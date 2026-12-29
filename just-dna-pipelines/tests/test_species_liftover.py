"""One analysis build per species: a file on an older build is lifted to it at normalization, or refused.

The lift here is just-vcf's own, run on a synthetic pair of dog assemblies built at test time (as
`test_liftover.py` does for the human pair): two short "CanFam3.1" chromosomes, 1 and 23, and their images on
"ROS_Cfam_1.0", one on the plus strand, one reverse-complemented onto another chromosome. The inputs are made
by the same functions `prepare-liftover --species dog` runs, from files shaped as NCBI and UCSC serve them
(sequences and the chain's target side named by accession). Expected positions come from the construction.
"""

from __future__ import annotations

import gzip
import json
import random
from pathlib import Path

import just_vcf
import polars as pl
import pytest

from just_dna_pipelines import species as species_vocab
from just_dna_pipelines.annotation import species_assemblies as sa
from just_dna_pipelines.annotation import species_liftover as sl
from just_dna_pipelines.annotation.builds import ParquetBuild, UnsupportedBuildError, build_refusal
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.annotation.restoration import absence_refusal
from just_dna_pipelines.module_config import QualityFilters

DOG = "canis_lupus_familiaris"
SRC, DST = "CanFam3.1", "ROS_Cfam_1.0"
FILTERS = QualityFilters(pass_filters=["PASS", "."])
rng = random.Random(9615)


def _bases(n: int) -> str:
    return "".join(rng.choice("ACGT") for _ in range(n))


def _revcomp(text: str) -> str:
    return text[::-1].translate(str.maketrans("ACGT", "TGCA"))


def _other(*bases: str) -> str:
    return next(b for b in "ACGT" if b not in bases)


def _accession(build: str, chrom: str) -> str:
    """The RefSeq accession NCBI's FASTA names a chromosome by (the table's own, read back)."""
    return next(a for a, c in sa.ACCESSIONS[DOG][build].items() if c == chrom and a.startswith("NC_"))


# CanFam3.1: chromosomes 1 and 23. ROS: chromosome 1 = 40 filler + source-1[100:500] + filler;
# chromosome 5 = 20 filler + reverse complement of source-23[200:300] + filler.
S1, S23 = _bases(800), _bases(600)
T1 = _bases(40) + S1[100:500] + _bases(30)
T5_HEAD = 20
T5 = _bases(T5_HEAD) + _revcomp(S23[200:300]) + _bases(15)


def _expected(chrom: str, pos: int) -> tuple[str, int]:
    """The construction's image of a 1-based CanFam3.1 position on ROS_Cfam_1.0."""
    i = pos - 1
    if chrom == "1" and 100 <= i < 500:
        return "1", i - 100 + 40 + 1
    if chrom == "23" and 200 <= i < 300:
        return "5", T5_HEAD + (299 - i) + 1
    raise AssertionError((chrom, pos))


def _ncbi_fasta(path: Path, build: str, seqs: dict[str, str], packed: bool) -> Path:
    """A FASTA as NCBI serves it: each chromosome under its accession, and a scaffold the lift must leave out."""
    text = "".join(f">{_accession(build, chrom)} Canis lupus familiaris chromosome {chrom}\n{seq}\n" for chrom, seq in seqs.items())
    text += f">NW_999999999.1 unplaced scaffold\n{_bases(50)}\n"
    path.write_bytes(gzip.compress(text.encode()) if packed else text.encode())
    return path


def _ucsc_chain(path: Path) -> Path:
    """A chain as UCSC serves this pair: `chr` names on the source, RefSeq accessions on the target, and one
    chain onto a scaffold."""
    t5 = len(T5)
    path.write_bytes(gzip.compress("\n".join([
        f"chain 1000 chr1 {len(S1)} + 100 500 {_accession(DST, '1')} {len(T1)} + 40 440 1", "400", "",
        f"chain 900 chr23 {len(S23)} + 200 300 {_accession(DST, '5')} {t5} - {t5 - T5_HEAD - 100} {t5 - T5_HEAD} 2", "100", "",
        f"chain 800 chr1 {len(S1)} + 600 650 NW_999999999.1 50 + 0 50 3", "50", "",
    ]).encode()))
    return path


@pytest.fixture
def inputs(tmp_path: Path) -> sl.SpeciesLiftInputs:
    """The dog lift's inputs, prepared from local files by the function `prepare-liftover --species dog` runs."""
    lift = sl.SPECIES_LIFTS[(DOG, SRC)]
    files = {
        "chain": _ucsc_chain(tmp_path / "raw" / "c.over.chain.gz") if (tmp_path / "raw").mkdir() is None else None,
        SRC: _ncbi_fasta(tmp_path / "raw" / "src.fna.gz", SRC, {"1": S1, "23": S23}, packed=True),
        DST: _ncbi_fasta(tmp_path / "raw" / "dst.fna", DST, {"1": T1, "5": T5}, packed=False),
    }
    made = sl.SpeciesLiftInputs(chain=tmp_path / "lift" / lift.chain_name, reference=tmp_path / "lift" / "store",
                                source_build=SRC, target_build=DST)
    assert len(sl.species_lift_problems(made)) == 2                         # no chain, no store
    said: list[str] = []
    prepared = sl.prepare_species_lift(lift, made, lambda what: (files[what], False), on_progress=said.append)
    assert (prepared.chain_written, prepared.builds_added) == (True, [SRC, DST])
    assert any("2 chains between chromosomes kept, 1 on a scaffold left out" in line for line in said)
    assert sl.species_lift_problems(made) == []
    # A second run does nothing, and the local files are still there.
    again = sl.prepare_species_lift(lift, made, lambda what: pytest.fail(f"asked for {what} again"))
    assert (again.chain_written, again.builds_added) == (False, [])
    assert all(path.exists() for path in files.values())
    return made


# (chrom, pos, ref, alt, gt): on a plus block, on the minus block, off every block, and where the dog carries
# two copies of a letter that is the newer assembly's own.
A1 = _other(S1[250])
A23 = _other(S23[250])
ROWS = [
    ("1", 251, S1[250], A1, "0/1"),
    ("23", 251, S23[250], A23, "1/1"),
    ("1", 51, S1[50], _other(S1[50]), "0/1"),
    ("1", 621, S1[620], _other(S1[620]), "0/1"),                         # its chain goes to a scaffold
]


def _vcf(path: Path, naming: str, rows: list[tuple] = ROWS, lengths: bool = False) -> Path:
    def name(chrom: str) -> str:
        return {"ucsc": f"chr{chrom}", "bare": chrom, "refseq": _accession(SRC, chrom)}[naming]

    sizes = {"1": len(S1), "23": len(S23)}
    lines = ["##fileformat=VCFv4.2",
             *(f"##contig=<ID={name(c)}" + (f",length={n}>" if lengths else ">") for c, n in sizes.items()),
             '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
             "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tREX"]
    lines += [f"{name(c)}\t{pos}\t.\t{ref}\t{alt}\t50\tPASS\t.\tGT\t{gt}" for c, pos, ref, alt, gt in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_each_species_has_one_analysis_build_its_newest() -> None:
    assert {s: sa.analysis_build(s) for s in sa.ASSEMBLY_LENGTHS} == {
        DOG: "ROS_Cfam_1.0", "felis_catus": "F.catus_Fca126_mat1.0", "bos_taurus": "ARS-UCD2.0",
        "equus_caballus": "EquCab3.0", "mus_musculus": "GRCm39",
    }
    for species_id in sa.ASSEMBLY_LENGTHS:
        assert sa.analysis_build(species_id) == species_vocab.SPECIES_BY_ID[species_id].assemblies[0]
    assert sa.analysis_build("homo_sapiens") is None and sa.analysis_build(None) is None
    # Every listed lift ends on its species' analysis build, and its chain and FASTAs are pinned.
    for (species_id, source), lift in sl.SPECIES_LIFTS.items():
        assert (lift.species_id, lift.source_build, lift.target_build) == (species_id, source, sa.analysis_build(species_id))
        assert all(len(pinned) == 64 for pinned in (lift.chain.sha256, lift.source_fasta.sha256, lift.target_fasta.sha256))
        assert sl.lift_for(species_id, source) is lift
    assert sl.lift_for(DOG, DST) is None and sl.lift_for("mus_musculus", "GRCm38") is None


def test_the_prepared_inputs_name_chromosomes_as_just_vcf_keeps_them(inputs: sl.SpeciesLiftInputs) -> None:
    store = just_vcf.ReferenceStore.open(inputs.reference)
    # (`XY` is just-vcf's own entry for the pseudo-autosomal region, present for every collection.)
    held = {store.assembly_label(d): sorted(c for c in store.contigs_by_chrom(d) if c != "XY") for d in store.collections()}
    # `chr1` is just-vcf's `1`; `chr23` it keeps as written, apart from X. No scaffold was taken.
    assert held == {SRC: ["1", "chr23"], DST: ["1", "5"]}
    chain = just_vcf.read_chain(inputs.chain)
    assert set(chain.target_sizes) == {"chr1", "chr5"} and set(chain.source_sizes) == {"1", "chr23"}


@pytest.mark.parametrize("naming", ["ucsc", "bare"])
def test_a_dog_file_on_canfam3_1_is_lifted_to_the_analysis_build(tmp_path: Path, inputs: sl.SpeciesLiftInputs, naming: str) -> None:
    vcf = _vcf(tmp_path / "rex.vcf", naming)
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species="dog", stated_build=SRC,
                           species_liftover=inputs)
    facet = json.loads(result.facet_path.read_text(encoding="utf-8"))
    assert (facet["assembly_label"], facet["lifted_from"], facet["assembly_as_file"]) == (DST, SRC, SRC)
    assert (facet["species"], facet["assembly_known_from"]) == (DOG, "declared")
    assert (result.lifted_from, result.rows_lifted) == (SRC, 2)
    lift = facet["liftover"]
    assert (lift["rows_in"], lift["rows_lifted"]) == (4, 2)
    assert sum(lift["unlifted_reasons"].values()) == 2                     # one off every block, one onto a scaffold
    assert lift["source_ref_check"] == {"match": 4}
    rows = {(r["chrom"], r["start"]): r for r in pl.read_parquet(result.output_path).iter_rows(named=True)}
    plus, minus = _expected("1", 251), _expected("23", 251)
    assert set(rows) == {plus, minus}
    # Plus strand: the same letters at the constructed place; REF is the target's own base there.
    assert (rows[plus]["ref"], rows[plus]["alt"], rows[plus]["genotype"]) == (S1[250], A1, sorted([S1[250], A1]))
    assert T1[plus[1] - 1] == rows[plus]["ref"]
    # Minus strand, onto another chromosome: the letters complemented, and still the target's base as REF.
    comp = str.maketrans("ACGT", "TGCA")
    assert (rows[minus]["ref"], rows[minus]["genotype"]) == (S23[250].translate(comp), [A23.translate(comp)] * 2)
    assert T5[minus[1] - 1] == rows[minus]["ref"]
    # A bare `23` was read from a copy that keeps it apart from X, then lifted like the rest.
    assert facet["contigs_rewritten_before_reading"] == ({"23": "chr23"} if naming == "bare" else {})
    # Restoration stays off for a lifted sample, by the record alone.
    assert "lifted from CanFam3.1" in absence_refusal(result.facet_path)


def test_a_bare_chromosome_past_the_human_ones_is_lifted_too(tmp_path: Path) -> None:
    """just-vcf keeps `31` and the reference's `chr31` apart, so chromosomes 27 to 38 of a public dog file, the SOD1
    change among them, were left behind."""
    s31, lift = _bases(400), sl.SPECIES_LIFTS[(DOG, SRC)]
    raw = tmp_path / "raw"
    raw.mkdir()
    chain = raw / "c.over.chain.gz"
    chain.write_bytes(gzip.compress(f"chain 1000 chr31 400 + 0 400 {_accession(DST, '31')} 410 + 10 410 1\n400\n\n"
                                  f"chain 900 chr1 {len(S1)} + 0 800 {_accession(DST, '1')} 800 + 0 800 2\n800\n\n".encode()))
    files = {"chain": chain, SRC: _ncbi_fasta(raw / "src.fna.gz", SRC, {"1": S1, "31": s31}, packed=True),
             DST: _ncbi_fasta(raw / "dst.fna", DST, {"1": S1, "31": _bases(10) + s31}, packed=False)}
    made = sl.SpeciesLiftInputs(chain=tmp_path / "lift" / lift.chain_name, reference=tmp_path / "lift" / "store",
                                source_build=SRC, target_build=DST)
    sl.prepare_species_lift(lift, made, lambda what: (files[what], False))
    vcf = tmp_path / "rex.vcf"
    vcf.write_text('##fileformat=VCFv4.2\n##contig=<ID=31>\n##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n'
                   "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tREX\n"
                   f"31\t101\t.\t{s31[100]}\t{_other(s31[100])}\t50\tPASS\t.\tGT\t1/1\n", encoding="utf-8")
    result = normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species="dog", stated_build=SRC, species_liftover=made)
    assert pl.read_parquet(result.output_path).select("chrom", "start", "genotype").rows() == [("31", 111, [_other(s31[100])] * 2)]


def test_without_the_lifts_inputs_the_file_is_refused_naming_the_command(tmp_path: Path) -> None:
    missing = sl.SpeciesLiftInputs(chain=tmp_path / "no.chain", reference=tmp_path / "no_store", source_build=SRC, target_build=DST)
    with pytest.raises(UnsupportedBuildError, match="prepare-liftover --species dog") as raised:
        normalize_vcf(_vcf(tmp_path / "rex.vcf", "ucsc"), FILTERS, tmp_path / "out", run_tag="t", species="dog",
                      stated_build=SRC, species_liftover=missing)
    assert "must be converted to ROS_Cfam_1.0, the analysis build for dog" in str(raised.value)
    assert not (tmp_path / "out" / "user_vcf_normalized.parquet").exists()


@pytest.mark.parametrize(("species", "build", "target"), [
    ("dog", "UU_Cfam_GSD_1.0", "ROS_Cfam_1.0"), ("mouse", "GRCm38", "GRCm39"), ("cow", "UMD3.1", "ARS-UCD2.0"),
    ("horse", "EquCab2.0", "EquCab3.0"), ("cat", "Felis_catus_9.0", "F.catus_Fca126_mat1.0"),
])
def test_an_older_build_with_no_listed_lift_is_refused_never_read_on_it(tmp_path: Path, species: str, build: str, target: str) -> None:
    vcf = _vcf(tmp_path / "old.vcf", "ucsc")
    with pytest.raises(UnsupportedBuildError) as raised:
        normalize_vcf(vcf, FILTERS, tmp_path / "out", run_tag="t", species=species, stated_build=build)
    said = str(raised.value)
    assert f"is on {build}, which is not supported" in said and f"is {target}" in said and f"never read on {build}" in said
    assert not (tmp_path / "out" / "user_vcf_normalized.parquet").exists()


def test_a_cow_file_on_ars_ucd1_2_is_on_the_analysis_builds_coordinates_already(tmp_path: Path) -> None:
    """ARS-UCD2.0 kept every chromosome of ARS-UCD1.2, sequence for sequence, and added a Y: nothing to lift."""
    assert sa.same_sequences("bos_taurus", "ARS-UCD1.2")
    assert [(s, b) for s in sa.ASSEMBLY_LENGTHS for b in sa.ASSEMBLY_LENGTHS[s] if sa.same_sequences(s, b)] == [("bos_taurus", "ARS-UCD1.2")]
    result = normalize_vcf(_vcf(tmp_path / "cow.vcf", "bare"), FILTERS, tmp_path / "out", run_tag="t", species="cow",
                           stated_build="ARS-UCD1.2")
    facet = result.facet
    assert (facet["assembly_label"], facet["assembly_as_file"], facet["assembly_known_from"]) == ("ARS-UCD2.0", "ARS-UCD1.2", "declared")
    assert "lifted_from" not in facet and "same sequence in ARS-UCD2.0" in facet["assembly_label_reason"]
    got = {(r["chrom"], r["start"]) for r in pl.read_parquet(result.output_path).iter_rows(named=True)}
    assert got == {(c, pos) for c, pos, *_ in ROWS}                        # positions untouched


def test_rows_named_by_accession_on_an_older_build_are_refused_not_emptied(tmp_path: Path, inputs: sl.SpeciesLiftInputs) -> None:
    """just-vcf keeps an accession as the row's contig and finds no such contig in the source assembly: every
    row would be left behind, and the sample would look analysed with nothing in it."""
    with pytest.raises(UnsupportedBuildError, match="none of this file's rows could be converted.*by sequence accession"):
        normalize_vcf(_vcf(tmp_path / "ncbi.vcf", "refseq"), FILTERS, tmp_path / "out", run_tag="t", species="dog",
                      stated_build=SRC, species_liftover=inputs)
    assert not (tmp_path / "out" / "user_vcf_normalized.parquet").exists()


def test_a_dog_is_analysable_only_on_its_analysis_build(monkeypatch: pytest.MonkeyPatch) -> None:
    found = species_vocab.SPECIES_BY_ID[DOG]
    monkeypatch.setitem(species_vocab.SPECIES_BY_ID, DOG, found.model_copy(
        update={"capabilities": species_vocab.SpeciesCapabilities(annotation_modules=True)}))
    assert build_refusal("dog", None, ParquetBuild(assembly_label=DST, species=DOG)) == ""
    assert build_refusal("dog", None, ParquetBuild(assembly_label=DST, species=DOG, lifted_from=SRC)) == ""
    for older in (SRC, "UU_Cfam_GSD_1.0"):
        refused = build_refusal("dog", None, ParquetBuild(assembly_label=older, species=DOG))
        assert "the analysis build for dog is ROS_Cfam_1.0" in refused and "switched off" in refused
