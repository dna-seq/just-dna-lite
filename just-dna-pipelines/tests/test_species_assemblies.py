"""The stop-gap table of non-human assemblies (`annotation.species_assemblies`): which assembly a header names,
which contig names just-vcf conflated, which it left a prefix on.

The headers here are built from `species_fixtures` (UCSC's lengths) where the table is NCBI's, so a named
assembly is two independent copies agreeing. Delete this file with the module it tests.
"""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest
from just_vcf import schema as just_vcf_schema
from just_vcf.bgzf import compress_block
from just_vcf.assembly import ASSEMBLY_LENGTHS as HUMAN_LENGTHS
from just_vcf.assembly import infer_assembly as just_vcf_infer_assembly

from just_dna_pipelines.annotation import species_assemblies as sa
from just_dna_pipelines.lite_mcp.catalog import _declared_or_default
from just_dna_pipelines.species import SPECIES_BY_ID
from species_fixtures import CANFAM3_1, FELIS_CATUS_9_0, contig_name

DOG = "canis_lupus_familiaris"
#: BGZF's end-of-file marker, an empty block (the SAM specification, section 4.1.2).
BGZF_EOF = bytes.fromhex("1f8b08040000000000ff0600424302001b0003000000000000000000")
CAT = "felis_catus"
COW = "bos_taurus"


def _header(lengths: dict[str, int], naming: str = "ucsc") -> list[dict]:
    return [{"name": contig_name(chrom, naming), "length": length, "md5": None} for chrom, length in lengths.items()]


def test_the_table_and_the_vocabulary_list_the_same_assemblies() -> None:
    assert sa.vocabulary_gaps() == {}
    for species_id, tables in sa.ASSEMBLY_LENGTHS.items():
        assert list(tables) == SPECIES_BY_ID[species_id].assemblies


@pytest.mark.parametrize("species_id", sorted(sa.ASSEMBLY_LENGTHS))
def test_each_assembly_names_only_the_species_chromosomes_and_no_two_share_all_lengths_but_the_cow_pair(species_id: str) -> None:
    tables = sa.ASSEMBLY_LENGTHS[species_id]
    for build, table in tables.items():
        assert set(table) <= set(sa.CHROMOSOMES[species_id]), build
        assert all(length > 1_000_000 for length in table.values()), build
    builds = list(tables)
    same = {(a, b) for i, a in enumerate(builds) for b in builds[i + 1:]
            if all(tables[a][c] == tables[b][c] for c in set(tables[a]) & set(tables[b]))}
    assert same == ({("ARS-UCD2.0", "ARS-UCD1.2")} if species_id == COW else set())


def test_no_length_is_shared_with_a_human_assembly_or_another_species() -> None:
    """A length that two species shared could name the wrong one; none does, and none is a human length."""
    human = {length for table in HUMAN_LENGTHS.values() for chrom, seen in table.items() if chrom != "MT" for length in seen}
    by_species = {s: {length for table in tables.values() for length in table.values()}
                  for s, tables in sa.ASSEMBLY_LENGTHS.items()}
    for species_id, lengths in by_species.items():
        assert not lengths & human, species_id
        for other, theirs in by_species.items():
            assert other == species_id or not lengths & theirs, (species_id, other)


@pytest.mark.parametrize("naming", ["ucsc", "ensembl"])
@pytest.mark.parametrize(("species_id", "lengths", "build"), [
    (DOG, CANFAM3_1, "CanFam3.1"),
    (CAT, FELIS_CATUS_9_0, "Felis_catus_9.0"),
])
def test_a_header_with_an_assemblys_lengths_names_it_whatever_the_naming(species_id: str, lengths: dict, build: str, naming: str) -> None:
    decision = sa.decide_build(species_id, _header(lengths, naming))
    assert (decision.label, decision.known_from, decision.outcome) == (build, "contig_lengths", "inferred")
    # The fixture's chromosomes are exactly the table's: every one of them matched.
    assert str(len(sa.ASSEMBLY_LENGTHS[species_id][build])) in decision.reason
    # And the stated assembly does not overrule a header that names another.
    other = next(b for b in sa.ASSEMBLY_LENGTHS[species_id] if b != build)
    assert sa.decide_build(species_id, _header(lengths, naming), other).label == build


def test_just_vcf_names_no_assembly_for_a_dog_header() -> None:
    """The fact this module stands in for: when it stops holding, just-vcf has learnt the assembly."""
    found = just_vcf_infer_assembly(_header(CANFAM3_1))
    assert found.label is None


def test_every_table_assembly_is_named_from_its_own_lengths() -> None:
    for species_id, tables in sa.ASSEMBLY_LENGTHS.items():
        for build, table in tables.items():
            decision = sa.decide_build(species_id, _header(table))
            if (species_id, build) == (COW, "ARS-UCD1.2"):
                # ARS-UCD1.2 without a Y fits ARS-UCD2.0 as well: not named without a statement.
                assert (decision.label, decision.outcome, set(decision.fitting)) == (None, "ambiguous", {"ARS-UCD2.0", "ARS-UCD1.2"})
                continue
            assert (decision.label, decision.outcome) == (build, "inferred"), (species_id, build, decision.reason)


def test_the_cow_pair_is_settled_by_a_y_or_by_the_stated_assembly_and_by_nothing_else() -> None:
    cow = sa.ASSEMBLY_LENGTHS[COW]
    without_y = _header(cow["ARS-UCD1.2"])
    assert sa.decide_build(COW, _header(cow["ARS-UCD2.0"])).label == "ARS-UCD2.0"          # its Y decides
    for stated in ("ARS-UCD1.2", "ARS-UCD2.0"):
        decision = sa.decide_build(COW, without_y, stated)
        assert (decision.label, decision.known_from) == (stated, "declared")
    for stated in (None, "UMD3.1", "GRCh38", "bosTau9"):
        assert sa.decide_build(COW, without_y, stated).label is None
    # A Y of another length (ARS-UCD1.3's) contradicts 2.0 and says nothing of 1.2, which has none.
    other_y = [*without_y, {"name": "chrY", "length": 43300181, "md5": None}]
    assert sa.decide_build(COW, other_y).label == "ARS-UCD1.2"


def test_a_header_without_lengths_takes_the_stated_assembly_only_when_it_is_the_species_own() -> None:
    bare = [{"name": contig_name(chrom, "ucsc"), "length": None, "md5": None} for chrom in CANFAM3_1]
    assert sa.decide_build(DOG, bare).outcome == "no_contig_lengths"
    assert sa.decide_build(DOG, []).label is None
    stated = sa.decide_build(DOG, bare, "ROS_Cfam_1.0")
    assert (stated.label, stated.known_from, stated.outcome) == ("ROS_Cfam_1.0", "declared", "stated")
    for not_a_dog_build in ("GRCh38", "Felis_catus_9.0", "canfam3.1", ""):
        assert sa.decide_build(DOG, bare, not_a_dog_build).label is None


def test_lengths_that_fit_no_assembly_are_never_given_the_stated_or_the_nearest_one() -> None:
    off_by_one = {chrom: length + 1 for chrom, length in CANFAM3_1.items()}
    decision = sa.decide_build(DOG, _header(off_by_one), "CanFam3.1")
    assert (decision.label, decision.outcome) == (None, "conflicting")
    # One wrong chromosome among forty is a contradiction, not a near match.
    one_wrong = {**CANFAM3_1, "7": CANFAM3_1["7"] + 1}
    assert sa.decide_build(DOG, _header(one_wrong)).label is None
    # A cat's header is no dog assembly, and a human one neither.
    assert sa.decide_build(DOG, _header(FELIS_CATUS_9_0)).label is None
    human = {chrom: next(iter(seen)) for chrom, seen in HUMAN_LENGTHS["GRCh38"].items() if chrom != "MT"}
    assert sa.decide_build(DOG, _header(human)).label is None


def test_too_few_matching_chromosomes_name_nothing() -> None:
    two = {chrom: CANFAM3_1[chrom] for chrom in ("1", "2")}
    assert sa.decide_build(DOG, _header(two)).outcome == "too_few"
    three = {chrom: CANFAM3_1[chrom] for chrom in ("1", "2", "3")}
    assert sa.decide_build(DOG, _header(three)).label == "CanFam3.1"
    assert sa.MIN_MATCHING_CONTIGS == 3


def test_a_header_names_its_species_only_when_it_is_a_table_assembly() -> None:
    assert sa.species_of_header(_header(CANFAM3_1)) == (DOG, "CanFam3.1")
    assert sa.species_of_header(_header(FELIS_CATUS_9_0, "ensembl")) == (CAT, "Felis_catus_9.0")
    assert sa.species_of_header(_header(sa.ASSEMBLY_LENGTHS[COW]["ARS-UCD1.2"]))[0] == COW
    human = {chrom: next(iter(seen)) for chrom, seen in HUMAN_LENGTHS["GRCh38"].items() if chrom != "MT"}
    assert sa.species_of_header(_header(human)) is None
    assert sa.species_of_header([]) is None
    assert sa.decide_build("homo_sapiens", _header(human)).outcome == "not_a_table_species"


def test_the_plink_codes_are_just_vcfs_and_they_conflate_a_dogs_chromosomes() -> None:
    """`PLINK_CODES` restates just-vcf's aliases; held to them, so a just-vcf that drops one fails here."""
    for source, chrom in sa.PLINK_CODES.items():
        assert just_vcf_schema.canonical_chrom(source) == chrom
    names = ["1", "22", "23", "24", "25", "26", "27", "38", "X"]
    contig_map = just_vcf_schema.contig_map(names)
    assert sa.conflated_contigs(DOG, contig_map) == {"23": "X", "24": "Y", "25": "XY", "26": "MT"}
    assert sa.conflated_contigs(COW, contig_map) == {"23": "X", "24": "Y", "25": "XY", "26": "MT"}
    # A mouse has 19 autosomes and a cat's are lettered: neither has a chromosome of those names.
    assert sa.conflated_contigs("mus_musculus", contig_map) == {}
    assert sa.conflated_contigs(CAT, just_vcf_schema.contig_map(["A1", "F2", "X"])) == {}
    # The same chromosomes under UCSC's names are kept apart, and so is the mitochondrion's own name.
    ucsc = just_vcf_schema.contig_map([f"chr{n}" for n in names] + ["chrM"])
    assert sa.conflated_contigs(DOG, ucsc) == {}


def test_only_a_species_chromosome_loses_its_prefix() -> None:
    chroms = ["1", "X", "MT", "chr23", "chr38", "Chr24", "chrUn_JH373233", "chr39", "chrA1"]
    assert sa.chrom_renames(DOG, chroms) == {"chr23": "23", "chr38": "38", "Chr24": "24"}
    assert sa.chrom_renames(CAT, ["chrA1", "chrF2", "X", "chr23"]) == {"chrA1": "A1", "chrF2": "F2"}
    assert sa.chrom_renames("homo_sapiens", ["chr23"]) == {}
    assert sa.unmapped_contigs(DOG, chroms) == ["chr39", "chrA1", "chrUn_JH373233"]


def test_an_accession_names_its_chromosome_on_its_own_assembly_and_version_only() -> None:
    """Spot values read from NCBI's reports by hand, against the runs the table expands."""
    assert sa.chromosome_of(DOG, "CM000001.3") == "1" and sa.chromosome_of(DOG, "CM000039.3") == "X"
    assert sa.chromosome_of(DOG, "NC_006583.3") == "1" and sa.chromosome_of(DOG, "NC_051844.1") == "Y"
    assert sa.chromosome_of(DOG, "U96639.2") == "MT"
    assert sa.chromosome_of(CAT, "NC_058368.1") == "A1" and sa.chromosome_of(CAT, "NC_058386.1") == "X"
    assert sa.chromosome_of(CAT, "CM031411.1") == "X"                      # GenBank lists the X out of order
    assert sa.chromosome_of("mus_musculus", "NC_000087.8") == "Y"          # RefSeq versions differ per chromosome
    assert sa.chromosome_of("mus_musculus", "NC_000087.7") == "Y"          # GRCm38's
    # Another version, a scaffold, another species' accession: no chromosome.
    for name in ("CM000001.2", "CM000001", "JH373233.1", "NW_025408497.1", "NC_058368.1", "chrUn", "39"):
        assert sa.chromosome_of(DOG, name) is None, name
    # On a named assembly, only that assembly's accessions.
    assert sa.chromosome_of(DOG, "NC_006583.3", "CanFam3.1") == "1"
    assert sa.chromosome_of(DOG, "NC_006583.3", "ROS_Cfam_1.0") is None
    assert sa.chromosome_of(DOG, "chr7", "ROS_Cfam_1.0") == "7"
    # Every assembly's accessions name its own chromosomes and the mitochondrion, nothing else, each once.
    for species_id, builds in sa.ACCESSIONS.items():
        for build, names in builds.items():
            assert set(names.values()) <= {*sa.ASSEMBLY_LENGTHS[species_id][build], "MT"}, build
            assert set(sa.ASSEMBLY_LENGTHS[species_id][build]) <= set(names.values()), build
        chromosome = {}
        for names in builds.values():
            for accession, chrom in names.items():
                assert chromosome.setdefault(accession, chrom) == chrom, accession


@pytest.mark.parametrize("kind", [0, 1], ids=["genbank", "refseq"])
def test_a_header_of_accessions_names_its_assembly_from_the_lengths(kind: int) -> None:
    """The real dog file's shape: `##contig=<ID=CM000001.3,length=122678785>` with rows on `chr1`."""
    prefix = ("CM", "NC_")[kind]
    by_chrom = {chrom: name for name, chrom in sa.ACCESSIONS[DOG]["CanFam3.1"].items() if name.startswith(prefix)}
    header = [{"name": by_chrom[chrom], "length": length, "md5": None} for chrom, length in CANFAM3_1.items() if chrom != "MT"]
    decision = sa.decide_build(DOG, header)
    assert (decision.label, decision.known_from) == ("CanFam3.1", "contig_lengths")
    rows = ["chr1", "chr23", by_chrom["38"], "X", "JH373233.1"]
    assert sa.chrom_renames(DOG, rows, "CanFam3.1") == {"chr1": "1", "chr23": "23", by_chrom["38"]: "38"}
    assert sa.unmapped_contigs(DOG, rows, "CanFam3.1") == ["JH373233.1"]
    # The same accessions are no chromosome of another dog assembly: all but the plain names are unmapped.
    assert set(sa.unmapped_contigs(DOG, rows, "ROS_Cfam_1.0")) == {by_chrom["38"], "JH373233.1"}


def test_the_reference_file_a_header_names_gives_the_assembly_only_by_an_assemblys_own_name() -> None:
    assert sa.build_named_in(DOG, "HaplotypeCaller --reference GCA_000002285.2_CanFam3.1_genomic.fna") == "CanFam3.1"
    assert sa.build_named_in(DOG, "--reference /ref/GCF_014441545.1/genome.fna") == "ROS_Cfam_1.0"
    assert sa.build_named_in(DOG, "##reference=file:///refs/canfam3.1/ref.fa") == "CanFam3.1"
    assert sa.build_named_in("equus_caballus", "-f /refs/EquCab3.0.fa") == "EquCab3.0"
    for silent in ("", None, "genome.fa", "canFam31.fa", "mycanfam3.fa", "GCA_0000022851",
                   "liftover CanFam3.1 to ROS_Cfam_1.0", "canFam3_to_canFam4.fa"):
        assert sa.build_named_in(DOG, silent) is None, silent
    # UCSC's names for the same assemblies, as a reference file is often called.
    for species_id, name, build in (
        (DOG, "/refs/canFam3.fa", "CanFam3.1"), (DOG, "canFam4.fa.gz", "UU_Cfam_GSD_1.0"),
        (CAT, "felCat9.fa", "Felis_catus_9.0"), (COW, "bosTau9.fa", "ARS-UCD1.2"),
        ("equus_caballus", "EQUCAB3.fasta", "EquCab3.0"), ("mus_musculus", "mm10.fa", "GRCm38"),
        ("mus_musculus", "/idx/mm39/genome.fa", "GRCm39"),
    ):
        assert sa.build_named_in(species_id, name) == build, name
    assert sa.build_named_in("mus_musculus", "mm100.fa") is None
    # The cow pair shares its accession number: only a label tells them apart.
    assert sa.build_named_in(COW, "GCF_002263795.1_ARS-UCD1.2_genomic.fna") == "ARS-UCD1.2"
    assert sa.build_named_in(COW, "GCF_002263795.3.fna") is None


def test_only_a_callers_reference_argument_names_the_reference(tmp_path: Path) -> None:
    """An annotation against `CanFam3.1_dbsnp.vcf.gz` on a file aligned to another assembly named CanFam3.1."""
    # The review's case from the file itself: aligned to ROS_Cfam_1.0, later annotated against a CanFam3.1 database.
    vcf = tmp_path / "ros.vcf"
    vcf.write_text(
        "##fileformat=VCFv4.2\n##bcftoolsCommand=mpileup -f /refs/ROS_Cfam_1.0.fa x.bam\n"
        "##bcftools_annotateCommand=annotate -a /db/CanFam3.1_dbsnp.vcf.gz -c ID in.vcf\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n", encoding="utf-8")
    no_lengths = [{"name": contig_name(chrom, "ucsc"), "length": None, "md5": None} for chrom in CANFAM3_1]
    from_file = sa.decide_build(DOG, no_lengths, None, sa.reference_statements(vcf))
    assert (from_file.label, from_file.known_from) == ("ROS_Cfam_1.0", "caller_reference")
    not_a_caller = [
        "##bcftools_annotateCommand=annotate -a /db/CanFam3.1_dbsnp.vcf.gz -c ID in.vcf; Date=Mon",
        "##bcftools_viewCommand=view -f PASS -R /regions/CanFam3.1.bed in.vcf",
        "##bcftools_normCommand=norm -f /refs/CanFam3.1.fa -m- in.vcf",
        "##SnpEffCmd=\"SnpEff CanFam3.1.99 in.vcf\"",
        "##source=CanFam3.1 pipeline",
        "##liftOverCommand=liftOver in.vcf canFam3ToCanFam4.over.chain out.vcf",
        "##GATKCommandLine=<ID=SelectVariants,CommandLine=\"SelectVariants --variant CanFam3.1.vcf --output o.vcf\">",
    ]
    assert sa.reference_arguments(not_a_caller) == []
    callers = {
        '##GATKCommandLine=<ID=HaplotypeCaller,CommandLine="HaplotypeCaller --output o.vcf --reference /r/ROS_Cfam_1.0.fa --x 1">': "/r/ROS_Cfam_1.0.fa",
        '##GATKCommandLine=<ID=GenotypeGVCFs,CommandLine="GenotypeGVCFs -V a.g.vcf -R /r/canFam4.fa">': "/r/canFam4.fa",
        "##GATKCommandLine.HaplotypeCaller=<ID=HaplotypeCaller,CommandLineOptions=\"reference_sequence=/r/canFam3.fa nt=4\">": "/r/canFam3.fa",
        "##bcftoolsCommand=mpileup -q 1 -a DP -f /r/bosTau9.fa -R regions.bed x.bam": "/r/bosTau9.fa",
        "##bcftools_mpileupCommand=mpileup --fasta-ref=/r/mm10.fa x.bam": "/r/mm10.fa",
        "##samtoolsCommand=mpileup -u -f /r/equCab3.fa x.bam": "/r/equCab3.fa",
        '##commandline="freebayes -f /r/felCat9.fa -b x.bam"': "/r/felCat9.fa",
        '##DRAGENCommandLine=<ID=dragen,CommandLine="dragen -r /refs/mm39 --enable-variant-caller true">': "/refs/mm39",
        '##DeepVariant_commandline="run_deepvariant --model_type=WGS --ref=/r/GRCm39.fa --reads=x.bam"': "/r/GRCm39.fa",
        "##reference=file:///r/UU_Cfam_GSD_1.0.fa": "file:///r/UU_Cfam_GSD_1.0.fa",
    }
    for line, reference in callers.items():
        assert sa.reference_arguments([line]) == [reference], line
    # `bcftools call` takes no reference, so its line gives none.
    assert sa.reference_arguments(["##bcftools_callCommand=call -mO z -o /out/CanFam3.1/raw.vcf.gz"]) == []
    # The review's case end to end: a ROS-aligned file annotated against a CanFam3.1 database.
    said = "\n".join(sa.reference_arguments([
        not_a_caller[0], "##bcftoolsCommand=mpileup -f /refs/ROS_Cfam_1.0.fa x.bam"]))
    bare = [{"name": contig_name(chrom, "ucsc"), "length": None, "md5": None} for chrom in CANFAM3_1]
    decision = sa.decide_build(DOG, bare, None, said)
    assert (decision.label, decision.known_from) == ("ROS_Cfam_1.0", "caller_reference")


def test_a_statement_the_lengths_overrule_is_named_in_the_reason() -> None:
    quiet = sa.decide_build(DOG, _header(CANFAM3_1), "CanFam3.1", "/r/canFam3.fa")
    assert "overrule" not in quiet.reason
    declared = sa.decide_build(DOG, _header(CANFAM3_1), "ROS_Cfam_1.0")
    assert declared.label == "CanFam3.1" and declared.known_from == "contig_lengths"
    assert "the sample's details state ROS_Cfam_1.0" in declared.reason and "overrule" in declared.reason
    both = sa.decide_build(DOG, _header(CANFAM3_1), "ROS_Cfam_1.0", "/r/canFam4.fa")
    assert "ROS_Cfam_1.0" in both.reason and "UU_Cfam_GSD_1.0" in both.reason and both.label == "CanFam3.1"
    # The upload form's GRCh38 is no dog assembly: nothing was declared, so nothing is said to be overruled.
    assert "overrule" not in sa.decide_build(DOG, _header(CANFAM3_1), "GRCh38").reason


def test_one_or_two_lengths_that_match_nothing_are_too_few_to_tell_not_a_misfit() -> None:
    one = sa.decide_build(DOG, [{"name": "chr5", "length": 12345, "md5": None}], "CanFam3.1")
    assert (one.label, one.outcome) == (None, "too_few")
    assert "only 1 chromosome" in one.reason and "too few to tell" in one.reason and "fit none" not in one.reason
    two = sa.decide_build(DOG, [{"name": "5", "length": 1, "md5": None}, {"name": "X", "length": 2, "md5": None}])
    assert two.outcome == "too_few" and "5, X" in two.reason
    three = sa.decide_build(DOG, [{"name": str(n), "length": n, "md5": None} for n in (1, 2, 3)])
    assert three.outcome == "conflicting" and "fit none" in three.reason


def test_without_lengths_the_headers_reference_decides_before_the_details_and_a_disagreement_is_refused() -> None:
    bare = [{"name": contig_name(chrom, "ucsc"), "length": None, "md5": None} for chrom in CANFAM3_1]
    said = "\n".join(sa.reference_arguments(
        ["##GATKCommandLine=<ID=HaplotypeCaller,CommandLine=\"--reference GCA_000002285.2_CanFam3.1_genomic.fna\">"]))
    assert said == "GCA_000002285.2_CanFam3.1_genomic.fna"
    from_file = sa.decide_build(DOG, bare, None, said)
    assert (from_file.label, from_file.known_from) == ("CanFam3.1", "caller_reference")
    assert sa.decide_build(DOG, bare, "CanFam3.1", said).known_from == "caller_reference"
    assert sa.decide_build(DOG, bare, "GRCh38", said).label == "CanFam3.1"            # the form's default says nothing
    clash = sa.decide_build(DOG, bare, "ROS_Cfam_1.0", said)
    assert (clash.label, clash.outcome) == (None, "statements_disagree")
    assert "CanFam3.1" in clash.reason and "ROS_Cfam_1.0" in clash.reason
    # Lengths overrule both statements, and no statement rescues lengths that fit nothing.
    assert sa.decide_build(DOG, _header(CANFAM3_1), "ROS_Cfam_1.0", "ref=UU_Cfam_GSD_1.0.fa").label == "CanFam3.1"
    off = {chrom: length + 1 for chrom, length in CANFAM3_1.items()}
    assert sa.decide_build(DOG, _header(off), "CanFam3.1", said).label is None
    # Every way of knowing has its words for a reader.
    assert set(sa.KNOWN_FROM_WORDS) == {"contig_lengths", "caller_reference", "declared"}
    assert "declared" in sa.KNOWN_FROM_WORDS["declared"] and "not detected" in sa.KNOWN_FROM_WORDS["declared"]


@pytest.mark.parametrize("packed", [False, True], ids=["plain", "gzip"])
def test_the_rewrite_prefixes_only_the_named_contigs_in_header_and_rows(tmp_path: Path, packed: bool) -> None:
    lines = [
        "##fileformat=VCFv4.2", "##contig=<ID=2>", "##contig=<ID=23,length=52294480>", "##contig=<ID=230>",
        "##contig=<ID=26>", "##reference=file:///23/ref.fa", "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO",
        "2\t23\t.\tA\tC\t.\t.\t.", "23\t26\t.\tA\tC\t.\t.\tX=23", "230\t5\t.\tA\tC\t.\t.\t.",
        "26\t7\t.\tG\tT\t.\t.\t.", "X\t9\t.\tG\tT\t.\t.\t.",
    ]
    source = tmp_path / ("in.vcf.gz" if packed else "in.vcf")
    text = "\n".join(lines) + "\n"
    source.write_bytes(gzip.compress(text.encode()) if packed else text.encode())
    copy = sa.rewrite_contigs(source, tmp_path / "out" / "copy.vcf", ["23", "26"])
    got = copy.read_text().splitlines()
    want = [line.replace("ID=23,", "ID=chr23,").replace("ID=26>", "ID=chr26>") for line in lines]
    want[8] = "chr" + want[8]
    want[10] = "chr" + want[10]
    assert got == want
    assert sa.reference_statements(source) == "file:///23/ref.fa"


@pytest.mark.parametrize("wrapped", [True, False], ids=["bgzf", "bare"])
def test_a_bcf_is_refused_before_anything_is_written(tmp_path: Path, wrapped: bool) -> None:
    """A BCF on disk is BGZF: it starts with gzip's magic, like a `.vcf.gz`, and `BCF` shows only once it is
    unpacked. Checked on the raw bytes, a real BCF was unpacked and copied as if it were text."""
    header = b"##fileformat=VCFv4.2\n##contig=<ID=23>\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n\x00"
    body = b"BCF\x02\x02" + len(header).to_bytes(4, "little") + header + bytes(range(256)) * 4
    bcf = tmp_path / "real.bcf"
    bcf.write_bytes(compress_block(body) + BGZF_EOF if wrapped else body)
    assert bcf.read_bytes()[:2] == (b"\x1f\x8b" if wrapped else b"BC")
    with pytest.raises(ValueError, match="is a BCF") as raised:
        sa.rewrite_contigs(bcf, tmp_path / "copy" / "never.vcf", ["23"])
    assert type(raised.value) is sa.NotATextVcf
    assert not (tmp_path / "copy").exists()
    assert sa.reference_statements(bcf) == ""


def test_a_sample_of_another_species_is_never_shown_as_grch38_before_normalization() -> None:
    dog = SPECIES_BY_ID[DOG]
    assert _declared_or_default(dog, None) == ""
    assert _declared_or_default(dog, "GRCh38") == ""
    assert _declared_or_default(dog, "CanFam3.1") == "CanFam3.1"
    # A human sample, and one of no known species, as before.
    assert _declared_or_default(SPECIES_BY_ID["homo_sapiens"], None) == "GRCh38"
    assert _declared_or_default(SPECIES_BY_ID["homo_sapiens"], "GRCh37") == "GRCh37"
    assert _declared_or_default(None, None) == "GRCh38"
