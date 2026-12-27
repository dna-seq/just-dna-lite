"""Which human reference build a file's rows are on, told from the rows themselves (GitHub issue 57).

A GRCh37 file whose header names no build was read as GRCh38: about 47 false rows a person, nearly all
"(likely) pathogenic", and about 99 % of the true results lost (`docs/probes/BUILD_FROM_DATA.md`). The
position join's `ref` check does not protect it, because a common variant of one build often lies at the
number of a rare one on the other, with the same letters.

**The table** (`BUILD_SITES_PATH`, shipped in the package) lists common autosomal SNVs, each with its
GRCh38 position and reference letter (`pos38`, `ref38`), its GRCh37 position and reference letter (`pos37`,
`ref37`) and its other allele (`alt`). Every site lies at another number on the two builds, and neither
number is, on the other build, the place of a common variant. So a person's file hits tens of thousands of
its sites under its own build and a few dozen by chance under the other.

**The count** (`count_hits`): a row hits a site under a build when it lies at the site's position on that
build, states the site's reference letter, and lists the site's other allele among its ALTs (a row with no
ALT, a reference genotype of a chip written as a VCF, hits on the letter alone). It asks which variants the
person has, not which reference letters the file prints, so a file whose REF was rewritten from another
reference is still told (the probe's last row).

**The verdict** (`verdict_of`): a build is told when it has at least `MIN_BUILD_HITS` hits, those are at
least `MIN_HIT_SHARE` of the file's single-base rows (so a large file of another build, whose rows meet a
few dozen sites by chance, is told nothing), and the other build has at most `MAX_OTHER_BUILD_SHARE` of
them; anything else is `UNDECIDED`. `settle_build` turns the
verdict and just-vcf's label into the build the file is read on, or refuses: an unlabelled file whose rows
do not settle it, and a file whose label and rows name different builds. The measured counts are in
`docs/LIFTOVER.md`, "A file that does not name its build".

**The builder** (`build_sites`, `uv run pipelines build-check build-table`) reproduces the table from three
things the app already reads, and downloads nothing:

- the Ensembl variation snapshot (the enricher's `ensembl` lane: the core's GRCh38 position and alleles,
  the `frequency` group's gnomAD genomes and 1000 Genomes allele frequencies, the `consequence` group for
  the sites inside coding sequence);
- Ensembl's GRCh37 to GRCh38 chain (`liftover.LIFT_CHAIN`), read backwards for the GRCh37 position, and
  each kept site lifted forwards again with `just_vcf.lift_positions` to the very GRCh38 position;
- the reference store (`prepare-liftover`'s), for the letter at each position on both assemblies.

This module holds the counting only for normalization's sake; nothing here reads a sample folder.
"""

import hashlib
import json
from pathlib import Path
from typing import Literal

import just_vcf
import polars as pl
from eliot import start_action
from pydantic import BaseModel

from just_dna_pipelines.annotation.builds import LIFT_SOURCE_BUILD, TARGET_BUILD, UnsupportedBuildError
from just_dna_pipelines.annotation.liftover import LiftoverInputs, liftover_problems
from just_dna_pipelines.annotation.logic import ensembl_group_dirs

#: The shipped table and the record of how it was built.
BUILD_SITES_PATH = Path(__file__).parent / "build_sites" / "build_sites.parquet"
BUILD_SITES_RECORD_PATH = BUILD_SITES_PATH.with_suffix(".json")

SITE_COLUMNS = ("chrom", "pos38", "ref38", "pos37", "ref37", "alt")

UNDECIDED = "undecided"
Verdict = Literal["GRCh38", "GRCh37", "undecided"]

#: A build is told from the rows when this many of them hit the table under it ...
MIN_BUILD_HITS = 25
#: ... which is at least this share of the file's rows whose REF is one base. Measured (docs/LIFTOVER.md): of the
#: real files measured the lowest reads 0.0067 even counted against all of its rows (a whole genome of two
#: callers' merged calls, 10 million rows), an exome 0.05 and more; a file with every position moved, as a file of another build meets the table, reads
#: 0.000005 to 0.00002. The floor of 25 alone is within reach of chance for a whole genome: 22 to 30 hits a
#: build with the positions moved by 1,000, and 85 moved by 1.
MIN_HIT_SHARE = 0.0003
#: ... and the other build's hits are at most this share of them. Measured (docs/LIFTOVER.md): a whole genome
#: gives 59,000 to 69,000 hits on its own build and 11 at most on the other (a share under 0.0002), an exome
#: over 9,000 against 1 at most; a file that mixes the builds nine to one reads 0.11 and is refused.
MAX_OTHER_BUILD_SHARE = 0.1

#: The builder's defaults. A site is common when both frequencies lie in `COMMON_AF`; a place counts as a
#: common variant's (for the two exclusions) from `KNOWN_VARIANT_AF` on in either.
TABLE_SITES = 100_000
CODING_SITES = 20_000
COMMON_AF = (0.25, 0.75)
KNOWN_VARIANT_AF = 0.01
AUTOSOMES = tuple(str(number) for number in range(1, 23))
CODING_TERMS = ("missense_variant", "synonymous_variant")
#: Candidates drawn beyond the table's size, since some fail the letter and the round-trip checks.
OVERSAMPLE = 1.5
BASES = ("A", "C", "G", "T")


class BuildFromRows(BaseModel):
    """What the rows said: the facet record's `build_from_rows`."""

    grch38_hits: int
    grch37_hits: int
    sites_tested: int
    # The file's rows whose REF is one base: what the hits are a share of.
    rows_tested: int
    verdict: Verdict

    def counts(self) -> str:
        return (
            f"{self.grch38_hits:,} of its {self.rows_tested:,} single-base rows hit the build table's "
            f"{self.sites_tested:,} sites on {TARGET_BUILD} and {self.grch37_hits:,} on {LIFT_SOURCE_BUILD}"
        )


def read_build_sites(path: Path | None = None) -> pl.DataFrame:
    """The table of sites (`SITE_COLUMNS`); the shipped one when `path` is None."""
    return pl.read_parquet(path or BUILD_SITES_PATH, columns=list(SITE_COLUMNS))


def verdict_of(grch38_hits: int, grch37_hits: int, rows_tested: int) -> Verdict:
    """The build the two counts tell, or `UNDECIDED`: the larger must reach `MIN_BUILD_HITS` and
    `MIN_HIT_SHARE` of `rows_tested`, and the smaller stay within `MAX_OTHER_BUILD_SHARE` of it."""
    most, least = max(grch38_hits, grch37_hits), min(grch38_hits, grch37_hits)
    if most < MIN_BUILD_HITS or most < MIN_HIT_SHARE * rows_tested or least > MAX_OTHER_BUILD_SHARE * most:
        return UNDECIDED
    return TARGET_BUILD if grch38_hits > grch37_hits else LIFT_SOURCE_BUILD


def _hits(rows: pl.LazyFrame, sites: pl.DataFrame, pos: str, ref: str) -> pl.LazyFrame:
    """The distinct table sites `rows` hit when read on the build whose columns are `pos` and `ref`."""
    on_build = sites.lazy().select(
        pl.col("chrom"), pl.col(pos).cast(pl.UInt32).alias("pos"), pl.col(ref).alias("ref"), pl.col("alt")
    )
    return (
        rows.join(on_build, on=["chrom", "pos", "ref"], how="inner")
        .filter((pl.col("alts").list.len().fill_null(0) == 0) | pl.col("alts").list.contains(pl.col("alt")))
        .select("chrom", "pos")
        .unique()
    )


def count_hits(calls: pl.LazyFrame, sites: pl.DataFrame) -> BuildFromRows:
    """How many table sites just-vcf's `calls` hit under each build, and what that tells.

    `calls` is a file as loaded (its REF is `source_ref`; `ref` where a later step read it). Contigs are
    just-vcf's canonical names, as the table's are.
    """
    rows = calls.select(
        pl.col("chrom").cast(pl.String),
        pl.col("pos").cast(pl.UInt32),
        pl.coalesce(pl.col("source_ref"), pl.col("ref")).alias("ref"),
        pl.col("alts"),
    ).filter(pl.col("ref").is_in(BASES))
    counted = pl.concat(
        [
            _hits(rows, sites, "pos38", "ref38").select(pl.len().alias("hits")),
            _hits(rows, sites, "pos37", "ref37").select(pl.len().alias("hits")),
            rows.select(pl.len().alias("hits")),
        ]
    ).collect()["hits"].to_list()
    grch38_hits, grch37_hits, rows_tested = (int(count) for count in counted)
    return BuildFromRows(
        grch38_hits=grch38_hits,
        grch37_hits=grch37_hits,
        sites_tested=sites.height,
        rows_tested=rows_tested,
        verdict=verdict_of(grch38_hits, grch37_hits, rows_tested),
    )


def _rule() -> str:
    return (
        f"a build is told from at least {MIN_BUILD_HITS} hits, {MIN_HIT_SHARE:.2%} of those rows or more, "
        f"with at most {MAX_OTHER_BUILD_SHARE:.0%} as many on the other"
    )


def settle_build(assembly_label: str | None, rows: BuildFromRows) -> str:
    """The build a human file is read on, `TARGET_BUILD` or `LIFT_SOURCE_BUILD`; raises for every other case.

    `assembly_label` is just-vcf's, from the header (None when it names no build). A label other than these
    two is refused as before (`normalization.build_action`) and never reaches here.

    - No label: the rows' verdict, and a refusal when they do not settle it. Nothing is read as
      `TARGET_BUILD` on trust.
    - A label the rows contradict (a clear verdict for the other build) is refused, naming both.
    - A label the rows confirm, or cannot judge (a small panel), stands.
    """
    if assembly_label is None:
        if rows.verdict == UNDECIDED:
            raise UnsupportedBuildError(
                f"the file does not say which human reference build it is on (its header names no chromosome "
                f"lengths and no reference), and its rows do not settle it: {rows.counts()} ({_rule()}). It is "
                f"not read as {TARGET_BUILD} on trust: a {LIFT_SOURCE_BUILD} file read so shows false findings. "
                f"Add a file whose header names its reference, or one with more of the genome in it"
            )
        return rows.verdict
    if rows.verdict not in (UNDECIDED, assembly_label):
        raise UnsupportedBuildError(
            f"the file's header says {assembly_label} (just-vcf), but its rows are on {rows.verdict}: "
            f"{rows.counts()}. Neither is taken on trust; correct the header (the reference and contig lines) "
            f"or add the file as its caller wrote it"
        )
    return assembly_label


# ---------------------------------------------------------------------------
# The builder
# ---------------------------------------------------------------------------


class BuiltSites(BaseModel):
    """What `build_sites` wrote."""

    path: Path
    record_path: Path
    sites: int
    coding_sites: int
    bytes: int
    sha256: str


def _draw_key() -> pl.Expr:
    """A fixed pseudo-random order of sites, the same on every machine and every Polars (its own `hash` is
    not stable between versions): Knuth's multiplicative hash of the position, mixed with the chromosome."""
    mixed = pl.col("pos38").cast(pl.UInt64) * 2654435761 + pl.col("chrom").cast(pl.UInt64) * 40503
    return ((mixed % 4294967296) * 2246822519 % 4294967296).alias("_draw")


def _backward_blocks(chain: "just_vcf.Chain", chrom: str) -> pl.DataFrame:
    """The chain's plus-strand blocks that stay on `chrom`, by their GRCh38 start: `[q_start, q_end)` 0-based
    on GRCh38, and `delta` to add to a GRCh38 position for the GRCh37 one."""
    return (
        chain.blocks.filter((pl.col("t_chrom") == chrom) & (pl.col("q_chrom") == chrom) & ~pl.col("q_minus"))
        .select(
            pl.col("q_start").cast(pl.Int64),
            (pl.col("q_start") + pl.col("t_end") - pl.col("t_start")).cast(pl.Int64).alias("q_end"),
            (pl.col("t_start") - pl.col("q_start")).cast(pl.Int64).alias("delta"),
        )
        .sort("q_start")
    )


def _with_pos37(sites: pl.DataFrame, blocks: pl.DataFrame) -> pl.DataFrame:
    """`sites` (with `pos38`) with `pos37` through `blocks`, null where no block holds the position."""
    placed = sites.with_columns((pl.col("pos38").cast(pl.Int64) - 1).alias("_zero")).sort("_zero")
    joined = placed.join_asof(blocks, left_on="_zero", right_on="q_start", strategy="backward")
    inside = pl.col("q_end").is_not_null() & (pl.col("_zero") < pl.col("q_end"))
    return joined.with_columns(
        pl.when(inside).then(pl.col("pos38").cast(pl.Int64) + pl.col("delta")).otherwise(None).cast(pl.UInt32).alias("pos37")
    ).drop("_zero", "q_start", "q_end", "delta")


def _chromosome_candidates(
    chrom: str, core_dir: Path, groups: dict[str, Path], chain: "just_vcf.Chain"
) -> pl.DataFrame:
    """One autosome's candidate sites: common SNVs whose two positions differ and are not, on the other build,
    a known variant's place. Columns `chrom, pos38, ref38, alt, pos37, coding`."""
    name = f"homo_sapiens-chr{chrom}.parquet"
    frequency = pl.scan_parquet(groups["frequency"] / name).select("row_idx", "af_gnomad_genomes", "af_1kg")
    coding = (
        pl.scan_parquet(groups["consequence"] / name)
        .filter(pl.any_horizontal([pl.col("consequence").str.contains(term, literal=True) for term in CODING_TERMS]))
        .select("row_idx", pl.lit(True).alias("coding"))
    )
    known = (
        pl.scan_parquet(core_dir / name)
        .filter(pl.col("ref").is_in(BASES) & pl.col("alt").is_in(BASES))
        .join(frequency, on="row_idx", how="inner")
        .filter(pl.max_horizontal("af_gnomad_genomes", "af_1kg") >= KNOWN_VARIANT_AF)
        .join(coding, on="row_idx", how="left")
        .group_by(pl.col("start").alias("pos38"), pl.col("ref").alias("ref38"), "alt")
        .agg(
            pl.col("af_gnomad_genomes").max(), pl.col("af_1kg").max(), pl.col("coding").any().fill_null(False)
        )
        .collect()
    )
    known = _with_pos37(known, _backward_blocks(chain, chrom))
    alleles_at = known.group_by("pos38").len().rename({"len": "_alleles"})
    low, high = COMMON_AF
    candidates = (
        known.join(alleles_at, on="pos38")
        .filter(
            (pl.col("_alleles") == 1)
            & pl.col("af_gnomad_genomes").is_between(low, high)
            & pl.col("af_1kg").is_between(low, high)
            & pl.col("pos37").is_not_null()
            & (pl.col("pos37") != pl.col("pos38"))
        )
    )
    places38 = known.select(pl.col("pos38").alias("_place")).unique()
    places37 = known.select(pl.col("pos37").alias("_place")).drop_nulls().unique()
    # Neither number may be a known variant's place on the other build.
    candidates = candidates.join(places38, left_on="pos37", right_on="_place", how="anti")
    candidates = candidates.join(places37, left_on="pos38", right_on="_place", how="anti")
    return candidates.select(
        pl.lit(chrom).alias("chrom"), "pos38", "ref38", "alt", "pos37", "coding"
    ).sort("pos38")


def _letters(store: "just_vcf.ReferenceStore", build: str, sites: pl.DataFrame, pos: str) -> pl.Series:
    """The reference letter of `build` at each row's `pos` (1-based), in `sites`' order; null where the
    collection serves the chromosome by no single sequence."""
    contigs = store.contigs_by_chrom(store.collection_for(build))
    read: list[pl.DataFrame] = []
    for (chrom,), part in sites.select("chrom", pos).unique().sort("chrom", pos).group_by("chrom", maintain_order=True):
        serving = contigs.get(str(chrom), [])
        positions = part[pos].to_list()
        letters = (
            store.fetch(serving[0], [(position - 1, position) for position in positions])
            if len(serving) == 1
            else [None] * len(positions)
        )
        read.append(part.with_columns(pl.Series("_letter", letters, dtype=pl.String)))
    found = pl.concat(read) if read else sites.select("chrom", pos).head(0).with_columns(pl.lit(None, dtype=pl.String).alias("_letter"))
    return sites.join(found, on=["chrom", pos], how="left", maintain_order="left")["_letter"]


def build_sites(
    ensembl_cache: Path,
    liftover: LiftoverInputs,
    out_path: Path,
    sites: int = TABLE_SITES,
    coding_sites: int = CODING_SITES,
) -> BuiltSites:
    """Write the table of `sites` sites to `out_path`, and its record beside it (the module's docstring).

    `coding_sites` of them, where the snapshot has as many, lie in coding sequence (so an exome or a gene panel
    hits them); the rest are drawn over the autosomes. The draw is a fixed order of positions, so the same
    snapshot, chain and reference give the same file. Raises when the snapshot's groups or the lift's inputs
    are not in place: nothing is downloaded here.
    """
    problems = liftover_problems(liftover)
    if problems:
        raise ValueError(f"{'; '.join(problems)}; run `uv run pipelines prepare-liftover` first")
    groups, missing = ensembl_group_dirs(ensembl_cache, ["frequency", "consequence"])
    if missing:
        raise ValueError(
            "the Ensembl snapshot lacks " + "; ".join(f"{group}: {why}" for group, why in missing.items())
            + "; run `uv run pipelines enrich cache pull --only ensembl` first"
        )
    chain = just_vcf.read_chain(liftover.chain)
    store = just_vcf.ReferenceStore.open(liftover.reference)
    with start_action(action_type="build_sites_candidates", ensembl_cache=str(ensembl_cache)):
        candidates = pl.concat(
            [_chromosome_candidates(chrom, ensembl_cache / "data", groups, chain) for chrom in AUTOSOMES]
        ).with_columns(_draw_key())
    pool = candidates.height
    drawn = pl.concat(
        [
            candidates.filter(pl.col("coding")).sort("_draw", "chrom", "pos38").head(int(coding_sites * OVERSAMPLE)),
            candidates.filter(~pl.col("coding")).sort("_draw", "chrom", "pos38").head(int(sites * OVERSAMPLE)),
        ]
    )
    drawn = drawn.with_columns(
        _letters(store, LIFT_SOURCE_BUILD, drawn, "pos37").alias("ref37"),
        _letters(store, TARGET_BUILD, drawn, "pos38").alias("_store38"),
    )
    lifted = just_vcf.lift_positions(drawn.select("chrom", pl.col("pos37").alias("pos")), chain).positions
    drawn = drawn.with_columns(
        lifted["lift_chrom"].alias("_lift_chrom"), lifted["lift_pos"].alias("_lift_pos"),
        lifted["lift_strand"].alias("_lift_strand"),
    )
    # The same letter on both assemblies (where they differ a GRCh37 caller reports the other allele), the
    # snapshot's letter the GRCh38 store's own, and the GRCh37 position lifted forwards to this very place.
    checked = drawn.filter(
        (pl.col("ref37") == pl.col("ref38"))
        & (pl.col("_store38") == pl.col("ref38"))
        & (pl.col("_lift_chrom") == pl.col("chrom"))
        & (pl.col("_lift_pos") == pl.col("pos38"))
        & (pl.col("_lift_strand") == "+")
    )
    coding_kept = checked.filter(pl.col("coding")).sort("_draw", "chrom", "pos38").head(coding_sites)
    others = checked.filter(~pl.col("coding")).sort("_draw", "chrom", "pos38").head(sites - coding_kept.height)
    table = (
        pl.concat([coding_kept, others])
        .with_columns(pl.col("chrom").cast(pl.UInt8).alias("_order"), pl.col("pos37").cast(pl.UInt32))
        .sort("_order", "pos38")
        .select(SITE_COLUMNS)
    )
    if table.height < sites:
        raise ValueError(f"only {table.height:,} of the {sites:,} sites asked for passed the checks (pool {pool:,})")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    table.write_parquet(out_path, compression="zstd", compression_level=22, statistics=False)
    digest = hashlib.sha256(out_path.read_bytes()).hexdigest()
    manifest = json.loads((ensembl_cache / "manifest.json").read_text(encoding="utf-8"))
    record = {
        "sites": table.height,
        "coding_sites": coding_kept.height,
        "candidate_pool": pool,
        "sha256": digest,
        "ensembl_release": manifest.get("release_id"),
        "chain": chain.name,
        "chain_sha256": chain.sha256,
        "common_af": list(COMMON_AF),
        "known_variant_af": KNOWN_VARIANT_AF,
        "frequencies": ["af_gnomad_genomes", "af_1kg"],
        "coding_terms": list(CODING_TERMS),
    }
    record_path = out_path.with_suffix(".json")
    record_path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return BuiltSites(
        path=out_path, record_path=record_path, sites=table.height, coding_sites=coding_kept.height,
        bytes=out_path.stat().st_size, sha256=digest,
    )
