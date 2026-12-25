"""RM15 liftover: `normalize_vcf` lifts a GRCh37 file to GRCh38, refuses other builds, and restoration stays off.

A synthetic source assembly (stored as GRCh37), a target built from it by known edits (stored as GRCh38),
and the chain describing those edits, all under tmp_path, as just-vcf's own liftover tests build them. The
expected positions and bases come from the construction, never from a run.
"""

import functools
import gzip
import hashlib
import json
import logging
import random
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import just_vcf
import polars as pl
import pytest

from just_dna_pipelines.annotation import hf_logic
from just_dna_pipelines.annotation.assets import NORMALIZATION_VERSION
from just_dna_pipelines.annotation.builds import (
    HUMAN,
    TARGET_BUILD,
    ParquetBuild,
    UnsupportedBuildError,
    build_refusal,
    read_parquet_build,
)
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation import liftover
from just_dna_pipelines.annotation.liftover import (
    ChainSource,
    LiftoverInputs,
    download,
    fasta_source,
    liftover_problems,
    missing_store_builds,
    prepare_liftover,
)
from just_dna_pipelines.annotation.normalization import (
    _fold_absence,
    build_action,
    normalize_vcf,
)
from just_dna_pipelines.annotation.restoration import FILTERED_OUT_SITES_NAME, absence_refusal
from just_dna_pipelines.module_config import QualityFilters

rng = random.Random(15)


def _bases(n: int) -> str:
    return "".join(rng.choice("ACGT") for _ in range(n))


def _revcomp(text: str) -> str:
    return text[::-1].translate(str.maketrans("ACGT", "TGCA"))


def _other(*bases: str) -> str:
    return next(b for b in "ACGT" if b not in bases)


S1 = _bases(1000)
# Target 1: 50 filler bases, then source 100..400 (0-based, half-open). Target 2: 30 filler bases, then
# source 700..800 reverse-complemented (a minus-strand chain), then filler.
T1 = _bases(50) + S1[100:400] + _bases(60)
T2_HEAD = 30
T2 = _bases(T2_HEAD) + _revcomp(S1[700:800]) + _bases(25)
SOURCE = {"1": S1}
TARGET = {"1": T1, "2": T2}


def _chain_text() -> str:
    q2 = len(T2)
    return "\n".join(
        [
            f"chain 1000 1 {len(S1)} + 100 400 1 {len(T1)} + 50 350 1",
            "300",
            "",
            f"chain 900 1 {len(S1)} + 700 800 2 {q2} - {q2 - T2_HEAD - 100} {q2 - T2_HEAD} 2",
            "100",
            "",
        ]
    )


def _expected(pos: int) -> tuple[str, int]:
    """The construction's own image of a 1-based source position: (target chrom, 1-based position)."""
    i = pos - 1
    if 100 <= i < 400:
        return "1", i - 100 + 50 + 1
    if 700 <= i < 800:
        return "2", T2_HEAD + (799 - i) + 1
    raise AssertionError(pos)


def _s(pos: int) -> str:
    return S1[pos - 1]


COMP = str.maketrans("ACGT", "TGCA")

# The ALT of each case, fixed once so the expectations below read the same alleles the file states.
PLUS_ALT = _other(_s(201))
MULTI_ALTS = (_other(_s(271)), _other(_s(271), _other(_s(271))))
MINUS_ALT = _other(_s(751))
FILTERED_ALT = _other(_s(301))

ROWS = [
    # (pos, id, ref, alt, filter, gt)
    (201, "rs_plus", _s(201), PLUS_ALT, "PASS", "0/1"),
    (271, "rs_multi", _s(271), ",".join(MULTI_ALTS), "PASS", "1/2"),
    (301, "rs_filtered", _s(301), FILTERED_ALT, "LowQual", "0/1"),
    (751, "rs_minus", _s(751), MINUS_ALT, "PASS", "1/1"),
    (50, "rs_unmapped", _s(50), _other(_s(50)), "PASS", "0/1"),
]


def _write_vcf(path: Path, stated: str) -> Path:
    header = [
        "##fileformat=VCFv4.2",
        f"##reference={stated}",
        *[f"##contig=<ID={name},length={len(seq)}>" for name, seq in SOURCE.items()],
        '##FILTER=<ID=LowQual,Description="Low quality">',
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1",
    ]
    body = [f"1\t{pos}\t{rid}\t{ref}\t{alt}\t50\t{flt}\t.\tGT\t{gt}" for pos, rid, ref, alt, flt, gt in ROWS]
    path.write_text("\n".join(header + body) + "\n")
    return path


def _write_fasta(path: Path, seqs: dict[str, str]) -> Path:
    path.write_text("".join(f">{name}\n{seq}\n" for name, seq in seqs.items()))
    return path


@pytest.fixture
def inputs(tmp_path: Path) -> LiftoverInputs:
    store_dir = tmp_path / "store"
    store = just_vcf.ReferenceStore.open(store_dir)
    store.add_fasta(_write_fasta(tmp_path / "source.fa", SOURCE), assembly_label="GRCh37")
    store.add_fasta(_write_fasta(tmp_path / "target.fa", TARGET), assembly_label=TARGET_BUILD)
    chain = tmp_path / "synthetic.chain"
    chain.write_text(_chain_text())
    return LiftoverInputs(chain=chain, reference=store_dir)


FILTERS = QualityFilters(pass_filters=["PASS", "."])


@pytest.fixture
def lifted(tmp_path: Path, inputs: LiftoverInputs):
    vcf = _write_vcf(tmp_path / "sample.vcf", "GRCh37")
    assert just_vcf.load(vcf).facets.select("assembly_label").collect().item() == "GRCh37"
    out = tmp_path / "out"
    return normalize_vcf(vcf, FILTERS, out, run_tag="t", liftover=inputs)


@pytest.mark.parametrize(
    ("label", "action"),
    [("GRCh38", "read"), (None, "read"), ("GRCh37", "lift")],
)
def test_build_action_reads_lifts(label: str | None, action: str) -> None:
    assert build_action(label) == action


@pytest.mark.parametrize("label", ["GRCh36", "T2T-CHM13", "hg19", ""])
def test_build_action_refuses_every_other_build(label: str) -> None:
    with pytest.raises(UnsupportedBuildError, match="only GRCh38"):
        build_action(label)


def test_lifted_rows_land_where_the_construction_puts_them(lifted) -> None:
    frame = pl.read_parquet(lifted.output_path)
    got = {r["rsid"]: r for r in frame.iter_rows(named=True)}
    # The unmapped row is left behind, the filtered one dropped by the quality filter after the lift.
    assert set(got) == {"rs_plus", "rs_multi", "rs_minus"}

    for rid, pos in (("rs_plus", 201), ("rs_multi", 271), ("rs_minus", 751)):
        chrom, start = _expected(pos)
        assert (got[rid]["chrom"], got[rid]["start"]) == (chrom, start), rid
        # REF is the target's base there, read by the lift (the file's own REF is the source's).
        assert got[rid]["ref"] == TARGET[chrom][start - 1], rid

    assert got["rs_plus"]["alt"] == PLUS_ALT
    assert got["rs_plus"]["genotype"] == sorted([_s(201), PLUS_ALT])
    # Minus strand: the alleles are complemented, the hom-alt call kept.
    assert got["rs_minus"]["alt"] == MINUS_ALT.translate(COMP)
    assert got["rs_minus"]["genotype"] == [MINUS_ALT.translate(COMP)] * 2
    # A multi-allelic site stays one row: `1/2` keeps both ALTs, never a REF it does not carry.
    assert got["rs_multi"]["alt"] == "|".join(MULTI_ALTS)
    assert got["rs_multi"]["genotype"] == sorted(MULTI_ALTS)
    assert got["rs_multi"]["GT"] == "1/2"


def test_the_facet_record_says_what_the_lift_did(lifted) -> None:
    record = json.loads(lifted.facet_path.read_text())
    assert record["assembly_label"] == TARGET_BUILD
    assert record["lifted_from"] == "GRCh37"
    lift = record["liftover"]
    assert lift["rows_in"] == len(ROWS)
    assert lift["rows_lifted"] + sum(lift["unlifted_reasons"].values()) == lift["rows_in"]
    assert lift["unlifted_reasons"] == {"no_chain_block": 1}
    assert lifted.lifted_from == "GRCh37"
    assert lifted.unlifted_reasons == lift["unlifted_reasons"]


def test_the_build_readers_see_the_lifted_sample_as_grch38(lifted) -> None:
    # What normalization wrote is what the web UI, the PRS set-up and the engines read (`builds`): a
    # sample declared GRCh37 and lifted is analysed, on GRCh38.
    parquet = read_parquet_build(lifted.output_path.parent)
    assert parquet == ParquetBuild(assembly_label=TARGET_BUILD, lifted_from="GRCh37")
    assert build_refusal(HUMAN, "GRCh37", parquet) == ""


def test_the_engine_refuses_a_parquet_on_a_build_it_cannot_read(lifted, tmp_path: Path) -> None:
    # The engine's own gate, before any module is read: a record on a build with no lift (written by
    # normalization before it refused such files) stops the run with the verdict's reason.
    sample = tmp_path / "t2t_sample"
    sample.mkdir()
    normalized = sample / lifted.output_path.name
    normalized.write_bytes(lifted.output_path.read_bytes())
    record = json.loads(lifted.facet_path.read_text())
    record.update(assembly_label="T2T-CHM13v2.0", lifted_from=None)
    (sample / lifted.facet_path.name).write_text(json.dumps(record))
    config = HfModuleAnnotationConfig(modules=[], output_dir=str(tmp_path / "modules"), user_name="t")
    with pytest.raises(UnsupportedBuildError, match="T2T-CHM13v2.0"):
        hf_logic.annotate_vcf_with_all_modules(
            logging.getLogger(__name__), vcf_path=normalized, config=config, user_name="t",
            sample_name="t2t_sample", normalized_parquet_path=normalized,
        )


def test_filtered_out_sites_are_in_target_coordinates(lifted) -> None:
    sites = pl.read_parquet(lifted.filtered_out_path)
    assert lifted.filtered_out_path.name == FILTERED_OUT_SITES_NAME
    # The rejected call's position on the target, never its source position (301 on contig 1).
    assert sites.rows() == [_expected(301)]


def test_restoration_stays_off_for_a_lifted_sample(lifted) -> None:
    record = json.loads(lifted.facet_path.read_text())
    # The lifted facet's own `absence_means` alone would allow restoration; the lift must refuse it.
    assert record["absence_means"] == "unknown"
    reason = absence_refusal(lifted.facet_path)
    assert "lifted from GRCh37" in reason


def test_a_grch37_file_without_lift_inputs_is_refused(tmp_path: Path) -> None:
    vcf = _write_vcf(tmp_path / "sample.vcf", "GRCh37")
    out = tmp_path / "out"
    with pytest.raises(UnsupportedBuildError, match="prepare-liftover"):
        normalize_vcf(vcf, FILTERS, out, run_tag="t", liftover=None)
    # Nothing is written for a refused file: no parquet a later run could take as current.
    assert not out.exists() or not any(out.iterdir())


def test_missing_lift_files_are_named(tmp_path: Path, inputs: LiftoverInputs) -> None:
    vcf = _write_vcf(tmp_path / "sample.vcf", "GRCh37")
    gone = LiftoverInputs(chain=tmp_path / "absent.chain", reference=inputs.reference)
    with pytest.raises(UnsupportedBuildError, match="absent.chain"):
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", liftover=gone)


def test_a_grch38_file_is_read_as_written_even_with_lift_inputs(tmp_path: Path, inputs: LiftoverInputs) -> None:
    vcf = _write_vcf(tmp_path / "sample.vcf", "GRCh38")
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", liftover=inputs)
    record = json.loads(result.facet_path.read_text())
    assert result.lifted_from is None and "lifted_from" not in record
    frame = pl.read_parquet(result.output_path)
    # Every PASS row, at the file's own positions and REF.
    expected = {(str(pos), ref) for pos, _, ref, _, flt, _ in ROWS if flt == "PASS"}
    assert {(str(s), r) for s, r in frame.select("start", "ref").rows()} == expected


def test_normalization_version_moved_with_the_lift() -> None:
    # A GRCh37 parquet written before the lift was read as GRCh38; it must be normalized again.
    assert NORMALIZATION_VERSION >= 5


# `prepare_liftover` (`pipelines prepare-liftover`): fetches what `liftover_problems` lists and nothing else,
# over HTTP from a server on this machine, never the network.


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, Path]]:
    """A local HTTP server over `tmp_path / "served"`: the base URL, and the directory it serves."""
    for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "served"
    root.mkdir()
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", root
    server.shutdown()
    server.server_close()


def _gzip(path: Path, text: str) -> Path:
    path.write_bytes(gzip.compress(text.encode()))
    return path


def _serve_inputs(base: str, root: Path) -> tuple[ChainSource, str]:
    chain = _gzip(root / "c.chain.gz", _chain_text())
    _gzip(root / "source.fa.gz", "".join(f">{name}\n{seq}\n" for name, seq in SOURCE.items()))
    source = ChainSource(file_name=chain.name, url=f"{base}/{chain.name}", sha256=hashlib.sha256(chain.read_bytes()).hexdigest())
    return source, f"{base}/source.fa.gz"


@pytest.mark.parametrize("store_state", ["absent", "empty"])
def test_readiness_names_what_is_missing_and_creates_nothing(tmp_path: Path, store_state: str) -> None:
    # An empty directory is what just-vcf's default store location is before anything was added to it.
    store = tmp_path / "store"
    if store_state == "empty":
        store.mkdir()
    inputs = LiftoverInputs(chain=tmp_path / "c.chain.gz", reference=store)
    problems = liftover_problems(inputs)
    assert len(problems) == 2 and "c.chain.gz" in problems[0] and "GRCh37 or GRCh38" in problems[1]
    assert store.exists() == (store_state == "empty")


def test_fasta_source_uses_local_files_else_fetches_grch37_and_keeps_grch38(
    tmp_path: Path, served, monkeypatch: pytest.MonkeyPatch
) -> None:
    base, root = served
    _, fasta_url = _serve_inputs(base, root)
    grch38 = _write_fasta(tmp_path / "grch38.fa", TARGET)
    local37 = _write_fasta(tmp_path / "local37.fa", SOURCE)
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("JUST_DNA_REFERENCE_FASTA", str(grch38))
    monkeypatch.setattr(liftover, "GRCH37_FASTA_URL", fasta_url)

    assert fasta_source({"GRCh37": local37})("GRCh37") == (local37, False)
    fetched, temporary = fasta_source({})("GRCh37")
    assert temporary and fetched.parent == tmp_path / "cache" / "liftover"
    assert fetched.read_bytes() == (root / "source.fa.gz").read_bytes()
    assert fasta_source({})(TARGET_BUILD) == (grch38, False)


def test_a_chain_that_is_not_the_pinned_file_is_refused(tmp_path: Path, inputs: LiftoverInputs) -> None:
    vcf = _write_vcf(tmp_path / "sample.vcf", "GRCh37")
    pinned = inputs.model_copy(update={"chain_sha256": "0" * 64})
    with pytest.raises(UnsupportedBuildError, match="not the pinned file.*prepare-liftover"):
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", liftover=pinned)


def test_prepare_fetches_what_is_missing_and_the_lift_then_runs(tmp_path: Path, served) -> None:
    base, root = served
    source, fasta_url = _serve_inputs(base, root)
    target_fasta = _write_fasta(tmp_path / "target.fa", TARGET)
    fetched: list[Path] = []

    def fasta_for(build: str) -> tuple[Path, bool]:
        if build == TARGET_BUILD:
            return target_fasta, False
        fetched.append(download(fasta_url, tmp_path / "cache" / "source.fa.gz"))
        return fetched[-1], True

    inputs = LiftoverInputs(chain=tmp_path / "cache" / source.file_name, reference=tmp_path / "store", chain_sha256=source.sha256)
    prepared = prepare_liftover(inputs, fasta_for, chain_source=source)
    assert prepared.chain_fetched and prepared.builds_added == ["GRCh37", TARGET_BUILD]
    assert liftover_problems(inputs) == []
    # The fetched GRCh37 copy is gone once stored; the local GRCh38 file stays.
    assert len(fetched) == 1 and not fetched[0].exists() and target_fasta.exists()

    result = normalize_vcf(_write_vcf(tmp_path / "sample.vcf", "GRCh37"), FILTERS, tmp_path / "out", run_tag="t", liftover=inputs)
    got = {r["rsid"]: (r["chrom"], r["start"]) for r in pl.read_parquet(result.output_path).iter_rows(named=True)}
    assert got == {rid: _expected(pos) for rid, pos in (("rs_plus", 201), ("rs_multi", 271), ("rs_minus", 751))}

    def never(build: str) -> tuple[Path, bool]:
        raise AssertionError(f"a second run asked for {build}")

    again = prepare_liftover(inputs, never, chain_source=source)
    assert not again.chain_fetched and again.builds_added == []


def test_a_half_built_store_gets_only_the_missing_assembly(tmp_path: Path) -> None:
    store_dir = tmp_path / "store"
    just_vcf.ReferenceStore.open(store_dir).add_fasta(_write_fasta(tmp_path / "target.fa", TARGET), assembly_label=TARGET_BUILD)
    assert missing_store_builds(store_dir) == ["GRCh37"]
    chain = tmp_path / "c.chain"
    chain.write_text(_chain_text())
    asked: list[str] = []

    def fasta_for(build: str) -> tuple[Path, bool]:
        asked.append(build)
        return _write_fasta(tmp_path / "source.fa", SOURCE), False

    prepared = prepare_liftover(LiftoverInputs(chain=chain, reference=store_dir), fasta_for)
    assert asked == ["GRCh37"] and prepared.builds_added == ["GRCh37"] and not prepared.chain_fetched


def test_a_present_chain_that_is_not_the_pinned_file_is_never_overwritten(tmp_path: Path) -> None:
    chain = tmp_path / "c.chain"
    chain.write_text(_chain_text())
    before = chain.read_bytes()
    inputs = LiftoverInputs(chain=chain, reference=tmp_path / "store", chain_sha256="0" * 64)
    with pytest.raises(ValueError, match="not the pinned file"):
        prepare_liftover(inputs, lambda build: (_ for _ in ()).throw(AssertionError(build)))
    assert chain.read_bytes() == before


def test_a_download_failing_its_checksum_leaves_no_file(tmp_path: Path, served) -> None:
    base, root = served
    source, _ = _serve_inputs(base, root)
    destination = tmp_path / "cache" / source.file_name
    with pytest.raises(ValueError, match="SHA-256"):
        download(source.url, destination, sha256="0" * 64)
    assert list(destination.parent.iterdir()) == []
    assert download(source.url, destination, sha256=source.sha256).read_bytes() == (root / source.file_name).read_bytes()


def test_an_empty_store_refuses_the_lift_naming_the_command(tmp_path: Path) -> None:
    chain = tmp_path / "c.chain"
    chain.write_text(_chain_text())
    (tmp_path / "store").mkdir()
    vcf = _write_vcf(tmp_path / "sample.vcf", "GRCh37")
    with pytest.raises(UnsupportedBuildError, match="GRCh37 or GRCh38 collection.*prepare-liftover"):
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", liftover=LiftoverInputs(chain=chain, reference=tmp_path / "store"))


# --- a file two callers wrote (the Personal Genome Project's freeBayes and VarScan2 callsets) ----------------

#: Which caller's vcf-merge input carries each row of `ROWS` (INFO/SF: 0 freeBayes, 1 VarScan2).
TWO_CALLER_SF = {201: "0,1", 271: "0", 301: "0", 751: "1", 50: "1"}


def _write_two_caller_vcf(path: Path) -> Path:
    """`ROWS` as PGP-HMS publishes a genome: two callers merged, two sample names declared, one data column."""
    header = [
        "##fileformat=VCFv4.1",
        "##source=freeBayes v0.9.15-3-g6022d6a",
        "##reference=/vbin/ref/hg19.fa",
        '##INFO=<ID=SF,Number=.,Type=String,Description="Source File (index to sourceFiles, f when filtered)">',
        "##source=VarScan2",
        '##FILTER=<ID=LowQual,Description="Low quality">',
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        "##source_20160428.1=vcf-merge(r840) S_combined.chr1.FB.vcf.gz S_combined.chr1.VS.vcf.gz",
        "##sourceFiles_20160428.1=0:S_combined.chr1.FB.vcf.gz,1:S_combined.chr1.VS.vcf.gz",
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tunknown\tSample1",
    ]
    body = [f"chr1\t{pos}\t{rid}\t{ref}\t{alt}\t50\t{flt}\tSF={TWO_CALLER_SF[pos]}\tGT\t{gt}"
            for pos, rid, ref, alt, flt, gt in sorted(ROWS)]
    path.write_text("\n".join(header + body) + "\n")
    return path


def test_a_file_two_callers_wrote_is_lifted_as_the_one_callset_it_is(tmp_path: Path, inputs: LiftoverInputs, lifted) -> None:
    """just-vcf reads a PGP genome as one facet per caller. Normalization read the first facet's fields with
    `.item()` and ended on "can only call `.item()` ... shape=(2, 1)", and just-vcf lifts one facet at a time
    (all 43 genomes of the V8 cohort are such files). The parquet must hold the file's records, whichever caller
    wrote each: the same rows as the same records in a one-caller file."""
    vcf = _write_two_caller_vcf(tmp_path / "pgp.vcf")
    facets = just_vcf.load(vcf).facets.collect()
    assert facets.height == 2 and set(facets["caller"]) == {"freeBayes", "VarScan2"}, "the fixture must be read as two caller facets"
    result = normalize_vcf(vcf, FILTERS, tmp_path / "two", run_tag="t", liftover=inputs)

    columns = ["chrom", "start", "rsid", "ref", "alt", "GT", "genotype"]
    two = pl.read_parquet(result.output_path).select(columns).sort("chrom", "start")
    one = pl.read_parquet(lifted.output_path).select(columns).sort("chrom", "start")
    assert two.equals(one) and two.height == 3
    assert (result.lifted_from, result.rows_lifted) == (lifted.lifted_from, lifted.rows_lifted)
    assert sum(result.unlifted_reasons.values()) == sum(lifted.unlifted_reasons.values()) == 1
    assert pl.read_parquet(result.filtered_out_path).equals(pl.read_parquet(lifted.filtered_out_path))

    record = json.loads(result.facet_path.read_text())
    assert record["assembly_label"] == TARGET_BUILD and record["lifted_from"] == "GRCh37"
    assert record["caller"] == "freeBayes + VarScan2"
    by_caller = {facet["caller"]: facet for facet in record["caller_facets"]}
    # Rows after the lift, per caller: freeBayes has 201, 271 and the filtered 301; VarScan2 alone has 751 (50 is unmapped).
    assert {caller: facet["calls"] for caller, facet in by_caller.items()} == {"freeBayes": 3, "VarScan2": 1}
    # A lifted sample is refused restoration whatever its callers say an absent position means.
    assert absence_refusal(result.facet_path)


def _write_two_column_vcf(path: Path) -> Path:
    """The other layout PGP-HMS publishes: a column per caller, `.` where a caller did not call the site. At the one
    site both called (201) VarScan2's column states another genotype than freeBayes's."""
    header = _write_two_caller_vcf(path).read_text().split("\n")[:10]
    body = []
    for pos, rid, ref, alt, flt, gt in sorted(ROWS):
        sources = TWO_CALLER_SF[pos].split(",")
        free, var = (gt if "0" in sources else "."), (("1/1" if pos == 201 else gt) if "1" in sources else ".")
        body.append(f"chr1\t{pos}\t{rid}\t{ref}\t{alt}\t50\t{flt}\tSF={TWO_CALLER_SF[pos]}\tGT\t{free}\t{var}")
    path.write_text("\n".join(header + body) + "\n")
    return path


def test_a_record_both_callers_wrote_is_in_the_parquet_once(tmp_path: Path, inputs: LiftoverInputs, lifted) -> None:
    """Five of the 43 PGP genomes fill both callers' columns at a shared site, so each caller's facet holds its own
    genotype there. Put together unchanged they gave 9.6 to 9.8 million rows for 4.9 million records, and V8 read
    "2 rows matched one position" at rs4988235. The record is kept once, from the caller with the most calls."""
    vcf = _write_two_column_vcf(tmp_path / "pgp2.vcf")
    loaded = just_vcf.load(vcf)
    per_facet = dict(loaded.calls.group_by("facet_id").len().collect().iter_rows())
    assert len(per_facet) == 2 and sum(per_facet.values()) == len(ROWS) + 1, "the fixture must hold site 201 in both facets"
    result = normalize_vcf(vcf, FILTERS, tmp_path / "two", run_tag="t", liftover=inputs)

    columns = ["chrom", "start", "rsid", "ref", "alt", "GT", "genotype"]
    two = pl.read_parquet(result.output_path).select(columns).sort("chrom", "start")
    one = pl.read_parquet(lifted.output_path).select(columns).sort("chrom", "start")
    # The same rows as the one-caller file: no position twice, and at 201 freeBayes's 0/1, not VarScan2's 1/1.
    assert two.equals(one)
    assert two.select("chrom", "start").is_unique().all()
    record = json.loads(result.facet_path.read_text())
    assert record["caller_overlap"] == {"records_two_callers_wrote": 1, "of_them_with_another_genotype": 1, "kept_from": "freeBayes"}
    # The one-column layout has no record twice, and says so.
    single = normalize_vcf(_write_two_caller_vcf(tmp_path / "pgp1.vcf"), FILTERS, tmp_path / "onecol", run_tag="t", liftover=inputs)
    assert json.loads(single.facet_path.read_text())["caller_overlap"]["records_two_callers_wrote"] == 0


@pytest.mark.parametrize(("statements", "folded"), [
    (["weak_reference", "weak_reference"], "weak_reference"),
    (["weak_reference", "unknown"], "unknown"),
    (["reference", "weak_reference"], "unknown"),
    (["weak_reference", "blocks"], "blocks"),
    ([None, "unknown"], "unknown"),
])
def test_what_absence_means_is_folded_cautiously_over_caller_facets(statements: list, folded: str) -> None:
    assert _fold_absence(statements) == folded
