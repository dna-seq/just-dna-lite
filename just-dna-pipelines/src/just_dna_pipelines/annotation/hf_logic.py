"""
Logic for annotating VCF files with HuggingFace modules.

This module contains the core annotation logic using lazy Polars
for memory-efficient processing. HF modules are self-contained
and don't require Ensembl joins.

Modules are identified by string names (e.g., "longevitymap") rather than
enums, enabling dynamic discovery of new modules from the HF repository.
"""

import shutil
from pathlib import Path
from typing import Any, Optional

import polars as pl
from dagster import MetadataValue
from eliot import start_action
from just_dna_format.vrs import normalize_chrom

from just_dna_pipelines.runtime import resource_tracker
from just_dna_pipelines.annotation.hf_modules import (
    MODULE_INFOS,
    ModuleTable,
    local_module_dir,
    local_module_path,
    ModuleOutputMapping,
    AnnotationManifest,
    scan_module_table,
    get_module_info,
    module_kind,
    has_pair_combiner,
    has_prediction_model,
    read_module_provenance,
    check_module_files,
    require_modules_fit,
    species_refusal,
    ModuleInfo,
)
from just_dna_pipelines.annotation.builds import (
    analysed_build,
    build_metadata,
    module_assembly_refusal,
    require_analysable,
)
from just_dna_pipelines.module_config import get_module_meta
from just_dna_pipelines.species import capability_refusal, resolve_species, steps_off
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.annotation.run_progress import report_progress
from just_dna_pipelines.annotation.indel_spelling import Respellings, find_respellings, with_respellings
from just_dna_pipelines.annotation.module_icons import manifest_display
from just_dna_pipelines.annotation.phenotype_caller import call_phenotype_module
from just_dna_pipelines.annotation.model_caller import call_model_module, prediction_status_counts
from just_dna_pipelines.annotation.restoration import (
    EVIDENCE_CALLED,
    EVIDENCE_COLUMN,
    FILTERED_OUT_CALLS_NAME,
    FILTERED_OUT_SITES_NAME,
    VCF_FACET_NAME,
    RestorationContext,
    unread_sites_path,
    absence_refusal,
    build_restoration_context,
    chip_refusal,
    no_complete_genotype_expr,
    restored_rows,
    site_coverage,
)


class UnsupportedLeadTable(Exception):
    """A module and VCF share no variant key this engine can join on.

    Raised rather than returned so the per-module loop can tell "this family is not annotatable
    yet" apart from "this module is broken", and skip it without failing the whole run.
    """


def _normalize_lead_genotype(lead_lf: pl.LazyFrame) -> pl.LazyFrame:
    """Put a lead table's `genotype` in the representation `weights.parquet` already uses.

    `weights.parquet` stores a genotype as `List(Utf8)`, but the 0.4 table families
    (`pharm_variants` and friends) are materialized verbatim from their authored CSV and keep the
    authored string, e.g. `"G/G"`. The VCF side is always `List(Utf8)`
    (`io._compute_genotype_expr`), so joining a 0.4 family straight to it raises
    `SchemaError: datatypes of join keys don't match`.

    This mirrors the compiler's own `_split_genotype` exactly — split on `/` or `|`, drop empty
    fragments, **do not sort** — so a 0.4 table reaches the join in the same shape the compiler
    would have given the same alleles in `weights.parquet`. Sorting here would be a second,
    divergent convention, and on a phased genotype it would destroy information: the format's
    grammar requires an unphased `A/G` to be sorted already and holds a phased `A|G` in
    *homolog order*, which `weights.parquet` preserves (phase itself travels in its own `phased`
    column). Sorting would make `G|A` and `A|G` one key and manufacture a match the module never
    stated.

    Note the VCF side sorts unconditionally, so a phased authored genotype in non-sorted order
    matches nothing — the same as for a weights-led module, which is the point: this function
    removes a representation difference, it does not invent matching semantics.

    The Python twin for a row already read out of a parquet is `report_logic._genotype_alleles`.
    """
    schema = lead_lf.collect_schema()
    if "genotype" not in schema.names() or schema["genotype"] != pl.String:
        return lead_lf
    return lead_lf.with_columns(
        pl.col("genotype")
        .str.replace_all(r"\|", "/")
        .str.split("/")
        .list.eval(pl.element().filter(pl.element().str.len_chars() > 0))
        .alias("genotype")
    )


def _normalize_vcf_contigs(vcf_lf: pl.LazyFrame) -> pl.LazyFrame:
    """Fold the VCF's contig spellings onto the ones a module writes.

    Stripping a leading `chr` is not enough, and the gap is silent. Real GRCh38 files split on the
    mitochondrion: Ensembl-style writes `MT`, while the analysis set most pipelines align against
    (hs38DH) writes `chrM`, which our strip turned into `M` — a contig no module has, so **every
    mitochondrial annotation was dropped without a word**. One of the three samples in this repo is
    exactly that case, and `heteroplasmy` is an entire 0.4 table family about mtDNA.

    `just_dna_format.vrs.normalize_chrom` is the format's own folding (it is what mints VRS ids),
    so using it is what keeps our spelling and the module's identical by construction rather than by
    a rule we maintain. It is total — a scaffold or an HLA contig comes back unchanged rather than
    raising — so unmatched contigs simply stay unmatched, as they should.

    Mapped over the *distinct* contigs (a few thousand at most) and applied as one vectorized
    replace, rather than a per-row Python call over millions of variants.
    """
    if "chrom" not in vcf_lf.collect_schema().names():
        return vcf_lf
    contigs = vcf_lf.select(pl.col("chrom").unique()).collect().to_series().to_list()
    mapping = {
        contig: normalize_chrom(contig)
        for contig in contigs
        if contig is not None and normalize_chrom(contig) != contig
    }
    if not mapping:
        return vcf_lf
    return vcf_lf.with_columns(pl.col("chrom").replace(mapping))


# VCF §1.6.1.3: ID is a *semicolon-separated list* of identifiers, so one record may legitimately
# carry `rs123;rs456`. The authored side names exactly one variant per row (`validate_rsid`), so the
# split belongs to the consumer — and nothing in the format says so, which is why this is spelled
# out here (just-dna-format ROADMAP RM64).
_VCF_ID_SEP: str = ";"
# The column the rsid join actually keys on. Held apart from `rsid` so the output parquet keeps the
# record's ID verbatim rather than whichever member happened to match.
_RSID_KEY: str = "_rsid_join_key"


def _vcf_rsid_join_keys(vcf_lf: pl.LazyFrame) -> pl.LazyFrame:
    """Add one row per identifier a VCF record carries, keyed in `_RSID_KEY`.

    A no-op in row count for the usual single-ID record, and it keeps a null ID as one null row
    rather than dropping it.
    """
    # `empty_as_null=True` is pinned rather than left to the default, which flips in Polars 2.0:
    # an identifier-less record must survive as one null-keyed row, never be dropped from the VCF.
    return vcf_lf.with_columns(
        pl.col("rsid").str.split(_VCF_ID_SEP).alias(_RSID_KEY)
    ).explode(_RSID_KEY, empty_as_null=True)


def _vcf_has_rsids(vcf_lf: pl.LazyFrame) -> bool:
    """Whether a prepared VCF carries any rsID at all.

    An rsid join against a VCF whose ID column is empty throughout matches nothing, and the run
    otherwise reports success with zero annotations — indistinguishable from a genome that simply
    carries none of the module's variants.
    """
    if "rsid" not in vcf_lf.collect_schema().names():
        return False
    return bool(
        vcf_lf.select(
            (pl.col("rsid").is_not_null() & pl.col("rsid").str.starts_with("rs")).any()
        )
        .collect()
        .item()
    )


def _unmatchable_phased_rows(lead_lf: pl.LazyFrame) -> tuple[int, int]:
    """`(phased rows, phased rows that can never match)` in a lead table, before normalization.

    **Call this on the raw table**: `_normalize_lead_genotype` folds `|` into `/`, so by the time a
    genotype is in the VCF's representation there is nothing left to detect.

    Why the second number exists. The VCF side sorts a genotype unconditionally
    (`io._compute_genotype_expr`) and the module side deliberately does not — sorting there would
    fold `A|G` and `G|A` into one key and manufacture a match the module never stated. Both rules
    are right on their own and their consequence is that an authored genotype held in *homolog*
    order rather than sorted order matches nothing, in either ordering, with no error. A curator
    who correctly recorded phase gets the same result as one who authored a nonexistent variant.

    So we do not sort, and we do not drop the row either — a phased genotype that happens to be in
    sorted order does match, and its phase is simply ignored by a join that has none to compare
    against. What we refuse to do is stay quiet: the caller logs both counts, which is the "refuse
    loudly" half of the choice just-module-creator put to us on 2026-08-20.

    Two shapes carry phase. A 0.4 family keeps the authored string, where `|` is the marker; a
    weights-led module has already been split to `List(Utf8)` at compile time and states phase in
    its own `phased` column. Neither is present on every module, so both are optional and a table
    with no phase information at all returns `(0, 0)`.
    """
    schema = lead_lf.collect_schema()
    names = schema.names()
    if "genotype" not in names:
        return (0, 0)

    if schema["genotype"] == pl.String:
        alleles = pl.col("genotype").str.split("|")
        is_phased = pl.col("genotype").str.contains(r"\|", literal=False)
    elif "phased" in names:
        alleles = pl.col("genotype")
        is_phased = pl.col("phased").fill_null(False)
    else:
        return (0, 0)

    # Compare as joined strings rather than as lists: list equality is not uniformly supported
    # across polars versions and this reads the same either way.
    unsorted = alleles.list.join(",") != alleles.list.sort().list.join(",")
    counts = (
        lead_lf.select(
            is_phased.sum().alias("phased"),
            (is_phased & unsorted).sum().alias("unmatchable"),
        )
        .collect()
        .row(0)
    )
    return (int(counts[0] or 0), int(counts[1] or 0))


def _lead_join_strategy(lead_lf: pl.LazyFrame) -> tuple[str, str]:
    """How a module's lead table can be joined to a VCF, and why — `(strategy, reason)`.

    Classified by the schema the table actually has, not by its family name: ten families exist
    today and the format keeps adding them, so a name-keyed switch would need editing every
    release while a schema-keyed check absorbs new families for free.

    - `position` — `chrom`/`start`/`genotype` all exist *and* at least one row carries both
      coordinates. A table typed with coordinates but null throughout is not positionally
      joinable, and treating it as if it were annotates nothing instead of erroring. Both halves
      are tested because a partially filled table — `chrom` placed, `start` still null — joins to
      nothing just as surely as an empty one.
    - `rsid` — no usable coordinates, but `rsid` + `genotype` are there.
    - `unsupported` — neither. `diplotypes`, `pgs`, `allele_function` and the binning families
      carry no per-variant key at all; the caller skips them with the reason recorded rather than
      dying on a `ColumnNotFoundError`.

    **Every strategy names the columns its join actually reads, `genotype` included.** Testing
    only `{chrom, start}` for `position` was not a smaller version of the same check: a
    `haplotypes`-led module carries coordinates and states one `allele` per row rather than a
    diploid `genotype`, so it was classified `position` and then died at collect time on a
    `ColumnNotFoundError` — an unhandled crash instead of the recorded skip a module we cannot
    join is supposed to get. Reproduced on a compiled `apoe_epsilon`. Reported by
    just-module-creator, 2026-08-20.

    **On coordinates and the 0.4 families.** This probes *values*, not family names, which is why
    it needed no change when format 0.6 landed RM43: since then the compiler joins
    `resolution.csv` onto `pharm_variants` / `haplotypes` / `heteroplasmy` as well as
    `weights.parquet`, so a 0.6-compiled PGx module carries real coordinates and gets the position
    join, while every module published before that carries `chrom` null throughout and correctly
    falls back to rsid. Measured on the shipped 0.5 `pharmgkb`: 0 of 1482 rows placed. The manifest
    publishes `positional_rows` / `positional_rows_placed` to state the same thing without opening
    the parquet; we do not read them here because the value probe already answers it for artifacts
    of every generation, including the ones with no manifest at all.
    """
    schema = set(lead_lf.collect_schema().names())
    if {"chrom", "start", "genotype"}.issubset(schema) and bool(
        lead_lf.select(
            (pl.col("chrom").is_not_null() & pl.col("start").is_not_null()).any()
        )
        .collect()
        .item()
    ):
        return "position", "lead table carries coordinates"
    if {"rsid", "genotype"}.issubset(schema):
        return "rsid", "lead table carries no coordinates; joining on rsid + genotype instead"
    missing = sorted(({"rsid", "genotype"} - schema) or ({"chrom", "start", "genotype"} - schema))
    return "unsupported", (
        "lead table has no populated coordinates and no rsid + genotype to fall back on "
        f"(missing: {', '.join(missing)})"
    )


#: Chromosomes a person or an animal can have one copy of. A file writes such a call as one letter (`1`) or as two
#: equal ones (`1/1`), and a module as either: our X rows hold two letters, our mitochondrial rows one.
_ONE_COPY_CONTIGS = ("X", "Y", "MT")


def _as_module_writes_one_copy(vcf_lf: pl.LazyFrame, weights_lf: pl.LazyFrame, keys: list[str]) -> pl.LazyFrame:
    """The sample's one-copy calls in the number of letters the module writes at the same place.

    `A` and `A/A` on X, Y or MT are one statement, but the joins compare the genotype lists whole, so a man's
    `1` on X met no row of any module, and a mitochondrial `1/1` none that holds one letter (just-dna-curation's
    module seat, 2026-12-29). Only the `genotype` compared and shown is written the module's way; the file's own
    `GT` stays beside it. Left as it is: a call with a copy missing (`./1`), two different letters, any other
    chromosome, and a letter the module writes both ways at one place, where the file's own form finds its row.
    """
    one_letter = pl.col("genotype").list.n_unique() == 1
    authored = (
        weights_lf.filter(one_letter & pl.all_horizontal(pl.col(k).is_not_null() for k in keys))
        .group_by(*keys, pl.col("genotype").list.first().alias("_copy_letter"))
        .agg(pl.col("genotype").unique().alias("_authored"))
        .filter(pl.col("_authored").list.len() == 1)
        .select(*keys, "_copy_letter", pl.col("_authored").list.first())
    )
    eligible = (
        pl.col("chrom").is_in(_ONE_COPY_CONTIGS) & one_letter & ~no_complete_genotype_expr(vcf_lf.collect_schema())
    ).fill_null(False)
    return (
        vcf_lf.with_columns(pl.when(eligible).then(pl.col("genotype").list.first()).alias("_copy_letter"))
        .join(authored, on=[*keys, "_copy_letter"], how="left")
        .with_columns(pl.coalesce("_authored", "genotype").alias("genotype"))
        .drop("_copy_letter", "_authored")
    )


def _reference_as_module_spells(vcf_lf: pl.LazyFrame, weights_lf: pl.LazyFrame) -> pl.LazyFrame:
    """The sample's reference calls in the module's spelling of the reference, where the file's is longer.

    A file may state a place under another change than the module tests: `CAATT>C 0/0` where the module reads
    `CA>C` (a dog's FGA, 24 public dogs, just-dna-curation's model reviewer, 2027-01-02). The call says the animal
    has the reference letters over the whole of `CAATT`, so over `CA` too, yet the joins compare the letters whole
    and `CAATT/CAATT` met no row: the page said the module describes only other versions of a place whose
    reference genotype it does describe. Such a call takes the module's `ref` and is written in its letters, as
    many as the file wrote. Only a call whose every letter is the file's reference, whose `ref` begins with the
    module's shorter one, at a place where the module authors the reference genotype and no row under the file's
    own `ref`; of several shorter spellings the longest is taken. A call that carries the file's other change
    (`C/CAATT`) is left as it is: a different change, which matches nothing.
    """
    vcf_schema = vcf_lf.collect_schema()
    weight_names = weights_lf.collect_schema().names()
    if not {"chrom", "start", "ref", "genotype"} <= set(vcf_schema.names()) or not {"chrom", "start", "ref", "genotype"} <= set(weight_names):
        return vcf_lf
    letters = pl.col("genotype").list
    is_reference = ((letters.len() > 0) & (letters.n_unique() == 1) & (letters.first() == pl.col("ref"))).fill_null(False)
    placed = weights_lf.filter(pl.col("chrom").is_not_null() & pl.col("start").is_not_null() & pl.col("ref").is_not_null())
    authored = placed.filter(is_reference).select("chrom", "start", _module_ref="ref").unique()
    own = placed.select("chrom", "start", "ref").unique()
    mapping = (
        vcf_lf.filter(is_reference).select("chrom", "start", "ref").unique()
        .join(own, on=["chrom", "start", "ref"], how="anti")
        .join(authored, on=["chrom", "start"])
        .filter((pl.col("ref").str.len_chars() > pl.col("_module_ref").str.len_chars())
                & pl.col("ref").str.starts_with(pl.col("_module_ref")))
        .collect()
        .sort("chrom", "start", "ref", pl.col("_module_ref").str.len_chars(), "_module_ref", descending=[False, False, False, True, False])
        .unique(["chrom", "start", "ref"], keep="first", maintain_order=True)
    )
    if mapping.is_empty():
        return vcf_lf
    respelled = pl.col("_module_ref").is_not_null() & is_reference
    return (
        vcf_lf.join(mapping.lazy(), on=["chrom", "start", "ref"], how="left")
        .with_columns(
            pl.when(respelled).then(pl.col("_module_ref").repeat_by(letters.len())).otherwise(pl.col("genotype")).alias("genotype"),
            pl.when(respelled).then(pl.col("_module_ref")).otherwise(pl.col("ref")).alias("ref"),
        )
        .drop("_module_ref")
    )


def _covered_reference_rows(annotated_lf: pl.LazyFrame, module_name: str) -> pl.DataFrame:
    """The matched reference rows (`chrom`, `start`, `ref`, `genotype`) that a wider matched reference row already states.

    A module may read one place both ways a file can write it: `G>T` alone, and `GA>TA,T` with the deletion beside
    it (a cat's FGF5). A file that writes `G>T 0/0` and `GA>G 0/0` as two records matches both, and one absence
    was shown and counted twice. The narrower row goes only when the wider one is about the same change: its `ref`
    begins with the narrower `ref`, and its alternates hold each of the narrower row's, spelled in the longer `ref`.
    A deletion and a single change that merely start at one base are two findings, and both stay.
    """
    names = annotated_lf.collect_schema().names()
    if "alts" not in names:
        return pl.DataFrame(schema={"chrom": pl.String, "start": pl.Int64, "ref": pl.String, "genotype": pl.List(pl.String)})
    letters = pl.col("genotype").list
    rows = (
        annotated_lf.filter(pl.col("alts").is_not_null() & pl.col(f"ref_{module_name}").is_not_null()
                            & (letters.n_unique() == 1) & (letters.first() == pl.col("ref")))
        .select("chrom", "start", "ref", "genotype", "alts").unique().collect()
    )
    wide = rows.select("chrom", "start", wide_ref="ref", wide_alts="alts")
    pairs = rows.join(wide, on=["chrom", "start"]).filter(
        (pl.col("wide_ref").str.len_chars() > pl.col("ref").str.len_chars())
        & pl.col("wide_ref").str.starts_with(pl.col("ref"))
    )
    covered = [
        all(alt + wide_ref[len(ref):] in wide_alts for alt in alts)
        for ref, alts, wide_ref, wide_alts in pairs.select("ref", "alts", "wide_ref", "wide_alts").iter_rows()
    ]
    return pairs.filter(pl.Series(covered, dtype=pl.Boolean)).select("chrom", "start", "ref", "genotype").unique()


def annotate_vcf_with_module_weights(
    vcf_lf: pl.LazyFrame,
    module_name: str,
    output_path: Path,
    compression: str = "zstd",
    join_on: str = "position",
    module_info: Optional[ModuleInfo] = None,
    restoration: Optional[RestorationContext] = None,
    respellings: Optional[Respellings] = None,
) -> tuple[Path, int, dict[str, int]]:
    """
    Annotate VCF variants with a module's weights table.
    
    Supports two join strategies:
    - "position": Join on chrom + start + ref + alt, then filter by genotype (default)
    - "rsid": Join on rsid + genotype (requires VCF to have rsids)
    
    Uses streaming sink_parquet for memory efficiency.
    
    Args:
        vcf_lf: Prepared VCF LazyFrame with genotype column
        module_name: Name of the annotator module (e.g., "longevitymap")
        output_path: Where to write the output parquet
        compression: Parquet compression (default: zstd)
        join_on: Join strategy - "position" or "rsid"
        module_info: Optional ModuleInfo for the module
        restoration: Sample-side inputs for reference-genotype restoration. When given (and the
            callset is variant-only), the module's authored hom-ref rows at sites the callset never
            emitted are appended, marked ``genotype_evidence="restored_hom_ref"``. See
            ``restoration`` for why this is the annotator's call and not the module's.
        respellings: The sample's indel records that are one of this module's indel sites under another
            spelling (`indel_spelling.find_respellings`), when the caller has already looked (the run does,
            with the quality-dropped records beside the passing ones); looked for here when not given.

    Returns:
        Tuple of (output_path, num_matched_variants, restoration_stats).

        **The count is matched rows, not written rows.** A position join keeps every unmatched VCF
        row (the report needs them to distinguish "probed and did not match" from "never looked"), so
        the parquet's height is a *positions probed* number. Reporting it as "variants annotated"
        made `total_variants_annotated` read 567 against a real 259 on a WGS genome, and told the
        user "cancer: 29 variants" for a module that annotated none of them.
    """
    with start_action(action_type="annotate_with_module_weights", module=module_name, join_on=join_on) as action:
        # Load the module's lead table (lazy) — weights for most modules, pharm_variants for a
        # pharmacogenomics one — and put its genotype in the VCF's representation before any join.
        weights_lf = scan_module_table(module_name, ModuleTable.LEAD, module_info=module_info)

        # Before normalization, while `|` is still there to see: an authored genotype in homolog
        # order cannot match a VCF genotype the reader sorted, and would otherwise report as an
        # ordinary miss. Say so rather than letting a curated row vanish quietly.
        phased_rows, unmatchable_phased = _unmatchable_phased_rows(weights_lf)
        if unmatchable_phased:
            action.log(
                message_type="warning",
                step="phased_rows_cannot_match",
                module=module_name,
                num_phased=phased_rows,
                num_unmatchable=unmatchable_phased,
                reason=(
                    "the module states these genotypes in homolog order and the VCF side is "
                    "sorted, so they can match in neither ordering; sorting the module side "
                    "would instead manufacture matches it never stated"
                ),
            )

        weights_lf = _normalize_lead_genotype(weights_lf)

        # A position join needs coordinates, and whether a 0.4-family table has them depends on
        # when it was compiled: before format 0.6 the compiler applied resolution.csv to
        # weights.parquet alone, so a pharm_variants-led module reached us with chrom/start null on
        # every row; since 0.6 (RM43) it fills them from the same table and such a module qualifies
        # for the position join. `_lead_join_strategy` probes the values rather than the family
        # name, so both generations are classified correctly. Fall back to rsid rather than
        # silently annotating zero variants, and stop outright when there is nothing to fall back on.
        strategy, reason = _lead_join_strategy(weights_lf)
        if strategy == "unsupported":
            raise UnsupportedLeadTable(f"{module_name}: {reason}")
        if join_on == "position" and strategy == "rsid":
            action.log(
                message_type="info",
                step="join_strategy_downgraded",
                module=module_name,
                reason=reason,
            )
            join_on = "rsid"

        if join_on == "rsid":
            # Join on rsid + genotype (requires VCF to have rsids)
            #
            # A VCF whose ID column is empty throughout — DeepVariant output among others — matches
            # such a module on nothing at all. That is an *unassessable pairing*, not a biological
            # zero: the same variant may be present at its coordinate while the VCF simply omits its
            # dbSNP identifier. Stop before writing an empty parquet so the manifest/report can say
            # why this module was not evaluated instead of claiming that it found no variants.
            if not _vcf_has_rsids(vcf_lf):
                reason = (
                    "the module exposes only rsid + genotype join keys, but this VCF carries no "
                    "rsIDs. Recompile the module with coordinate resolution (just-dna-compiler "
                    ">=0.6) or use an ID-populated VCF"
                )
                action.log(
                    message_type="info",
                    step="vcf_has_no_rsids",
                    module=module_name,
                    reason=reason,
                )
                raise UnsupportedLeadTable(f"{module_name}: {reason}")

            # Key on each identifier the record carries, not on the raw ID cell (RM64).
            vcf_keyed = _vcf_rsid_join_keys(vcf_lf)
            module_rsids = weights_lf.select(pl.col("rsid").alias(_RSID_KEY)).unique()
            vcf_filtered = vcf_keyed.join(module_rsids, on=_RSID_KEY, how="semi")
            vcf_filtered = _as_module_writes_one_copy(
                vcf_filtered, weights_lf.with_columns(pl.col("rsid").alias(_RSID_KEY)), [_RSID_KEY]
            )

            annotated_lf = vcf_filtered.join(
                weights_lf,
                left_on=[_RSID_KEY, "genotype"],
                right_on=["rsid", "genotype"],
                how="left",
                suffix=f"_{module_name}"
            ).drop(_RSID_KEY)
            # The rsID and genotype say which letters, not which event: a deletion row and an SNV under one
            # rsID can spell the same genotype. Where the module states a `ref`, the record's must agree, as
            # on the position join (the compiler team's note on format 0.14, 2026-12-24: without it a person
            # lacking a deletion can read as carrying two copies). A table that states no `ref` joins as before.
            module_ref = f"ref_{module_name}"
            if module_ref in annotated_lf.collect_schema().names():
                ref_agrees = pl.col(module_ref).is_null() | (pl.col(module_ref) == pl.col("ref"))
                discarded = annotated_lf.filter(~ref_agrees).select(pl.len()).collect().item()
                if discarded:
                    action.log(
                        message_type="info",
                        step="ref_mismatch_discarded",
                        module=module_name,
                        num_discarded=discarded,
                        reason="matched rsID and genotype but the module states a different ref allele",
                    )
                annotated_lf = annotated_lf.filter(ref_agrees)
        else:
            # Join on position (chrom, start) + genotype
            # HF modules use 'start' for position, VCF also uses 'start' after polars-bio parsing

            # The HF weights table has: chrom, start, ref, alts (list), genotype (list)
            # VCF has: chrom, start, ref, alt (string), genotype (list)

            # First, get position keys from module
            module_positions = weights_lf.select(["chrom", "start"]).unique()

            # An indel inside a repeat has several valid spellings, and a join on position and `ref` sees
            # one of them: the dog's ABCB1 deletion written `14:13726595 TATCT>T` never met the module's
            # left-aligned `14:13726593 GCTAT>G`, and its carrier read as not listed. The sample's indel
            # records shown to be a module indel site's event (`indel_spelling`, the phenotype caller's
            # definition) are read at the module's position too, in its spelling, the file's own kept in
            # `FILE_SPELLING_COLUMNS`. Only those few records are collected; the frame stays lazy.
            if respellings is None:
                respellings = find_respellings(vcf_lf, weights_lf)
            if respellings.respelled is not None or respellings.refused.height:
                action.log(
                    message_type="info",
                    step="indel_respellings",
                    module=module_name,
                    respelled=respellings.respelled_sites.height,
                    refused=respellings.refused.height,
                    set_aside=respellings.set_aside.height,
                )
            vcf_read = with_respellings(vcf_lf, respellings)

            # Semi-join to filter VCF to only positions in module
            vcf_filtered = vcf_read.join(
                module_positions,
                on=["chrom", "start"],
                how="semi"
            )
            vcf_filtered = _reference_as_module_spells(vcf_filtered, weights_lf)
            vcf_filtered = _as_module_writes_one_copy(vcf_filtered, weights_lf, ["chrom", "start"])

            # Join on position + genotype. The genotype lists hold allele *strings*, not GT
            # indices, so matching them already requires the alleles themselves to agree — but
            # only for the alleles the sample carries. The module's `ref` used to be dropped
            # outright to avoid a name collision, which left nothing to catch two different
            # representations of the same locus (indel left-alignment above all). Keep it under
            # the suffix and require agreement where the module states one.
            annotated_lf = vcf_filtered.join(
                weights_lf,
                on=["chrom", "start", "genotype"],
                how="left",
                suffix=f"_{module_name}"
            )
            module_ref = f"ref_{module_name}"
            ref_agrees = pl.col(module_ref).is_null() | (pl.col(module_ref) == pl.col("ref"))
            # A left join keeps unmatched VCF rows with every module column null; those carry a
            # null module ref and survive, which is what `report_logic._annotated_rows` expects.
            #
            # String equality is the right test *here*, though it is the wrong test in general —
            # one indel has several valid spellings, which is what `just_dna_format.alleles`
            # (`parsimony_reduce` / `event_profile`) exists to compare. It is sufficient on the set
            # this filter can actually see: for a row to reach it, the genotype allele lists already
            # matched, so a differing `ref` means the genotype was hom-alt and only the ALT strings
            # coincided — and then the two records delete different numbers of bases, which is a
            # *positive* contradiction under that algebra rather than a spelling difference. Checked
            # against it on every real discard; see `TestPositionJoinRequiresRefAgreement`.
            #
            # Costs one extra pass over a frame the semi-join has already made small.
            discarded = (
                annotated_lf.filter(~ref_agrees).select(pl.len()).collect().item()
            )
            if discarded:
                action.log(
                    message_type="info",
                    step="ref_mismatch_discarded",
                    module=module_name,
                    num_discarded=discarded,
                    reason=(
                        "matched position and genotype but the module states a different ref "
                        "allele — a different variant whose ALT string happens to coincide"
                    ),
                )
            annotated_lf = annotated_lf.filter(ref_agrees)
            covered = _covered_reference_rows(annotated_lf, module_name)
            if covered.height:
                action.log(message_type="info", step="reference_rows_covered", module=module_name, num_covered=covered.height)
                annotated_lf = annotated_lf.join(covered.lazy(), on=covered.columns, how="anti")

        # Mark every row the caller actually supplied, so the restored rows appended below are
        # distinguishable from them in the parquet itself and not only in the report.
        annotated_lf = annotated_lf.with_columns(
            pl.lit(EVIDENCE_CALLED).alias(EVIDENCE_COLUMN)
        )

        restoration_stats: dict[str, int] = {}
        if restoration is not None:
            # A site whose event the file writes under another spelling was seen by the caller: never
            # restored as reference, whether the record was read, refused or set aside by the filter.
            extra, restoration_stats = restored_rows(
                vcf_lf, weights_lf, module_name, restoration,
                seen_elsewhere=respellings.sites if respellings is not None else None,
            )
            if extra is not None:
                annotated_lf = pl.concat([annotated_lf, extra], how="diagonal_relaxed")
                action.log(
                    message_type="info",
                    step="hom_ref_restored",
                    module=module_name,
                    **restoration_stats,
                )

        # A total-order sort before the streaming sink, for determinism. `sink_parquet` runs the
        # streaming engine, which emits a left join's rows in a **non-deterministic multiset** — two
        # identical runs of `longevitymap` on one genome produced different `qual`/`conclusion`
        # multisets and a different rendered report each time, because a poly-effect module fans one
        # position into several rows and the streaming join's morsel emission is not stable. A sort is
        # a pipeline barrier: it forces the join to complete before emitting, which both stabilises the
        # multiset and gives the report a deterministic row order — without materialising the frame
        # into memory the way `collect()` would (the point of streaming for a large module). `genotype`
        # is a List, so it is stringified into a throwaway key for the sort; every other key is used
        # only where the column is present (the rsid- and position-join paths carry different columns).
        # The keys must reach the lead family's row identity or ties stay unordered: a `pharm_variants`
        # row is one `(variant_key, drug, genotype, phenotype_category, annotation_id)` (the format's
        # `PharmVariantRow` key), and without the last three, pharmgkb's rows for one call differing
        # only by drug came out in a different order on every run.
        sort_keys = ["chrom", "start", "_genotype_sort_key"]
        for optional in (
            "variant_key", "weight", "conclusion", "priority", EVIDENCE_COLUMN,
            "drug", "phenotype_category", "annotation_id",
        ):
            if optional in annotated_lf.collect_schema().names():
                sort_keys.append(optional)
        annotated_lf = (
            annotated_lf.with_columns(
                pl.col("genotype").list.join("/").alias("_genotype_sort_key")
            )
            .sort(sort_keys, nulls_last=True)
            .drop("_genotype_sort_key")
        )

        # Write to parquet using streaming
        output_path.parent.mkdir(parents=True, exist_ok=True)
        annotated_lf.sink_parquet(output_path, compression=compression)

        # Two numbers, because they answer different questions and conflating them is how a module
        # that annotated nothing reported 29 variants. `written` is what the parquet holds — the
        # position join keeps unmatched rows on purpose. `matched` is what was actually annotated,
        # detected the same way `report_logic._annotated_rows` detects it.
        written_lf = pl.scan_parquet(output_path)
        num_written = written_lf.select(pl.len()).collect().item()
        num_matched = (
            written_lf.filter(pl.col("module").is_not_null()).select(pl.len()).collect().item()
            if "module" in written_lf.collect_schema().names()
            else num_written
        )

        action.log(
            message_type="info",
            step="weights_annotation_complete",
            module=module_name,
            num_matched=num_matched,
            num_written=num_written,
            join_on=join_on,
            output_path=str(output_path)
        )

        return output_path, num_matched, restoration_stats


def download_file(url: str, output_path: Path) -> Path:
    """Download a file from a URL or HuggingFace, or copy it when it is already on this disk.

    The local branch is not a Windows fix — it closes a gap on every platform. A locally
    registered module (a registry install or a local compile) states a filesystem path for its
    logo and metadata, and with only the `hf://` and http(s) branches below such a URL fell
    through to `requests.get`, which has no adapter for a path and none for `file://` either. The
    caller catches and warns, so every local module quietly lost its logo and its metadata.
    """
    import requests

    # Already on this filesystem: copy rather than fetch.
    local_source = local_module_path(url)
    if local_source is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(local_source, output_path)
        return output_path

    # hf:// protocol handling
    if url.startswith("hf://"):
        from huggingface_hub import hf_hub_download, get_token
        
        # hf://datasets/owner/repo/data/module/file -> owner/repo, data/module/file
        # HuggingFace repo IDs are "owner/repo", so we need BOTH parts
        remainder = url.replace("hf://datasets/", "")
        parts = remainder.split("/")
        
        # Take first TWO parts for repo_id (owner/repo format)
        repo_id = f"{parts[0]}/{parts[1]}"
        
        # Everything after owner/repo is the file path
        subpath = "/".join(parts[2:])
        
        # Get token to access private repos (if logged in)
        token = get_token()
        
        downloaded_path = hf_hub_download(
            repo_id=repo_id,
            filename=subpath,
            repo_type="dataset",
            token=token,
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(downloaded_path, output_path)
        return output_path
    
    # Zenodo URL handling
    if "zenodo.org/record" in url or "zenodo.org/api/records" in url:
        # If it's a record URL but not a direct content link, we might need to resolve it
        if "content" not in url and "/files/" in url:
             # Already a file link, might work directly or need /content
             pass
    
    # Regular URL handling
    response = requests.get(url, stream=True)
    response.raise_for_status()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "wb") as f:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)
    return output_path


def _phenotype_status_counts(phenotypes_path: Path) -> dict[str, int]:
    """Count phenotype calls by status from a written `{module}_phenotypes.parquet`.

    Returns e.g. `{"called": 1, "ambiguous": 0, ...}` — one entry per status present. Best-effort: an
    unreadable or absent parquet returns an empty dict, since the file was just written and a failure
    to re-read it should not sink a completed run.
    """
    if not phenotypes_path.exists():
        return {}
    frame = pl.read_parquet(phenotypes_path)
    if frame.height == 0 or "status" not in frame.columns:
        return {}
    counts = frame.group_by("status").len()
    return {row["status"]: int(row["len"]) for row in counts.iter_rows(named=True)}


def _evaluate_side_model(
    logger: Any,
    vcf_lf: pl.LazyFrame,
    module_name: str,
    info: ModuleInfo,
    restoration: RestorationContext,
    output_dir: Path,
    sex: Optional[str],
    module_output: ModuleOutputMapping,
    model_predictions: dict[str, dict[str, int]],
    skipped: dict[str, str],
    failed: dict[str, str],
) -> int:
    """Evaluate the prediction model a module carries beside its own lead table (RM24); returns models predicted.

    The module's own rows or pairs stand whatever happens here, so the model's outcome is recorded under
    ``"<module> (prediction model)"``: ``failed`` when the caller raised, ``skipped`` when the module ships
    ``model_terms`` without the ``meta`` table that states each model's link (nothing can be evaluated, and
    saying nothing would read as "this module has no model").
    """
    key = f"{module_name} (prediction model)"
    if info.model_terms_url is None:
        return 0
    if not has_prediction_model(info):
        skipped[key] = (
            "the module carries a prediction model's terms (model_terms) without its meta table, which states "
            "each model's link and outcomes; the table may have failed to attest"
        )
        logger.warning(f"  Skipping the prediction model of {module_name}: {skipped[key]}")
        return 0
    model_path = output_dir / f"{module_name}_model.parquet"
    try:
        model_path, n_predicted = call_model_module(vcf_lf, module_name, info, restoration, model_path, sex=sex)
    except Exception as exc:
        failed[key] = f"{type(exc).__name__}: {exc}"
        logger.error(f"  Failed to evaluate the prediction model of {module_name}: {exc}")
        return 0
    module_output.model_path = str(model_path)
    model_predictions[module_name] = prediction_status_counts(model_path)
    logger.info(f"  {module_name}: {n_predicted} model(s) predicted")
    return n_predicted


def _title(module_name: str, info: ModuleInfo) -> str:
    """The module's own title, as the page's list of modules has it: a store module's install key is no name to read."""
    try:
        own = manifest_display(local_module_dir(info)).get("title")
    except (ValueError, OSError):       # a manifest that cannot be read costs its title, never the run
        own = None
    return own or get_module_meta(module_name).title


def annotate_vcf_with_all_modules(
    logger,
    vcf_path: Path,
    config: HfModuleAnnotationConfig,
    user_name: str,
    sample_name: Optional[str] = None,
    normalized_parquet_path: Optional[Path] = None,
) -> tuple[AnnotationManifest, dict]:
    """
    Annotate VCF with all selected HF modules.

    Produces one parquet per module, `{module}_weights.parquet`, holding the VCF joined to that
    module's *lead* table. The name says weights because every downstream consumer globs for it;
    which family actually led is recorded as `lead_table` on the manifest entry, so a
    `pharm_variants`-led module is not silently read as a weights one.

    A module that cannot be annotated does not take the others down with it: an unjoinable lead
    family is skipped and a failing one is recorded, both with their reason, and the run continues.

    Args:
        logger: Logger instance
        vcf_path: Path to input VCF (for manifest metadata and the default sample name; never read)
        config: HfModuleAnnotationConfig with module selection
        user_name: User identifier for output organization
        sample_name: Optional sample name
        normalized_parquet_path: The user_vcf_normalized parquet; required, a missing one raises
            FileNotFoundError.
        
    Returns:
        Tuple of (AnnotationManifest, metadata_dict)
    """
    module_infos = MODULE_INFOS
    selected_names = config.get_modules()
    
    sample_name = sample_name or config.sample_name or vcf_path.stem
    
    # Determine output directory
    if config.output_dir:
        output_dir = Path(config.output_dir)
    else:
        output_dir = get_user_output_dir() / user_name / sample_name / "modules"
    
    output_dir.mkdir(parents=True, exist_ok=True)
    logger.info(f"Output directory: {output_dir}")
    logger.info(f"Annotating with modules: {selected_names}")
    
    with resource_tracker("Annotate VCF with HF Modules") as tracker:
        if normalized_parquet_path is None or not normalized_parquet_path.exists():
            raise FileNotFoundError(
                f"No normalized parquet for {vcf_path.name}: every annotation reads the quality-filtered "
                "user_vcf_normalized parquet, never the raw VCF. Normalize the sample first."
            )
        parquet_build = require_analysable(config.species, config.reference_genome, normalized_parquet_path.parent)
        # A module of another species, or of a species its manifest does not state, never runs on this sample.
        # Named by the caller, it refuses the run with the reason. In a run that names no modules (every
        # installed one, `annotate` without `-m`) it is left out by itself with that reason, as a module on
        # another build is: one installed dog module, or one manifest without a species, must not stop the rest.
        not_for_this_species: dict[str, str] = {}
        if config.modules is None:
            not_for_this_species = {name: why for name in selected_names if (why := species_refusal(config.species, [name]))}
            selected_names = [name for name in selected_names if name not in not_for_this_species]
        else:
            require_modules_fit(config.species, selected_names)
        logger.info(f"Using normalized parquet: {normalized_parquet_path}")
        vcf_lf = pl.scan_parquet(str(normalized_parquet_path))
        # What the quality filter dropped: emitted by the caller, so never restored (GitHub issue 39).
        filtered_out_lf: Optional[pl.LazyFrame] = None
        filtered_out_unknown = ""
        filtered_out_path = normalized_parquet_path.with_name(FILTERED_OUT_SITES_NAME)
        # A parquet normalized before the dropped records were kept has none: the page then says only that a
        # reading was set aside.
        dropped_calls_path = normalized_parquet_path.with_name(FILTERED_OUT_CALLS_NAME)
        dropped_calls_lf: Optional[pl.LazyFrame] = (
            _normalize_vcf_contigs(pl.scan_parquet(str(dropped_calls_path))) if dropped_calls_path.exists() else None
        )
        if filtered_out_path.exists():
            filtered_out_lf = _normalize_vcf_contigs(pl.scan_parquet(str(filtered_out_path)))
        else:
            filtered_out_unknown = (
                f"no {FILTERED_OUT_SITES_NAME} beside the normalized parquet, so the sites the "
                "quality filter dropped are unknown and an absent site cannot be told from a "
                "rejected call; normalize the sample again"
            )
        absence_refused = absence_refusal(normalized_parquet_path.with_name(VCF_FACET_NAME))
        # A chip export lists what the chip read, reference genotypes included: nothing is inferred beyond it.
        chip_refused = chip_refusal(normalized_parquet_path.with_name(VCF_FACET_NAME))

        # Fold contig spellings onto the module's once, here, rather than per module — and on both
        # inputs, since a normalized parquet written before this existed still carries `M` for the
        # mitochondrion.
        vcf_lf = _normalize_vcf_contigs(vcf_lf)

        # Sample-side inputs for reference-genotype restoration, computed once for all modules: the
        # callset's own (chrom, start) set is a 4.3M-row frame on a WGS genome and every module
        # would otherwise rebuild it.
        # Off for a sample of a species restoration is not built for, with the reason (human mask, human
        # thresholds); the mask is then never loaded.
        species_refused = capability_refusal(config.species, "restoration")
        restoration = build_restoration_context(
            vcf_lf, config.restoration_max_flank_bp, filtered_out_lf, filtered_out_unknown, absence_refused,
            species_refused, chip_refused,
        )
        logger.info(
            f"Reference-genotype restoration: "
            f"{'ON' if restoration.enabled else 'OFF'} — callset is "
            f"{restoration.mode.value} / {restoration.scope.value}; {restoration.scope_reason}"
            + (f" (flank <= {config.restoration_max_flank_bp:,} bp)" if restoration.enabled else "")
            + (f"; {restoration.filtered_out_unknown}" if restoration.filtered_out_unknown else "")
            + (f"; {restoration.absence_refused}" if restoration.absence_refused else "")
            + (f"; {restoration.species_refused}" if restoration.species_refused else "")
            + (f"; {restoration.chip_refused}" if restoration.chip_refused else "")
        )
        if restoration.enabled:
            logger.info(f"Restoration hard-region mask: {restoration.hard_regions_reason}")

        # Process each module
        module_outputs: list[ModuleOutputMapping] = []
        total_annotated = 0
        total_restored = 0
        skipped: dict[str, str] = dict(not_for_this_species)
        failed: dict[str, str] = {}
        restored_by_module: dict[str, int] = {}
        withheld_by_module: dict[str, int] = {}
        phenotype_calls: dict[str, dict[str, int]] = {}
        total_phenotypes_called = 0
        model_predictions: dict[str, dict[str, int]] = {}
        total_models_predicted = 0

        for place, module_name in enumerate(selected_names):
            logger.info(f"Processing module: {module_name}")
            info = module_infos[module_name]
            report_progress(place, len(selected_names), "modules", _title(module_name, info))
            # A side result an earlier run left (gene pairs, a prediction model) must not outlive a run that
            # fails to write its own: `get_results` reads whatever file is there, and a failure of the side
            # result is recorded under another key than the module's, so the old predictions read as this run's.
            for stale in (output_dir / f"{module_name}_phenotypes.parquet", output_dir / f"{module_name}_model.parquet"):
                stale.unlink(missing_ok=True)

            # A module on another assembly of the sample's species shares no coordinate with it, and nothing
            # here converts between them: left out with the reason, the other modules run.
            other_assembly = module_assembly_refusal(config.species, parquet_build, info.requirement.assembly)
            if other_assembly:
                skipped[module_name] = other_assembly
                logger.warning(f"  Skipping {module_name}: {other_assembly}")
                continue

            # Do the module's files match its own manifest (RM7)? Desk #92's default: a mismatch is
            # a warning on the module in the report, and the run goes on. Leaving the module out
            # instead is `skipped[module_name] = ...; continue` here.
            files_match, files_check = check_module_files(info)
            if files_match is False:
                logger.warning(
                    f"  {module_name}: files do not match the module's manifest: {files_check}"
                )

            # A compound-phenotype module (haplotypes + a combiner) is a different kind of
            # annotation: the diplotype caller reads a gene's sites together, where the weights
            # engine reads one position at a time. Dispatch on `module_kind` *before* the weights
            # call — the caller is reached only here, so a weights- or pharm-led module (even a mixed
            # one that also ships haplotypes) is untouched. This is the whole of the routing change.
            kind = module_kind(info)

            # A phenotype-shaped module that lost its combiner table (a `haplotypes` lead whose
            # `diplotypes`/activity attestation is incomplete — the "partial manifest" case) would
            # otherwise fall to the weights call and be skipped with a misleading "no coordinates"
            # reason. Say what actually happened.
            if kind == "unsupported" and info.haplotypes_url is not None:
                skipped[module_name] = (
                    "phenotype-shaped module (has a haplotypes table) but no usable combiner — needs "
                    "diplotypes, or both allele_function and activity_phenotype; the diplotypes/activity "
                    "table may have failed to attest"
                )
                logger.warning(f"  Skipping {module_name}: {skipped[module_name]}")
                continue

            # A directory holding only a haplotype's open positions (format 0.14): nothing defines the
            # haplotypes they belong to, so there is nothing to call.
            if kind == "unsupported" and info.lead_table == "haplotype_open_positions":
                skipped[module_name] = (
                    "the module holds only haplotype_open_positions, the positions a named gene version leaves "
                    "open, without the haplotypes table that defines those versions; the haplotypes table may "
                    "have failed to attest"
                )
                logger.warning(f"  Skipping {module_name}: {skipped[module_name]}")
                continue

            # A module led by a prediction model's terms that lost the table stating the model's link.
            if kind == "unsupported" and info.lead_table == "model_terms":
                skipped[module_name] = (
                    "prediction-model module (led by model_terms) without its meta table, which states each "
                    "model's link and outcomes; the table may have failed to attest"
                )
                logger.warning(f"  Skipping {module_name}: {skipped[module_name]}")
                continue

            # A prediction model (format 0.12 `model_terms`, RM24) is a third kind of result: allele counts at
            # a few positions weighted into a probability per outcome. `model_caller` evaluates it.
            if kind == "model":
                model_path = output_dir / f"{module_name}_model.parquet"
                try:
                    model_path, n_predicted = call_model_module(
                        vcf_lf, module_name, info, restoration, model_path, sex=config.sex
                    )
                except Exception as exc:
                    failed[module_name] = f"{type(exc).__name__}: {exc}"
                    logger.error(f"  Failed to evaluate the prediction model of {module_name}: {exc}")
                    continue
                model_predictions[module_name] = prediction_status_counts(model_path)
                total_models_predicted += n_predicted
                module_version, module_digest, module_weighting = read_module_provenance(info)
                module_outputs.append(
                    ModuleOutputMapping(
                        module=module_name,
                        lead_table=info.lead_table,
                        kind="model",
                        model_path=str(model_path),
                        version=module_version,
                        digest=module_digest,
                        weighting=module_weighting,
                        source_url=info.source_url or info.lead_url or None,
                        files_match=files_match,
                        files_check=files_check or None,
                    )
                )
                logger.info(
                    f"  {module_name}: {n_predicted} model(s) predicted "
                    f"({sum(model_predictions[module_name].values())} model(s) read)"
                )
                continue

            if kind == "phenotype":
                phenotypes_path = output_dir / f"{module_name}_phenotypes.parquet"
                try:
                    phenotypes_path, n_called = call_phenotype_module(
                        vcf_lf, module_name, info, restoration, phenotypes_path, dropped_calls_lf
                    )
                except Exception as exc:
                    failed[module_name] = f"{type(exc).__name__}: {exc}"
                    logger.error(f"  Failed to call phenotype module {module_name}: {exc}")
                    continue
                status_counts = _phenotype_status_counts(phenotypes_path)
                phenotype_calls[module_name] = status_counts
                total_phenotypes_called += n_called
                module_version, module_digest, module_weighting = read_module_provenance(info)
                module_outputs.append(
                    ModuleOutputMapping(
                        module=module_name,
                        lead_table=info.lead_table,
                        kind="phenotype",
                        phenotypes_path=str(phenotypes_path),
                        version=module_version,
                        digest=module_digest,
                        weighting=module_weighting,
                        source_url=info.source_url or info.lead_url or None,
                        files_match=files_match,
                        files_check=files_check or None,
                    )
                )
                logger.info(
                    f"  {module_name}: {n_called} phenotype(s) called "
                    f"({sum(status_counts.values())} gene(s) assessed)"
                )
                # A phenotype-led module may carry a prediction model beside its pairs: evaluated too, and
                # recorded under its own name when it cannot be, so it is never dropped without a word.
                total_models_predicted += _evaluate_side_model(
                    logger, vcf_lf, module_name, info, restoration, output_dir, config.sex,
                    module_outputs[-1], model_predictions, skipped, failed,
                )
                continue

            # Weights (genotype-specific) - main annotation.
            #
            # Modules are remote, user-selectable and third-party, so an artifact this engine
            # cannot join is a condition of normal operation rather than a bug to surface as a
            # crash — and one such module must not cost the user every other module's annotation.
            # Register the outcome here and let the caller decide what to say about it.
            weights_path = output_dir / f"{module_name}_weights.parquet"
            try:
                # Looked for once per module, here, so the same findings reach the join, restoration and
                # the count of positions read; the quality-dropped records are searched with the passing.
                respellings = find_respellings(
                    vcf_lf,
                    _normalize_lead_genotype(scan_module_table(module_name, ModuleTable.LEAD, module_info=info)),
                    dropped_calls_lf,
                )
                weights_path, num_weights, restore_stats = annotate_vcf_with_module_weights(
                    vcf_lf, module_name, weights_path, config.compression,
                    module_info=info, restoration=restoration, respellings=respellings,
                )
            except UnsupportedLeadTable as exc:
                skipped[module_name] = str(exc)
                logger.warning(f"  Skipping {module_name}: {exc}")
                continue
            except Exception as exc:
                failed[module_name] = f"{type(exc).__name__}: {exc}"
                logger.error(f"  Failed to annotate {module_name}: {exc}")
                continue

            # Download logo if exists
            logo_path = None
            if info.logo_url:
                try:
                    ext = info.logo_url.split(".")[-1]
                    target = output_dir / f"{module_name}_logo.{ext}"
                    logo_path = str(download_file(info.logo_url, target))
                    logger.info(f"  Downloaded logo: {logo_path}")
                except Exception as e:
                    logger.warning(f"  Failed to download logo for {module_name}: {e}")

            # Download metadata if exists
            metadata_json_path = None
            if info.metadata_url:
                try:
                    target = output_dir / f"{module_name}_metadata.json"
                    metadata_json_path = str(download_file(info.metadata_url, target))
                    logger.info(f"  Downloaded metadata: {metadata_json_path}")
                except Exception as e:
                    logger.warning(f"  Failed to download metadata for {module_name}: {e}")
            
            # Record which module bytes produced these rows. Without it a rendered report cannot be
            # tied to the module version behind it, and nothing can answer "which of my saved
            # results are stale" — the missing prerequisite under any later verification harness.
            module_version, module_digest, module_weighting = read_module_provenance(info)
            module_output = ModuleOutputMapping(
                module=module_name,
                lead_table=info.lead_table,
                weights_path=str(weights_path),
                logo_path=logo_path,
                metadata_path=metadata_json_path,
                version=module_version,
                digest=module_digest,
                weighting=module_weighting,
                source_url=info.source_url or info.lead_url or None,
                files_match=files_match,
                files_check=files_check or None,
                coverage=site_coverage(
                    _normalize_lead_genotype(scan_module_table(module_name, ModuleTable.LEAD, module_info=info)),
                    pl.scan_parquet(weights_path),
                    restoration,
                    reasons_path=unread_sites_path(output_dir, module_name),
                    dropped_calls=dropped_calls_lf,
                    respellings=respellings,
                ),
            )

            # A weights-led module that also carries haplotypes and a combiner (Longevity Map 2.0.0
            # reads APOE as its ε pair, not as two positions) gets its pairs called too (RM8). Its
            # weights rows stand either way, so a failure here is recorded under its own name, never
            # as the module's.
            if has_pair_combiner(info):
                pairs_path = output_dir / f"{module_name}_phenotypes.parquet"
                try:
                    pairs_path, n_pairs_called = call_phenotype_module(
                        vcf_lf, module_name, info, restoration, pairs_path, dropped_calls_lf
                    )
                except Exception as exc:
                    failed[f"{module_name} (haplotype pairs)"] = f"{type(exc).__name__}: {exc}"
                    logger.error(f"  Failed to call the haplotype pairs of {module_name}: {exc}")
                else:
                    module_output.phenotypes_path = str(pairs_path)
                    phenotype_calls[module_name] = _phenotype_status_counts(pairs_path)
                    total_phenotypes_called += n_pairs_called
                    logger.info(f"  {module_name}: {n_pairs_called} haplotype pair(s) called")

            # A weights-led module that also carries a prediction model gets it evaluated too; its rows stand
            # either way, so a failure here is recorded under its own name (RM24).
            total_models_predicted += _evaluate_side_model(
                logger, vcf_lf, module_name, info, restoration, output_dir, config.sex,
                module_output, model_predictions, skipped, failed,
            )

            total_annotated += num_weights
            module_outputs.append(module_output)

            restored = restore_stats.get("restored", 0)
            if restored:
                restored_by_module[module_name] = restored
                total_restored += restored
            withheld = restore_stats.get("withheld_hard_region", 0)
            if withheld:
                withheld_by_module[module_name] = withheld

            suffix = (
                f" ({restored} restored from reference, "
                f"{restore_stats.get('hom_ref_rows', 0)} hom-ref rows authored)"
                if restored else ""
            )
            logger.info(f"  {module_name}: {num_weights} variants annotated{suffix}")
        report_progress(len(selected_names), len(selected_names), "modules")
    
    # Get execution metrics from resource tracker
    from datetime import datetime, timezone
    duration_sec = None
    cpu_percent = None
    peak_memory_mb = None
    
    if "report" in tracker:
        report = tracker["report"]
        duration_sec = round(report.duration, 2)
        cpu_percent = round(report.cpu_usage_percent, 1)
        peak_memory_mb = round(report.peak_memory_mb, 2)
    
    # Build manifest with execution metrics
    manifest = AnnotationManifest(
        user_name=user_name,
        sample_name=sample_name,
        source_vcf=str(vcf_path),
        output_dir=str(output_dir),
        species=config.species or None,
        species_id=resolve_species(config.species).species_id,
        reference_genome=analysed_build(config.reference_genome, parquet_build),
        assembly_known_from=parquet_build.known_from if parquet_build is not None else None,
        steps_off=steps_off(config.species),
        modules=module_outputs,
        skipped_modules=skipped,
        failed_modules=failed,
        total_variants_annotated=total_annotated,
        restored_variants=restored_by_module,
        total_variants_restored=total_restored,
        restoration_withheld_hard_region=withheld_by_module,
        restoration_mask=restoration.hard_regions_reason if restoration.enabled else None,
        phenotype_calls=phenotype_calls,
        total_phenotypes_called=total_phenotypes_called,
        model_predictions=model_predictions,
        total_models_predicted=total_models_predicted,
        duration_sec=duration_sec,
        cpu_percent=cpu_percent,
        peak_memory_mb=peak_memory_mb,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
    
    # Write manifest to JSON
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(manifest.model_dump_json(indent=2))
    logger.info(f"Manifest written to: {manifest_path}")
    
    # Build metadata for Dagster
    metadata_dict = {
        "user_name": MetadataValue.text(user_name),
        "sample_name": MetadataValue.text(sample_name),
        "source_vcf": MetadataValue.path(str(vcf_path.absolute())),
        "output_dir": MetadataValue.path(str(output_dir.absolute())),
        "manifest_path": MetadataValue.path(str(manifest_path.absolute())),
        "modules_processed": MetadataValue.int(len(module_outputs)),
        "modules_requested": MetadataValue.int(len(selected_names)),
        "module_names": MetadataValue.text(", ".join(m.module for m in module_outputs)),
        "total_variants_annotated": MetadataValue.int(total_annotated),
        "compression": MetadataValue.text(config.compression),
    }

    # A module that produced nothing is as much a result as one that did, so name it rather than
    # leaving the user to infer it from a shorter module list.
    if skipped:
        metadata_dict["modules_skipped"] = MetadataValue.json(skipped)
    if failed:
        metadata_dict["modules_failed"] = MetadataValue.json(failed)
    if restored_by_module:
        metadata_dict["variants_restored"] = MetadataValue.json(restored_by_module)
        metadata_dict["total_variants_restored"] = MetadataValue.int(total_restored)
    if phenotype_calls:
        metadata_dict["modules_phenotype"] = MetadataValue.json(phenotype_calls)
        metadata_dict["total_phenotypes_called"] = MetadataValue.int(total_phenotypes_called)
    if model_predictions:
        metadata_dict["modules_model"] = MetadataValue.json(model_predictions)
        metadata_dict["total_models_predicted"] = MetadataValue.int(total_models_predicted)

    # Add resource metrics to Dagster metadata
    if duration_sec is not None:
        metadata_dict.update({
            "duration_sec": MetadataValue.float(duration_sec),
            "cpu_percent": MetadataValue.float(cpu_percent),
            "peak_memory_mb": MetadataValue.float(peak_memory_mb),
        })
    
    # Add sample/subject metadata from SampleInfo base class
    if config.species:
        metadata_dict["species"] = MetadataValue.text(config.species)
    if manifest.steps_off:
        metadata_dict["steps_off"] = MetadataValue.json(manifest.steps_off)
    for key, value in build_metadata(config.reference_genome, parquet_build).items():
        metadata_dict[key] = MetadataValue.text(value)
    if config.sample_description:
        metadata_dict["sample_description"] = MetadataValue.text(config.sample_description)
    if config.sequencing_type:
        metadata_dict["sequencing_type"] = MetadataValue.text(config.sequencing_type)
    
    # Add user-provided metadata (well-known optional fields)
    if config.subject_id:
        metadata_dict["subject_id"] = MetadataValue.text(config.subject_id)
    if config.sex:
        metadata_dict["sex"] = MetadataValue.text(config.sex)
    if config.tissue:
        metadata_dict["tissue"] = MetadataValue.text(config.tissue)
    if config.study_name:
        metadata_dict["study_name"] = MetadataValue.text(config.study_name)
    if config.description:
        metadata_dict["description"] = MetadataValue.text(config.description)
    
    # Add arbitrary custom metadata fields (user-defined key-value pairs)
    if config.custom_metadata:
        # Store the full dict as JSON for complete access
        metadata_dict["custom_metadata"] = MetadataValue.json(config.custom_metadata)
        # Also add each field individually with a "custom/" prefix for visibility in Dagster UI
        for key, value in config.custom_metadata.items():
            # Sanitize key to be a valid metadata key (alphanumeric + underscore)
            safe_key = "".join(c if c.isalnum() or c == "_" else "_" for c in key)
            metadata_dict[f"custom/{safe_key}"] = MetadataValue.text(str(value))
    
    return manifest, metadata_dict
