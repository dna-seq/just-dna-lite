"""The ancient mixture (`ancestry.ancient`, `ancestry.ancient_panel`) and the hard-region rule both mixtures share.

Every truth is the simulation's own parameter or is counted in the test from what the test wrote; seeds are
fixed. Nothing reads the real panel, the AADR or the real hard-region mask.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import numpy as np
import polars as pl
import pytest

from just_dna_pipelines.ancestry import ancient, ancient_panel, artefacts, compute, mixture, models, results
from just_dna_pipelines.ancestry.compute import run_models
from just_dna_pipelines.ancestry.models import Artefact
from just_dna_pipelines.annotation import restoration
from just_dna_pipelines.sample_ancestry import NORMALIZED_PARQUET_NAME

#: Alleles counted per source and site, as thin as real ancient sources are (the thinnest rests on about 30).
ALLELES = {"whg": 60, "farmer": 150, "steppe": 30}
SOURCES = tuple(ALLELES)
STEPPE = SOURCES.index("steppe")
N_SITES = 24_000
CHROMS = [str(c) for c in range(1, 9)]
SPACING = 3_000


def balding_nichols(rng: np.random.Generator, parent: np.ndarray, fst: float, columns: int) -> np.ndarray:
    return rng.beta(parent[:, None] * (1 - fst) / fst, (1 - parent[:, None]) * (1 - fst) / fst, size=(len(parent), columns))


class World:
    """Three source populations drifted apart from one ancestor, a fourth far from all of them, and a panel
    of counts drawn from the three with the sources' few alleles."""

    def __init__(self, seed: int) -> None:
        self.rng = np.random.default_rng(seed)
        ancestor = self.rng.uniform(0.1, 0.9, N_SITES)
        self.truth = np.clip(balding_nichols(self.rng, ancestor, 0.08, len(SOURCES)), 0.01, 0.99)
        self.distant = np.clip(balding_nichols(self.rng, ancestor, 0.30, 1)[:, 0], 0.01, 0.99)
        self.n = np.tile(np.array(list(ALLELES.values()), dtype=np.float64), (N_SITES, 1))
        self.x = self.rng.binomial(self.n.astype(np.int64), self.truth).astype(np.float64)
        self.chrom = np.repeat(CHROMS, N_SITES // len(CHROMS))
        self.pos = np.tile(np.arange(1, N_SITES // len(CHROMS) + 1) * SPACING, len(CHROMS)).astype(np.int64)

    def sites(self) -> pl.DataFrame:
        return pl.DataFrame({"chrom": self.chrom, "pos": self.pos, "ref": ["A"] * N_SITES, "alt": ["C"] * N_SITES})

    def panel(self) -> ancient.Panel:
        return ancient.Panel(self.sites(), self.x, self.n, SOURCES)

    def person(self, q: list[float]) -> np.ndarray:
        """Alternate copies of a person each of whose alleles comes from source k with probability q[k]."""
        return mixture.simulate_copies(self.truth, np.array(q), self.rng)

    def write_panel(self, path: Path) -> Path:
        table = self.sites().with_columns(pl.col("pos").cast(pl.UInt32))
        for i, source in enumerate(SOURCES):
            table = table.with_columns(pl.Series(f"x_{source}", self.x[:, i].astype(np.uint16)),
                                       pl.Series(f"n_{source}", self.n[:, i].astype(np.uint16)))
        return ancient_panel.write_panel(table, path)


@pytest.fixture(scope="module")
def world() -> World:
    return World(seed=11)


def likelihood_shares(panel: ancient.Panel, copies: np.ndarray) -> np.ndarray:
    """The gnomAD mixture's estimator on the same counts, which takes the frequencies as exact (one prior
    allele keeps them off 0 and 1)."""
    prior = np.clip(panel.frequencies.mean(axis=1, keepdims=True), 0.02, 0.98)
    return mixture.fit_admixture(copies.astype(np.float64), (panel.x + prior) / (panel.n + 1)).q


# --- the estimator -----------------------------------------------------------------------------


def test_subtracting_the_sources_sampling_noise_recovers_a_mixture_the_likelihood_misses(world: World) -> None:
    """The prototype's main finding. With sources of 60, 150 and 30 alleles a site, the likelihood that takes
    their frequencies as exact gives the thinnest source too little; the corrected least squares does not."""
    truth = np.array([0.15, 0.45, 0.40])
    panel = world.panel()
    blocks = ancient.genome_blocks(panel.sites)
    corrected, plain, likelihood = [], [], []
    for _ in range(6):
        copies = world.person(truth.tolist())
        corrected.append(ancient.moment_fit(copies, panel.frequencies, panel.noise, blocks).q)
        plain.append(ancient.moment_fit(copies, panel.frequencies, panel.noise, blocks, subtract_noise=False).q)
        likelihood.append(likelihood_shares(panel, copies))
    bias = np.mean(corrected, axis=0) - truth
    assert np.abs(bias).max() < 0.015, bias
    assert np.abs(np.array(corrected) - truth).max() < 0.05
    for biased in (np.mean(likelihood, axis=0) - truth, np.mean(plain, axis=0) - truth):
        assert biased[STEPPE] < -0.04, biased  # the thinnest source loses
        assert abs(biased[STEPPE]) > 3 * np.abs(bias).max()


def test_a_person_of_one_source_who_is_held_out_of_its_counts_comes_back_as_that_source() -> None:
    """Fifteen diploid people make the thinnest source (30 alleles). Each in turn is taken out of the counts
    and fitted: near 1 with the noise subtracted, well short of it for the likelihood."""
    rng = np.random.default_rng(5)
    base = World(seed=5)
    members = rng.binomial(2, base.truth[:, [STEPPE]], size=(N_SITES, ALLELES["steppe"] // 2))
    own_corrected, own_likelihood = [], []
    for held in range(4):
        x, n = base.x.copy(), base.n.copy()
        rest = np.delete(members, held, axis=1)
        x[:, STEPPE], n[:, STEPPE] = rest.sum(axis=1), 2 * rest.shape[1]
        panel = ancient.Panel(base.sites(), x, n, SOURCES)
        fit, _ = ancient.fit_copies(panel, members[:, held])
        own_corrected.append(fit.q[STEPPE])
        own_likelihood.append(likelihood_shares(panel, members[:, held])[STEPPE])
    assert min(own_corrected) > 0.95, own_corrected
    assert max(own_likelihood) < 0.90, own_likelihood


def test_the_solver_finds_the_corner_and_the_inside_of_the_simplex() -> None:
    a = np.diag([1.0, 2.0, 3.0])
    inside = np.array([0.2, 0.3, 0.5])
    assert ancient.solve_on_simplex(a, a @ inside) == pytest.approx(inside)  # the minimum of (q - t)'A(q - t)
    corner = ancient.solve_on_simplex(a, a @ np.array([1.4, -0.2, -0.2]))
    assert corner == pytest.approx([1.0, 0.0, 0.0]) and corner.min() >= 0.0


def test_the_verdict_is_outside_beyond_the_limit_and_edge_when_a_source_is_at_zero() -> None:
    limit = ancient.DISTANCE_LIMIT
    assert ancient.fit_verdict(limit + 0.001, 0.3) == "outside"
    assert ancient.fit_verdict(limit + 0.001, 0.0) == "outside"  # far from the model whatever the shares
    assert ancient.fit_verdict(limit, 0.3) == "inside"
    assert ancient.fit_verdict(0.0, ancient.EDGE_SHARE - 0.001) == "edge"
    assert ancient.fit_verdict(0.0, ancient.EDGE_SHARE) == "inside"


def test_a_mixture_is_inside_a_distant_person_outside_and_a_person_missing_a_source_at_the_edge(world: World) -> None:
    panel = world.panel()
    mixed, verdict = ancient.fit_copies(panel, world.person([0.2, 0.4, 0.4]), bootstrap=100)
    assert verdict == "inside" and abs(mixed.distance) < ancient.DISTANCE_LIMIT / 2
    assert np.all(mixed.low <= mixed.q) and np.all(mixed.q <= mixed.high) and np.all(mixed.high - mixed.low < 0.15)

    stranger = world.rng.binomial(2, world.distant)  # of a fourth population, far from all three
    far, verdict = ancient.fit_copies(panel, stranger, bootstrap=100)
    assert verdict == "outside" and far.distance > 2 * ancient.DISTANCE_LIMIT

    two_way, verdict = ancient.fit_copies(panel, world.person([0.0, 0.6, 0.4]), bootstrap=100)
    assert verdict == "edge" and two_way.low[0] < ancient.EDGE_SHARE
    assert two_way.q[1:] == pytest.approx([0.6, 0.4], abs=0.05)


def test_sites_without_a_genotype_leave_the_fit(world: World) -> None:
    panel = world.panel()
    copies = world.person([0.2, 0.4, 0.4])
    unread = world.rng.random(N_SITES) < 0.3
    whole, _ = ancient.fit_copies(panel, copies)
    part, _ = ancient.fit_copies(panel, np.where(unread, -1, copies))
    assert part.sites == int((~unread).sum()) and whole.sites == N_SITES
    assert part.q == pytest.approx(whole.q, abs=0.04)
    # Read as reference instead, the unread sites pull the genome away from every mixture of the sources.
    wrong, verdict = ancient.fit_copies(panel, np.where(unread, 0, copies))
    assert wrong.distance > whole.distance + 0.05 and verdict == "outside"


def test_a_strand_ambiguous_site_is_never_used(world: World) -> None:
    table = world.panel().frame().head(6).with_columns(
        ref=pl.Series(["A", "A", "C", "G", "T", "A"]), alt=pl.Series(["C", "T", "G", "T", "A", "AC"]))
    kept = ancient.panel_from_frame(table, SOURCES)
    assert kept.sites.select("ref", "alt").rows() == [("A", "C"), ("G", "T")]  # A/T, C/G, T/A and the indel are gone


# --- building the panel from a Poseidon package ------------------------------------------------

BED_CODE = {2: 0b00, -1: 0b01, 1: 0b10, 0: 0b11}  # copies of the .bim's first allele -> the .bed's two bits
OTHER_TRANSVERSION = {"A": "C", "C": "A", "G": "T", "T": "G"}
LIFT_SHIFT = 100  # the test chain moves chromosome 1 by this much and leaves chromosome 2 where it is


class Package:
    """A small Poseidon package, a chain and a GRCh38 FASTA, with the alternate copies each person carries."""

    def __init__(self, root: Path, seed: int = 3, markers_per_chrom: int = 120) -> None:
        rng = np.random.default_rng(seed)
        length = 40_000
        sequences = {c: rng.choice(list("ACGT"), size=length + LIFT_SHIFT) for c in ("1", "2")}
        rows: list[dict] = []
        for chrom, shift in (("1", LIFT_SHIFT), ("2", 0)):
            for pos37 in range(300, 300 + 300 * markers_per_chrom, 300):
                ref = str(sequences[chrom][pos37 + shift - 1])
                rows.append({"chrom": chrom, "pos37": pos37, "pos": pos37 + shift, "ref": ref,
                             "alt": OTHER_TRANSVERSION[ref], "kept": True})
        # Markers the panel must not hold: a strand-ambiguous pair, a transition, alleles that are not the
        # reference base, and a marker on a chromosome that is not an autosome.
        ambiguous, transition, foreign = rows[5], rows[11], rows[17]
        ambiguous.update(alt={"A": "T", "T": "A", "C": "G", "G": "C"}[ambiguous["ref"]], kept=False)
        transition.update(alt={"A": "G", "G": "A", "C": "T", "T": "C"}[transition["ref"]], kept=False)
        foreign.update(kept=False, bim={"A": ("G", "T"), "C": ("G", "T"), "G": ("A", "C"), "T": ("A", "C")}[foreign["ref"]])
        rows.append({"chrom": "X", "pos37": 500, "pos": 500, "ref": "A", "alt": "C", "kept": False})
        # Which .bim column holds the alternate allele is arbitrary: here it alternates.
        for i, row in enumerate(rows):
            row.setdefault("bim", (row["alt"], row["ref"]) if i % 2 else (row["ref"], row["alt"]))
        self.markers = rows

        people: list[dict] = []

        def add(group: str, date: int, ploidy: int, n: int, assessment: str = "PASS", **more: object) -> None:
            for _ in range(n):
                people.append({"id": f"P{len(people):03d}.AG", "group": group, "date": date, "ploidy": ploidy,
                               "assessment": assessment, "snps": 600_000, "alternative": "", **more})

        add("Luxembourg_Mesolithic.AG", -6000, 1, 9)
        add("Serbia_IronGates_Mesolithic.AG", -7000, 2, 1)
        add("Germany_EN_LBK.AG", -5200, 1, 11)
        add("Turkey_Marmara_Barcin_N.AG", -6200, 2, 2)
        add("Russia_Samara_EBA_Yamnaya.AG", -3000, 1, 7)
        add("Russia_Samara_EBA_Yamnaya.AG", -3000, 2, 1)
        self.sources = {"whg": range(0, 10), "farmer": range(10, 23), "steppe": range(23, 31)}
        # People the rules leave out: an outlier group, a date outside the window, a failed assessment, and
        # a second, thinner record of a person already taken (the AADR's master id names them).
        add("Germany_EN_LBK_o.AG", -5200, 1, 1)
        add("Russia_Samara_EBA_Yamnaya.AG", -1000, 1, 1)
        add("Luxembourg_Mesolithic.AG", -6000, 1, 1, assessment="QUESTIONABLE")
        people[0]["alternative"] = "I0001"
        add("Luxembourg_Mesolithic.AG", -6000, 1, 1, snps=200_000, alternative="I0001;other")
        self.people = people

        # Copies of each marker's alternate allele, markers by people; a tenth of the genotypes are missing.
        frequency = rng.uniform(0.1, 0.9, len(rows))
        copies = np.empty((len(rows), len(people)), dtype=np.int8)
        for column, person in enumerate(people):
            diploid = rng.binomial(2, frequency)
            copies[:, column] = diploid if person["ploidy"] == 2 else 2 * rng.binomial(1, frequency)
        copies[rng.random(copies.shape) < 0.1] = -1
        self.copies = copies

        self.folder = root / "package"
        self.folder.mkdir(parents=True)
        (self.folder / "p.bim").write_text("".join(
            f"{r['chrom']}\trs{i}\t0\t{r['pos37']}\t{r['bim'][0]}\t{r['bim'][1]}\n" for i, r in enumerate(rows)))
        (self.folder / "p.fam").write_text("".join(f"{p['group']}\t{p['id']}\t0\t0\t0\t1\n" for p in people))
        header = "Poseidon_ID\tGroup_Name\tDate_BC_AD_Median\tGenotype_Ploidy\tAADR_Assessment\tAADR_SNPs_1240K\tAlternative_IDs\n"
        (self.folder / "p.janno").write_text(header + "".join(
            f"{p['id']}\t{p['group']}\t{p['date']}\t{'diploid' if p['ploidy'] == 2 else 'haploid'}\t{p['assessment']}"
            f"\t{p['snps']}\t{p['alternative']}\n" for p in people))
        bed = bytearray(ancient_panel.BED_MAGIC)
        for row, marker in zip(copies, rows):
            first = np.where(row < 0, -1, row if marker["bim"][0] == marker["alt"] else 2 - row)
            codes = [BED_CODE[int(c)] for c in first] + [0] * (-len(people) % 4)
            bed.extend(sum(code << (2 * j) for j, code in enumerate(codes[i:i + 4])) for i in range(0, len(codes), 4))
        (self.folder / "p.bed").write_bytes(bytes(bed))

        self.chain = root / "test.chain"
        self.chain.write_text(
            f"chain 1000 1 {length} + 0 {length} 1 {length + LIFT_SHIFT} + {LIFT_SHIFT} {length + LIFT_SHIFT} 1\n{length}\n\n"
            f"chain 1000 2 {length} + 0 {length} 2 {length} + 0 {length} 2\n{length}\n\n")
        self.fasta = root / "grch38.fa"
        self.fasta.write_text("".join(f">{c}\n{''.join(sequences[c])}\n" for c in ("1", "2")))

    def expected(self, min_alleles: int) -> pl.DataFrame:
        """The panel counted here, person by person: a pseudo-haploid person is one allele, a diploid one two."""
        records = []
        for marker, row in zip(self.markers, self.copies):
            if not marker["kept"]:
                continue
            record = {"chrom": marker["chrom"], "pos": marker["pos"], "ref": marker["ref"], "alt": marker["alt"]}
            for source, members in self.sources.items():
                x = n = 0
                for column in members:
                    if row[column] < 0:
                        continue
                    one = self.people[column]["ploidy"] == 1
                    x += int(row[column]) // 2 if one else int(row[column])
                    n += 1 if one else 2
                record[f"x_{source}"], record[f"n_{source}"] = x, n
            if all(record[f"n_{s}"] >= min_alleles for s in self.sources):
                records.append(record)
        return pl.DataFrame(records).sort("chrom", "pos")


RULES = ancient_panel.SOURCE_DEFINITIONS.model_copy(update={"min_snps": 300_000})


@pytest.fixture(scope="module")
def package(tmp_path_factory: pytest.TempPathFactory) -> Package:
    return Package(tmp_path_factory.mktemp("aadr"))


def test_the_panel_counts_one_allele_for_a_pseudo_haploid_person_whichever_column_holds_the_allele(package: Package) -> None:
    """The whole build on a package written here: markers lifted (chromosome 1 moves by the chain's shift),
    alleles named by the reference base, people chosen by the rules, alleles counted. The expected table is
    counted person by person from the genotypes the test wrote."""
    built = ancient_panel.build_panel([package.folder], package.chain, package.fasta, RULES, min_alleles=5)
    expected = package.expected(min_alleles=5)
    got = built.panel.with_columns(pl.all().exclude("chrom", "ref", "alt").cast(pl.Int64)).sort("chrom", "pos")
    assert got.columns == ["chrom", "pos", "ref", "alt", "x_whg", "n_whg", "x_farmer", "n_farmer", "x_steppe", "n_steppe"]
    assert got.equals(expected.select(got.columns))
    assert expected.height > 200  # nearly every kept marker has five alleles in each source

    # Who was taken, and how each was counted.
    assert {s: built.people.filter(pl.col("source") == s).height for s in package.sources} == {
        s: len(members) for s, members in package.sources.items()}
    assert set(built.people["Poseidon_ID"]) == {package.people[c]["id"] for m in package.sources.values() for c in m}
    by_id = dict(zip(built.people["Poseidon_ID"], built.people["observed_ploidy"]))
    assert by_id == {package.people[c]["id"]: package.people[c]["ploidy"] for m in package.sources.values() for c in m}

    # What the lift dropped, and why.
    kept = sum(m["kept"] for m in package.markers)
    assert built.lift_counts["markers in the .bim"] == len(package.markers)
    assert built.lift_counts["autosomal"] == len(package.markers) - 1
    assert built.lift_counts["dropped: strand-ambiguous alleles (A/T or C/G)"] == 1
    assert built.lift_counts["dropped: neither allele is the GRCh38 reference base"] == 1
    assert built.lift_counts["kept"] == kept + 1 and built.lift_counts["kept, transversions"] == kept  # + the transition


def test_a_marker_reads_the_same_whichever_bim_column_holds_its_alternate_allele(package: Package, tmp_path: Path) -> None:
    """The same people in a package whose .bim columns are swapped at every marker, with the .bed's bits
    swapped to match: the same panel."""
    swapped = tmp_path / "swapped"
    swapped.mkdir()
    for suffix in (".fam", ".janno"):
        (swapped / f"p{suffix}").write_bytes((package.folder / f"p{suffix}").read_bytes())
    (swapped / "p.bim").write_text("".join(
        "\t".join([*line.split("\t")[:4], line.split("\t")[5].strip(), line.split("\t")[4]]) + "\n"
        for line in (package.folder / "p.bim").read_text().splitlines()))
    bed = np.frombuffer((package.folder / "p.bed").read_bytes(), dtype=np.uint8)[3:]
    pairs = np.stack([(bed >> shift) & 3 for shift in (0, 2, 4, 6)])
    flipped = np.where(pairs == 0b00, 0b11, np.where(pairs == 0b11, 0b00, pairs)).astype(np.uint8)  # the two homozygotes
    swapped_bed = (flipped[0] | (flipped[1] << 2) | (flipped[2] << 4) | (flipped[3] << 6)).astype(np.uint8)
    (swapped / "p.bed").write_bytes(ancient_panel.BED_MAGIC + swapped_bed.tobytes())
    first = ancient_panel.build_panel([package.folder], package.chain, package.fasta, RULES, min_alleles=5).panel
    second = ancient_panel.build_panel([swapped], package.chain, package.fasta, RULES, min_alleles=5).panel
    assert second.equals(first) and first.height > 200


def test_the_written_panel_is_read_back_as_it_was_built(package: Package, tmp_path: Path) -> None:
    built = ancient_panel.build_panel([package.folder], package.chain, package.fasta, RULES, min_alleles=5).panel
    read = ancient.read_panel(ancient_panel.write_panel(built, tmp_path / "panel.parquet"), min_alleles=5)
    assert read.sites.height == built.height and read.sources == SOURCES
    counts = [pl.col(c).cast(pl.Int64) for c in built.columns if c not in ("chrom", "ref", "alt")]
    assert read.frame().select("chrom", "ref", "alt", *counts).equals(
        built.sort("chrom", "pos").select("chrom", "ref", "alt", *counts))
    assert ancient.read_panel(tmp_path / "panel.parquet").sites.height < built.height  # the real floor of 20 alleles


def test_the_real_rules_name_the_sources_the_estimator_reads() -> None:
    assert tuple(ancient_panel.SOURCE_DEFINITIONS.sources) == ancient.SOURCES
    assert tuple(g.id for g in models.ANCIENT_MIXTURE.groups) == ancient.SOURCES


# --- a sample's file, end to end ---------------------------------------------------------------

SCHEMA = {"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String,
          "genotype": pl.List(pl.String), "filter": pl.String, "GT": pl.String}


def write_genome(
    folder: Path, world: World, copies: np.ndarray, facet: Optional[dict] = None, alt_first: bool = False,
) -> Path:
    """A person as a whole-genome, variant-only sample folder: a record only where they carry the alternate
    allele, the facet record just-vcf leaves, and the (empty) record of filtered-out sites."""
    carried = copies >= 1
    het = ["C", "A"] if alt_first else ["A", "C"]
    folder.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({
        "chrom": world.chrom[carried], "start": world.pos[carried].astype(np.uint32),
        "ref": ["A"] * int(carried.sum()), "alt": ["C"] * int(carried.sum()),
        "genotype": [het if c == 1 else ["C", "C"] for c in copies[carried].tolist()],
        "filter": ["PASS"] * int(carried.sum()),
        "GT": ["0/1" if c == 1 else "1/1" for c in copies[carried].tolist()],
    }, schema=SCHEMA).write_parquet(folder / NORMALIZED_PARQUET_NAME)
    if facet is not None:
        (folder / restoration.VCF_FACET_NAME).write_text(json.dumps(facet), encoding="utf-8")
    pl.DataFrame(schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(folder / restoration.FILTERED_OUT_SITES_NAME)
    return folder


WHOLE_GENOME = {"assembly_label": "GRCh38", "absence_means": "weak_reference"}


def gnomad_says(folder: Path, absent_read_as: str = "restore", version: Optional[int] = None, **shares: float) -> Path:
    """Store a gnomAD mixture answer for the sample in `folder`, as that model's own run would: the shares
    given, the rest as its non-Finnish European group. The ancient mixture reads it as its gate."""
    listed = {"nfe": 1.0 - sum(shares.values()), **shares}
    key = results.normalized_key(folder)
    assert key is not None
    results.write_record(folder, results.ModelRecord(
        model="gnomad_mixture", model_version=models.MODELS["gnomad_mixture"].version if version is None else version,
        status="computed", computed_at="2026-12-25T10:00:00+00:00", normalized_file=key,
        result={"shares": [{"group": g, "share": s} for g, s in listed.items()], "absent_read_as": absent_read_as}))
    return folder


def european(folder: Path) -> Path:
    """A sample the gnomAD mixture reads as wholly European."""
    return gnomad_says(folder)
#: A mask over the second quarter of every chromosome of the synthetic genome.
MASK = pl.DataFrame({
    "chrom": CHROMS,
    "region_start": [SPACING * N_SITES // len(CHROMS) // 4] * len(CHROMS),
    "region_end": [SPACING * N_SITES // len(CHROMS) // 2] * len(CHROMS),
}, schema={"chrom": pl.String, "region_start": pl.Int64, "region_end": pl.Int64})


def in_mask(world: World) -> np.ndarray:
    return (world.pos > MASK["region_start"][0]) & (world.pos <= MASK["region_end"][0])


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "cache"
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(directory))
    monkeypatch.setenv("PRS_CACHE_DIR", str(tmp_path / "prs-cache"))
    return directory


@pytest.fixture
def small_genomes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The synthetic genome has thousands of calls, not millions: the whole-genome and site floors are lowered,
    and the hard-region mask is the test's, never the network's."""
    monkeypatch.setattr(restoration, "MIN_WGS_SITES", 5_000)
    monkeypatch.setattr(compute, "MIN_ANCIENT_SITES", 10_000)
    monkeypatch.setattr(restoration, "load_hard_regions", lambda: (MASK, "the test's mask"))


@pytest.fixture
def installed(cache: Path, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch, small_genomes: None) -> models.AncestryModel:
    """The ancient model registered with the synthetic panel as its artefact, installed in a cache of its own."""
    path = world.write_panel(tmp_path / "ancient_panel.parquet")
    artefact = Artefact(filename=path.name, size_bytes=path.stat().st_size, sha256=artefacts.sha256_of(path), description="test")
    model = models.ANCIENT_MIXTURE.model_copy(update={"artefacts": (artefact,)})
    monkeypatch.setitem(models.MODELS, model.id, model)
    monkeypatch.setattr(compute, "ANCIENT_MIXTURE", model)
    artefacts.install_artefact(model, path)
    return model


def test_a_whole_genome_file_gets_shares_with_intervals_the_fit_and_how_it_was_read(
    tmp_path: Path, world: World, installed: models.AncestryModel
) -> None:
    truth = {"whg": 0.2, "farmer": 0.45, "steppe": 0.35}
    copies = world.person(list(truth.values()))
    record = run_models(european(write_genome(tmp_path / "mixed", world, copies, WHOLE_GENOME)), ["ancient_mixture"])[0]
    assert record.status == "computed", record.reason
    result = record.result
    assert [row["share"] for row in result["shares"]] == sorted((row["share"] for row in result["shares"]), reverse=True)
    names = {g.id: (g.name, g.short_name) for g in models.ANCIENT_SOURCES}
    assert names["whg"] == ("Western hunter-gatherers", "Hunter-gatherers")
    for row in result["shares"]:
        assert (row["name"], row["short_name"]) == names[row["group"]]
        assert row["share"] == pytest.approx(truth[row["group"]], abs=0.05)
        assert row["low"] <= row["share"] <= row["high"] and row["high"] - row["low"] < 0.2
    assert sum(row["share"] for row in result["shares"]) == pytest.approx(1.0, abs=0.001)
    assert result["fit"] == "inside" and result["distance_limit"] == ancient.DISTANCE_LIMIT
    assert abs(result["distance"]) < ancient.DISTANCE_LIMIT
    assert result["intervals"] is True and result["absent_read_as"] == "restore" and result["note"] == ""
    assert result["reading"] == models.ANCIENT_READING

    # How the file was read: carriers are called, the rest restored where a call lies within the flank, and
    # nothing inside the mask is used, called or not.
    masked = in_mask(world)
    markers = result["markers"]
    assert markers["in_table"] == N_SITES and markers["called"] == int((copies >= 1).sum())
    assert markers["hard_region_mask"] is True
    assert markers["left_out_in_hard_regions"] == int(((copies >= 1) & masked).sum()) > 1000
    assert markers["called"] + markers["restored"] + markers["absent"] + markers["unreadable"] == N_SITES
    assert markers["absent"] >= int(((copies == 0) & masked).sum())  # none of those is restored
    assert markers["used"] == markers["called"] + markers["restored"] - markers["left_out_in_hard_regions"]
    assert markers["used"] <= int((~masked).sum())


def test_a_genome_outside_the_model_gets_the_refusal_and_no_shares(
    tmp_path: Path, world: World, installed: models.AncestryModel
) -> None:
    stranger = world.rng.binomial(2, world.distant)
    record = run_models(european(write_genome(tmp_path / "far", world, stranger, WHOLE_GENOME)), ["ancient_mixture"])[0]
    assert record.status == "not_assessed"
    assert record.reason.startswith(models.ANCIENT_OUTSIDE_REASON)
    assert "shares" not in record.result and record.result["fit"] == "outside"
    assert record.result["distance"] > ancient.DISTANCE_LIMIT == record.result["distance_limit"]
    assert f"{record.result['distance']:.3f}" in record.reason


def test_a_genome_with_a_source_at_zero_gets_its_shares_with_the_warning(
    tmp_path: Path, world: World, installed: models.AncestryModel
) -> None:
    record = run_models(european(write_genome(tmp_path / "edge", world, world.person([0.0, 0.55, 0.45]), WHOLE_GENOME)),
                        ["ancient_mixture"])[0]
    assert record.status == "computed" and record.result["fit"] == "edge"
    assert models.ANCIENT_EDGE_NOTE in record.result["note"]
    shares = {row["group"]: row for row in record.result["shares"]}
    assert shares["whg"]["low"] < ancient.EDGE_SHARE and shares["whg"]["share"] < 0.05


@pytest.mark.parametrize(("facet", "said"), [
    (None, "normalize the sample again"),  # no facet record: what an absent position means is unknown
    ({"assembly_label": "GRCh38", "absence_means": "blocks"}, "blocks"),  # a gVCF
    ({"assembly_label": "GRCh38", "lifted_from": "GRCh37", "absence_means": "unknown"}, "lifted from GRCh37"),
])
def test_a_file_whose_absent_positions_cannot_be_read_gets_no_answer(
    tmp_path: Path, world: World, installed: models.AncestryModel, facet: Optional[dict], said: str
) -> None:
    """The gnomAD mixture falls back to the positions the file lists; here that would be the biased estimate
    without the check that the model applies, so nothing is given."""
    folder = european(write_genome(tmp_path / "unreadable", world, world.person([0.2, 0.4, 0.4]), facet))
    if facet is None:  # the build is then read from the declared one
        record = run_models(folder, ["ancient_mixture"], declared_build="GRCh38")[0]
    else:
        record = run_models(folder, ["ancient_mixture"])[0]
    assert record.status == "not_assessed" and record.result is None
    assert said in record.reason and "only a biased estimate could be made" in record.reason


def test_an_exome_sized_file_gets_no_answer(tmp_path: Path, world: World, installed: models.AncestryModel) -> None:
    copies = np.where(np.arange(N_SITES) < 3000, world.person([0.2, 0.4, 0.4]), 0)  # calls in one corner only
    record = run_models(european(write_genome(tmp_path / "exome", world, copies, WHOLE_GENOME)), ["ancient_mixture"])[0]
    assert record.status == "not_assessed" and record.result is None
    assert "whole-genome" in record.reason


def test_too_few_sites_read_gets_no_answer(
    tmp_path: Path, world: World, installed: models.AncestryModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(compute, "MIN_ANCIENT_SITES", N_SITES)  # more than any file of this panel can show
    record = run_models(european(write_genome(tmp_path / "thin", world, world.person([0.2, 0.4, 0.4]), WHOLE_GENOME)),
                        ["ancient_mixture"])[0]
    assert record.status == "not_assessed" and f"under {N_SITES:,}" in record.reason


def test_a_record_is_read_by_its_letters_and_one_with_another_reference_base_is_not_read(
    tmp_path: Path, world: World, small_genomes: None
) -> None:
    """A heterozygote written alternate allele first is one copy; a record whose REF is not the panel's
    reference base (another strand, another build) is unreadable, never counted as a genotype."""
    copies = world.person([0.2, 0.4, 0.4])
    panel = world.panel()
    plain = mixture.read_sample(panel.frame(), write_genome(tmp_path / "a", world, copies, WHOLE_GENOME) / NORMALIZED_PARQUET_NAME)
    turned = mixture.read_sample(panel.frame(), write_genome(tmp_path / "b", world, copies, WHOLE_GENOME, alt_first=True) / NORMALIZED_PARQUET_NAME)
    assert turned.frame.select("copies", "status").equals(plain.frame.select("copies", "status"))
    called = plain.frame.filter(pl.col("status") == "called")
    order = np.lexsort((world.pos, world.chrom))
    assert called["copies"].to_list() == copies[order][copies[order] >= 1].tolist()

    other = tmp_path / "c"
    write_genome(other, world, copies, WHOLE_GENOME)
    stored = pl.read_parquet(other / NORMALIZED_PARQUET_NAME)
    first = stored.row(0, named=True)
    stored.with_columns(
        ref=pl.when(pl.int_range(pl.len()) == 0).then(pl.lit("C")).otherwise(pl.col("ref")),
        alt=pl.when(pl.int_range(pl.len()) == 0).then(pl.lit("A")).otherwise(pl.col("alt")),
    ).write_parquet(other / NORMALIZED_PARQUET_NAME)
    swapped = mixture.read_sample(panel.frame(), other / NORMALIZED_PARQUET_NAME)
    site = swapped.frame.filter((pl.col("chrom") == first["chrom"]) & (pl.col("pos") == first["start"]))
    assert site.select("status", "copies").row(0) == ("unreadable", None)
    assert swapped.counts["unreadable"] == 1


def test_a_computed_answer_is_reused_until_the_file_or_the_model_changes_and_a_refusal_is_tried_again(
    tmp_path: Path, world: World, installed: models.AncestryModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[Path] = []
    real = ancient.estimate_sample

    def counted(panel: Path, normalized: Path, **more: object) -> ancient.SampleEstimate:
        calls.append(normalized)
        return real(panel, normalized, **more)

    monkeypatch.setattr(ancient, "estimate_sample", counted)
    folder = european(write_genome(tmp_path / "person", world, world.person([0.2, 0.4, 0.4]), WHOLE_GENOME))
    first = run_models(folder, ["ancient_mixture"])[0]
    assert first.status == "computed" and len(calls) == 1
    again = run_models(folder, ["ancient_mixture"], intervals=True)[0]  # it always has its intervals
    assert again == first and len(calls) == 1
    assert run_models(folder, ["ancient_mixture"], force=True)[0].result == first.result and len(calls) == 2

    monkeypatch.setitem(models.MODELS, "ancient_mixture", installed.model_copy(update={"version": installed.version + 1}))
    newer = run_models(folder, ["ancient_mixture"])[0]
    assert newer.model_version == installed.version + 1 and len(calls) == 3

    european(write_genome(folder, world, world.person([0.5, 0.3, 0.2]), WHOLE_GENOME))  # the sample is normalized again
    other = run_models(folder, ["ancient_mixture"])[0]
    assert len(calls) == 4 and other.normalized_file != newer.normalized_file
    assert other.result["shares"][0]["group"] == "whg"

    far = european(write_genome(tmp_path / "far", world, world.rng.binomial(2, world.distant), WHOLE_GENOME))
    for expected in (5, 6):  # a refusal is stored for the reader and asked again on the next run
        assert run_models(far, ["ancient_mixture"])[0].status == "not_assessed" and len(calls) == expected


# --- the European gate: a second check, independent of the model's own fit ----------------------


def test_the_model_s_own_distance_passes_a_child_of_two_populations_and_heterozygosity_sees_them(world: World) -> None:
    """Why the gate exists. A child with one parent from a mixture of the sources and one from the distant
    population has two alleles of different origin at every site; the distance's heterozygosity term takes the
    parents' difference off, so the child scores far lower than a person of the distant population and lower
    than that population mixed evenly into one. The heterozygosity statistic is what tells them apart."""
    panel = world.panel()
    inside_parent = world.person([0.2, 0.4, 0.4])
    stranger = world.rng.binomial(2, world.distant)

    def gamete(copies: np.ndarray) -> np.ndarray:
        return np.where(copies == 1, world.rng.integers(0, 2, copies.shape), copies // 2)

    child = gamete(inside_parent) + gamete(stranger)
    own, _ = ancient.fit_copies(panel, inside_parent)
    far, far_verdict = ancient.fit_copies(panel, stranger)
    mixed, _ = ancient.fit_copies(panel, child)
    assert far_verdict == "outside" and far.distance > 2 * ancient.DISTANCE_LIMIT
    assert mixed.distance < far.distance / 4  # half the foreign ancestry, a quarter or less of the distance
    assert abs(own.het_excess) < 0.02  # a mixture of the sources: as many heterozygous sites as predicted
    assert mixed.het_excess > own.het_excess + 0.03 and mixed.het_excess > far.het_excess + 0.03  # two origins: more
    # Parents who are related, or heterozygous sites the file misses, pull it the other way.
    missed = np.where((inside_parent == 1) & (world.rng.random(N_SITES) < 0.1), 0, inside_parent)
    assert ancient.fit_copies(panel, missed)[0].het_excess < own.het_excess - 0.05


@pytest.mark.parametrize(("shares", "passes"), [
    ({}, True),                                    # wholly gnomAD's European groups
    ({"fin": 0.17, "asj": 0.24, "mid": 0.09}, True),  # spread over the European groups and their neighbour
    ({"sas": 0.02, "afr": 0.02}, True),            # under the limit together
    ({"eas": 0.12, "mid": 0.27}, True),            # as far as the reference Europeans reach on each side
    ({"eas": 0.5}, False),                         # a child of a European and an East Asian parent
    ({"afr": 0.25}, False),                        # a grandchild
    ({"sas": 0.08, "amr": 0.08}, False),           # over the limit only together
    ({"mid": 0.45}, False),                        # a child of a European and a Middle Eastern parent
])
def test_the_ancient_mixture_answers_only_for_a_genome_the_gnomad_mixture_reads_as_european(
    tmp_path: Path, world: World, installed: models.AncestryModel, shares: dict[str, float], passes: bool
) -> None:
    folder = gnomad_says(write_genome(tmp_path / "person", world, world.person([0.2, 0.4, 0.4]), WHOLE_GENOME), **shares)
    record = run_models(folder, ["ancient_mixture"])[0]
    outside = sum(v for g, v in shares.items() if g in compute.OUTSIDE_EUROPE_GROUPS)
    near = shares.get(compute.NEAR_EUROPE_GROUP, 0.0)
    # The case is what its comment says.
    assert (outside <= compute.MAX_OUTSIDE_EUROPE_SHARE and near <= compute.MAX_NEAR_EUROPE_SHARE) == passes
    gate = {"model": "gnomad_mixture", "model_version": models.MODELS["gnomad_mixture"].version,
            "outside_europe_share": round(outside, 4), "limit": compute.MAX_OUTSIDE_EUROPE_SHARE,
            "groups": list(compute.OUTSIDE_EUROPE_GROUPS), "near_europe_share": round(near, 4),
            "near_europe_limit": compute.MAX_NEAR_EUROPE_SHARE, "near_europe_group": compute.NEAR_EUROPE_GROUP}
    if passes:
        assert record.status == "computed", record.reason
        assert record.result["gate"] == gate and record.result["shares"]
        return
    assert record.status == "not_assessed" and record.result == {"gate": gate}  # no shares, no fit: nothing to show
    assert "describes European ancestry only" in record.reason
    largest = max(shares, key=shares.get)
    assert models.group_short_name(models.GNOMAD_MIXTURE, largest) in record.reason
    assert f"{outside if outside > compute.MAX_OUTSIDE_EUROPE_SHARE else near:.0%}" in record.reason


def test_without_a_current_gnomad_answer_the_ancient_mixture_gives_none_and_names_the_model_to_run(
    tmp_path: Path, world: World, installed: models.AncestryModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing stored, an answer of an older version of that model, an answer of another normalized file, one
    read from listed positions only, and a refusal: each is no evidence that the genome is European."""
    asked: list[Path] = []
    monkeypatch.setattr(ancient, "estimate_sample", lambda *a, **k: asked.append(a[1]))
    folder = write_genome(tmp_path / "person", world, world.person([0.2, 0.4, 0.4]), WHOLE_GENOME)
    none_stored = run_models(folder, ["ancient_mixture"])[0]
    assert none_stored.status == "not_assessed" and none_stored.result is None
    assert "has no answer for this file yet" in none_stored.reason and "Run `gnomad_mixture` first" in none_stored.reason

    gnomad_says(folder, version=models.MODELS["gnomad_mixture"].version - 1)
    assert "has no answer for this file yet" in run_models(folder, ["ancient_mixture"])[0].reason

    gnomad_says(folder)
    write_genome(folder, world, world.person([0.3, 0.3, 0.4]), WHOLE_GENOME)  # normalized again since
    assert "has no answer for this file yet" in run_models(folder, ["ancient_mixture"])[0].reason

    gnomad_says(folder, absent_read_as="truncated")
    listed_only = run_models(folder, ["ancient_mixture"])[0]
    assert listed_only.status == "not_assessed" and "only the positions the file lists" in listed_only.reason

    key = results.normalized_key(folder)
    results.write_record(folder, results.ModelRecord(
        model="gnomad_mixture", model_version=models.MODELS["gnomad_mixture"].version, status="not_assessed",
        reason="too few markers", computed_at="2026-12-25T10:00:00+00:00", normalized_file=key))
    refused = run_models(folder, ["ancient_mixture"])[0]
    assert "gave no answer for this file (too few markers)" in refused.reason
    assert asked == []  # the model itself never ran


def test_a_run_of_the_ancient_mixture_computes_the_gnomad_mixture_first_and_reads_its_new_answer(
    tmp_path: Path, world: World, installed: models.AncestryModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Asked for alone, the ancient mixture has the model it reads run before it; asked for in the other
    order, the order is put right. When that model's answer is made anew, a stored ancient answer that read
    the old one is not reused."""
    table = tmp_path / "markers.parquet"
    table.write_bytes(b"stand-in")
    artefact = Artefact(filename=table.name, size_bytes=table.stat().st_size, sha256=artefacts.sha256_of(table), description="test")
    gnomad = models.GNOMAD_MIXTURE.model_copy(update={"artefacts": (artefact,)})
    monkeypatch.setitem(models.MODELS, gnomad.id, gnomad)
    artefacts.install_artefact(gnomad, table)
    ran: list[str] = []
    east_asian = {"share": 0.0}

    def gnomad_runner(sample_dir: Path, intervals: bool) -> compute.Outcome:
        ran.append("gnomad_mixture")
        return compute.Outcome("computed", result={
            "shares": [{"group": "nfe", "share": 1.0 - east_asian["share"]}, {"group": "eas", "share": east_asian["share"]}],
            "absent_read_as": "restore"})

    def ancient_runner(sample_dir: Path, intervals: bool) -> compute.Outcome:
        ran.append("ancient_mixture")
        return compute.run_ancient_mixture(sample_dir, intervals)

    runners = {"gnomad_mixture": gnomad_runner, "ancient_mixture": ancient_runner}
    folder = write_genome(tmp_path / "person", world, world.person([0.2, 0.4, 0.4]), WHOLE_GENOME)
    records = run_models(folder, ["ancient_mixture"], runners=runners)
    assert [r.model for r in records] == ran == ["gnomad_mixture", "ancient_mixture"]
    assert [r.status for r in records] == ["computed", "computed"]
    assert [r.model for r in run_models(folder, ["ancient_mixture", "gnomad_mixture"], runners=runners)] == [
        "gnomad_mixture", "ancient_mixture"]
    assert len(ran) == 2  # both reused

    east_asian["share"] = 0.5  # that model now answers otherwise (forced here; a new version does the same)
    again = run_models(folder, ["gnomad_mixture"], runners=runners, force=True)
    assert [r.model for r in again] == ["gnomad_mixture"]
    both = run_models(folder, ["ancient_mixture", "gnomad_mixture"], runners=runners, force=True)
    assert [r.status for r in both] == ["computed", "not_assessed"] and "describes European ancestry only" in both[1].reason
    # Reuse: the gnomAD answer recomputed in this very call invalidates the ancient answer stored before it.
    east_asian["share"] = 0.0
    run_models(folder, ["ancient_mixture"], runners=runners, force=True)
    east_asian["share"] = 0.5
    ran.clear()
    monkeypatch.setitem(models.MODELS, gnomad.id, gnomad.model_copy(update={"version": gnomad.version + 1}))
    mixed = run_models(folder, ["ancient_mixture"], runners=runners)
    assert ran == ["gnomad_mixture", "ancient_mixture"] and [r.status for r in mixed] == ["computed", "not_assessed"]


def test_a_required_model_this_machine_cannot_run_is_not_added_and_the_gate_says_so(
    tmp_path: Path, world: World, installed: models.AncestryModel, cache: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unpublished = models.GNOMAD_MIXTURE.model_copy(update={"artefacts": tuple(
        a.model_copy(update={"published": None}) for a in models.GNOMAD_MIXTURE.artefacts)})
    monkeypatch.setitem(models.MODELS, unpublished.id, unpublished)
    folder = write_genome(tmp_path / "person", world, world.person([0.2, 0.4, 0.4]), WHOLE_GENOME)
    records = run_models(folder, ["ancient_mixture"], fetch_missing=True)
    assert [r.model for r in records] == ["ancient_mixture"]
    assert records[0].status == "not_assessed" and "Run `gnomad_mixture` first" in records[0].reason


# --- the hard-region rule of both mixtures ------------------------------------------------------


def gnomad_like(world: World, tmp_path: Path) -> tuple[Path, np.ndarray]:
    """A two-group marker table on the world's sites. The second group carries the alternate allele more
    often throughout, as groups differ in a real table, so reading carriers alone looks like that group."""
    low = world.rng.uniform(0.03, 0.35, N_SITES)
    freqs = np.stack([low, np.clip(low + world.rng.uniform(0.1, 0.5, N_SITES), 0.0, 0.97)], axis=1)
    table = tmp_path / "markers.parquet"
    world.sites().with_columns(AF_low=pl.Series(freqs[:, 0]), AF_high=pl.Series(freqs[:, 1])).write_parquet(table)
    return table, freqs


def test_a_called_marker_inside_the_hard_region_mask_is_left_out_as_an_absent_one_there_is(
    tmp_path: Path, world: World, small_genomes: None
) -> None:
    """Inside the mask an absent marker is never restored. Keeping the markers the file calls there keeps
    carriers and drops non-carriers, which reads as more of the group with more alternate alleles."""
    table, freqs = gnomad_like(world, tmp_path)
    truth = np.array([0.7, 0.3])
    groups = ("low", "high")
    masked = in_mask(world)
    errors_out, errors_kept = [], []
    for i in range(3):
        copies = mixture.simulate_copies(freqs, truth, world.rng)
        normalized = write_genome(tmp_path / f"p{i}", world, copies, WHOLE_GENOME) / NORMALIZED_PARQUET_NAME
        sample = mixture.read_sample(mixture.read_markers(table, groups), normalized)
        assert sample.restoration_enabled and sample.hard_region_mask
        inside = sample.frame.filter(pl.col("in_hard_region"))
        assert inside.height == int(masked.sum())
        assert set(inside["status"].unique()) == {"called", "absent"}  # nothing is restored in there
        assert sample.called_in_hard_regions == int(((copies >= 1) & masked).sum())

        used, _ = mixture.likelihood_inputs(sample.frame, "restore")
        assert used.filter(pl.col("in_hard_region")).height == 0
        found = mixture.estimate_sample(table, normalized, groups)
        assert found.estimate.markers_used == used.height and found.hard_region_mask is True
        assert found.left_out_in_hard_regions == sample.called_in_hard_regions and found.note == ""
        errors_out.append(found.estimate.proportions[1] - truth[1])
        # What the estimate was before: the same frame without the mask column keeps the called ones.
        kept = mixture.estimate_from_frame(sample.frame.drop("in_hard_region"), groups, "restore", bootstrap=0)
        assert kept.markers_used == used.height + sample.called_in_hard_regions
        errors_kept.append(kept.proportions[1] - truth[1])
    assert np.abs(errors_out).max() < 0.03, errors_out
    assert min(errors_kept) > 0.05, errors_kept  # carriers alone: too much of the group with more alternate alleles


def test_the_truncated_reading_keeps_markers_inside_the_mask(tmp_path: Path, world: World, small_genomes: None) -> None:
    """It conditions on the marker being carried, so missing non-carriers cannot bias it."""
    table, freqs = gnomad_like(world, tmp_path)
    copies = mixture.simulate_copies(freqs, np.array([0.7, 0.3]), world.rng)
    normalized = write_genome(tmp_path / "p", world, copies, WHOLE_GENOME) / NORMALIZED_PARQUET_NAME
    found = mixture.estimate_sample(table, normalized, ("low", "high"), absent="truncated")
    assert found.estimate.markers_used == int((copies >= 1).sum())
    assert found.hard_region_mask is None and found.left_out_in_hard_regions == 0


def test_both_mixtures_say_whether_the_hard_region_mask_ran(
    tmp_path: Path, world: World, installed: models.AncestryModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the mask cannot be loaded restoration runs without it; the result must say so, not look the same."""
    table, freqs = gnomad_like(world, tmp_path)
    artefact = Artefact(filename=table.name, size_bytes=table.stat().st_size, sha256=artefacts.sha256_of(table), description="test")
    gnomad = models.GNOMAD_MIXTURE.model_copy(update={
        "artefacts": (artefact,), "groups": (models.Group(id="low", name="low"), models.Group(id="high", name="high"))})
    monkeypatch.setitem(models.MODELS, gnomad.id, gnomad)
    monkeypatch.setattr(compute, "GNOMAD_MIXTURE", gnomad)
    artefacts.install_artefact(gnomad, table)
    copies = world.person([0.2, 0.4, 0.4])
    both = ["gnomad_mixture", "ancient_mixture"]

    with_mask = run_models(write_genome(tmp_path / "with", world, copies, WHOLE_GENOME), both)
    for record in with_mask:
        assert record.status == "computed", record.reason
        assert record.result["markers"]["hard_region_mask"] is True and record.result["note"] == ""
        assert record.result["markers"]["left_out_in_hard_regions"] == int(((copies >= 1) & in_mask(world)).sum())

    monkeypatch.setattr(restoration, "load_hard_regions", lambda: (None, "hard-region mask unavailable (no network)"))
    without = run_models(write_genome(tmp_path / "without", world, copies, WHOLE_GENOME), both)
    for record, before in zip(without, with_mask):
        assert record.status == "computed", record.reason
        markers = record.result["markers"]
        assert markers["hard_region_mask"] is False and markers["left_out_in_hard_regions"] == 0
        assert markers["used"] > before.result["markers"]["used"]  # markers in hard regions were read after all
        assert "could not be loaded (hard-region mask unavailable (no network))" in record.result["note"]

    # A file read without restoration has no mask to speak of.
    listed = run_models(write_genome(tmp_path / "listed", world, copies, None), ["gnomad_mixture"], declared_build="GRCh38")[0]
    assert listed.result["absent_read_as"] == "truncated" and listed.result["markers"]["hard_region_mask"] is None
