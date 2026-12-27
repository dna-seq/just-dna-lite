"""A human genome is analysed on the build its normalized parquet is on, and refused, with the reason, when
that is not GRCh38.

Before desk #59 the web UI set every sample to GRCh38, so a GRCh37 or T2T file was scored and
position-joined against GRCh38 coordinates with no warning (docs/INVESTIGATE_GRCH37_UI.md). Since RM15
normalization lifts a GRCh37 file to GRCh38 and records it beside the parquet (`restoration.VCF_FACET_NAME`),
so the verdict (`builds.build_refusal`) reads that record first and the declared build only where the
record cannot say. The builds come from the upload's own list (`species_choices.reference_genome_options`) and from `builds`'
constants, not restated here; records are written as JSON files, as normalization writes them.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from just_dna_pipelines.annotation import builds
from just_dna_pipelines.annotation.builds import (
    HUMAN,
    LIFTABLE_BUILDS,
    TARGET_BUILD,
    UNKNOWN_BUILD,
    ParquetBuild,
    UnsupportedBuildError,
    analysed_build,
    build_refusal,
    read_parquet_build,
    require_analysable,
)
from just_dna_pipelines.annotation.restoration import VCF_FACET_NAME
from just_dna_pipelines.species import resolve_species
from webui.pages.annotate import new_analysis_section
from webui.species_choices import reference_genome_options, species_options

SPECIES_OPTIONS = species_options()
REFERENCE_GENOMES = {s: reference_genome_options(s) for s in SPECIES_OPTIONS}

OTHER_HUMAN_BUILDS = [b for b in REFERENCE_GENOMES[HUMAN] if b != TARGET_BUILD]
LIFTABLE = sorted(LIFTABLE_BUILDS)
NOT_LIFTABLE = [b for b in OTHER_HUMAN_BUILDS if b not in LIFTABLE_BUILDS] + ["custom"]


def _record(sample_dir: Path, **fields: str | None) -> Path:
    sample_dir.mkdir(parents=True, exist_ok=True)
    (sample_dir / VCF_FACET_NAME).write_text(
        json.dumps({"callset_type": "wgs", "absence_means": "unknown", **fields}), encoding="utf-8"
    )
    return sample_dir


def _lifted(source: str) -> ParquetBuild:
    return ParquetBuild(assembly_label=TARGET_BUILD, lifted_from=source)


def test_the_upload_offers_the_target_a_liftable_and_a_refused_build() -> None:
    assert TARGET_BUILD in REFERENCE_GENOMES[HUMAN]
    assert set(LIFTABLE) <= set(REFERENCE_GENOMES[HUMAN])
    assert [b for b in NOT_LIFTABLE if b in REFERENCE_GENOMES[HUMAN]], "the upload offers a build with no lift"


# --- the record on disk --------------------------------------------------------------------------------


def test_no_record_reads_as_none(tmp_path: Path) -> None:
    assert read_parquet_build(tmp_path) is None


@pytest.mark.parametrize("source", LIFTABLE)
def test_a_lifted_record_reads_back(tmp_path: Path, source: str) -> None:
    _record(tmp_path, assembly_label=TARGET_BUILD, lifted_from=source)
    assert read_parquet_build(tmp_path) == _lifted(source)


def test_a_record_with_no_label_reads_as_unknown(tmp_path: Path) -> None:
    _record(tmp_path, assembly_label=None)
    assert read_parquet_build(tmp_path) == ParquetBuild(assembly_label=None, lifted_from=None)


# --- before normalization: the declared build decides ----------------------------------------------------


@pytest.mark.parametrize("species, declared", [(None, None), (HUMAN, None), (None, ""), (HUMAN, ""), (HUMAN, TARGET_BUILD)])
def test_a_target_or_missing_declaration_is_analysed(species: str | None, declared: str | None) -> None:
    assert build_refusal(species, declared, None) == ""


@pytest.mark.parametrize("declared", LIFTABLE)
def test_a_liftable_build_waits_for_normalization_and_says_so(declared: str) -> None:
    reason = build_refusal(HUMAN, declared, None)
    assert declared in reason and TARGET_BUILD in reason
    assert "prepared" in reason and "converted" in reason


@pytest.mark.parametrize("declared", NOT_LIFTABLE)
def test_a_build_with_no_lift_is_refused_and_named(declared: str) -> None:
    reason = build_refusal(HUMAN, declared, None)
    assert declared in reason and TARGET_BUILD in reason
    assert "no conversion" in reason


@pytest.mark.parametrize("species", [s for s in REFERENCE_GENOMES if s != HUMAN])
def test_another_species_is_refused_whatever_its_build_and_says_no_modules_exist_for_it(species: str) -> None:
    """RM22: read with the human modules, a dog's file gave results about a dog. A species of the vocabulary is told
    that no modules exist for it yet; the form's "Other" that no analysis exists for other species. Neither is told
    the app does not know a species it offered itself (the review of RM22)."""
    known = resolve_species(species).species
    for parquet in (None, ParquetBuild(assembly_label=TARGET_BUILD), ParquetBuild(assembly_label=None)):
        for declared in (REFERENCE_GENOMES[species][-1], TARGET_BUILD, None):
            reason = build_refusal(species, declared, parquet)
            assert "switched off" in reason and "not a species the app knows" not in reason
            if known is not None:
                assert f"No modules exist yet for {known.common_name}" in reason and known.scientific_name in reason
            else:
                assert species == "Other" and "No analysis exists for other species yet" in reason


def test_the_form_s_species_are_all_known_but_its_own_other() -> None:
    found = {s: resolve_species(s).status for s in REFERENCE_GENOMES}
    assert found.pop("Other") == "other" and set(found.values()) == {"recognised"}
    assert set(REFERENCE_GENOMES) == set(SPECIES_OPTIONS)


def test_text_the_vocabulary_does_not_hold_is_refused_by_name() -> None:
    reason = build_refusal("unicorn", TARGET_BUILD, None)
    assert '"unicorn"' in reason and "not a species the app knows" in reason and "switched off" in reason


@pytest.mark.parametrize("species", [s for s in REFERENCE_GENOMES if s != HUMAN])
def test_a_prediction_for_another_species_is_refused_in_words_about_prediction_models(species: str) -> None:
    """The review of RM22: a prediction for a dog's file was refused with `build_refusal`'s words, about modules
    and analysis, which a prediction does not run."""
    for parquet in (None, ParquetBuild(assembly_label=TARGET_BUILD)):
        reason = builds.prediction_refusal(species, TARGET_BUILD, parquet)
        assert reason and "modules exist" not in reason and "switched off" not in reason
        if species == "Other":
            assert "No analysis exists for other species yet" in reason
        else:
            assert reason == (f"Prediction models are not available for {resolve_species(species).label} genomes "
                              f"yet: the packaged models are set to human DNA and cannot be told the species yet.")


@pytest.mark.parametrize("declared", [None, TARGET_BUILD, *OTHER_HUMAN_BUILDS])
def test_a_prediction_for_a_human_sample_is_judged_by_its_build_as_an_analysis_is(declared: str | None) -> None:
    for parquet in (None, ParquetBuild(assembly_label=TARGET_BUILD), ParquetBuild(assembly_label="CHM13")):
        assert builds.prediction_refusal(HUMAN, declared, parquet) == build_refusal(HUMAN, declared, parquet)


# --- after normalization: the parquet's build decides -----------------------------------------------------


@pytest.mark.parametrize("declared", [None, TARGET_BUILD, *OTHER_HUMAN_BUILDS])
def test_a_parquet_on_the_target_is_analysed_whatever_the_form_says(declared: str | None) -> None:
    # Read as GRCh38 or lifted to it: just-vcf's label (from the contigs) outranks the form, including a
    # form that says T2T for a file whose contigs are GRCh38's.
    assert build_refusal(HUMAN, declared, ParquetBuild(assembly_label=TARGET_BUILD)) == ""
    for source in LIFTABLE:
        assert build_refusal(HUMAN, declared, _lifted(source)) == ""


@pytest.mark.parametrize("source", LIFTABLE)
def test_a_parquet_from_before_the_lift_names_normalization_as_the_step(source: str) -> None:
    # Normalization version 4 (just-vcf, no lift) recorded a GRCh37 label without lifting.
    reason = build_refusal(HUMAN, TARGET_BUILD, ParquetBuild(assembly_label=source))
    assert source in reason and "prepared again" in reason


@pytest.mark.parametrize("label", [b for b in NOT_LIFTABLE if b != "custom"])
def test_a_parquet_on_a_build_with_no_lift_is_refused(label: str) -> None:
    assert label in build_refusal(HUMAN, TARGET_BUILD, ParquetBuild(assembly_label=label))


@pytest.mark.parametrize("declared", [None, TARGET_BUILD, *LIFTABLE, *NOT_LIFTABLE])
def test_a_prepared_copy_whose_record_names_no_build_is_refused_whatever_is_declared(declared: str | None) -> None:
    # GitHub issue 57: such a record was written when an unlabelled file was read as GRCh38 on trust; a GRCh37
    # file read so shows false findings. Since normalization version 10 the build is told from the rows or the
    # file is refused, so the record is refused until the sample is prepared again, never analysed as GRCh38.
    reason = build_refusal(HUMAN, declared, ParquetBuild(assembly_label=None))
    assert "does not say which reference" in reason and "prepared (normalized) again" in reason


# --- the build a run analyses and records ------------------------------------------------------------------


@pytest.mark.parametrize("source", LIFTABLE)
def test_a_lifted_sample_is_analysed_on_the_target(source: str) -> None:
    assert analysed_build(source, _lifted(source)) == TARGET_BUILD


def test_without_a_label_the_declared_build_is_the_analysed_one() -> None:
    assert analysed_build("T2T-CHM13v2.0", ParquetBuild(assembly_label=None)) == "T2T-CHM13v2.0"
    assert analysed_build(None, None) == TARGET_BUILD
    # A prepared copy that names no build, of a file that declares none, is on no known build: never GRCh38.
    assert analysed_build(None, ParquetBuild(assembly_label=None)) == UNKNOWN_BUILD != TARGET_BUILD


def test_the_engines_gate_raises_with_the_same_reason(tmp_path: Path) -> None:
    label = next(b for b in NOT_LIFTABLE if b != "custom")
    _record(tmp_path, assembly_label=label)
    with pytest.raises(UnsupportedBuildError) as raised:
        require_analysable(HUMAN, TARGET_BUILD, tmp_path)
    assert str(raised.value) == build_refusal(HUMAN, TARGET_BUILD, ParquetBuild(assembly_label=label))
    source = LIFTABLE[0]
    _record(tmp_path, assembly_label=TARGET_BUILD, lifted_from=source)
    assert require_analysable(HUMAN, source, tmp_path) == _lifted(source)


def test_the_new_analysis_section_with_the_refusal_banner_builds() -> None:
    # The banner went in as a fourth positional child of rx.cond, which takes two or three, so the
    # whole annotate page failed to compile (TypeError in rx.cond) until the banner and the Start
    # Analysis button were wrapped in one element.
    assert new_analysis_section() is not None
