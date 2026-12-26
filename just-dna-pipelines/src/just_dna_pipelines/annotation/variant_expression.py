"""Whether a report row's variant goes with more or less activity of a nearby gene, as GTEx v8 measured it (RM19).

Agreed with just-dna-curation and longevity-loci (2026-12-14): computed at report time by position and allele, the
same for every module, labelled as measured and kept apart from the studies; "not tested" is never "no link"; turned
to the row's own effect allele; the module's `gene` says which gene the row is about.

Read only, from the enricher's `gtex_eqtl` lane (`pipelines prepare-caches --lane gtex_eqtl`, about 900 MB): without
it rows carry nothing and the reason is logged. The enricher's `lookup_eqtl` answers one allele in 0.3 s, too slow
for a module of 1,000 rows, so a table is read in one pass here; `tests/test_variant_expression.py` holds the two equal.
"""

import re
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
    default_ensembl_cache_dir,
    default_gtex_eqtl_cache_dir,
    resolve_gtex_eqtl_reference,
)
from just_dna_format.alleles import trim_allele
from just_dna_format.snapshot import read_release
from just_dna_format.vrs import normalize_chrom, par_partner

from just_dna_pipelines.annotation.variant_biology import allele_asked
from just_dna_pipelines.annotation.logic import ensembl_group_dirs
from just_dna_pipelines.runtime import load_env

load_env()  # before any default cache folder is resolved, as in `variant_biology`

Locus = tuple[str, int, str, str]

#: GTEx's tissue names in plain words. A name missing here is shown with its underscores as spaces.
TISSUE_WORDS: dict[str, str] = {
    "Adipose_Subcutaneous": "fat under the skin", "Adipose_Visceral_Omentum": "fat around the inner organs",
    "Adrenal_Gland": "adrenal gland", "Artery_Aorta": "aorta", "Artery_Coronary": "heart arteries",
    "Artery_Tibial": "leg artery", "Brain_Amygdala": "brain (amygdala)",
    "Brain_Anterior_cingulate_cortex_BA24": "brain (anterior cingulate cortex)",
    "Brain_Caudate_basal_ganglia": "brain (caudate)", "Brain_Cerebellar_Hemisphere": "brain (side of the cerebellum)",
    "Brain_Cerebellum": "brain (cerebellum)", "Brain_Cortex": "brain (cortex)",
    "Brain_Frontal_Cortex_BA9": "brain (frontal cortex)", "Brain_Hippocampus": "brain (hippocampus)",
    "Brain_Hypothalamus": "brain (hypothalamus)", "Brain_Nucleus_accumbens_basal_ganglia": "brain (nucleus accumbens)",
    "Brain_Putamen_basal_ganglia": "brain (putamen)", "Brain_Spinal_cord_cervical_c-1": "spinal cord",
    "Brain_Substantia_nigra": "brain (substantia nigra)", "Breast_Mammary_Tissue": "breast",
    "Cells_Cultured_fibroblasts": "skin cells grown in the lab",
    "Cells_EBV-transformed_lymphocytes": "virus-treated white blood cells grown in the lab",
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
    "Gene activity comes from GTEx release 8, which does not reflect the most current or most accurate data "
    "available from the GTEx Portal. The data used here were obtained from the GTEx Portal on 24 December 2026. GTEx does not endorse this "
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
    (gene, tissue) pair with its slope on `effect_allele`, GTEx's own alternate letter, which is the asked REF where
    `swapped`; `tested` counts the tissues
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
            "SELECT l.chrom, l.start, l.q_ref, l.q_alt, split_part(s.gene_id, '.', 1), s.gene_symbol, s.tissue, s.slope, "
            "s.slope_se "
            "FROM listed l JOIN read_parquet(?) s ON s.chrom = l.chrom AND s.start = l.start "
            "AND s.ref = l.ref AND s.alt = l.alt ORDER BY ALL", [files[GTEX_EQTL_SIGNIFICANT]]).fetchall()
    answers: dict[Locus, dict] = {
        key: {"state": "untested", "effect_allele": None, "other_allele": None, "swapped": False, "tested": {}, "effects": []}
        for key in keys.values()}
    for chrom, start, q_ref, q_alt, ref, alt in listed:
        answers[(chrom, start, q_ref, q_alt)] |= {"effect_allele": alt, "other_allele": ref, "swapped": ref != q_ref}
    for chrom, start, q_ref, q_alt, gene_id, tissues in tested:
        answer = answers[(chrom, start, q_ref, q_alt)]
        answer["tested"][gene_id] = tissues
        answer["state"] = "tested_null"
    for chrom, start, q_ref, q_alt, gene_id, symbol, tissue, slope, slope_se in effects:
        answer = answers[(chrom, start, q_ref, q_alt)]
        answer["effects"].append({"gene_id": gene_id, "gene": symbol, "tissue": tissue, "slope": slope,
                                  "slope_se": slope_se})
        answer["state"] = "significant"
    return {locus: answers[key] for locus, key in keys.items()}


#: Ensembl's ids per (snapshot, contig, symbol): a comparison asks the same genes once per person.
_GENE_IDS: dict[tuple[str, str, str], frozenset[str]] = {}


def gene_ids(wanted: set[tuple[str, str]], ensembl_cache: Optional[Path] = None) -> dict[tuple[str, str], frozenset[str]]:
    """Ensembl's gene ids for each (contig, symbol), from the local snapshot's consequence group; empty where it has none.

    GTEx names genes as they were called in 2016 (ENTPD4-DT is its CTC-756D1.2), so only the id says whether the
    module's gene is one it linked, one it tested without a link, or one it never measured.
    """
    folder = ensembl_cache or default_ensembl_cache_dir(load_dotenv_file=False)
    groups = ensembl_group_dirs(folder, ["consequence"])[0] if folder.is_dir() else {}
    missing = {w for w in wanted if (str(folder), *w) not in _GENE_IDS}
    for contig in sorted({c for c, _ in missing}) if groups else []:
        path = groups["consequence"] / f"homo_sapiens-chr{contig}.parquet"
        symbols = sorted(symbol for c, symbol in missing if c == contig)
        rows = pl.scan_parquet(path).filter(pl.col("gene_symbol").is_in(symbols)).select(
            "gene_symbol", "gene_id").drop_nulls().unique().collect().rows() if path.is_file() else []
        for symbol in symbols:
            _GENE_IDS[(str(folder), contig, symbol)] = frozenset(i.split(".")[0] for s, i in rows if s == symbol)
    return {w: _GENE_IDS.get((str(folder), *w), frozenset()) for w in wanted}


def _genes_named(gene: object) -> list[str]:
    """The gene symbols of a row's `gene` cell, in its order: "ABO", "HLA-DQA1/HLA-DQB1"."""
    return list(dict.fromkeys(g.strip() for g in re.split(r"[/,;]", str(gene or "")) if g.strip()))


def _tissues(effects: list[dict]) -> str:
    """The tissues of these effects in words, the clearest links first (slope over its error: the largest slopes sit in
    the tissues with the fewest donors), a few named: "for example liver, blood and lung"."""
    ordered = sorted(effects, key=lambda e: (-abs(e["slope"] / e["slope_se"]) if e["slope_se"] else 0.0, e["tissue"]))
    names = [TISSUE_WORDS.get(e["tissue"], e["tissue"].replace("_", " ")) for e in ordered]
    shown = names if len(names) <= _TISSUES_NAMED + 1 else names[:_TISSUES_NAMED]
    words = f"{', '.join(shown[:-1])} and {shown[-1]}" if len(shown) > 1 else shown[0]
    return words if shown is names else f"for example {words}"


def _in_tissues(count: int) -> str:
    return f"{count} tissue{'' if count == 1 else 's'}"


def _allele_words(allele: str) -> str:
    return allele if len(allele) <= 12 else f"{allele[:8]}… ({len(allele)} letters)"


#: A gene known only by the clone it was read from (RP11-91P24.7, CTC-550B14.7): counted, named after the others.
_CLONE_NAME = re.compile(r"^(RP|CT[ABCD]|KB|XX|AC|AL|AP)\d*-?.*\.\d+$")
_MISSED = "A link can be missed when few donors carry the variant, so this takes nothing away from the result above."


def expression_view(answer: dict, ref: str, alt: str, genes: Optional[dict[str, frozenset[str]]] = None,
                    effect_allele: str = "", strand_unconfirmed: bool = False) -> dict:
    """One row's answer in words: `state`, and `sentences` for its details.

    ``ref`` and ``alt`` are the asked allele as the row spells it, ``genes`` the module's gene symbols with their
    Ensembl ids (none: not known). The direction is said for the row's effect allele where it is one of the two; else
    (no effect allele, another letter, a strand the module could not confirm) for the one GTEx counted, named either
    way. The module's genes lead, by the module's names; without one, the gene linked in the most tissues does.
    """
    if answer["state"] == "untested":
        return {"state": "untested", "sentences": [
            "GTEx did not test this variant, so it cannot say whether a gene's activity goes with it."]}
    genes = genes or {}
    by_gene: dict[tuple[str, str], list[dict]] = {}
    for e in answer["effects"]:
        by_gene.setdefault((e["gene"], e["gene_id"]), []).append(e)
    ranked = sorted(by_gene.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    counted, other = (ref, alt) if answer["swapped"] else (alt, ref)
    turned = not strand_unconfirmed and effect_allele.upper() == other.upper()
    letter = _allele_words(other if turned else counted)

    own: list[tuple[str, str]] = []
    leads: list[str] = []
    silent: list[str] = []  # the module's genes without a link, each with what is known of it
    unlinked: list[tuple[str, int]] = []
    for symbol, ids in genes.items():
        linked = [key for key in by_gene if key[1] in ids or key[0] == symbol]
        tested = max((answer["tested"].get(i, 0) for i in ids), default=0)
        if linked:
            own += linked
            leads.append(_lead(symbol, letter, [e for key in linked for e in by_gene[key]], turned))
        elif tested:
            unlinked.append((symbol, tested))
            silent.append(f"GTEx found no clear link with the activity of the {symbol} gene, tested in {_in_tissues(tested)}.")
        elif ids:
            silent.append(f"GTEx did not test this variant with the {symbol} gene.")
        else:
            silent.append(f"We could not tell whether GTEx tested this variant with the {symbol} gene.")
    if not genes and ranked:
        own = [ranked[0][0]]
        leads = [_lead(ranked[0][0][0], letter, ranked[0][1], turned)]
    if not answer["effects"]:
        count = len(answer["tested"])
        near = f"any of the {count} nearby genes it tested" if count > 1 else "the one nearby gene it tested"
        including = " and ".join(f"{symbol}, tested in {_in_tissues(n)}" for symbol, n in unlinked)
        first = f"GTEx found no clear link with the activity of {near}{f', including {including}' if including and count > 1 else ''}."
        rest = [x for x in silent if "no clear link" not in x]
        return {"state": answer["state"], "sentences": [first, *rest, _MISSED]}
    sentences = leads + silent
    others = sorted((kv for kv in ranked if kv[0] not in own), key=lambda kv: bool(_CLONE_NAME.match(kv[0][0])))
    if others:
        named = [f"{symbol} ({_in_tissues(len(effects))})" for (symbol, _), effects in others[:_GENES_NAMED]]
        rest_count = len(others) - len(named)
        listed = ", ".join(named) + (f" and {rest_count} more" if rest_count else "")
        sentences.append(f"GTEx {'also links' if leads else 'does link'} this variant with how active other nearby genes are: {listed}.")
    if unlinked:
        sentences.append(_MISSED)
    sentences.append("More or less active is neither good nor bad by itself, and another DNA difference close by, inherited "
                     "together with this one, may be the real reason.")
    return {"state": answer["state"], "sentences": sentences}


def _lead(symbol: str, letter: str, effects: list[dict], turned: bool) -> str:
    more = [e for e in effects if (e["slope"] < 0) == turned]
    less = [e for e in effects if (e["slope"] < 0) != turned]
    parts = [f"{word} in {_in_tissues(len(group))} ({_tissues(group)})"
             for word, group in (("more active", more), ("less active", less)) if group]
    return f"In donors with more copies of {letter}, the {symbol} gene was {' and '.join(parts)}."


def apply_variant_expression(variants: list[dict], cache: Optional[Path] = None, ensembl_cache: Optional[Path] = None) -> int:
    """Stamp `expression` on each row GTEx can be asked about; returns how many got one.

    A row with several alternate letters and no effect allele among them is answered by the only one GTEx tested; where
    it tested more than one, the row says so rather than pick.
    """
    asked: dict[int, list[Locus]] = {}
    for i, v in enumerate(variants):
        v["expression"] = None
        if v.get("chrom") and v.get("start") and v.get("ref"):
            one = allele_asked(v)
            alleles = [one] if one else [a for a in str(v.get("alt") or "").split("/") if a]
            asked[i] = [(str(v["chrom"]), int(v["start"]), str(v["ref"]), a) for a in alleles]
    found = eqtls_at(sorted({locus for loci in asked.values() for locus in loci}), cache)
    if not found:
        return 0
    named = {i: [(normalize_chrom(str(variants[i]["chrom"])), g) for g in _genes_named(variants[i].get("gene"))] for i in asked}
    ids = gene_ids({w for i, wanted in named.items() if any(found.get(q, {}).get("tested") for q in asked[i]) for w in wanted},
                   ensembl_cache)
    for i, loci in asked.items():
        v = variants[i]
        answered = [q for q in loci if q in found]
        tested = [q for q in answered if found[q]["state"] != "untested"]
        if len(tested) > 1:
            v["expression"] = {"state": "several", "sentences": [
                "GTEx tested more than one version of this spot, and the study behind this result does not say which of them "
                "is meant, so no gene activity is given."]}
        elif answered:
            q = (tested or answered)[0]
            v["expression"] = expression_view(
                found[q], q[2], q[3], {g: ids.get((contig, g), frozenset()) for contig, g in named[i]},
                v.get("effect_allele") or "", bool(v.get("strand_settled") or v.get("no_bar") == "strand_unconfirmed"))
    return sum(1 for v in variants if v["expression"])
