"""Ancestry-informative markers from gnomAD's per-group allele frequencies (roadmap RM23).

gnomAD's genome sites VCFs carry, for every variant, the allele frequency (``AF_<group>``) and the number
of alleles genotyped (``AN_<group>``) in each genetic-ancestry group, and no individuals. This script turns
one chromosome's file into a small table of markers whose frequencies differ between groups, which
``just_dna_pipelines.ancestry.mixture`` reads to estimate a sample's mixture over the groups.

Three steps, each resumable through a done marker beside its output:

``extract``
    streams one ``.vcf.bgz`` and keeps PASS biallelic SNVs whose frequency differs between groups by at
    least ``--min-spread``, with every group's AF and AN, the largest frequency of any other allele at the
    position, and gnomAD's ``lcr`` / ``segdup`` flags. The file is read in pure Python (``zlib`` on BGZF
    blocks, split over worker processes at block boundaries), because the cluster's compute nodes have no
    bcftools and the environment no pysam. A file without its finished marker (``<file>.ok``) is refused.
``select``
    keeps sites genotyped in nearly everyone of every group, scores each pair of groups with Hudson's
    F_ST, and picks markers pair by pair in turn (so close pairs get as many as distant ones), never two
    within ``--min-distance`` base pairs (thinning by distance, which stands in for linkage).
``merge``
    joins the per-chromosome marker tables into one parquet: ``chrom`` (no ``chr``), ``pos`` (1-based),
    ``ref``, ``alt`` and ``AF_<group>`` per group.

``chromosome`` runs extract and select for one chromosome and is what the sbatch array task calls::

    sbatch --array=1-22 ... scripts/ancestry/gnomad_aims.sbatch VCF_DIR OUT_DIR
    uv run python scripts/ancestry/gnomad_aims.py merge --out-dir OUT_DIR
"""

from __future__ import annotations

import bisect
import json
import multiprocessing
import os
import time
import zlib
from array import array
from itertools import combinations
from pathlib import Path
from typing import Annotated, Optional

import numpy as np
import polars as pl
import typer

app = typer.Typer(add_completion=False, help=__doc__)

#: gnomAD v4.1 genomes' genetic-ancestry groups, as the INFO keys spell them.
GNOMAD_GROUPS: tuple[str, ...] = ("afr", "ami", "amr", "asj", "eas", "fin", "mid", "nfe", "remaining", "sas")
#: Groups a marker is chosen to tell apart. ``remaining`` is no population, and ``ami`` (Amish) is a small
#: founder group inside European ancestry; both stay in the table but pick no marker.
SELECTION_GROUPS: tuple[str, ...] = ("afr", "amr", "asj", "eas", "fin", "mid", "nfe", "sas")
AUTOSOMES: tuple[str, ...] = tuple(str(i) for i in range(1, 23))
#: GRCh38 autosome lengths (the assembly's own), used only to share the marker target between chromosomes.
GRCH38_LENGTHS: dict[str, int] = {
    "1": 248956422, "2": 242193529, "3": 198295559, "4": 190214555, "5": 181538259, "6": 170805979,
    "7": 159345973, "8": 145138636, "9": 138394717, "10": 133797422, "11": 135086622, "12": 133275309,
    "13": 114364328, "14": 107043718, "15": 101991189, "16": 90338345, "17": 83257441, "18": 80373285,
    "19": 58617616, "20": 64444167, "21": 46709983, "22": 50818468,
}
BGZF_MAGIC = b"\x1f\x8b\x08\x04"
VCF_NAME = "gnomad.genomes.v4.1.sites.chr{chrom}.vcf.bgz"
TEMPFAIL = 75  # EX_TEMPFAIL: the input is not there yet, run the task again later
_BASES = frozenset((b"A", b"C", b"G", b"T"))


# --------------------------------------------------------------------------- BGZF, split at blocks


def _block_size(header: bytes) -> int:
    """Total size of the BGZF block whose first 18 bytes are ``header``, or 0 when it is not one."""
    if len(header) < 18 or header[:4] != BGZF_MAGIC or header[12:16] != b"BC\x02\x00":
        return 0
    return int.from_bytes(header[16:18], "little") + 1


def find_block(path: Path, offset: int, window: int = 1 << 18) -> Optional[tuple[int, int]]:
    """The first BGZF block starting at or after ``offset``: ``(its start, the next block's start)``.

    A hit is accepted only when the block it names is followed by another block (or the file's end), so a
    chance occurrence of the magic bytes inside compressed data is not taken for a block.
    """
    size = path.stat().st_size
    with path.open("rb") as handle:
        handle.seek(offset)
        data = handle.read(window)
        at = data.find(BGZF_MAGIC)
        while at >= 0:
            start = offset + at
            block = _block_size(data[at:at + 18])
            if block:
                following = start + block
                if following == size:
                    return start, following
                handle.seek(following)
                if _block_size(handle.read(18)):
                    return start, following
            at = data.find(BGZF_MAGIC, at + 1)
    return None


def split_points(path: Path, parts: int) -> list[tuple[Optional[int], int, int]]:
    """``(block before, start, end)`` for up to ``parts`` contiguous ranges of whole BGZF blocks.

    A range's lines are those that begin inside it. The block before a range is read only for its last
    byte, which says whether the range opens at a line's start.
    """
    size = path.stat().st_size
    starts: list[tuple[Optional[int], int]] = [(None, 0)]
    for i in range(1, parts):
        found = find_block(path, size * i // parts)
        if found is not None and found[1] < size and found[1] > starts[-1][1]:
            starts.append(found)
    ends = [start for _, start in starts[1:]] + [size]
    return [(before, start, end) for (before, start), end in zip(starts, ends)]


def _read_block(handle) -> Optional[tuple[int, bytes]]:
    """The next block's ``(compressed size, inflated bytes)``, or ``None`` at the end of the file."""
    header = handle.read(18)
    if len(header) < 18:
        return None
    size = _block_size(header)
    if not size:
        raise ValueError("not a BGZF block where one was expected")
    rest = handle.read(size - 18)
    return size, zlib.decompress(rest[:-8], -15)


def scan_range(
    path: str,
    before: Optional[int],
    start: int,
    end: int,
    groups: tuple[str, ...],
    spread_groups: tuple[str, ...],
    min_spread: float,
    min_global_af: float,
) -> dict:
    """Candidate sites among the lines that begin in ``[start, end)`` of the BGZF file at ``path``.

    Runs in a worker process and uses the standard library only. Returns flat arrays (``n`` sites, the
    per-group values ``n * len(groups)`` long in ``groups`` order) and the counts read.
    """
    af_keys = [f";AF_{g}=".encode() for g in groups]
    an_keys = [f";AN_{g}=".encode() for g in groups]
    spread_idx = [groups.index(g) for g in spread_groups]
    n_groups = len(groups)
    pos_out, af_out, other_out = array("I"), array("f"), array("f")
    group_af, group_an = array("f"), array("i")
    refs, alts, flags = bytearray(), bytearray(), bytearray()
    chrom = b""
    lines_read = pass_snvs = inflated = 0
    cur_pos = b""
    cur_afs: list[float] = []
    cur_rows: list[tuple[int, int]] = []

    def close_group() -> None:
        for k, row in cur_rows:
            other_out[row] = max((a for i, a in enumerate(cur_afs) if i != k), default=0.0)

    with open(path, "rb", buffering=1 << 23) as handle:
        skipping = False
        if before is not None:
            handle.seek(before)
            block = _read_block(handle)
            skipping = block is not None and not block[1].endswith(b"\n")
        handle.seek(start)
        offset = start
        tail = b""
        finishing = False
        while True:
            if offset >= end:
                if not tail or skipping:
                    break
                finishing = True  # the last line of the range runs on into the next one
            block = _read_block(handle)
            if block is None:
                break
            offset += block[0]
            data = block[1]
            inflated += len(data)
            if skipping:
                cut = data.find(b"\n")
                if cut < 0:
                    continue
                data = data[cut + 1:]
                skipping = False
            lines = (tail + data).split(b"\n")
            tail = lines.pop()
            if finishing:
                if not lines:
                    continue
                lines = lines[:1]
                tail = b""
            for line in lines:
                if line[:1] == b"#" or not line:
                    continue
                lines_read += 1
                c = line.split(b"\t", 8)
                info = b";" + c[7]  # every key, the first too, now follows a semicolon
                i = info.find(b";AF=")
                af = float(info[i + 4:info.find(b";", i + 4)]) if i >= 0 else 0.0
                if c[1] != cur_pos:
                    if cur_rows:
                        close_group()
                    cur_pos = c[1]
                    cur_afs = [af]
                    cur_rows = []
                else:
                    cur_afs.append(af)
                if c[6] != b"PASS" or c[3] not in _BASES or c[4] not in _BASES:
                    continue
                pass_snvs += 1
                if af < min_global_af:
                    continue
                afs: list[float] = []
                ans: list[int] = []
                at = 0
                for af_key, an_key in zip(af_keys, an_keys):
                    j = info.find(an_key, at)
                    if j < 0:
                        j = info.find(an_key)
                        if j < 0:
                            break
                    k = info.find(af_key, at)
                    if k < 0:
                        k = info.find(af_key)
                        if k < 0:
                            break
                    at = min(j, k)
                    j += len(an_key)
                    k += len(af_key)
                    j_end = info.find(b";", j)
                    k_end = info.find(b";", k)
                    ans.append(int(info[j:j_end] if j_end >= 0 else info[j:]))
                    afs.append(float(info[k:k_end] if k_end >= 0 else info[k:]))
                if len(afs) < n_groups:
                    continue
                chosen = [afs[i] for i in spread_idx]
                if max(chosen) - min(chosen) < min_spread:
                    continue
                padded = info + b";"
                chrom = c[0]
                cur_rows.append((len(cur_afs) - 1, len(pos_out)))
                pos_out.append(int(c[1]))
                af_out.append(af)
                other_out.append(0.0)
                refs += c[3]
                alts += c[4]
                flags.append((1 if b";lcr;" in padded else 0) | (2 if b";segdup;" in padded else 0))
                group_af.extend(afs)
                group_an.extend(ans)
        if cur_rows:
            close_group()
    return {
        "chrom": chrom.decode(), "pos": pos_out.tobytes(), "af": af_out.tobytes(), "other": other_out.tobytes(),
        "ref": bytes(refs), "alt": bytes(alts), "flags": bytes(flags),
        "group_af": group_af.tobytes(), "group_an": group_an.tobytes(),
        "lines": lines_read, "pass_snvs": pass_snvs, "compressed": end - start, "inflated": inflated,
    }


def _scan_star(args: tuple) -> dict:
    return scan_range(*args)


def candidates_frame(parts: list[dict], groups: tuple[str, ...]) -> pl.DataFrame:
    """The workers' arrays as one frame, ordered by position."""
    n_groups = len(groups)
    frames: list[pl.DataFrame] = []
    for part in parts:
        pos = np.frombuffer(part["pos"], dtype=np.uint32)
        if not len(pos):
            continue
        flags = np.frombuffer(part["flags"], dtype=np.uint8)
        group_af = np.frombuffer(part["group_af"], dtype=np.float32).reshape(-1, n_groups)
        group_an = np.frombuffer(part["group_an"], dtype=np.int32).reshape(-1, n_groups)
        columns: dict[str, object] = {
            "chrom": [part["chrom"].removeprefix("chr")] * len(pos),
            "pos": pos,
            "ref": [chr(b) for b in part["ref"]],
            "alt": [chr(b) for b in part["alt"]],
            "af": np.frombuffer(part["af"], dtype=np.float32),
            "other_af_max": np.frombuffer(part["other"], dtype=np.float32),
            "lcr": (flags & 1).astype(bool),
            "segdup": (flags & 2).astype(bool),
        }
        for i, group in enumerate(groups):
            columns[f"AF_{group}"] = group_af[:, i]
        for i, group in enumerate(groups):
            columns[f"AN_{group}"] = group_an[:, i]
        frames.append(pl.DataFrame(columns))
    if not frames:
        return pl.DataFrame(schema={"chrom": pl.String, "pos": pl.UInt32})
    return pl.concat(frames).sort("pos")


def extract_candidates(
    vcf: Path,
    workers: int,
    parts_per_worker: int = 8,
    groups: tuple[str, ...] = GNOMAD_GROUPS,
    spread_groups: tuple[str, ...] = SELECTION_GROUPS,
    min_spread: float = 0.05,
    min_global_af: float = 1e-4,
) -> tuple[pl.DataFrame, dict]:
    """Every candidate site of one sites VCF, and what reading it cost."""
    started = time.monotonic()
    ranges = split_points(vcf, max(1, workers * parts_per_worker))
    jobs = [(str(vcf), before, start, end, groups, spread_groups, min_spread, min_global_af)
            for before, start, end in ranges]
    if workers <= 1:
        parts = [scan_range(*job) for job in jobs]
    else:
        with multiprocessing.get_context("spawn").Pool(workers) as pool:
            parts = pool.map(_scan_star, jobs, chunksize=1)
    seconds = time.monotonic() - started
    frame = candidates_frame(parts, groups)
    size = vcf.stat().st_size
    stats = {
        "vcf": vcf.name, "bytes": size, "workers": workers, "ranges": len(ranges),
        "seconds": round(seconds, 1), "compressed_mb_per_s": round(size / 1e6 / seconds, 1),
        "inflated_bytes": sum(p["inflated"] for p in parts),
        "lines": sum(p["lines"] for p in parts), "pass_snvs": sum(p["pass_snvs"] for p in parts),
        "candidates": frame.height, "min_spread": min_spread, "min_global_af": min_global_af,
    }
    return frame, stats


# --------------------------------------------------------------------------- choosing the markers


def hudson_fst(p1: np.ndarray, n1: np.ndarray, p2: np.ndarray, n2: np.ndarray) -> np.ndarray:
    """Hudson's F_ST per site for two groups (Bhatia et al. 2013, eq. 10), from frequencies and allele counts.

    The numerator takes off each group's sampling variance, so a small group's noisy frequency does not
    read as divergence on average. Sites fixed alike in both groups score 0.
    """
    n1 = np.maximum(n1.astype(np.float64), 2.0)
    n2 = np.maximum(n2.astype(np.float64), 2.0)
    numerator = (p1 - p2) ** 2 - p1 * (1 - p1) / (n1 - 1) - p2 * (1 - p2) / (n2 - 1)
    denominator = p1 * (1 - p2) + p2 * (1 - p1)
    return np.where(denominator > 0, numerator / np.where(denominator > 0, denominator, 1.0), 0.0)


def usable_sites(
    candidates: pl.DataFrame,
    groups: tuple[str, ...] = GNOMAD_GROUPS,
    min_an_fraction: float = 0.9,
    max_other_af: float = 0.001,
) -> pl.DataFrame:
    """Candidates genotyped in nearly everyone of every group, alone at their position, outside flagged sequence.

    ``min_an_fraction`` is taken of each group's largest AN among the candidates (the group's size as this
    chromosome shows it). A position listed twice among the candidates is dropped whole.
    """
    if not candidates.height:
        return candidates
    enough = pl.all_horizontal(
        [pl.col(f"AN_{g}") >= min_an_fraction * pl.col(f"AN_{g}").max() for g in groups]
    )
    return (
        candidates.filter(enough & ~pl.col("lcr") & ~pl.col("segdup") & (pl.col("other_af_max") < max_other_af))
        .filter(pl.len().over("pos") == 1)
        .sort("pos")
    )


def pick_markers(
    positions: np.ndarray,
    scores: np.ndarray,
    quota_per_pair: int,
    min_distance: int,
    min_score: float = 0.0,
) -> list[int]:
    """Row indices chosen from ``scores`` (sites by pairs): each pair in turn takes its best site still free.

    A site is free when no chosen site lies within ``min_distance`` base pairs. A pair stops when it has
    added its quota of sites, or when its next best score is not above ``min_score``; so the pairs together
    choose ``quota_per_pair`` times their number, less only where a pair runs out of sites that separate it.
    The result is in order of choice.
    """
    n_pairs = scores.shape[1]
    order = [np.argsort(-scores[:, j], kind="stable") for j in range(n_pairs)]
    cursor = [0] * n_pairs
    taken = [0] * n_pairs
    active = set(range(n_pairs))
    chosen_positions: list[int] = []
    chosen: list[int] = []
    chosen_set: set[int] = set()
    while active:
        for j in sorted(active):
            if taken[j] >= quota_per_pair:
                active.discard(j)
                continue
            picked = False
            while cursor[j] < len(order[j]):
                row = int(order[j][cursor[j]])
                cursor[j] += 1
                if scores[row, j] <= min_score:
                    cursor[j] = len(order[j])
                    break
                if row in chosen_set:
                    continue  # another pair's site serves this pair too, and costs it nothing of its quota
                pos = int(positions[row])
                at = bisect.bisect_left(chosen_positions, pos)
                near_left = at > 0 and pos - chosen_positions[at - 1] < min_distance
                near_right = at < len(chosen_positions) and chosen_positions[at] - pos < min_distance
                if near_left or near_right:
                    continue
                chosen_positions.insert(at, pos)
                chosen.append(row)
                chosen_set.add(row)
                taken[j] += 1
                picked = True
                break
            if not picked:
                active.discard(j)
    return chosen


def select_markers(
    candidates: pl.DataFrame,
    target: int,
    min_distance: int = 2000,
    selection_groups: tuple[str, ...] = SELECTION_GROUPS,
    groups: tuple[str, ...] = GNOMAD_GROUPS,
    min_an_fraction: float = 0.9,
    max_other_af: float = 0.001,
) -> pl.DataFrame:
    """About ``target`` markers of one chromosome: ``chrom``, ``pos``, ``ref``, ``alt`` and each group's AF."""
    usable = usable_sites(candidates, groups, min_an_fraction, max_other_af)
    keep = ["chrom", "pos", "ref", "alt", *[f"AF_{g}" for g in groups]]
    if not usable.height:
        return usable.select([c for c in keep if c in usable.columns])
    pairs = list(combinations(selection_groups, 2))
    scores = np.column_stack([
        hudson_fst(
            usable[f"AF_{a}"].to_numpy().astype(np.float64), usable[f"AN_{a}"].to_numpy(),
            usable[f"AF_{b}"].to_numpy().astype(np.float64), usable[f"AN_{b}"].to_numpy(),
        )
        for a, b in pairs
    ])
    quota = max(1, -(-target // len(pairs)))
    rows = pick_markers(usable["pos"].to_numpy(), scores, quota, min_distance)
    return usable[sorted(rows)].select(keep)


# --------------------------------------------------------------------------- files and commands


def _done(path: Path) -> Path:
    return path.with_name(path.name + ".done")


def _write_done(path: Path, record: dict) -> None:
    _done(path).write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def _write_parquet(frame: pl.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    frame.write_parquet(partial, compression="zstd")
    os.replace(partial, path)


def candidates_path(out_dir: Path, chrom: str) -> Path:
    return out_dir / "candidates" / f"chr{chrom}.parquet"


def markers_path(out_dir: Path, chrom: str) -> Path:
    return out_dir / "markers" / f"chr{chrom}.parquet"


def chromosome_target(chrom: str, target_total: int) -> int:
    """This chromosome's share of the genome-wide marker target, by length."""
    return max(1, round(target_total * GRCH38_LENGTHS[chrom] / sum(GRCH38_LENGTHS.values())))


VcfOpt = Annotated[Path, typer.Option(help="One chromosome's gnomAD sites VCF (.vcf.bgz).")]
OutOpt = Annotated[Path, typer.Option(help="Folder for candidates/, markers/ and the merged table.")]
ChromOpt = Annotated[str, typer.Option(help="Chromosome, without 'chr' (1 to 22).")]


@app.command()
def extract(
    vcf: VcfOpt,
    chrom: ChromOpt,
    out_dir: OutOpt,
    workers: Annotated[int, typer.Option(help="Worker processes.")] = len(os.sched_getaffinity(0)),
    min_spread: Annotated[float, typer.Option(help="Smallest AF difference between two groups.")] = 0.05,
    marker_suffix: Annotated[str, typer.Option(help="Suffix of the file that says the VCF is complete.")] = ".ok",
    force: Annotated[bool, typer.Option(help="Read again even when done.")] = False,
) -> None:
    """Read one chromosome's VCF into ``candidates/chr<chrom>.parquet``."""
    out = candidates_path(out_dir, chrom)
    if _done(out).exists() and out.exists() and not force:
        typer.echo(f"have {out}")
        return
    if marker_suffix and not vcf.with_name(vcf.name + marker_suffix).exists():
        typer.echo(f"{vcf} has no {marker_suffix} marker yet: not read")
        raise typer.Exit(TEMPFAIL)
    frame, stats = extract_candidates(vcf, workers, min_spread=min_spread)
    _write_parquet(frame, out)
    _write_done(out, stats)
    typer.echo(json.dumps(stats))


@app.command()
def select(
    chrom: ChromOpt,
    out_dir: OutOpt,
    target_total: Annotated[int, typer.Option(help="Markers wanted over the 22 autosomes.")] = 250_000,
    min_distance: Annotated[int, typer.Option(help="Least distance between two markers, bp.")] = 2000,
    min_an_fraction: Annotated[float, typer.Option(help="Least AN, as a share of the group's largest.")] = 0.9,
    force: Annotated[bool, typer.Option(help="Choose again even when done.")] = False,
) -> None:
    """Choose one chromosome's markers from its candidates into ``markers/chr<chrom>.parquet``."""
    source = candidates_path(out_dir, chrom)
    out = markers_path(out_dir, chrom)
    if _done(out).exists() and out.exists() and not force:
        typer.echo(f"have {out}")
        return
    if not _done(source).exists():
        typer.echo(f"{source} is not finished: nothing chosen")
        raise typer.Exit(TEMPFAIL)
    candidates = pl.read_parquet(source)
    target = chromosome_target(chrom, target_total)
    markers = select_markers(candidates, target, min_distance, min_an_fraction=min_an_fraction)
    _write_parquet(markers, out)
    record = {
        "chrom": chrom, "candidates": candidates.height,
        "usable": usable_sites(candidates, min_an_fraction=min_an_fraction).height,
        "markers": markers.height, "target": target, "min_distance": min_distance,
        "min_an_fraction": min_an_fraction, "selection_groups": list(SELECTION_GROUPS),
    }
    _write_done(out, record)
    typer.echo(json.dumps(record))


@app.command()
def chromosome(
    vcf_dir: Annotated[Path, typer.Option(help="Folder holding the gnomAD sites VCFs.")],
    out_dir: OutOpt,
    chrom: ChromOpt,
    workers: Annotated[int, typer.Option(help="Worker processes.")] = len(os.sched_getaffinity(0)),
    target_total: Annotated[int, typer.Option(help="Markers wanted over the 22 autosomes.")] = 250_000,
    min_distance: Annotated[int, typer.Option(help="Least distance between two markers, bp.")] = 2000,
) -> None:
    """Extract, then select, one chromosome (the sbatch array task). Steps already done are skipped."""
    if chrom not in GRCH38_LENGTHS:
        typer.echo(f"chromosome {chrom!r} is not an autosome: the estimator reads 1 to 22 only")
        raise typer.Exit(2)
    extract(vcf=vcf_dir / VCF_NAME.format(chrom=chrom), chrom=chrom, out_dir=out_dir, workers=workers,
            min_spread=0.05, marker_suffix=".ok", force=False)
    select(chrom=chrom, out_dir=out_dir, target_total=target_total, min_distance=min_distance,
           min_an_fraction=0.9, force=False)


@app.command()
def merge(
    out_dir: OutOpt,
    output: Annotated[Optional[Path], typer.Option(help="The merged table (default: OUT_DIR/gnomad_aims.parquet).")] = None,
) -> None:
    """Join the finished chromosomes' markers into one table, and say which chromosomes it holds."""
    finished = [c for c in AUTOSOMES if _done(markers_path(out_dir, c)).exists()]
    if not finished:
        typer.echo("no chromosome is finished")
        raise typer.Exit(TEMPFAIL)
    table = pl.concat([pl.read_parquet(markers_path(out_dir, c)) for c in finished])
    target = output or out_dir / "gnomad_aims.parquet"
    _write_parquet(table, target)
    record = {
        "source": "gnomAD v4.1 genome sites, per-group allele frequencies",
        "chromosomes": finished, "missing_chromosomes": [c for c in AUTOSOMES if c not in finished],
        "markers": table.height, "bytes": target.stat().st_size,
        "groups": [c.removeprefix("AF_") for c in table.columns if c.startswith("AF_")],
    }
    target.with_suffix(".json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    typer.echo(json.dumps(record))


if __name__ == "__main__":
    app()
