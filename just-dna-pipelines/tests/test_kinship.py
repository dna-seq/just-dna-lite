"""Relatedness between two samples (`just_dna_pipelines.kinship`), on simulated families.

The truth is computed at test time by the simulation (`kinship_fixtures`): the pedigree it drew, and for two
children the share of the genome their crossovers left them in common. Every file is written as normalization
leaves one and read by the code a cohort's job runs.
"""

from __future__ import annotations

from itertools import combinations
from pathlib import Path
from typing import Optional

import numpy as np
import polars as pl
import pytest
from kinship_fixtures import (
    NO_HARD_REGIONS,
    Genome,
    Person,
    child,
    founder,
    make_genome,
    realised_sibling_kinship,
    write_sample,
)

from just_dna_pipelines import kinship
from just_dna_pipelines.annotation import restoration
from just_dna_pipelines.annotation.restoration import FILTERED_OUT_SITES_NAME, VCF_FACET_NAME, CallsetScope
from just_dna_pipelines.family import CLOSENESS, DIFFERENT_PERSON_MIN_IBS0, FamilyLabels
from just_dna_pipelines.kinship import (
    DUPLICATE_MIN,
    FIRST_DEGREE_MIN,
    IMPLAUSIBLE_KINSHIP,
    MIN_MEDIAN_DEPTH,
    MIN_SITES,
    PARENT_CHILD_MAX_IBS0,
    SECOND_DEGREE_MIN,
    THIRD_DEGREE_MIN,
    classify,
    cohort_kinship,
    pair_cache_path,
    pair_kinship,
    prepare_sample,
    stored_pair,
    with_labels,
    with_mask,
)

SEED = 20261224
SITES = 150_000
#: A simulated genome has tens of thousands of calls, not millions; the whole-genome gate's site floor is lowered
#: to its scale so the simulation's genomes read as whole genomes and its exomes (a tenth of them) do not.
SIMULATED_MIN_WGS_SITES = 30_000
# What the pedigree gives each pair of the family: (expected kinship, relation).
PEDIGREE = {
    ("father", "mother"): (0.0, "unrelated"),
    ("father", "kid1"): (0.25, "parent_child"),
    ("father", "kid2"): (0.25, "parent_child"),
    ("mother", "kid1"): (0.25, "parent_child"),
    ("mother", "kid2"): (0.25, "parent_child"),
    ("father", "stranger"): (0.0, "unrelated"),
    ("mother", "stranger"): (0.0, "unrelated"),
    ("stranger", "kid2"): (0.0, "unrelated"),
    ("stranger", "kid1"): (0.0, "unrelated"),
    ("kid1", "grandchild"): (0.25, "parent_child"),
    ("stranger", "grandchild"): (0.25, "parent_child"),
}


class Family:
    def __init__(self, root: Path) -> None:
        rng = np.random.default_rng(SEED)
        self.root = root
        self.genome: Genome = make_genome(rng, SITES)
        people: dict[str, Person] = {name: founder(rng, self.genome) for name in ("father", "mother", "stranger")}
        people["kid1"] = child(rng, self.genome, people["father"], people["mother"])
        people["kid2"] = child(rng, self.genome, people["father"], people["mother"])
        people["grandchild"] = child(rng, self.genome, people["kid1"], people["stranger"])
        self.people = people
        self.rng = rng
        for name, person in people.items():
            write_sample(root / "genomes" / name, self.genome, person)
        # The capture kit of the simulated exomes: 5 kb in every 50 kb.
        self.capture = ((self.genome.start.astype(np.int64) - 1) // 5_000) % 10 == 0

    def folder(self, name: str) -> Path:
        return self.root / "genomes" / name

    def write(self, folder: str, name: str, **how: object) -> Path:
        return write_sample(self.root / folder / name, self.genome, self.people[name], **how)

    def capture_bed(self) -> pl.DataFrame:
        """The kit's targets as `kinship.read_regions` gives them (0-based, half-open)."""
        return pl.DataFrame([
            {"chrom": str(c), "region_start": s, "region_end": s + 5_000}
            for c in range(1, 23) for s in range(0, 3_000_000, 50_000)
        ]).sort("chrom", "region_start")


@pytest.fixture(scope="module")
def family(tmp_path_factory: pytest.TempPathFactory) -> Family:
    return Family(tmp_path_factory.mktemp("family"))


@pytest.fixture(autouse=True)
def simulated_scale(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(restoration, "MIN_WGS_SITES", SIMULATED_MIN_WGS_SITES)


def estimate(a: Path, b: Path, **how: object) -> kinship.PairKinship:
    """The pair as an installation that has the hard-region mask reads it (the mask here holds no site)."""
    return pair_kinship(with_mask(prepare_sample(a, **how), NO_HARD_REGIONS),
                        with_mask(prepare_sample(b, **how), NO_HARD_REGIONS))


# --- the estimator against the pedigree ---------------------------------------------------------------------


def test_every_pair_of_the_family_gets_the_relation_the_pedigree_gives_it(family: Family) -> None:
    prepared = {name: prepare_sample(family.folder(name)) for name in family.people}
    assert {p.scope for p in prepared.values()} == {CallsetScope.WGS}
    drawn_pairs = {("kid1", "kid2"), ("father", "grandchild"), ("mother", "grandchild"), ("kid2", "grandchild")}
    assert set(PEDIGREE) | drawn_pairs == {tuple(pair) for pair in combinations(family.people, 2)}
    for (a, b), (expected, relation) in PEDIGREE.items():
        pair = pair_kinship(prepared[a], prepared[b])
        assert pair.status == "computed" and pair.relation == relation, (a, b, pair)
        assert pair.kinship == pytest.approx(expected, abs=0.02), (a, b, pair.kinship)
        assert pair.sites >= MIN_SITES and (pair.a, pair.b) == (a, b)
    # Parent and child are never homozygous for different alleles; unrelated people often are.
    assert pair_kinship(prepared["father"], prepared["kid1"]).opposite_homozygous == 0
    assert pair_kinship(prepared["father"], prepared["mother"]).ibs0 > 10 * PARENT_CHILD_MAX_IBS0


def test_full_siblings_come_out_as_siblings_with_the_kinship_their_crossovers_drew(family: Family) -> None:
    drawn = realised_sibling_kinship(family.people["kid1"], family.people["kid2"])
    assert 0.18 < drawn < 0.32                                      # a real draw, not the expectation typed in
    pair = estimate(family.folder("kid1"), family.folder("kid2"))
    assert pair.relation == "full_siblings" and pair.kinship == pytest.approx(drawn, abs=0.02)
    # They share nothing over about a quarter of the genome, where they are as often opposite as strangers are.
    strangers = estimate(family.folder("father"), family.folder("mother"))
    assert PARENT_CHILD_MAX_IBS0 < pair.ibs0 < strangers.ibs0 / 2


def test_second_degree_relatives_get_the_kinship_the_meioses_drew(family: Family) -> None:
    """A grandchild holds a quarter of each grandparent on average and some other share in fact: the truth is
    read off the crossovers, where the grandchild's paternal haplotype (from kid1) came from kid1's father's or
    mother's side, and for the uncle where kid1 and kid2 inherited that side alike."""
    people = family.people
    from_kid1 = people["grandchild"].origin[0]                      # which of kid1's two haplotypes, per site
    sites = np.arange(SITES)
    drawn = {
        "father": float((from_kid1 == 0).mean()) / 4,
        "mother": float((from_kid1 == 1).mean()) / 4,
        "kid2": float((people["kid1"].origin[from_kid1, sites] == people["kid2"].origin[from_kid1, sites]).mean()) / 4,
    }
    assert drawn["father"] + drawn["mother"] == pytest.approx(0.25)
    named = []
    for relative, truth in drawn.items():
        pair = estimate(family.folder(relative), family.folder("grandchild"))
        assert pair.kinship == pytest.approx(truth, abs=0.02), (relative, truth, pair.kinship)
        assert pair.relation in ("second_degree", "third_degree"), (relative, truth, pair)
        if SECOND_DEGREE_MIN + 0.02 < truth < FIRST_DEGREE_MIN - 0.02:      # well inside the band: no excuse
            assert pair.relation == "second_degree", (relative, truth, pair)
            named.append(relative)
    assert named, drawn                                              # at least one relative is asserted second degree


def test_one_person_written_twice_is_a_duplicate(family: Family) -> None:
    again = family.write("again", "kid1")
    pair = estimate(family.folder("kid1"), again)
    assert pair.relation == "duplicate_or_identical_twin" and pair.kinship == pytest.approx(0.5, abs=1e-9)
    assert pair.het_a == pair.het_b == pair.het_both and pair.opposite_homozygous == 0


def test_an_estimate_does_not_depend_on_which_sample_is_named_first(family: Family) -> None:
    ab = estimate(family.folder("father"), family.folder("kid2"))
    ba = estimate(family.folder("kid2"), family.folder("father"))
    assert (ab.kinship, ab.ibs0, ab.sites, ab.het_both) == (ba.kinship, ba.ibs0, ba.sites, ba.het_both)
    assert (ab.het_a, ab.het_b) == (ba.het_b, ba.het_a)


# --- what a missing position means ----------------------------------------------------------------------------


def test_files_that_state_every_site_give_the_relations_variant_only_files_give(family: Family) -> None:
    for name in family.people:
        family.write("all_sites", name, all_sites=True)
    stated = {name: prepare_sample(family.root / "all_sites" / name) for name in family.people}
    silent = {name: prepare_sample(family.folder(name)) for name in family.people}
    assert all(p.states_reference for p in stated.values()) and not any(p.states_reference for p in silent.values())
    for a, b in combinations(family.people, 2):
        from_variants = pair_kinship(silent[a], silent[b])
        from_all_sites = pair_kinship(stated[a], stated[b])
        mixed = pair_kinship(stated[a], silent[b])
        assert from_all_sites.relation == from_variants.relation == mixed.relation, (a, b)
        # The same sites carry the same genotypes either way, so the counts are the same counts.
        assert (from_all_sites.het_both, from_all_sites.opposite_homozygous, from_all_sites.het_a) == (
            from_variants.het_both, from_variants.opposite_homozygous, from_variants.het_a), (a, b)
        assert mixed.kinship == pytest.approx(from_variants.kinship, abs=1e-9), (a, b)


def test_a_file_that_states_its_reference_genotypes_is_silent_only_where_it_was_not_typed(family: Family) -> None:
    """An array types one site in three and writes every one of them, reference or not. Where it has no record
    it was not typed: a genome's variants there are no difference between the two people."""
    typed = np.arange(SITES) % 3 == 0
    for name in ("kid1", "father", "stranger"):
        family.write("arrays", name, all_sites=True, keep=typed)
    arrays = family.root / "arrays"
    assert prepare_sample(arrays / "kid1").states_reference
    for array_of, genome_of, relation, expected in (("kid1", "kid1", "duplicate_or_identical_twin", 0.5),
                                                    ("kid1", "father", "parent_child", 0.25),
                                                    ("father", "kid1", "parent_child", 0.25),
                                                    ("stranger", "father", "unrelated", 0.0)):
        pair = estimate(arrays / array_of, family.folder(genome_of))
        assert pair.relation == relation and pair.kinship == pytest.approx(expected, abs=0.03), (array_of, genome_of, pair)
        assert "states its reference genotypes" in pair.region
    assert estimate(arrays / "kid1", arrays / "father").relation == "parent_child"


def test_a_position_the_quality_filter_set_aside_is_never_read_as_the_reference(family: Family) -> None:
    """A child whose file lost one call in twelve to the filter: where the parent is homozygous alternate those
    positions would read as opposite homozygotes and the pair as siblings."""
    dropped = family.rng.random(SITES) < 1 / 12
    filtered = family.write("filtered", "kid1", filtered_out=dropped)
    lost = pl.read_parquet(filtered / FILTERED_OUT_SITES_NAME).height
    assert lost > 3_000
    pair = estimate(family.folder("father"), filtered)
    assert pair.relation == "parent_child" and pair.opposite_homozygous == 0
    assert pair.kinship == pytest.approx(0.25, abs=0.02)
    # The same file with no record of what was dropped is refused, not read with the gaps as reference.
    (filtered / FILTERED_OUT_SITES_NAME).unlink()
    refused = estimate(family.folder("father"), filtered)
    assert refused.status == "not_assessed" and "quality filter set aside" in refused.reason


def test_positions_inside_the_hard_region_mask_are_left_out_of_both_files(family: Family) -> None:
    """A caller that emits nothing in hard regions: one copy of a person lacks every site there. Read with the
    mask the two copies are one person; without it the missing sites count as differences."""
    hard = ((family.genome.start.astype(np.int64) - 1) // 20_000) % 5 == 0
    mask = pl.DataFrame([{"chrom": str(c), "region_start": s, "region_end": s + 20_000}
                         for c in range(1, 23) for s in range(0, 3_000_000, 100_000)]).sort("chrom", "region_start")
    gappy = family.write("gappy", "kid2", keep=~hard)
    whole, holed = prepare_sample(family.folder("kid2")), prepare_sample(gappy)
    unmasked = pair_kinship(whole, holed)
    masked = pair_kinship(with_mask(whole, mask), with_mask(holed, mask))
    assert masked.relation == "duplicate_or_identical_twin" and masked.kinship == pytest.approx(0.5, abs=1e-9)
    assert unmasked.kinship < masked.kinship - 0.1
    assert masked.sites < unmasked.sites and "outside hard-to-read regions" in masked.region
    assert any("mask was not available" in n for n in unmasked.notes)


# --- exomes ---------------------------------------------------------------------------------------------------


def test_an_exome_beside_a_genome_of_the_same_person_is_that_person(family: Family) -> None:
    exome = family.write("exomes", "kid1", keep=family.capture)
    prepared = prepare_sample(exome)
    assert prepared.scope == CallsetScope.TARGETED and len(prepared.keys) < SITES / 5
    pair = pair_kinship(prepared, prepare_sample(family.folder("kid1")))
    assert pair.relation == "duplicate_or_identical_twin" and pair.kinship == pytest.approx(0.5, abs=1e-9)
    # Read from the exome's side alone, and the result says so.
    assert "differs from the reference at" in pair.region and any("equally heterozygous" in n for n in pair.notes)
    assert pair.sites == int((prepared.dosage > 0).sum())


@pytest.mark.parametrize(("exome_of", "genome_of", "relation", "expected"), [
    ("kid1", "father", "parent_child", 0.25),
    ("father", "kid2", "parent_child", 0.25),
    ("father", "mother", "unrelated", 0.0),
    ("stranger", "kid2", "unrelated", 0.0),
])
def test_an_exome_beside_another_persons_genome_gets_their_relation(family: Family, exome_of: str, genome_of: str,
                                                                    relation: str, expected: float) -> None:
    """The genome's variants outside the exome's targets must not be read as differences: nearly all of them
    are, and counted they make any two people look less related than strangers."""
    exome = family.write("exomes", exome_of, keep=family.capture)
    pair = estimate(exome, family.folder(genome_of))
    assert pair.relation == relation and pair.kinship == pytest.approx(expected, abs=0.05), pair
    swapped = estimate(family.folder(genome_of), exome)
    assert (swapped.relation, swapped.kinship) == (pair.relation, pair.kinship)


def test_two_exomes_of_one_kit_and_an_exome_with_its_regions_given(family: Family) -> None:
    for name in ("father", "kid1", "mother"):
        family.write("exomes", name, keep=family.capture)
    exomes = family.root / "exomes"
    child_parent = estimate(exomes / "father", exomes / "kid1")
    assert child_parent.relation == "parent_child" and child_parent.kinship == pytest.approx(0.25, abs=0.04)
    assert any("as if they reached the same positions" in n for n in child_parent.notes)
    assert estimate(exomes / "father", exomes / "mother").relation == "unrelated"
    # With the kit's regions an exome and a genome are read from both sides, on the targets alone.
    regions = family.capture_bed()
    with_regions = estimate(exomes / "kid1", family.folder("mother"), regions=regions)
    assert with_regions.relation == "parent_child" and with_regions.region == "the regions given for the capture kit"
    assert with_regions.kinship == pytest.approx(0.25, abs=0.04) and not with_regions.notes
    in_targets = int(family.capture.sum())
    assert with_regions.sites < in_targets


def test_two_different_variants_at_one_position_are_not_counted_as_one(family: Family) -> None:
    """At a third of the sites the mother's file carries another alternate allele than the father's (G>A against
    G>T). Where both vary there the two share no variant, and the position is left out, never counted as both
    heterozygous."""
    genome = family.genome
    bases = np.array(["A", "C", "G", "T"])
    third_base = np.array([next(b for b in bases if b not in (r, a)) for r, a in zip(genome.ref, genome.alt)])
    other = family.rng.random(SITES) < 1 / 3
    another = Genome(chrom=genome.chrom, start=genome.start, ref=genome.ref,
                     alt=np.where(other, third_base, genome.alt), frequency=genome.frequency)
    folder = write_sample(family.root / "another_allele" / "mother", another, family.people["mother"])
    father, mother = family.people["father"].dosage, family.people["mother"].dosage
    clash = other & (father > 0) & (mother > 0)
    assert clash.sum() > 3_000
    pair = estimate(family.folder("father"), folder)
    assert pair.het_both == int(((father == 1) & (mother == 1) & ~clash).sum())
    assert pair.sites == int((((father > 0) | (mother > 0)) & ~clash).sum())
    assert pair.relation == "unrelated"


# --- files that can only understate relatedness ---------------------------------------------------------------


def _missing_hets(family: Family, name: str, share: float) -> np.ndarray:
    """Which of a person's sites a shallow caller kept: every one but ``share`` of the heterozygous ones."""
    lost = (family.people[name].dosage == 1) & (family.rng.random(SITES) < share)
    return ~lost


@pytest.mark.parametrize("depth", [int(MIN_MEDIAN_DEPTH) - 7, None])
@pytest.mark.parametrize("share", [0.1, 0.2, 0.3])
def test_a_shallow_file_never_makes_relatives_unrelated(family: Family, share: float, depth: Optional[int]) -> None:
    """The review: a child whose caller missed 10 % of its heterozygous sites read "full siblings" with its
    father, 20 % "second degree", 30 % "unrelated", each as a computed answer. The file states its depth, and a
    file that shallow gives a relation only where the estimate is still first degree, and never siblings. A
    file that states no depth at all (the review's own simulation) is doubted the same way."""
    said = "typical depth of 8" if depth else "states no read depth"
    shallow = family.write(f"shallow{share}_{depth}", "kid1", keep=_missing_hets(family, "kid1", share), depth=depth)
    pair = estimate(family.folder("father"), shallow)
    clean = estimate(family.folder("father"), family.folder("kid1"))
    assert pair.status == "not_assessed" or pair.kinship < clean.kinship          # the loss does pull it down
    if pair.status == "computed":
        assert pair.relation in ("parent_child", "first_degree") and pair.lower_bound, pair
        assert any(said in n for n in pair.notes)
        labelled = with_labels([pair], ["f/dad", "f/kid"], {"f/kid": FamilyLabels(father="f/dad")})[0]
        assert labelled.agreement == "agrees"
    else:
        assert pair.relation is None and pair.kinship is None
        assert said in pair.reason and "says nothing about these two" in pair.reason
    if share == 0.3:
        assert pair.status == "not_assessed"            # where the review read "unrelated"
        # The same person against that file read "full siblings": it is at least first degree, undecided.
        same = estimate(family.folder("kid1"), shallow)
        assert same.status == "computed" and same.lower_bound
        assert same.relation in ("first_degree", "parent_child", "duplicate_or_identical_twin"), same


@pytest.mark.parametrize("share", [0.1, 0.2, 0.3])
def test_a_child_whose_file_lost_calls_at_a_good_stated_depth_never_disagrees_with_its_label(family: Family,
                                                                                            share: float) -> None:
    """Nothing in such a file says it is damaged: the reading is clean, and it is full siblings, second or third
    degree. Under a parent-and-child label that is not a disagreement; a stranger's file under the label is."""
    labels = {"f/kid": FamilyLabels(father="f/dad")}
    thinned = family.write(f"thinned{share}", "kid1", keep=_missing_hets(family, "kid1", share))
    pair = estimate(family.folder("father"), thinned)
    assert pair.status == "computed" and not pair.lower_bound and pair.relation != "parent_child", pair
    labelled = with_labels([pair], ["f/dad", "f/kid"], labels)[0]
    assert labelled.agreement == "not_assessed" and "does not contradict the label" in labelled.agreement_words
    stranger = estimate(family.folder("father"), family.folder("stranger"))
    swapped = with_labels([stranger], ["f/dad", "f/kid"], labels)[0]
    assert swapped.agreement == "disagrees" and swapped.agreement_words == "labelled parent and child, DNA says unrelated"
    # The cut stands between the two: the damaged true pair far under it, the stranger over it.
    assert pair.ibs0 < DIFFERENT_PERSON_MIN_IBS0 < stranger.ibs0, (pair.ibs0, stranger.ibs0)


def test_files_that_do_not_describe_the_same_positions_are_not_called_unrelated(family: Family) -> None:
    """The review: two files on shifted coordinates gave kinship -0.99, named "unrelated"."""
    genome = family.genome
    shifted = Genome(chrom=genome.chrom, start=genome.start + 7, ref=genome.ref, alt=genome.alt,
                     frequency=genome.frequency)
    other_build = write_sample(family.root / "shifted" / "kid1", shifted, family.people["kid1"])
    for beside in ("kid1", "father", "stranger"):
        pair = estimate(family.folder(beside), other_build)
        assert pair.status == "not_assessed" and pair.relation is None, pair
        assert "do not describe the same positions" in pair.reason and "same reference build" in pair.reason
    # Strangers of one build are far above the floor, and are unrelated.
    strangers = estimate(family.folder("father"), family.folder("stranger"))
    assert strangers.relation == "unrelated" and strangers.kinship > IMPLAUSIBLE_KINSHIP + 0.3


def test_two_files_that_name_no_build_are_not_compared(family: Family) -> None:
    """The review: `None == None` passed the build check."""
    a = family.write("unnamed", "father", build=None)
    b = family.write("unnamed", "kid1", build=None)
    pair = estimate(a, b)
    assert pair.status == "not_assessed" and "which reference" in pair.reason
    assert "which reference" in estimate(family.folder("father"), b).reason


def test_two_exomes_of_different_kits_never_contradict_a_label_by_reading_low(family: Family) -> None:
    """The review: a true parent and child on two kits sharing three quarters of their targets read unrelated,
    and the labels then "disagreed". The app does not know a kit, so such a pair is a lower bound."""
    start = family.genome.start.astype(np.int64) - 1
    in_bin = (start // 5_000) % 10
    quarter = (start // 50_000) % 4
    kit_a = in_bin == 0
    kit_b = ((in_bin == 0) & (quarter != 0)) | ((in_bin == 1) & (quarter == 0))       # three quarters shared
    assert (kit_a & kit_b).sum() / kit_a.sum() == pytest.approx(0.75, abs=0.03)
    father = family.write("kit_a", "father", keep=kit_a)
    kid = family.write("kit_b", "kid1", keep=kit_b)
    pair = estimate(father, kid)
    assert pair.lower_bound and any("as if they reached the same positions" in n for n in pair.notes)
    assert pair.status == "computed" and CLOSENESS[pair.relation] < CLOSENESS["parent_child"], pair   # it does read low
    labelled = with_labels([pair], ["f/dad", "f/kid"], {"f/kid": FamilyLabels(father="f/dad")})[0]
    assert labelled.expected_relation == "parent_child" and labelled.agreement == "not_assessed"
    assert "does not contradict the label" in labelled.agreement_words and labelled.lower_bound
    # The other way stays a finding: labelled unrelated, and even such a reading says parent and child.
    same_kit = estimate(father, family.write("kit_a", "kid1", keep=kit_a))
    assert same_kit.relation == "parent_child"
    as_couple = {"f/x": FamilyLabels(father="f/dad", mother="f/kid")}
    assert with_labels([same_kit], ["f/dad", "f/kid"], as_couple)[0].agreement == "disagrees"


@pytest.mark.parametrize("how", ["no_mask", "lifted", "no_depth"])
def test_siblings_are_named_only_on_a_clean_reading(family: Family, how: str) -> None:
    """The review: a child by one caller beside a parent by another, read without the mask, crossed the cut in
    three of six real pairs and read "full siblings"; so did a lifted parent missing 3 % of its rows. Whatever
    raises the opposite share, the two are then first degree, not told apart; a low share is still parent and
    child."""
    kid1, kid2, father = family.folder("kid1"), family.folder("kid2"), family.folder("father")
    assert estimate(kid1, kid2).relation == "full_siblings" and not estimate(kid1, kid2).lower_bound
    if how == "no_mask":
        siblings = pair_kinship(prepare_sample(kid1), prepare_sample(kid2))
        parent = pair_kinship(prepare_sample(father), prepare_sample(kid2))
    else:
        other = (family.write("lifted", "kid2", lifted_from="GRCh37") if how == "lifted"
                 else family.write("no_depth", "kid2", depth=None))
        siblings, parent = estimate(kid1, other), estimate(father, other)
    assert siblings.relation == "first_degree" and siblings.lower_bound and siblings.notes
    assert siblings.relation_words == "parent and child, or full siblings"
    assert parent.relation == "parent_child" and parent.lower_bound
    # A lifted parent missing 3 % of its rows: its child is not "full siblings" with it.
    if how == "lifted":
        holed = family.write("lifted_holed", "father", lifted_from="GRCh37", keep=family.rng.random(SITES) > 0.03)
        assert estimate(holed, kid1).relation in ("parent_child", "first_degree")


def test_a_genotyping_chip_is_read_where_it_tested_and_its_pairs_are_a_lower_bound(family: Family) -> None:
    """A chip export as normalization leaves one: a row per tested position, reference genotypes among them, no
    depth, lifted from GRCh37, marked a chip. It is read only where it has a row (a third of the sites here),
    names the close relations, and never contradicts a label by reading low."""
    typed = np.arange(SITES) % 3 == 0
    how = {"all_sites": True, "keep": typed, "depth": None, "lifted_from": "GRCh37", "input_kind": "chip"}
    chips = {name: family.write("chips", name, **how) for name in ("kid1", "father", "stranger")}
    prepared = prepare_sample(chips["kid1"])
    assert prepared.chip and prepared.states_reference and not prepared.doubts and prepared.median_depth is None
    for beside, relation, expected in ((family.folder("kid1"), "duplicate_or_identical_twin", 0.5),
                                       (family.folder("father"), "parent_child", 0.25),
                                       (chips["father"], "parent_child", 0.25),
                                       (chips["stranger"], "unrelated", 0.0)):
        pair = estimate(chips["kid1"], beside)
        assert pair.status == "computed" and pair.relation == relation, pair
        assert pair.kinship == pytest.approx(expected, abs=0.03) and pair.lower_bound
        assert any("genotyping-chip export" in n for n in pair.notes)
        assert not any("lift could not carry" in n for n in pair.notes)       # nothing is assumed where a row is lost
        assert "states its reference genotypes" in pair.region
    # Every pair was read at the chip's positions alone: fewer sites than two genomes give.
    assert estimate(chips["kid1"], family.folder("father")).sites < estimate(
        family.folder("kid1"), family.folder("father")).sites / 2
    labels = {"f/kid": FamilyLabels(father="f/dad")}
    wrong = with_labels([estimate(chips["father"], chips["stranger"])], ["f/dad", "f/kid"], labels)[0]
    assert wrong.estimated_relation == "unrelated" and wrong.agreement == "not_assessed"
    siblings = estimate(chips["kid1"], family.write("chips", "kid2", **how))
    assert siblings.relation == "first_degree"                    # a lower bound never names siblings


# --- what cannot be assessed ----------------------------------------------------------------------------------


def test_too_few_sites_is_not_assessed_and_says_how_many(family: Family) -> None:
    few = np.zeros(SITES, dtype=bool)
    few[:3_000] = True
    a, b = family.write("few", "father", keep=few), family.write("few", "kid1", keep=few)
    pair = estimate(a, b)
    assert pair.status == "not_assessed" and pair.kinship is None and pair.relation is None
    assert f"at least {MIN_SITES:,} are needed" in pair.reason
    read = int(pair.reason.split()[1].replace(",", ""))
    assert 0 < read < MIN_SITES
    # The same two files pass a floor set under what they hold: the reason was the count.
    assert pair_kinship(prepare_sample(a), prepare_sample(b), min_sites=read).status == "computed"


def test_samples_that_cannot_be_matched_say_why(family: Family, tmp_path: Path) -> None:
    father = family.folder("father")
    older = family.write("b37", "kid1", build="GRCh37")
    assert "different references" in estimate(father, older).reason
    no_record = family.write("no_record", "kid1", facet=False)
    assert "which reference" in estimate(father, no_record).reason
    assert not (no_record / VCF_FACET_NAME).exists()
    dog = pair_kinship(prepare_sample(father), prepare_sample(family.folder("kid1"), species="Canis lupus familiaris"))
    assert dog.status == "not_assessed" and "22 human autosomes" in dog.reason
    missing = estimate(father, tmp_path / "nobody")
    assert missing.status == "not_assessed" and "has not been read yet" in missing.reason
    # Stated as human, or not stated, the same pair is read.
    assert pair_kinship(prepare_sample(father, species="Homo sapiens"),
                        prepare_sample(family.folder("kid1"))).relation == "parent_child"


@pytest.mark.parametrize(("coefficient", "ibs0", "relation"), [
    (0.5, 0.0, "duplicate_or_identical_twin"),
    (DUPLICATE_MIN + 0.001, 0.0, "duplicate_or_identical_twin"),
    (DUPLICATE_MIN, 0.0, "parent_child"),
    (0.25, PARENT_CHILD_MAX_IBS0 / 2, "parent_child"),
    (0.25, PARENT_CHILD_MAX_IBS0, "full_siblings"),
    (FIRST_DEGREE_MIN, 0.0, "second_degree"),
    (0.125, 0.03, "second_degree"),
    (SECOND_DEGREE_MIN, 0.05, "third_degree"),
    (0.0625, 0.05, "third_degree"),
    (THIRD_DEGREE_MIN, 0.08, "unrelated"),
    (0.0, 0.08, "unrelated"),
    (-0.2, 0.2, "unrelated"),
])
def test_kings_bounds_name_the_relation(coefficient: float, ibs0: float, relation: str) -> None:
    assert classify(coefficient, ibs0) == relation
    # A reading that can only understate relatedness changes one answer: siblings are no longer told apart.
    assert classify(coefficient, ibs0, clean=False) == ("first_degree" if relation == "full_siblings" else relation)


# --- the cache ------------------------------------------------------------------------------------------------


def test_a_pair_is_stored_beside_the_samples_and_read_back_until_a_file_changes(
        family: Family, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("father", "kid1", "stranger"):
        family.write("cached", name)
    dirs = [family.root / "cached" / name for name in ("father", "kid1", "stranger")]
    assert all(stored_pair(a, b).status == "not_computed" for a, b in combinations(dirs, 2))
    first = cohort_kinship(dirs, names=["Dad", "Kid", "Other"], mask=NO_HARD_REGIONS)
    assert [(p.a, p.b, p.relation) for p in first] == [
        ("Dad", "Kid", "parent_child"), ("Dad", "Other", "unrelated"), ("Kid", "Other", "unrelated")]
    assert all(pair_cache_path(a, b).is_file() for a, b in combinations(dirs, 2))

    def unread(*args: object, **kwargs: object) -> None:
        raise AssertionError("a stored pair was computed again")

    monkeypatch.setattr(kinship, "prepare_sample", unread)
    again = cohort_kinship(dirs, names=["Dad", "Kid", "Other"])
    assert [p.model_dump(exclude={"seconds"}) for p in again] == [p.model_dump(exclude={"seconds"}) for p in first]
    # Read the other way round, the pair is the same pair with its two people swapped.
    back = stored_pair(dirs[1], dirs[0], "Kid", "Dad")
    assert (back.a, back.b, back.kinship, back.het_a, back.het_b) == (
        "Kid", "Dad", first[0].kinship, first[0].het_b, first[0].het_a)
    monkeypatch.undo()
    monkeypatch.setattr(restoration, "MIN_WGS_SITES", SIMULATED_MIN_WGS_SITES)

    # Another person's file under the child's name: the stored pair no longer describes it.
    write_sample(dirs[1], family.genome, family.people["stranger"], filtered_out=family.rng.random(SITES) < 0.01)
    assert stored_pair(dirs[0], dirs[1]).status == "not_computed"
    assert stored_pair(dirs[0], dirs[2]).status == "computed"
    after = cohort_kinship(dirs, mask=NO_HARD_REGIONS)
    assert [p.relation for p in after] == ["unrelated", "unrelated", "duplicate_or_identical_twin"]


def test_a_run_with_capture_regions_neither_reads_nor_writes_the_cache(family: Family) -> None:
    for name in ("father", "kid2"):
        family.write("regional", name)
    dirs = [family.root / "regional" / name for name in ("father", "kid2")]
    in_regions = cohort_kinship(dirs, regions=family.capture_bed(), mask=NO_HARD_REGIONS)[0]
    assert in_regions.status == "computed" and not pair_cache_path(*dirs).exists()
    whole = cohort_kinship(dirs, mask=NO_HARD_REGIONS)[0]
    assert whole.sites > 5 * in_regions.sites and pair_cache_path(*dirs).is_file()


def test_what_is_stored_carries_no_names_and_reads_under_the_names_of_whoever_asks(family: Family) -> None:
    """The review: the stored region and notes kept the first caller's names."""
    exome = family.write("named", "kid1", keep=family.capture)
    genome = family.write("named", "father")
    first = cohort_kinship([exome, genome], names=["Zebedee", "Ysolde"], mask=NO_HARD_REGIONS)[0]
    assert "Zebedee" in first.region and any("Zebedee" in n and "Ysolde" in n for n in first.notes)
    text = pair_cache_path(exome, genome).read_text(encoding="utf-8")
    assert "Zebedee" not in text and "Ysolde" not in text
    again = cohort_kinship([genome, exome], names=["Parent", "Child"], mask=NO_HARD_REGIONS)[0]
    assert (again.a, again.b, again.kinship) == ("Parent", "Child", first.kinship)
    assert again.region == first.region.replace("Zebedee", "Child")
    assert again.notes == [n.replace("Zebedee", "Child").replace("Ysolde", "Parent") for n in first.notes]
    assert (again.het_a, again.het_b) == (first.het_b, first.het_a)


@pytest.mark.parametrize("damage", ["cut_short", "empty", "older_shape", "not_an_object"])
def test_a_stored_pair_that_cannot_be_read_is_a_pair_not_computed(family: Family, damage: str) -> None:
    """The review: a truncated or old-shaped file raised, which failed a report and was a 500 on the route."""
    dirs = [family.write(f"damaged_{damage}", name) for name in ("father", "kid1")]
    assert cohort_kinship(dirs, mask=NO_HARD_REGIONS)[0].status == "computed"
    path = pair_cache_path(*dirs)
    whole = path.read_text(encoding="utf-8")
    key = whole[whole.index('"key"'):whole.index('"pair"')]
    path.write_text({"cut_short": whole[:len(whole) // 2], "empty": "", "not_an_object": "[1, 2]",
                     "older_shape": "{" + key + '"pair": {"a": "x", "b": "y", "status": "computed", "sites": "many"}}'
                     }[damage], encoding="utf-8")
    assert stored_pair(*dirs).status == "not_computed"
    assert cohort_kinship(dirs, mask=NO_HARD_REGIONS)[0].relation == "parent_child"      # and it is computed again
    assert stored_pair(*dirs).status == "computed"


# --- beside the family labels ---------------------------------------------------------------------------------


def test_a_file_under_the_wrong_name_is_reported_as_a_disagreement(family: Family) -> None:
    """The trio is labelled by its links. Then the stranger's file is put under the child's name: the labels
    still say parent and child, the DNA no longer does."""
    ids = ["fam/father", "fam/mother", "fam/kid1"]
    labels = {
        "fam/father": FamilyLabels(family_id="F1", family_role="father"),
        "fam/mother": FamilyLabels(family_id="F1", family_role="mother"),
        "fam/kid1": FamilyLabels(family_id="F1", family_role="child", father="fam/father", mother="fam/mother"),
    }
    true_dirs = [family.folder(n) for n in ("father", "mother", "kid1")]
    honest = with_labels(cohort_kinship(true_dirs, names=["Dad", "Mum", "Kid"], mask=NO_HARD_REGIONS), ids, labels)
    assert [(p.a, p.b, p.expected_relation, p.estimated_relation, p.agreement) for p in honest] == [
        ("Dad", "Mum", "unrelated", "unrelated", "agrees"),
        ("Dad", "Kid", "parent_child", "parent_child", "agrees"),
        ("Mum", "Kid", "parent_child", "parent_child", "agrees"),
    ]
    assert [p.expected_from for p in honest] == ["pedigree_links", "pedigree_links", "pedigree_links"]

    swapped_dirs = [family.folder(n) for n in ("father", "mother", "stranger")]
    swapped = with_labels(cohort_kinship(swapped_dirs, names=["Dad", "Mum", "Kid"], mask=NO_HARD_REGIONS), ids, labels)
    assert [p.agreement for p in swapped] == ["agrees", "disagrees", "disagrees"]
    assert swapped[1].agreement_words == "labelled parent and child, DNA says unrelated"
    assert swapped[1].estimated_relation == "unrelated" and swapped[1].kinship == pytest.approx(0.0, abs=0.02)


def test_a_pair_without_labels_or_without_an_estimate_is_not_called_a_disagreement(family: Family,
                                                                                  tmp_path: Path) -> None:
    dirs = [family.folder("father"), family.folder("kid1"), tmp_path / "not_prepared"]
    ids = ["fam/father", "fam/kid1", "fam/late"]
    pairs = cohort_kinship(dirs, mask=NO_HARD_REGIONS)
    unlabelled = with_labels(pairs, ids, {})
    assert [p.agreement for p in unlabelled] == ["no_label", "no_label", "no_label"]
    assert all(p.expected_relation is None and p.agreement_words == "" for p in unlabelled)
    labels = {"fam/kid1": FamilyLabels(father="fam/father"), "fam/late": FamilyLabels(father="fam/father")}
    labelled = with_labels(pairs, ids, labels)
    assert [(p.status, p.expected_relation, p.agreement) for p in labelled] == [
        ("computed", "parent_child", "agrees"),
        ("not_assessed", "parent_child", "not_assessed"),
        ("not_assessed", None, "no_label"),
    ]
