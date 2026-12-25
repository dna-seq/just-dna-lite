"""GitHub issue 57: a human file's build is told from its rows, and nothing is read as GRCh38 on trust.

The synthetic two-assembly reference of the chip tests (`chip_files`: a source stored as GRCh37, a target
built from it by known edits and stored as GRCh38, the chain describing the edits). The table of sites is
built here from the construction: each site's GRCh37 position is a source position, its GRCh38 position the
construction's own image of it (`chip_files.target_of`), so every expectation comes from the construction,
never from a run.
"""

import json
import os
from pathlib import Path

import chip_files as cf
import polars as pl
import pytest
from species_fixtures import DOG_CALL_CHROMS, synthetic_calls, write_vcf

from just_dna_pipelines.annotation import builds, normalization
from just_dna_pipelines.annotation.build_from_rows import (
    BUILD_SITES_PATH,
    BUILD_SITES_RECORD_PATH,
    MAX_OTHER_BUILD_SHARE,
    MIN_BUILD_HITS,
    MIN_HIT_SHARE,
    SITE_COLUMNS,
    UNDECIDED,
    BuildFromRows,
    count_hits,
    settle_build,
    read_build_sites,
    verdict_of,
)
from just_dna_pipelines.annotation.builds import (
    HUMAN,
    LABELLED_BY_US,
    LIFT_SOURCE_BUILD,
    TARGET_BUILD,
    ParquetBuild,
    UnsupportedBuildError,
    analysed_build,
    build_refusal,
    read_parquet_build,
)
from just_dna_pipelines.annotation.liftover import LiftoverInputs
from just_dna_pipelines.annotation.normalization import build_action, normalize_vcf
from just_dna_pipelines.annotation.species_assemblies import ASSEMBLY_LENGTHS
from just_dna_pipelines.annotation.restoration import BUILD_UNKNOWN_REFUSAL, absence_refusal, build_unknown
from just_dna_pipelines.module_config import QualityFilters

FILTERS = QualityFilters(pass_filters=["PASS", "."])

DOG, DOG_BUILD = "canis_lupus_familiaris", "ROS_Cfam_1.0"
#: The dog's analysis build, by the lengths the app holds for it (a file on it is read without a lift).
ROS_CFAM_1_0 = {**ASSEMBLY_LENGTHS[DOG][DOG_BUILD], "MT": 16727}

# Source positions on the plus-strand block of contig 1 (0-based 100..400), seven apart: the target is 50
# bases to the left, and 50 is no multiple of 7, so no site's place on one assembly is another's on the other.
SITE_POSITIONS = tuple(range(106, 400, 7))
assert len(SITE_POSITIONS) > MIN_BUILD_HITS


def _site(pos37: int) -> dict:
    chrom, pos38 = cf.target_of("1", pos37)
    letter = cf.source_base("1", pos37)
    assert cf.TARGET[chrom][pos38 - 1] == letter and pos38 != pos37
    return {"chrom": chrom, "pos38": pos38, "ref38": letter, "pos37": pos37, "ref37": letter, "alt": cf.other(letter)}


SITES = pl.DataFrame([_site(pos) for pos in SITE_POSITIONS], schema_overrides={"pos38": pl.UInt32, "pos37": pl.UInt32})
HEADERS = {
    # No meta line at all, as the public Harvard PGP file `VTHIVCM.vcf.gz` is written.
    "none": [],
    # A header that names neither chromosome lengths nor a reference.
    "bare": ["##fileformat=VCFv4.2", '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">'],
}


def _labelled(stated: str, lengths: dict[str, str]) -> list[str]:
    return [
        "##fileformat=VCFv4.2",
        f"##reference={stated}",
        *[f"##contig=<ID={name},length={len(sequence)}>" for name, sequence in lengths.items()],
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
    ]


def _write(path: Path, header: list[str], build: str, positions: tuple[int, ...] = SITE_POSITIONS) -> Path:
    """A VCF of one heterozygous SNV per site of `positions` (given on the source), written on `build`."""
    rows = []
    for pos37 in positions:
        site = _site(pos37)
        pos, ref = (site["pos37"], site["ref37"]) if build == LIFT_SOURCE_BUILD else (site["pos38"], site["ref38"])
        rows.append(f"1\t{pos}\trs{pos37}\t{ref}\t{site['alt']}\t50\tPASS\t.\tGT\t0/1")
    columns = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1"
    path.write_text("\n".join([*header, columns, *rows]) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def inputs(tmp_path: Path) -> LiftoverInputs:
    return cf.write_store(tmp_path)


@pytest.fixture
def sites(tmp_path: Path) -> Path:
    path = tmp_path / "sites.parquet"
    SITES.write_parquet(path)
    return path


def _positions(result: normalization.NormalizationResult) -> dict[str, tuple[str, int]]:
    frame = pl.read_parquet(result.output_path)
    return {row["rsid"]: (row["chrom"], row["start"]) for row in frame.iter_rows(named=True)}


# ---------------------------------------------------------------------------
# The verdict
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("grch38", "grch37", "rows", "expected"),
    [
        (70_000, 23, 5_000_000, TARGET_BUILD),
        (22, 70_000, 5_000_000, LIFT_SOURCE_BUILD),
        (MIN_BUILD_HITS, 0, 250, TARGET_BUILD),
        (0, MIN_BUILD_HITS, 250, LIFT_SOURCE_BUILD),
        (MIN_BUILD_HITS - 1, 0, 250, UNDECIDED),
        (0, 0, 0, UNDECIDED),
        (78, 60, 5_000_000, UNDECIDED),
        (35_375, 35_444, 5_000_000, UNDECIDED),
        # The probe's nine-to-one mix of the two builds (docs/probes/BUILD_FROM_DATA.md).
        (63_730, 7_097, 5_000_000, UNDECIDED),
        (1_000, int(1_000 * MAX_OTHER_BUILD_SHARE), 100_000, TARGET_BUILD),
        (1_000, int(1_000 * MAX_OTHER_BUILD_SHARE) + 1, 100_000, UNDECIDED),
        # A whole genome of another build meets a few dozen sites by chance, on one build and not the other:
        # enough for the floor, far too few for a file of its size.
        (40, 0, 5_000_000, UNDECIDED),
        (0, 40, 5_000_000, UNDECIDED),
        (2 * round(MIN_HIT_SHARE * 5_000_000), 0, 5_000_000, TARGET_BUILD),
        (round(MIN_HIT_SHARE * 5_000_000) // 2, 0, 5_000_000, UNDECIDED),
    ],
)
def test_a_build_is_told_only_by_enough_hits_and_few_on_the_other(grch38: int, grch37: int, rows: int, expected: str) -> None:
    assert verdict_of(grch38, grch37, rows) == expected


def _rows(grch38: int, grch37: int, rows_tested: int = 1_000) -> BuildFromRows:
    return BuildFromRows(grch38_hits=grch38, grch37_hits=grch37, sites_tested=100, rows_tested=rows_tested,
                         verdict=verdict_of(grch38, grch37, rows_tested))


@pytest.mark.parametrize("build", [TARGET_BUILD, LIFT_SOURCE_BUILD])
def test_an_unlabelled_file_takes_the_build_its_rows_tell(build: str) -> None:
    hits = (60, 0) if build == TARGET_BUILD else (0, 60)
    assert settle_build(None, _rows(*hits)) == build


def test_an_unlabelled_file_whose_rows_do_not_settle_it_is_refused_with_the_counts() -> None:
    with pytest.raises(UnsupportedBuildError) as raised:
        settle_build(None, _rows(7, 3))
    said = str(raised.value)
    assert "7 of its 1,000 single-base rows" in said and f"3 on {LIFT_SOURCE_BUILD}" in said
    assert "not read as GRCh38 on trust" in said


@pytest.mark.parametrize(
    ("label", "hits", "told"), [(TARGET_BUILD, (0, 60), LIFT_SOURCE_BUILD), (LIFT_SOURCE_BUILD, (60, 0), TARGET_BUILD)]
)
def test_a_label_the_rows_contradict_is_refused_naming_both(label: str, hits: tuple[int, int], told: str) -> None:
    with pytest.raises(UnsupportedBuildError) as raised:
        settle_build(label, _rows(*hits))
    said = str(raised.value)
    assert f"header says {label}" in said and f"rows are on {told}" in said and "60" in said


@pytest.mark.parametrize("label", [TARGET_BUILD, LIFT_SOURCE_BUILD])
def test_a_label_the_rows_confirm_or_cannot_judge_stands(label: str) -> None:
    confirming = (60, 0) if label == TARGET_BUILD else (0, 60)
    assert settle_build(label, _rows(*confirming)) == label
    assert settle_build(label, _rows(2, 1)) == label


def test_no_action_reads_an_unknown_build_as_the_target() -> None:
    with pytest.raises(UnsupportedBuildError):
        build_action(None)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# The count
# ---------------------------------------------------------------------------


def _calls(rows: list[tuple[str, int, str, list[str]]]) -> pl.LazyFrame:
    return pl.DataFrame(
        {"chrom": [r[0] for r in rows], "pos": [r[1] for r in rows], "source_ref": [r[2] for r in rows],
         "ref": [None] * len(rows), "alts": [r[3] for r in rows]},
        schema={"chrom": pl.String, "pos": pl.UInt32, "source_ref": pl.String, "ref": pl.String, "alts": pl.List(pl.String)},
    ).lazy()


def test_a_row_hits_by_its_place_letter_and_allele_and_a_site_counts_once() -> None:
    first, second, third, fourth = (SITES.row(index, named=True) for index in range(4))
    wrong_letter = cf.other(first["ref38"])
    third_allele = next(base for base in "ACGT" if base not in (second["ref38"], second["alt"]))
    counted = count_hits(_calls([
        ("1", first["pos38"], first["ref38"], [first["alt"]]),
        ("1", first["pos38"], first["ref38"], [first["alt"]]),          # the same site twice counts once
        ("1", second["pos38"], second["ref38"], [third_allele]),        # another allele than the site's
        ("1", third["pos38"], third["ref38"], [third_allele, third["alt"]]),   # the site's allele among several
        ("1", fourth["pos38"], fourth["ref38"], []),                    # a reference genotype: the letter alone
        ("1", SITES["pos38"][5], wrong_letter, [first["alt"]]),          # another reference letter
        ("2", first["pos38"], first["ref38"], [first["alt"]]),          # another chromosome
        ("1", first["pos37"], first["ref37"], [first["alt"]]),          # the first site, on the other build
    ]), SITES)
    assert (counted.grch38_hits, counted.grch37_hits, counted.sites_tested, counted.rows_tested) == (3, 1, SITES.height, 8)
    assert counted.verdict == UNDECIDED


def test_the_shipped_table_keeps_the_two_builds_apart() -> None:
    table = read_build_sites()
    record = json.loads(BUILD_SITES_RECORD_PATH.read_text(encoding="utf-8"))
    assert tuple(table.columns) == SITE_COLUMNS and table.height == record["sites"]
    assert BUILD_SITES_PATH.stat().st_size < 1_000_000
    assert table.null_count().sum_horizontal().item() == 0
    assert set(table["chrom"].unique()) == {str(number) for number in range(1, 23)}
    for column in ("ref38", "ref37", "alt"):
        assert set(table[column].unique()) <= set("ACGT")
    assert table.filter(pl.col("alt") == pl.col("ref38")).height == 0
    # Every site lies at another number on the two builds, and no number is a site's on both.
    assert table.filter(pl.col("pos38") == pl.col("pos37")).height == 0
    on38 = table.select("chrom", pl.col("pos38").alias("pos"))
    on37 = table.select("chrom", pl.col("pos37").alias("pos"))
    assert on38.n_unique() == table.height and on37.n_unique() == table.height
    assert on38.join(on37, on=["chrom", "pos"], how="inner").height == 0
    # Read on its own build a file of the table's own variants hits every site, and none on the other.
    for pos, ref, own, other in (("pos38", "ref38", "grch38_hits", "grch37_hits"), ("pos37", "ref37", "grch37_hits", "grch38_hits")):
        calls = table.select(
            "chrom", pl.col(pos).alias("pos"), pl.col(ref).alias("source_ref"),
            pl.lit(None, dtype=pl.String).alias("ref"), pl.concat_list("alt").alias("alts"),
        ).lazy()
        counted = count_hits(calls, table).model_dump()
        assert (counted[own], counted[other]) == (table.height, 0)


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("header", sorted(HEADERS))
def test_a_headerless_grch37_file_is_lifted_as_a_labelled_one_is(
    tmp_path: Path, inputs: LiftoverInputs, sites: Path, header: str
) -> None:
    bare = _write(tmp_path / "bare.vcf", HEADERS[header], LIFT_SOURCE_BUILD)
    result = normalize_vcf(bare, FILTERS, tmp_path / "out", run_tag="t", liftover=inputs, build_sites=sites)
    expected = {f"rs{pos}": cf.target_of("1", pos) for pos in SITE_POSITIONS}
    assert _positions(result) == expected
    record = json.loads(result.facet_path.read_text(encoding="utf-8"))
    assert record["build_from_rows"] == {
        "grch38_hits": 0, "grch37_hits": len(SITE_POSITIONS), "sites_tested": SITES.height,
        "rows_tested": len(SITE_POSITIONS), "verdict": LIFT_SOURCE_BUILD,
    }
    assert (record["assembly_label"], record["lifted_from"], result.lifted_from) == (TARGET_BUILD, LIFT_SOURCE_BUILD, LIFT_SOURCE_BUILD)
    assert record["liftover"]["rows_lifted"] == len(SITE_POSITIONS)
    assert "lifted from GRCh37" in absence_refusal(result.facet_path)
    assert build_refusal(HUMAN, None, read_parquet_build(tmp_path / "out")) == ""

    # The same rows under a header that names GRCh37 give the same parquet, byte for byte.
    named = _write(tmp_path / "named.vcf", _labelled(LIFT_SOURCE_BUILD, cf.SOURCE), LIFT_SOURCE_BUILD)
    labelled = normalize_vcf(named, FILTERS, tmp_path / "named_out", run_tag="t", liftover=inputs, build_sites=sites)
    assert labelled.output_path.read_bytes() == result.output_path.read_bytes()


@pytest.mark.parametrize("header", sorted(HEADERS))
def test_a_headerless_grch37_file_without_the_lift_s_inputs_is_refused(tmp_path: Path, sites: Path, header: str) -> None:
    bare = _write(tmp_path / "bare.vcf", HEADERS[header], LIFT_SOURCE_BUILD)
    with pytest.raises(UnsupportedBuildError, match="prepare-liftover"):
        normalize_vcf(bare, FILTERS, tmp_path / "out", run_tag="t", liftover=None, build_sites=sites)
    assert not any((tmp_path / "out").iterdir())


@pytest.mark.parametrize("header", sorted(HEADERS))
def test_a_headerless_grch38_file_is_read_as_written_and_its_build_is_known(
    tmp_path: Path, inputs: LiftoverInputs, sites: Path, header: str
) -> None:
    bare = _write(tmp_path / "bare.vcf", HEADERS[header], TARGET_BUILD)
    result = normalize_vcf(bare, FILTERS, tmp_path / "out", run_tag="t", liftover=inputs, build_sites=sites)
    assert _positions(result) == {f"rs{pos}": cf.target_of("1", pos) for pos in SITE_POSITIONS}
    record = json.loads(result.facet_path.read_text(encoding="utf-8"))
    assert record["build_from_rows"] == {
        "grch38_hits": len(SITE_POSITIONS), "grch37_hits": 0, "sites_tested": SITES.height,
        "rows_tested": len(SITE_POSITIONS), "verdict": TARGET_BUILD,
    }
    assert (record["assembly_label"], record["assembly_label_by"], record["assembly_label_basis"]) == (
        TARGET_BUILD, LABELLED_BY_US, "inferred")
    assert "lifted_from" not in record and result.lifted_from is None
    # The build is known, so restoration is left to the callset gates again (GitHub issue 54 closed it for
    # a file read as GRCh38 without proof).
    assert not build_unknown(result.facet_path) and absence_refusal(result.facet_path) != BUILD_UNKNOWN_REFUSAL
    assert build_refusal(HUMAN, None, read_parquet_build(tmp_path / "out")) == ""

    # The same rows under a header that names GRCh38 give the same parquet, byte for byte; the labelled
    # file's record keeps just-vcf's label and gains only the counts.
    named = _write(tmp_path / "named.vcf", _labelled(TARGET_BUILD, cf.TARGET), TARGET_BUILD)
    labelled = normalize_vcf(named, FILTERS, tmp_path / "named_out", run_tag="t", liftover=inputs, build_sites=sites)
    assert labelled.output_path.read_bytes() == result.output_path.read_bytes()
    named_record = json.loads(labelled.facet_path.read_text(encoding="utf-8"))
    assert named_record["build_from_rows"] == record["build_from_rows"]
    assert "assembly_label_by" not in named_record and named_record["assembly_label"] == TARGET_BUILD


@pytest.mark.parametrize(
    ("positions", "builds_written"),
    [
        # Too few rows at the table's sites to tell.
        (SITE_POSITIONS[: MIN_BUILD_HITS - 1], (LIFT_SOURCE_BUILD,)),
        (SITE_POSITIONS[: MIN_BUILD_HITS - 1], (TARGET_BUILD,)),
        # Both builds in one file, half and half.
        (SITE_POSITIONS, (LIFT_SOURCE_BUILD, TARGET_BUILD)),
    ],
    ids=["few-grch37", "few-grch38", "mixed"],
)
def test_an_unlabelled_file_the_rows_do_not_settle_is_refused_with_its_counts(
    tmp_path: Path, inputs: LiftoverInputs, sites: Path, positions: tuple[int, ...], builds_written: tuple[str, ...]
) -> None:
    half = len(positions) // 2
    parts = [positions] if len(builds_written) == 1 else [positions[:half], positions[half:]]
    lines: list[str] = []
    for build, part in zip(builds_written, parts, strict=True):
        text = _write(tmp_path / f"{build}.vcf", [], build, part).read_text(encoding="utf-8").splitlines()
        lines += text if not lines else text[1:]
    vcf = tmp_path / "undecided.vcf"
    vcf.write_text("\n".join(lines) + "\n", encoding="utf-8")
    expected = {build: len(part) for build, part in zip(builds_written, parts, strict=True)}
    with pytest.raises(UnsupportedBuildError) as raised:
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", liftover=inputs, build_sites=sites)
    said = str(raised.value)
    assert f"{expected.get(TARGET_BUILD, 0):,} of its {len(positions):,} single-base rows hit" in said
    assert f"{expected.get(LIFT_SOURCE_BUILD, 0):,} on {LIFT_SOURCE_BUILD}" in said
    assert "does not say which human reference build" in said
    # Nothing is written for a refused file: no parquet a later run could take as current.
    assert not any((tmp_path / "out").iterdir())


@pytest.mark.parametrize(
    ("stated", "written"), [(TARGET_BUILD, LIFT_SOURCE_BUILD), (LIFT_SOURCE_BUILD, TARGET_BUILD)],
    ids=["says-38-is-37", "says-37-is-38"],
)
def test_a_file_whose_header_and_rows_name_different_builds_is_refused(
    tmp_path: Path, inputs: LiftoverInputs, sites: Path, stated: str, written: str
) -> None:
    lengths = cf.TARGET if stated == TARGET_BUILD else cf.SOURCE
    vcf = _write(tmp_path / "mislabelled.vcf", _labelled(stated, lengths), written)
    with pytest.raises(UnsupportedBuildError) as raised:
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", liftover=inputs, build_sites=sites)
    said = str(raised.value)
    assert f"header says {stated}" in said and f"rows are on {written}" in said
    assert f"{len(SITE_POSITIONS)}" in said
    assert not any((tmp_path / "out").iterdir())


def test_a_labelled_file_the_rows_cannot_judge_is_read_by_its_label(tmp_path: Path, inputs: LiftoverInputs, sites: Path) -> None:
    few = SITE_POSITIONS[:3]
    vcf = _write(tmp_path / "panel.vcf", _labelled(TARGET_BUILD, cf.TARGET), TARGET_BUILD, few)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", liftover=inputs, build_sites=sites)
    record = json.loads(result.facet_path.read_text(encoding="utf-8"))
    assert record["build_from_rows"]["verdict"] == UNDECIDED and record["build_from_rows"]["grch38_hits"] == len(few)
    assert record["assembly_label"] == TARGET_BUILD and "assembly_label_by" not in record
    assert len(_positions(result)) == len(few)


def _never(*args: object, **kwargs: object) -> None:
    raise AssertionError("the row check ran on a file that has its own path")


@pytest.mark.parametrize("layout", ["23andme", "ancestrydna"])
def test_a_chip_export_takes_none_of_the_row_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inputs: LiftoverInputs, layout: str
) -> None:
    monkeypatch.setattr(normalization, "count_hits", _never)
    result = normalize_vcf(cf.write_chip(tmp_path / f"{layout}.txt", layout), FILTERS, tmp_path / "out", run_tag="t",
                           liftover=inputs)
    record = json.loads(result.facet_path.read_text(encoding="utf-8"))
    assert record["input_kind"] == "chip" and "build_from_rows" not in record and result.build_from_rows == {}
    assert record["chip"]["stated_build"] == LIFT_SOURCE_BUILD and record["lifted_from"] == LIFT_SOURCE_BUILD


@pytest.mark.parametrize("contig_lengths", [True, False], ids=["lengths", "no-lengths"])
def test_a_dog_s_file_takes_none_of_the_row_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, contig_lengths: bool) -> None:
    monkeypatch.setattr(normalization, "count_hits", _never)
    calls = synthetic_calls(ROS_CFAM_1_0, DOG_CALL_CHROMS)
    vcf = write_vcf(tmp_path / "rex.vcf", ROS_CFAM_1_0, calls, contig_lengths=contig_lengths)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species=DOG, stated_build=DOG_BUILD)
    record = json.loads(result.facet_path.read_text(encoding="utf-8"))
    assert record["species"] == DOG and "build_from_rows" not in record and result.build_from_rows == {}
    assert record["assembly_label"] not in (TARGET_BUILD, LIFT_SOURCE_BUILD)


def test_a_dog_s_file_given_as_a_person_s_is_never_told_a_human_build(tmp_path: Path) -> None:
    calls = synthetic_calls(ROS_CFAM_1_0, DOG_CALL_CHROMS, per_chrom=400)
    # With the dog's chromosome lengths the header itself says whose file it is.
    named = write_vcf(tmp_path / "named.vcf", ROS_CFAM_1_0, calls)
    with pytest.raises(UnsupportedBuildError, match="dog assembly"):
        normalize_vcf(named, FILTERS, tmp_path / "out_named", run_tag="t")
    # Without them nothing names it, and its rows hit the shipped table under neither build.
    bare = write_vcf(tmp_path / "bare.vcf", ROS_CFAM_1_0, calls, contig_lengths=False)
    with pytest.raises(UnsupportedBuildError, match="do not settle it") as raised:
        normalize_vcf(bare, FILTERS, tmp_path / "out_bare", run_tag="t")
    assert f"0 of its {len(calls):,} single-base rows hit" in str(raised.value)
    assert f"0 on {LIFT_SOURCE_BUILD}" in str(raised.value)


# ---------------------------------------------------------------------------
# The readers of the record
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("declared", [None, TARGET_BUILD, LIFT_SOURCE_BUILD])
def test_a_prepared_copy_whose_record_names_no_build_is_never_analysed_as_grch38(declared: str | None) -> None:
    unlabelled = ParquetBuild(assembly_label=None)
    reason = build_refusal(HUMAN, declared, unlabelled)
    assert "does not say which reference" in reason and "prepared (normalized) again" in reason
    assert analysed_build(declared, unlabelled) == (declared or builds.UNKNOWN_BUILD)
    assert analysed_build(None, unlabelled) != TARGET_BUILD


#: Where the test below finds Harvard PGP's public `VTHIVCM.vcf.gz`; unset, the test is skipped.
HEADERLESS_GRCH37_ENV = "JUST_DNA_HEADERLESS_GRCH37_VCF"


@pytest.mark.slow
def test_the_real_headerless_harvard_file_is_told_grch37() -> None:
    """Harvard PGP's public `VTHIVCM.vcf.gz` (hg19, written with no meta line at all), counted against the
    shipped table: the case that was read as GRCh38. Its path is given in `JUST_DNA_HEADERLESS_GRCH37_VCF`."""
    given = os.environ.get(HEADERLESS_GRCH37_ENV)
    if not given or not Path(given).is_file():
        pytest.skip(f"{HEADERLESS_GRCH37_ENV} names no file on this machine")
    loaded = normalization.just_vcf.load(Path(given))
    assert loaded.facets.select("assembly_label").collect().item() is None
    counted = count_hits(loaded.calls, read_build_sites())
    assert counted.verdict == LIFT_SOURCE_BUILD
    assert counted.grch37_hits > 1_000 * MIN_BUILD_HITS
    assert counted.grch38_hits < 0.01 * counted.grch37_hits
    assert settle_build(None, counted) == LIFT_SOURCE_BUILD
    assert counted.grch37_hits > 5 * MIN_HIT_SHARE * counted.rows_tested
