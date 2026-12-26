"""V9's file makers (RM17): an exome and a chip made from one truth set, on synthetic data with fixed seeds.

Ground truth is computed in the test from the same random draws the files are written from: which positions lie
inside the regions, which genotype each position holds, where the chain carries a position.
"""

import gzip
import random
from pathlib import Path

import pytest

from just_dna_pipelines.annotation.liftover import default_liftover_inputs
from just_dna_pipelines.runtime import load_env
from just_dna_pipelines.validation import downsample
from just_dna_pipelines.validation.downsample import ChipSite, Regions

SEED = 20261224
BASES = "ACGT"
VCF_HEADER = ("##fileformat=VCFv4.2\n##FORMAT=<ID=GT,Number=1,Type=String,Description=\"Genotype\">\n"
              "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\n")
#: The synthetic chain: GRCh37 position p of chr1 is GRCh38 position p + SHIFT, for p in [1, SPAN]; chr2 is not carried.
SHIFT, SPAN = 1000, 100_000


def _reference(chrom: str, pos: int) -> str | None:
    """A deterministic reference base for every position of chr1 and chr2."""
    return BASES[(pos * 7 + len(chrom)) % 4] if chrom in ("1", "2") else None


def _lift(chrom: str, pos: int) -> tuple[str, int, bool] | None:
    return ("1", pos + SHIFT, False) if chrom == "1" and 1 <= pos <= SPAN else None


def _regions(rng: random.Random, chrom: str = "1", n: int = 40) -> list[tuple[int, int]]:
    """Non-overlapping BED intervals (0-based, half-open) with gaps between them."""
    intervals, cursor = [], 500
    for _ in range(n):
        start = cursor + rng.randint(50, 800)
        end = start + rng.randint(1, 600)
        intervals.append((start, end))
        cursor = end
    return intervals


def _write_bed(path: Path, intervals: list[tuple[int, int]], chrom: str = "chr1") -> Path:
    path.write_text("".join(f"{chrom}\t{s}\t{e}\n" for s, e in intervals), encoding="utf-8")
    return path


def _inside(intervals: list[tuple[int, int]], pos: int) -> bool:
    return any(s < pos <= e for s, e in intervals)


def _write_vcf(path: Path, records: list[tuple[str, int, str, str, str]], filters: dict[int, str] | None = None) -> Path:
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write(VCF_HEADER)
        for chrom, pos, ref, alt, gt in records:
            handle.write(f"{chrom}\t{pos}\t.\t{ref}\t{alt}\t50\t{(filters or {}).get(pos, 'PASS')}\t.\tGT\t{gt}\n")
    return path


def _snv_records(rng: random.Random, positions: list[int]) -> list[tuple[str, int, str, str, str]]:
    records = []
    for pos in sorted(positions):
        ref = _reference("1", pos)
        alt = rng.choice([b for b in BASES if b != ref])
        records.append(("chr1", pos, ref, alt, rng.choice(["0/1", "1/1", "1|0"])))
    return records


def test_bed_edges_are_half_open_and_touching_intervals_merge(tmp_path: Path) -> None:
    bed = _write_bed(tmp_path / "r.bed", [(10, 20), (20, 30), (25, 40), (100, 101)])
    regions = downsample.read_bed(bed)
    assert regions.starts["1"] == [10, 100] and regions.ends["1"] == [40, 101]
    # BED start is 0-based and excluded as a 1-based position; BED end is included.
    assert [regions.contains("1", p) for p in (10, 11, 40, 41, 100, 101, 102)] == [False, True, True, False, False, True, False]
    assert not regions.contains("2", 15) and regions.bases() == 31


def test_the_exome_keeps_exactly_the_calls_inside_the_regions(tmp_path: Path) -> None:
    rng = random.Random(SEED)
    intervals = _regions(rng)
    last = intervals[-1][1] + 500
    # Every edge of every interval is a call, plus random positions, plus a contig the BED does not list.
    edges = {p for s, e in intervals for p in (s, s + 1, e, e + 1)}
    positions = sorted(edges | set(rng.sample(range(1, last), 600)))
    records = _snv_records(rng, positions) + [("chr2", intervals[0][0] + 1, "A", "C", "0/1"), ("chrUn_KI270742v1", 5, "A", "C", "0/1")]
    vcf = _write_vcf(tmp_path / "truth.vcf.gz", records)
    out = tmp_path / "exome.vcf.gz"
    counts = downsample.make_exome(vcf, _write_bed(tmp_path / "capture.bed", intervals), out)
    lines = gzip.open(out, "rt", encoding="utf-8").read().splitlines()
    kept = [(line.split("\t")[0], int(line.split("\t")[1])) for line in lines if not line.startswith("#")]
    expected = [("chr1", p) for p in positions if _inside(intervals, p)]
    assert kept == expected and 0 < len(expected) < len(positions)
    assert counts == {"records": len(records), "kept": len(expected)}
    # The header and each kept record are the source's, byte for byte.
    source = gzip.open(vcf, "rt", encoding="utf-8").read().splitlines()
    assert [line for line in lines if line.startswith("#")] == [line for line in source if line.startswith("#")]
    assert set(lines) <= set(source)


def _chip_fixture(tmp_path: Path) -> tuple[list[ChipSite], dict[int, tuple[str, int, str, str, str]], list[tuple[int, int]], Path, Path]:
    """Chip positions on GRCh37, a truth VCF on GRCh38 holding a variant at some of them, and confident regions."""
    rng = random.Random(SEED + 1)
    confident = _regions(rng, n=60)
    last = confident[-1][1]
    pos37 = sorted(rng.sample(range(1, last - SHIFT), 900))
    sites = [ChipSite(f"rs{p}", "1", p) for p in pos37] + [ChipSite("rs_unlifted", "2", 5000), ChipSite("i700", "1", SPAN + 50)]
    variant38 = sorted(rng.sample([p + SHIFT for p in pos37], 250))
    records = {r[1]: r for r in _snv_records(rng, variant38)}
    vcf = _write_vcf(tmp_path / "truth.vcf.gz", [records[p] for p in sorted(records)])
    return sites, records, confident, vcf, _write_bed(tmp_path / "confident.bed", confident)


def _letters(record: tuple[str, int, str, str, str]) -> str:
    _, _, ref, alt, gt = record
    return "".join(sorted([ref, alt][int(i)] for i in gt.replace("|", "/").split("/")))


def test_the_chip_states_reference_genotypes_only_inside_the_confident_regions(tmp_path: Path) -> None:
    sites, records, confident, vcf, bed = _chip_fixture(tmp_path)
    out = tmp_path / "chip.txt"
    counts = downsample.make_chip(vcf, bed, sites, _lift, _reference, out)
    rows = list(downsample.read_export(out))
    assert [(r[0], r[1], r[2]) for r in rows] == [(s.rsid, s.chrom, s.pos) for s in sites], "the chip's own rows, in its order"
    reference_rows = variant_rows = 0
    for rsid, chrom, pos, letters in rows:
        lifted = _lift(chrom, pos)
        if lifted is None:
            assert letters == "--", f"{rsid} is not carried by the chain and must be a no-call"
            continue
        pos38 = lifted[1]
        if pos38 in records:
            assert letters == _letters(records[pos38])
            variant_rows += 1
        elif _inside(confident, pos38):
            assert letters == _reference("1", pos38) * 2
            reference_rows += 1
        else:
            assert letters == "--", f"{rsid}: a reference genotype stated outside the confident regions"
    assert reference_rows > 50 and variant_rows == len(records)
    assert counts["reference"] == reference_rows and counts["variant"] == variant_rows
    assert counts["not_lifted"] == 2 and counts["outside_confident"] > 50
    assert sum(counts[k] for k in ("not_lifted", "variant", "reference", "outside_confident", "unstated")) == counts["sites"]


def test_a_position_an_indel_or_a_failed_call_touches_is_never_a_reference_genotype(tmp_path: Path) -> None:
    bed = _write_bed(tmp_path / "confident.bed", [(SHIFT, SHIFT + 5000)])
    sites = [ChipSite(f"rs{p}", "1", p) for p in (100, 201, 202, 203, 300, 400, 500, 600)]
    ref = lambda p: _reference("1", p + SHIFT)  # noqa: E731
    records = [
        ("chr1", SHIFT + 200, ref(200) + ref(201) + ref(202), ref(200), "0/1"),   # a deletion covering 201 and 202
        ("chr1", SHIFT + 300, ref(300), ref(300) + "TT", "0/1"),                  # an insertion at a chip position
        ("chr1", SHIFT + 400, ref(400), "<DEL>", "0/1"),                          # a symbolic allele
        ("chr1", SHIFT + 500, ref(500), "A" if ref(500) != "A" else "C", "./."),  # a no-call
        ("chr1", SHIFT + 600, ref(600), "A" if ref(600) != "A" else "C", "0/1"),  # fails its filter below
    ]
    vcf = _write_vcf(tmp_path / "truth.vcf.gz", records, filters={SHIFT + 600: "LowQual"})
    out = tmp_path / "chip.txt"
    counts = downsample.make_chip(vcf, bed, sites, _lift, _reference, out)
    letters = {pos: g for _, _, pos, g in downsample.read_export(out)}
    assert letters[100] == ref(100) * 2 and letters[203] == ref(203) * 2, "untouched positions are reference"
    assert all(letters[p] == "--" for p in (201, 202, 300, 400, 500, 600)), letters
    assert counts["unstated"] == 6 and counts["reference"] == 2


def test_positions_survive_the_round_trip_through_the_lift(tmp_path: Path) -> None:
    """Truth (GRCh38) to export (GRCh37) to VCF (GRCh38): every genotyped position lands where the truth has it,
    with the genotype the truth states, and reference genotypes are written as 0/0."""
    sites, records, confident, vcf, bed = _chip_fixture(tmp_path)
    export, back = tmp_path / "chip.txt", tmp_path / "chip.vcf.gz"
    downsample.make_chip(vcf, bed, sites, _lift, _reference, export)
    counts = downsample.chip_to_vcf(export, _lift, _reference, back, sample="P1", contig_lengths={"1": 248956422})
    lines = gzip.open(back, "rt", encoding="utf-8").read().splitlines()
    assert "##contig=<ID=chr1,length=248956422>" in lines and lines[[i for i, x in enumerate(lines) if x.startswith("#CHROM")][0]].endswith("\tP1")
    written = {}
    for line in lines:
        if not line.startswith("#"):
            chrom, pos, rsid, ref, alt, _qual, flt, _info, _fmt, gt = line.split("\t")
            assert chrom == "chr1" and flt == "." and ref == _reference("1", int(pos))
            alleles = [ref, *([] if alt == "." else alt.split(","))]
            written[int(pos)] = ("".join(sorted(alleles[int(i)] for i in gt.split("/"))), gt, rsid)
    genotyped = {s.pos + SHIFT for s in sites if _lift(s.chrom, s.pos) and (s.pos + SHIFT in records or _inside(confident, s.pos + SHIFT))}
    assert set(written) == genotyped, "exactly the positions the chip genotyped, at their GRCh38 place"
    for pos, (letters, gt, rsid) in written.items():
        assert rsid == f"rs{pos - SHIFT}"
        if pos in records:
            assert letters == _letters(records[pos]) and gt != "0/0"
        else:
            assert gt == "0/0" and letters == _reference("1", pos) * 2
    assert sorted(written) == list(written), "records are written in position order"
    assert counts["written"] == len(genotyped) and counts["reference_genotypes"] == len(genotyped) - len(records)
    assert counts["no_call"] + counts["written"] == counts["rows"]


def test_a_minus_strand_lift_complements_the_letters_both_ways(tmp_path: Path) -> None:
    def minus_lift(chrom: str, pos: int) -> tuple[str, int, bool] | None:
        return ("1", 50_000 - pos, True) if chrom == "1" else None

    bed = _write_bed(tmp_path / "confident.bed", [(0, 60_000)])
    target = 50_000 - 120
    ref = _reference("1", target)
    alt = next(b for b in BASES if b not in (ref, ref.translate(downsample.COMPLEMENT)))
    vcf = _write_vcf(tmp_path / "truth.vcf.gz", [("chr1", target, ref, alt, "0/1")])
    export, back = tmp_path / "chip.txt", tmp_path / "chip.vcf.gz"
    downsample.make_chip(vcf, bed, [ChipSite("rs1", "1", 120), ChipSite("rs2", "1", 130)], minus_lift, _reference, export)
    letters = {pos: g for _, _, pos, g in downsample.read_export(export)}
    assert letters[120] == "".join(sorted((ref + alt).translate(downsample.COMPLEMENT))), "the export is in the other strand's letters"
    assert letters[130] == _reference("1", 50_000 - 130).translate(downsample.COMPLEMENT) * 2
    downsample.chip_to_vcf(export, minus_lift, _reference, back)
    rows = [line.split("\t") for line in gzip.open(back, "rt", encoding="utf-8").read().splitlines() if not line.startswith("#")]
    assert [(int(r[1]), r[3], r[4], r[9]) for r in rows] == [(50_000 - 130, _reference("1", 50_000 - 130), ".", "0/0"), (target, ref, alt, "0/1")]


def test_the_real_chain_lifts_a_known_position_when_it_is_in_the_cache() -> None:
    """rs4988235: GRCh37 2:136608646, GRCh38 2:135851076 (dbSNP). Skipped where `prepare-liftover` has not run."""
    load_env()
    chain = default_liftover_inputs().chain
    if not chain.exists():
        pytest.skip("no liftover chain in the cache")
    lift = downsample.chain_lifter(chain)
    assert lift("2", 136608646) == ("2", 135851076, False)
    assert lift("2", 10**10) is None


def test_two_callsets_of_one_person_are_compared_inside_the_regions(tmp_path: Path) -> None:
    bed = _write_bed(tmp_path / "capture.bed", [(0, 1000)])
    a = _write_vcf(tmp_path / "a.vcf.gz", [("chr1", 10, "A", "C", "0/1"), ("chr1", 20, "A", "C", "1/1"), ("chr1", 30, "A", "C", "0/1"),
                                           ("chr1", 40, "A", "C", "0/0"), ("chr1", 5000, "A", "C", "0/1")])
    b = _write_vcf(tmp_path / "b.vcf.gz", [("chr1", 10, "A", "C", "1|0"), ("chr1", 20, "A", "C", "0/1"), ("chr1", 50, "A", "T", "0/1"),
                                           ("chr1", 60, "A", "T", "0/1"), ("chr1", 6000, "A", "C", "0/1"), ("chr1", 7000, "A", "C", "0/1")],
                   filters={60: "LowQual"})
    assert downsample.compare_callsets(a, b, bed) == {"a": 3, "b": 3, "both": 2, "same_genotype": 1, "a_only": 1, "b_only": 1,
                                                      "a_outside_regions": 1, "b_outside_regions": 2}


def test_regions_with_no_intervals_contain_nothing() -> None:
    assert not Regions().contains("1", 1)
