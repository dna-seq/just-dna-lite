"""The gnomAD marker extraction (scripts/ancestry/gnomad_aims.py) on a synthetic sites VCF.

The expected sites are worked out here from the plain text of the VCF, never copied from a run.
"""

from __future__ import annotations

import random
import struct
import sys
import zlib
from itertools import combinations
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from typer.testing import CliRunner

ANCESTRY_DIR = Path(__file__).resolve().parents[1] / "scripts" / "ancestry"
sys.path.insert(0, str(ANCESTRY_DIR))

import gnomad_aims  # noqa: E402
from gnomad_aims import (  # noqa: E402
    GNOMAD_GROUPS,
    SELECTION_GROUPS,
    extract_candidates,
    hudson_fst,
    pick_markers,
    select_markers,
    split_points,
    usable_sites,
)

MIN_SPREAD = 0.05
MIN_GLOBAL_AF = 1e-4


def bgzf_bytes(text: bytes, block: int) -> bytes:
    """``text`` as BGZF: independent raw-deflate blocks of ``block`` bytes, then the empty end block."""
    out = bytearray()
    for start in list(range(0, len(text), block)) + [len(text)]:
        chunk = text[start:start + block]
        deflater = zlib.compressobj(6, zlib.DEFLATED, -15)
        body = deflater.compress(chunk) + deflater.flush()
        size = 18 + len(body) + 8
        out += b"\x1f\x8b\x08\x04" + b"\x00" * 4 + b"\x00\xff" + struct.pack("<H", 6)
        out += b"BC" + struct.pack("<HH", 2, size - 1) + body
        out += struct.pack("<II", zlib.crc32(chunk), len(chunk))
    return bytes(out)


def synthetic_records(seed: int, n: int) -> list[dict]:
    """Records with every case the reader must tell apart, in position order."""
    rng = random.Random(seed)
    records: list[dict] = []
    pos = 10_000
    for i in range(n):
        if rng.random() > 0.25:  # three in four records open a new position
            pos += rng.randint(1, 900)
        kind = rng.random()
        ref = rng.choice("ACGT")
        alt = rng.choice([b for b in "ACGT" if b != ref])
        if kind < 0.1:
            alt = ref + "T"  # an insertion
        elif kind < 0.15:
            ref = ref + "G"  # a deletion
        elif kind < 0.18:
            alt = "*"
        base = rng.choice([0.0, 0.00003, 0.02, 0.2, 0.5])
        afs = {g: min(1.0, max(0.0, base + rng.uniform(-0.2, 0.2) * (base > 0.01))) for g in GNOMAD_GROUPS}
        ans = {g: rng.choice([200, 2000, 30000]) for g in GNOMAD_GROUPS}
        records.append({
            "pos": pos, "ref": ref, "alt": alt,
            "filter": rng.choice(["PASS", "PASS", "PASS", "AS_VQSR", "AC0"]),
            "af": sum(afs.values()) / len(afs) if i % 17 else None,  # some records state no overall AF
            "afs": afs, "ans": ans,
            "drop_group": rng.choice(GNOMAD_GROUPS) if rng.random() < 0.05 else None,
            "lcr": rng.random() < 0.1, "segdup": rng.random() < 0.1,
            "padding": "x" * rng.randint(0, 400),
        })
    return records


def record_line(record: dict) -> str:
    info = ["AC=5", "AN=1000"]
    if record["af"] is not None:
        info.append(f"AF={record['af']:.6g}")
    info.append(f"junk={record['padding']}")
    for group in GNOMAD_GROUPS:
        if group == record["drop_group"]:
            continue
        # The sex-split keys share a prefix with the ones read, and must not be taken for them.
        info += [f"AC_{group}=3", f"AF_{group}_XX=0.999", f"AN_{group}={record['ans'][group]}",
                 f"AF_{group}={record['afs'][group]:.6g}"]
    if record["lcr"]:
        info.insert(3, "lcr")
    if record["segdup"]:
        info.append("segdup")
    return "\t".join(["chr21", str(record["pos"]), ".", record["ref"], record["alt"], ".", record["filter"],
                      ";".join(info)])


def expected_candidates(records: list[dict]) -> dict[int, dict]:
    """What the reader must keep, by position, from the records themselves."""
    by_pos: dict[int, list[dict]] = {}
    for record in records:
        by_pos.setdefault(record["pos"], []).append(record)
    kept: dict[int, dict] = {}
    for record in records:
        af = float(f"{record['af']:.6g}") if record["af"] is not None else 0.0
        afs = {g: float(f"{record['afs'][g]:.6g}") for g in GNOMAD_GROUPS}
        chosen = [afs[g] for g in SELECTION_GROUPS]
        if (record["filter"] != "PASS" or record["ref"] not in "ACGT" or record["alt"] not in "ACGT"
                or len(record["ref"]) != 1 or len(record["alt"]) != 1 or record["drop_group"] is not None
                or af < MIN_GLOBAL_AF or max(chosen) - min(chosen) < MIN_SPREAD):
            continue
        others = [float(f"{r['af']:.6g}") if r["af"] is not None else 0.0 for r in by_pos[record["pos"]] if r is not record]
        kept.setdefault(record["pos"], {"rows": []})["rows"].append({
            "ref": record["ref"], "alt": record["alt"], "afs": afs, "ans": record["ans"],
            "other": max(others, default=0.0), "lcr": record["lcr"], "segdup": record["segdup"],
        })
    return kept


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[dict]]:
    records = synthetic_records(seed=7, n=3000)
    header = "##fileformat=VCFv4.2\n##INFO=<ID=AF,Number=A,Type=Float>\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
    text = (header + "\n".join(record_line(r) for r in records) + "\n").encode()
    path = tmp_path_factory.mktemp("gnomad") / "gnomad.genomes.v4.1.sites.chr21.vcf.bgz"
    path.write_bytes(bgzf_bytes(text, block=3000))
    return path, records


def as_rows(frame: pl.DataFrame) -> set[tuple]:
    return set(frame.select("pos", "ref", "alt").iter_rows())


def test_the_reader_keeps_exactly_the_sites_the_text_says(synthetic: tuple[Path, list[dict]]) -> None:
    path, records = synthetic
    expected = expected_candidates(records)
    frame, stats = extract_candidates(path, workers=1, parts_per_worker=1, min_spread=MIN_SPREAD,
                                      min_global_af=MIN_GLOBAL_AF)
    want = {(pos, row["ref"], row["alt"]) for pos, site in expected.items() for row in site["rows"]}
    assert want, "the synthetic file must hold sites to keep"
    assert as_rows(frame) == want
    assert stats["lines"] == len(records)
    assert frame["chrom"].unique().to_list() == ["21"]
    # Whole rows as sets (a position may hold the same allele twice): the values are the text's, as float32.
    def stored(value: float) -> float:
        return float(np.float32(value))

    want_rows = {
        (pos, row["ref"], row["alt"], *[stored(row["afs"][g]) for g in GNOMAD_GROUPS],
         *[row["ans"][g] for g in GNOMAD_GROUPS], stored(row["other"]), row["lcr"], row["segdup"])
        for pos, site in expected.items() for row in site["rows"]
    }
    got_rows = set(frame.select(
        "pos", "ref", "alt", *[f"AF_{g}" for g in GNOMAD_GROUPS], *[f"AN_{g}" for g in GNOMAD_GROUPS],
        "other_af_max", "lcr", "segdup",
    ).iter_rows())
    assert got_rows == want_rows


@pytest.mark.parametrize("parts", [2, 7, 40, 500])
def test_splitting_the_file_changes_nothing(synthetic: tuple[Path, list[dict]], parts: int) -> None:
    """Lines that straddle a range's edge are read once, by the range they begin in."""
    path, records = synthetic
    whole, _ = extract_candidates(path, workers=1, parts_per_worker=1)
    split, stats = extract_candidates(path, workers=1, parts_per_worker=parts)
    assert stats["ranges"] > 1
    assert stats["lines"] == len(records)
    assert split.drop("other_af_max").equals(whole.drop("other_af_max"))
    # A position's records can fall either side of an edge, so a split read may miss another allele there.
    assert (split["other_af_max"] <= whole["other_af_max"]).all()


def test_ranges_tile_the_file(synthetic: tuple[Path, list[dict]]) -> None:
    path, _ = synthetic
    ranges = split_points(path, 13)
    assert ranges[0][:2] == (None, 0)
    assert ranges[-1][2] == path.stat().st_size
    assert all(a[2] == b[1] for a, b in zip(ranges, ranges[1:]))
    assert all(before is not None and before < start for before, start, _ in ranges[1:])


def test_worker_processes_give_the_same_sites(synthetic: tuple[Path, list[dict]]) -> None:
    path, _ = synthetic
    whole, _ = extract_candidates(path, workers=1, parts_per_worker=4)
    pooled, _ = extract_candidates(path, workers=2, parts_per_worker=2)
    assert pooled.equals(whole)


def test_a_file_without_its_finished_marker_is_not_read(synthetic: tuple[Path, list[dict]], tmp_path: Path) -> None:
    path, _ = synthetic
    runner = CliRunner()
    args = ["extract", "--vcf", str(path), "--chrom", "21", "--out-dir", str(tmp_path), "--workers", "1"]
    refused = runner.invoke(gnomad_aims.app, args)
    assert refused.exit_code == gnomad_aims.TEMPFAIL
    assert not (tmp_path / "candidates").exists()
    marker = path.with_name(path.name + ".ok")
    marker.touch()
    try:
        assert runner.invoke(gnomad_aims.app, args).exit_code == 0
    finally:
        marker.unlink()
    out = gnomad_aims.candidates_path(tmp_path, "21")
    assert out.exists() and out.with_name(out.name + ".done").exists()
    # Selection and the merge run on what extraction wrote, and the merged table has the documented columns.
    assert runner.invoke(gnomad_aims.app, ["select", "--chrom", "21", "--out-dir", str(tmp_path),
                                           "--target-total", "100000", "--min-distance", "500",
                                           "--min-an-fraction", "0"]).exit_code == 0
    assert runner.invoke(gnomad_aims.app, ["merge", "--out-dir", str(tmp_path)]).exit_code == 0
    merged = pl.read_parquet(tmp_path / "gnomad_aims.parquet")
    assert merged.columns == ["chrom", "pos", "ref", "alt", *[f"AF_{g}" for g in GNOMAD_GROUPS]]
    assert merged.height > 0
    assert set(merged["pos"]) <= set(pl.read_parquet(out)["pos"])
    gaps = merged["pos"].sort().diff().drop_nulls()
    assert gaps.len() == 0 or gaps.min() >= 500


def test_hudson_fst_matches_its_formula_and_is_symmetric() -> None:
    p1, p2 = np.array([0.1, 0.5, 0.0, 0.3]), np.array([0.7, 0.5, 0.0, 0.3])
    n1, n2 = np.array([100, 100, 100, 100]), np.array([40, 40, 40, 40])
    got = hudson_fst(p1, n1, p2, n2)
    by_hand = ((0.1 - 0.7) ** 2 - 0.1 * 0.9 / 99 - 0.7 * 0.3 / 39) / (0.1 * 0.3 + 0.7 * 0.9)
    assert got[0] == pytest.approx(by_hand)
    assert np.allclose(got, hudson_fst(p2, n2, p1, n1))
    assert got[2] == 0.0  # fixed alike in both groups: nothing to divide by, no divergence
    assert got[1] < 0 and got[3] < 0  # equal frequencies score below zero once sampling noise is taken off
    assert got[0] > got[1]


def test_pairs_take_turns_and_markers_keep_their_distance() -> None:
    positions = np.array([100, 150, 5000, 5100, 9000, 20000])
    #                 pair 0 likes the first two sites, pair 1 the next two
    scores = np.array([[0.9, 0.0], [0.8, 0.0], [0.1, 0.7], [0.05, 0.6], [0.3, 0.2], [0.2, 0.1]])
    chosen = pick_markers(positions, scores, quota_per_pair=2, min_distance=1000)
    picked = sorted(int(positions[i]) for i in chosen)
    assert all(b - a >= 1000 for a, b in zip(picked, picked[1:]))
    # Each pair's best site first. Then pair 0's second best lies too close, so it takes its next free one;
    # pair 1's second best lies too close too, its next is the site pair 0 just took (which costs it
    # nothing), so it adds the one after.
    assert chosen == [0, 2, 4, 5]
    # A pair never takes a site that does not separate it.
    assert pick_markers(positions, np.zeros_like(scores), quota_per_pair=2, min_distance=0) == []
    # Without a distance, quota two per pair is the two best of each.
    assert set(pick_markers(positions, scores, quota_per_pair=2, min_distance=0)) == {0, 1, 2, 3}


def candidate_table(rows: list[dict]) -> pl.DataFrame:
    base = {"chrom": "21", "ref": "A", "alt": "G", "af": 0.2, "other_af_max": 0.0, "lcr": False, "segdup": False}
    filled = []
    for row in rows:
        full = {**base, **{f"AF_{g}": 0.2 for g in GNOMAD_GROUPS}, **{f"AN_{g}": 1000 for g in GNOMAD_GROUPS}, **row}
        filled.append(full)
    return pl.DataFrame(filled).with_columns(pl.col("pos").cast(pl.UInt32))


def test_only_sites_genotyped_in_every_group_alone_and_unflagged_are_usable() -> None:
    table = candidate_table([
        {"pos": 1000, "AF_afr": 0.9},
        {"pos": 2000, "AF_afr": 0.9, "AN_mid": 500},        # half of the group missing
        {"pos": 3000, "AF_afr": 0.9, "lcr": True},
        {"pos": 4000, "AF_afr": 0.9, "segdup": True},
        {"pos": 5000, "AF_afr": 0.9, "other_af_max": 0.01},  # a second common allele at the position
        {"pos": 6000, "AF_afr": 0.9},
        {"pos": 6000, "AF_afr": 0.8, "alt": "T"},            # listed twice
        {"pos": 7000, "AF_eas": 0.7, "AN_mid": 900},         # exactly at the 0.9 threshold: kept
    ])
    assert usable_sites(table)["pos"].to_list() == [1000, 7000]
    markers = select_markers(table, target=1000, min_distance=0)
    assert markers["pos"].to_list() == [1000, 7000]
    assert markers.columns == ["chrom", "pos", "ref", "alt", *[f"AF_{g}" for g in GNOMAD_GROUPS]]
    assert usable_sites(table.head(0)).height == 0


def test_every_pair_of_groups_gets_its_own_marker() -> None:
    """A site that separates one pair only is chosen for that pair, however weak it looks over all pairs."""
    rows = []
    pairs = list(combinations(SELECTION_GROUPS, 2))
    for i, (a, b) in enumerate(pairs):
        rows.append({"pos": 10_000 * (i + 1), **{f"AF_{g}": 0.5 for g in GNOMAD_GROUPS}, f"AF_{a}": 0.9, f"AF_{b}": 0.1})
    rows += [{"pos": 5_000_000 + 10_000 * i} for i in range(50)]  # separate nothing
    markers = select_markers(candidate_table(rows), target=len(pairs), min_distance=1000)
    assert set(markers["pos"]) == {10_000 * (i + 1) for i in range(len(pairs))}
