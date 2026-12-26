"""Whether a report row's variant goes with more or less activity of a nearby gene, as GTEx v8 measured it (RM19).

Agreed with just-dna-curation and longevity-loci (2026-12-14): computed at report time by position and allele, the
same for every module, labelled as measured and kept apart from the studies; "not tested" is never "no link"; turned
to the row's own effect allele; the module's `gene` says which gene the row is about.

Read only, from the enricher's `gtex_eqtl` lane (`pipelines prepare-caches --lane gtex_eqtl`, about 900 MB): without
it rows carry nothing and the reason is logged. The enricher's `lookup_eqtl` answers one allele in 0.3 s, too slow
for a module of 1,000 rows, so a table is read in one pass here; `tests/test_variant_expression.py` holds the two equal.
"""

from pathlib import Path
from typing import Optional

import duckdb
import polars as pl
from eliot import log_message
from just_dna_enricher.locations import (
    GTEX_EQTL_SIGNIFICANT,
    GTEX_EQTL_TESTED_GENES,
    GTEX_EQTL_TESTED_VARIANTS,
    GTEX_EQTL_WINDOW,
    default_gtex_eqtl_cache_dir,
    resolve_gtex_eqtl_reference,
)
from just_dna_format.alleles import trim_allele
from just_dna_format.snapshot import read_release
from just_dna_format.vrs import normalize_chrom, par_partner

from just_dna_pipelines.annotation.variant_biology import allele_asked
from just_dna_pipelines.runtime import load_env

load_env()  # before any default cache folder is resolved, as in `variant_biology`

Locus = tuple[str, int, str, str]

#: GTEx's tissue names in plain words. A name missing here is shown with its underscores as spaces.
TISSUE_WORDS: dict[str, str] = {
    "Adipose_Subcutaneous": "fat under the skin", "Adipose_Visceral_Omentum": "belly fat",
    "Adrenal_Gland": "adrenal gland", "Artery_Aorta": "aorta", "Artery_Coronary": "heart arteries",
    "Artery_Tibial": "leg artery", "Brain_Amygdala": "brain (amygdala)",
    "Brain_Anterior_cingulate_cortex_BA24": "brain (anterior cingulate cortex)",
    "Brain_Caudate_basal_ganglia": "brain (caudate)", "Brain_Cerebellar_Hemisphere": "brain (cerebellar hemisphere)",
    "Brain_Cerebellum": "brain (cerebellum)", "Brain_Cortex": "brain (cortex)",
    "Brain_Frontal_Cortex_BA9": "brain (frontal cortex)", "Brain_Hippocampus": "brain (hippocampus)",
    "Brain_Hypothalamus": "brain (hypothalamus)", "Brain_Nucleus_accumbens_basal_ganglia": "brain (nucleus accumbens)",
    "Brain_Putamen_basal_ganglia": "brain (putamen)", "Brain_Spinal_cord_cervical_c-1": "spinal cord",
    "Brain_Substantia_nigra": "brain (substantia nigra)", "Breast_Mammary_Tissue": "breast",
    "Cells_Cultured_fibroblasts": "skin cells grown in the lab",
    "Cells_EBV-transformed_lymphocytes": "white blood cells grown in the lab",
    "Colon_Sigmoid": "large bowel (sigmoid)", "Colon_Transverse": "large bowel (transverse)",
    "Esophagus_Gastroesophageal_Junction": "gullet where it meets the stomach", "Esophagus_Mucosa": "gullet lining",
    "Esophagus_Muscularis": "gullet muscle", "Heart_Atrial_Appendage": "heart (atrium)",
    "Heart_Left_Ventricle": "heart (left ventricle)", "Kidney_Cortex": "kidney", "Liver": "liver", "Lung": "lung",
    "Minor_Salivary_Gland": "salivary gland", "Muscle_Skeletal": "skeletal muscle", "Nerve_Tibial": "leg nerve",
    "Ovary": "ovary", "Pancreas": "pancreas", "Pituitary": "pituitary gland", "Prostate": "prostate",
    "Skin_Not_Sun_Exposed_Suprapubic": "skin kept from the sun", "Skin_Sun_Exposed_Lower_leg": "skin of the lower leg",
    "Small_Intestine_Terminal_Ileum": "small bowel", "Spleen": "spleen", "Stomach": "stomach", "Testis": "testis",
    "Thyroid": "thyroid", "Uterus": "womb", "Vagina": "vagina", "Whole_Blood": "blood",
}

#: What GTEx's terms ask to be shown wherever its data are (the snapshot's LICENSE.txt).
GTEX_NOTICE = (
    "Gene activity comes from GTEx release 8, which does not reflect the most current data available from the GTEx "
    "Portal. The data used here were obtained from the GTEx Portal on 24 December 2026. GTEx does not endorse this "
    "report, and whether its data may be used commercially is not known."
)

_TISSUES_NAMED = 3
_GENES_NAMED = 4


def _key(chrom: str, start: int, ref: str, alt: str) -> Optional[Locus]:
    """The allele as GTEx's files spell it: contig folded, shared letters trimmed, a pseudoautosomal Y site on X.
    None for what is no placed allele (a missing letter, a symbolic one)."""
    ref, alt = ref.upper(), alt.upper()
    if not ref or not alt or ref == alt or not set(ref + alt) <= set("ACGT"):
        return None
    contig = normalize_chrom(chrom)
    position, ref, alt = trim_allele(int(start), ref, alt)
    partner = par_partner(contig, position) if contig == "Y" else None
    contig, position = partner if partner is not None else (contig, position)
    return contig, position, ref, alt


def _snapshot(cache: Optional[Path]) -> Optional[Path]:
    """The lane's folder, whole and on GRCh38; None, with the reason logged, otherwise."""
    folder = cache or default_gtex_eqtl_cache_dir(load_dotenv_file=False)
    root = resolve_gtex_eqtl_reference(folder, load_dotenv_file=False) if folder.is_dir() else None
    release = read_release(root) if root is not None else None
    reason = None
    if root is None:
        reason = "no GTEx snapshot (pipelines prepare-caches --lane gtex_eqtl)"
    elif release is None or release.genome_build != "GRCh38" or not release.row_counts:
        reason = "the GTEx snapshot has no GRCh38 release.json with its row counts"
    else:
        short = [name for name, rows in release.row_counts.items()
                 if pl.scan_parquet(root / "data" / name).select(pl.len()).collect().item() != rows]
        if short:
            reason = f"GTEx files with fewer or more rows than release.json records: {', '.join(short)}"
    if reason:
        log_message(message_type="variant_expression_skipped", reason=reason, cache=str(folder))
        return None
    return root


def eqtls_at(loci: list[Locus], cache: Optional[Path] = None) -> dict[Locus, dict]:
    """GTEx's answer for each (chrom, start, ref, alt) asked, keyed as asked; empty without the snapshot.

    `state` is `significant`, `tested_null` (tested, no link found) or `untested`; `effects` holds every significant
    (gene, tissue) pair with its slope on `effect_allele`, GTEx's own alternate letter; `tested` counts the tissues
    each gene in reach was tested in, by Ensembl id without its version.
    """
    keys = {locus: key for locus in loci if (key := _key(*locus)) is not None}
    root = _snapshot(cache) if keys else None
    if root is None:
        return {}
    asked = pl.DataFrame(sorted(set(keys.values())), orient="row",
                         schema={"chrom": pl.String, "start": pl.Int64, "ref": pl.String, "alt": pl.String})
    files = {name: str(root / "data" / name) for name in
             (GTEX_EQTL_TESTED_VARIANTS, GTEX_EQTL_TESTED_GENES, GTEX_EQTL_SIGNIFICANT)}
    with duckdb.connect() as con:
        con.execute(f"SET threads = {pl.thread_pool_size()}")  # DuckDB would take every core of a shared machine
        # Plain joins: DuckDB skips the blocks they rule out. Spelling the positions out in the query took 27 s, not 0.6.
        con.register("asked", asked.to_arrow())
        # A substitution written the other way round is the same variant; an insertion or deletion is not.
        con.execute(
            "CREATE TEMP TABLE listed AS SELECT a.chrom, a.start, a.ref AS q_ref, a.alt AS q_alt, t.ref, t.alt "
            "FROM asked a JOIN read_parquet(?) t ON a.chrom = t.chrom AND a.start = t.start "
            "AND ((t.ref = a.ref AND t.alt = a.alt) OR (length(a.ref) = length(a.alt) AND t.ref = a.alt AND t.alt = a.ref)) "
            "QUALIFY row_number() OVER (PARTITION BY a.chrom, a.start, a.ref, a.alt ORDER BY (t.ref = a.ref) DESC) = 1",
            [files[GTEX_EQTL_TESTED_VARIANTS]])
        listed = con.execute("SELECT * FROM listed").fetchall()
        tested = con.execute(
            "SELECT l.chrom, l.start, l.q_ref, l.q_alt, split_part(g.gene_id, '.', 1), count(*) FROM listed l "
            f"JOIN read_parquet(?) g ON g.chrom = l.chrom AND g.tss BETWEEN l.start - {GTEX_EQTL_WINDOW} AND l.start + {GTEX_EQTL_WINDOW} "
            "GROUP BY ALL", [files[GTEX_EQTL_TESTED_GENES]]).fetchall()
        effects = con.execute(
            "SELECT l.chrom, l.start, l.q_ref, l.q_alt, split_part(s.gene_id, '.', 1), s.gene_symbol, s.tissue, s.slope "
            "FROM listed l JOIN read_parquet(?) s ON s.chrom = l.chrom AND s.start = l.start "
            "AND s.ref = l.ref AND s.alt = l.alt ORDER BY ALL", [files[GTEX_EQTL_SIGNIFICANT]]).fetchall()
    answers: dict[Locus, dict] = {
        key: {"state": "untested", "effect_allele": None, "other_allele": None, "tested": {}, "effects": []}
        for key in keys.values()}
    for chrom, start, q_ref, q_alt, ref, alt in listed:
        answers[(chrom, start, q_ref, q_alt)] |= {"effect_allele": alt, "other_allele": ref}
    for chrom, start, q_ref, q_alt, gene_id, tissues in tested:
        answer = answers[(chrom, start, q_ref, q_alt)]
        answer["tested"][gene_id] = tissues
        answer["state"] = "tested_null"
    for chrom, start, q_ref, q_alt, gene_id, symbol, tissue, slope in effects:
        answer = answers[(chrom, start, q_ref, q_alt)]
        answer["effects"].append({"gene_id": gene_id, "gene": symbol, "tissue": tissue, "slope": slope})
        answer["state"] = "significant"
    return {locus: answers[key] for locus, key in keys.items()}


def _tissues(effects: list[dict]) -> str:
    """The tissues of these effects in words, the largest change first, a few named: "liver, blood and 4 more"."""
    ordered = sorted(effects, key=lambda e: (-abs(e["slope"]), e["tissue"]))
    names = [TISSUE_WORDS.get(e["tissue"], e["tissue"].replace("_", " ")) for e in ordered]
    if len(names) > _TISSUES_NAMED + 1:
        return f"{', '.join(names[:_TISSUES_NAMED])} and {len(names) - _TISSUES_NAMED} more"
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _in_tissues(count: int) -> str:
    return f"{count} tissue{'' if count == 1 else 's'}"


def expression_view(answer: dict, gene: str = "", gene_id: Optional[str] = None, effect_allele: str = "",
                    strand_unconfirmed: bool = False) -> dict:
    """One row's answer in words: `state`, and `sentences` for its details.

    The direction is said for the row's own effect allele where GTEx measured that letter against the other; else
    (no effect allele, another letter, a strand the module could not confirm) for GTEx's, which is named either way.
    The module's gene leads; without one, the gene linked in the most tissues does.
    """
    if answer["state"] == "untested":
        return {"state": "untested", "sentences": [
            "GTEx did not test this variant, so it cannot say whether a gene's activity goes with it."]}
    wanted = {g.strip() for g in gene.replace("/", ",").replace(";", ",").split(",") if g.strip()}
    by_gene: dict[tuple[str, str], list[dict]] = {}
    for e in answer["effects"]:
        by_gene.setdefault((e["gene"], e["gene_id"]), []).append(e)
    ranked = sorted(by_gene.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    own = [kv for kv in ranked if kv[0][0] in wanted or (gene_id and kv[0][1] == gene_id)]
    lead = own or ([] if wanted else ranked[:1])
    turned = not strand_unconfirmed and effect_allele.upper() == answer["other_allele"]
    letter = answer["other_allele"] if turned else answer["effect_allele"]
    sentences: list[str] = []
    for (symbol, _), effects in lead:
        more = [e for e in effects if (e["slope"] < 0) == turned]
        less = [e for e in effects if (e["slope"] < 0) != turned]
        parts = [f"{word} active in {_in_tissues(len(group))} ({_tissues(group)})"
                 for word, group in (("more", more), ("less", less)) if group]
        sentences.append(f"With each copy of {letter}, the {symbol} gene was {' and '.join(parts)}.")
    if wanted and not own:
        name = " or ".join(sorted(wanted))
        tissues = answer["tested"].get(gene_id) if gene_id else None
        if tissues:
            sentences.append(f"No link was found with the activity of the {name} gene, tested in {_in_tissues(tissues)}.")
        elif gene_id:
            sentences.append(f"The {name} gene was not tested with this variant.")
        else:
            sentences.append(f"GTEx lists no link with the activity of the {name} gene.")
    others = [kv for kv in ranked if kv not in lead]
    if others:
        named = [f"{symbol} ({_in_tissues(len(effects))})" for (symbol, _), effects in others[:_GENES_NAMED]]
        rest = len(others) - len(named)
        listed = ", ".join(named) + (f" and {rest} more" if rest else "")
        sentences.append(f"{'It also goes' if own or not wanted else 'It does go'} with the activity of {listed}.")
    elif not answer["effects"]:
        genes = len(answer["tested"])
        sentences = [f"No link was found with the activity of any of the {genes} nearby genes tested." if genes > 1
                     else "No link was found with the activity of the one nearby gene tested."]
    if answer["effects"]:
        sentences.append("This is a link, not proof of a cause: a neighbouring variant inherited with this one may be "
                         "what changes the gene.")
    return {"state": answer["state"], "sentences": sentences}


def apply_variant_expression(variants: list[dict], cache: Optional[Path] = None) -> int:
    """Stamp `expression` on each row GTEx can be asked about; returns how many got one. Call it after
    `apply_variant_biology`: Ensembl's id for the row's gene finds a gene GTEx knows by another symbol."""
    keys: dict[int, Locus] = {}
    for i, v in enumerate(variants):
        allele = allele_asked(v)
        if v.get("chrom") and v.get("start") and v.get("ref") and allele:
            keys[i] = (str(v["chrom"]), int(v["start"]), str(v["ref"]), allele)
    found = eqtls_at(sorted(set(keys.values())), cache)
    for i, v in enumerate(variants):
        answer = found.get(keys[i]) if i in keys else None
        biology = v.get("biology") or {}
        v["expression"] = expression_view(
            answer, v.get("gene") or "", biology.get("gene_id") if biology.get("gene") == v.get("gene") else None,
            v.get("effect_allele") or "", bool(v.get("strand_settled") or v.get("no_bar") == "strand_unconfirmed")) if answer else None
    return sum(1 for v in variants if v.get("expression"))
