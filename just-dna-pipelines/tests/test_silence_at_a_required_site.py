"""A medicine gene when the file says nothing, or says "not read", at a position its answer depends on.

The panel is shaped like CYP2C19 with two rare versions side by side (*8 and *39, 7 bases apart, both `requires_callable`),
the case that held Medicines 0.3.4 (just-dna-curation's model reviewer, 2026-12-28): a call close by proves only that
*another* position was read. The letters are invented; the positions are the real ones.
"""

from __future__ import annotations

import dataclasses

import polars as pl
import pytest
from just_prs.prs import GenotypeInputMode

from just_dna_pipelines.annotation.phenotype_caller import GeneDefinition, PhenotypeCall, call_gene, gather_site_evidence
from just_dna_pipelines.annotation.restoration import CallsetScope, RestorationContext

STAR2, STAR8, STAR39 = 94_781_859, 94_775_416, 94_775_423
SITES = {STAR2: ("rs4244285", "G", "A"), STAR8: ("rs41291556", "T", "C"), STAR39: ("rs17885179", "A", "C")}
RARE = {STAR8: "rs41291556", STAR39: "rs17885179"}
# Calls on both sides of the two rare positions, the nearest 16 bases away, none on them.
NEARBY = [(94_775_400, "C", "T", "0/1"), (94_775_440, "G", "A", "0/1"), (94_780_000, "C", "T", "0/1")]
STAR2_CARRIER = (STAR2, "G", "A", "0/1")


def panel() -> GeneDefinition:
    """*1 is the usual letter everywhere, and each other version differs from it at one position."""
    versions = {"*1": {}, "*2": {f"10:{STAR2}": "A"}, "*8": {f"10:{STAR8}": "C"}, "*39": {f"10:{STAR39}": "C"}}
    labels = {("*1", "*1"): "Normal Metabolizer", ("*1", "*2"): "Intermediate Metabolizer",
              ("*1", "*8"): "Intermediate Metabolizer", ("*1", "*39"): "Normal Metabolizer",
              ("*2", "*2"): "Poor Metabolizer", ("*2", "*8"): "Poor Metabolizer",
              ("*2", "*39"): "Intermediate Metabolizer", ("*39", "*8"): "Intermediate Metabolizer",
              ("*8", "*8"): "Poor Metabolizer", ("*39", "*39"): "Normal Metabolizer"}
    return GeneDefinition(
        gene="CYP2C19", haplotype_alleles=versions, structural_alleles=set(),
        site_meta={f"10:{p}": {"rsid": rs, "ref": ref, "requires_callable": True, "alleles": {ref, alt}}
                   for p, (rs, ref, alt) in SITES.items()},
        diplotypes=[{"haplotype_a": a, "haplotype_b": b, "phenotype": label, "conclusion": f"{label}.", "direction": None,
                     "clin_sig": None, "drug": "clopidogrel", "response": f"for a {label}", "clinical_context": "ACS"}
                    for (a, b), label in labels.items()])


def file_of(records: list[tuple[int, str, str, str]]) -> pl.LazyFrame:
    """The normalized table of a file holding `records` on chromosome 10; `./.` has no genotype."""
    rows = []
    for start, ref, alt, gt in sorted(records):
        letters = [ref, *alt.split(",")]
        rows.append({"chrom": "10", "start": start, "rsid": None, "ref": ref, "alt": alt, "filter": "PASS", "GT": gt,
                     "genotype": None if "." in gt else sorted(letters[int(i)] for i in gt.split("/"))})
    return pl.DataFrame(rows, schema_overrides={"start": pl.UInt32, "rsid": pl.String, "genotype": pl.List(pl.String)}).lazy()


def genome(records: list[tuple[int, str, str, str]], **changed: object) -> RestorationContext:
    """What the app knows of an ordinary whole-genome file: `records` are read, and no stretch is hard to read."""
    called = file_of(records).select("chrom", "start").unique().sort("start").collect()
    no_mask = pl.DataFrame(schema={"chrom": pl.String, "region_start": pl.Int64, "region_end": pl.Int64})
    context = RestorationContext(called_sites=called, mode=GenotypeInputMode.VARIANT_ONLY, scope=CallsetScope.WGS,
                                 scope_reason="a whole genome, for this test", max_flank_bp=10_000,
                                 hard_regions=no_mask, hard_regions_reason="test mask")
    return dataclasses.replace(context, **changed)


def not_covered(*positions: int) -> dict[str, pl.DataFrame]:
    """Exactly these positions, and no base beside them, lie in a stretch where a missing entry proves nothing."""
    return {"hard_regions": pl.DataFrame(
        {"chrom": ["10"] * len(positions), "region_start": [p - 1 for p in positions], "region_end": list(positions)},
        schema={"chrom": pl.String, "region_start": pl.Int64, "region_end": pl.Int64})}


def answer(records: list[tuple[int, str, str, str]], **changed: object) -> PhenotypeCall:
    gene = panel()
    return call_gene("drug_response", gene, gather_site_evidence(file_of(records), gene, genome(records, **changed)))


def assert_withheld(call: PhenotypeCall, *rsids: str) -> None:
    assert call.status == "not_assessable" and call.phenotype is None
    assert call.candidates == [] and call.drug_rows == []
    assert set(call.undecided_sites) == set(rsids)


def evidence(call: PhenotypeCall) -> dict[str, str]:
    return {s.rsid: s.evidence for s in call.sites}


@pytest.mark.parametrize("missing", [(STAR8,), (STAR39,), (STAR8, STAR39)], ids=["star8", "star39", "both"])
def test_a_call_close_by_does_not_stand_in_for_a_position_that_was_not_covered(missing: tuple[int, ...]) -> None:
    records = [*NEARBY, STAR2_CARRIER]
    control = answer(records)
    assert control.status == "called", "with every position covered the same file has an answer"
    call = answer(records, **not_covered(*missing))
    assert_withheld(call, *(RARE[p] for p in missing))
    assert {rs for rs, e in evidence(call).items() if e == "no_call"} == {RARE[p] for p in missing}


@pytest.mark.parametrize("why", ["absence_refused", "chip_refused", "filtered_out_unknown"])
def test_a_file_whose_silence_means_nothing_gives_no_answer_whatever_lies_close_by(why: str) -> None:
    """A gVCF, a chip and a file with no record of what its filter dropped."""
    assert_withheld(answer([*NEARBY, STAR2_CARRIER], **{why: "silence is not a reading here"}), *RARE.values())


def test_a_reading_set_aside_as_too_weak_is_not_taken_for_the_usual_letter() -> None:
    dropped = pl.DataFrame({"chrom": ["10"], "start": [STAR8]}, schema_overrides={"start": pl.UInt32})
    assert_withheld(answer([*NEARBY, STAR2_CARRIER], filtered_out_sites=dropped), RARE[STAR8])


@pytest.mark.parametrize("unread", [(STAR8,), (STAR39,), (STAR8, STAR39)], ids=["star8", "star39", "both"])
def test_a_stated_no_call_is_never_the_usual_letter(unread: tuple[int, ...]) -> None:
    no_calls = [(p, SITES[p][1], SITES[p][2], "./.") for p in unread]
    assert_withheld(answer([*NEARBY, STAR2_CARRIER, *no_calls]), *(RARE[p] for p in unread))


def test_usual_letters_the_file_states_decide_the_result_without_any_assumption() -> None:
    stated = [(p, SITES[p][1], SITES[p][2], "0/0") for p in RARE]
    # Even where silence would prove nothing: the reading is of the position itself.
    call = answer([*NEARBY, STAR2_CARRIER, *stated], **not_covered(*RARE))
    assert (call.status, call.phenotype) == ("called", "Intermediate Metabolizer")
    assert set(evidence(call).values()) == {"called"}


def test_a_position_filled_from_a_call_close_by_is_marked_as_not_read() -> None:
    """The rule in force: such a result is shown, and nothing in it passes for a reading."""
    call = answer([*NEARBY, STAR2_CARRIER])
    assert call.status == "called"
    assert evidence(call) == {"rs4244285": "called", "rs41291556": "restored_hom_ref", "rs17885179": "restored_hom_ref"}


def test_a_carrier_of_a_rare_version_gets_their_pair() -> None:
    call = answer([*NEARBY, (STAR8, "T", "C", "0/1"), (STAR39, "A", "C", "0/0"), (STAR2, "G", "A", "0/0")])
    assert (call.status, call.phenotype) == ("called", "Intermediate Metabolizer")
    assert {tuple(sorted((c.haplotype_a, c.haplotype_b))) for c in call.candidates} == {("*1", "*8")}


def test_an_unread_position_withholds_the_gene_wherever_another_pair_would_fit() -> None:
    usual = [(STAR2, "G", "A", "0/0"), (STAR8, "T", "C", "0/0")]
    # *8 unread beside a carrier of *2: *1/*2 and *2/*8 give different advice.
    assert_withheld(answer([*NEARBY, STAR2_CARRIER, (STAR39, "A", "C", "0/0")], **not_covered(STAR8)), RARE[STAR8])
    # Stricter than the advice alone: with *39 unread, *1/*1, *1/*39 and *39/*39 are all normal metabolizers here, and
    # the gene is still withheld, because the page would name a pair nobody read.
    assert_withheld(answer([*NEARBY, *usual], **not_covered(STAR39)), RARE[STAR39])
    # A letter that would fit no pair the module knows is another answer too: two copies of *39's beside one *8.
    assert_withheld(answer([*NEARBY, (STAR8, "T", "C", "0/1"), (STAR2, "G", "A", "0/0")], **not_covered(STAR39)), RARE[STAR39])
    # Read as the usual letter, the same position gives the answer.
    read = answer([*NEARBY, *usual, (STAR39, "A", "C", "0/0")], **not_covered(STAR39))
    assert (read.status, read.phenotype) == ("called", "Normal Metabolizer")


def test_two_rare_changes_read_together_are_the_pair_of_both_and_never_the_usual_pair() -> None:
    call = answer([*NEARBY, (STAR8, "T", "C", "0/1"), (STAR39, "A", "C", "0/1"), (STAR2, "G", "A", "0/0")])
    assert {tuple(sorted((c.haplotype_a, c.haplotype_b))) for c in call.candidates} == {("*39", "*8")}


def test_a_letter_no_version_has_never_reads_as_the_usual_pair() -> None:
    call = answer([*NEARBY, (STAR8, "T", "G", "0/1"), (STAR39, "A", "C", "0/0"), (STAR2, "G", "A", "0/0")])
    assert call.status == "no_match" and call.phenotype is None and call.drug_rows == []
