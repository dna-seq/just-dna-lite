"""What kind of variant a report row is, from Ensembl's prediction, the same for every module (RM19).

Anton, 2026-12-14, reading Longevity Map: the report "gives zero information what type of the mutation it is,
is it missense, is it coding, do we have any prediction". Agreed with longevity-loci and just-dna-curation:
the consequence and the protein-change predictors come from the local Ensembl snapshot, by the module's own
position, at report time; a short label shows in the collapsed row, the rest in the details, all labelled a
prediction and kept apart from the studies. The expression effect is `variant_expression`'s, measured, not predicted.

Read only: nothing is downloaded here. Without the snapshot, or a group not pulled at the core's release
(`logic.ensembl_group_dirs`), rows carry no label and the reason is logged.
"""

import re
from pathlib import Path
from typing import Optional

import polars as pl
from eliot import log_message
from just_dna_enricher.locations import default_ensembl_cache_dir
from just_dna_format.vrs import normalize_chrom

from just_dna_pipelines.annotation.logic import ensembl_group_dirs
from just_dna_pipelines.runtime import load_env

# The enricher's resolvers can load a .env themselves, but their search climbs past this checkout and exports every
# variable of the first .env it meets (a worktree read its parent checkout's; a checkout without one, ~/sources'):
# load ours, bounded at the workspace root, and call them with load_dotenv_file=False.
load_env()

# Sequence Ontology terms, most severe first (Ensembl's own order, the subset its variation data uses).
SEVERITY: tuple[str, ...] = (
    "transcript_ablation", "splice_acceptor_variant", "splice_donor_variant", "stop_gained", "frameshift_variant",
    "stop_lost", "start_lost", "transcript_amplification", "inframe_insertion", "inframe_deletion",
    "missense_variant", "protein_altering_variant", "splice_donor_5th_base_variant", "splice_region_variant",
    "splice_donor_region_variant", "splice_polypyrimidine_tract_variant", "incomplete_terminal_codon_variant",
    "start_retained_variant", "stop_retained_variant", "synonymous_variant", "coding_sequence_variant",
    "mature_miRNA_variant", "5_prime_UTR_variant", "3_prime_UTR_variant", "non_coding_transcript_exon_variant",
    "intron_variant", "NMD_transcript_variant", "non_coding_transcript_variant", "upstream_gene_variant",
    "downstream_gene_variant", "TFBS_ablation", "TFBS_amplification", "TF_binding_site_variant",
    "regulatory_region_ablation", "regulatory_region_amplification", "regulatory_region_variant",
    "intergenic_variant",
)
_RANK = {term: i for i, term in enumerate(SEVERITY)}

# The collapsed row's words (longevity-loci's survey: 'missense', 'stop', 'intron', 'near gene', 'between genes').
LABELS: dict[str, str] = {
    "transcript_ablation": "gene deleted", "splice_acceptor_variant": "splice site", "splice_donor_variant": "splice site",
    "stop_gained": "stop gained", "frameshift_variant": "frameshift", "stop_lost": "stop lost", "start_lost": "start lost",
    "inframe_insertion": "in-frame insertion", "inframe_deletion": "in-frame deletion", "missense_variant": "missense",
    "protein_altering_variant": "protein-altering", "splice_region_variant": "near splice site",
    "splice_donor_5th_base_variant": "near splice site", "splice_donor_region_variant": "near splice site",
    "splice_polypyrimidine_tract_variant": "near splice site", "synonymous_variant": "silent",
    "start_retained_variant": "silent", "stop_retained_variant": "silent", "coding_sequence_variant": "coding",
    "mature_miRNA_variant": "microRNA", "5_prime_UTR_variant": "untranslated end",
    "3_prime_UTR_variant": "untranslated end", "non_coding_transcript_exon_variant": "non-coding RNA",
    "intron_variant": "intron", "NMD_transcript_variant": "intron", "non_coding_transcript_variant": "non-coding RNA",
    "upstream_gene_variant": "near gene", "downstream_gene_variant": "near gene",
    "TF_binding_site_variant": "regulatory", "regulatory_region_variant": "regulatory", "intergenic_variant": "between genes",
}

# What each badge word means, in plain words, for the report's *How to read this report* (Livia, 2026-12-24: "a short
# glossary of terms like frameshift, exon, stop gained"). One entry per distinct label in `LABELS`, in the order a
# reader meets them from the most to the least disruptive, then the words the badge adds about where a variant lies.
BADGE_GLOSSARY: dict[str, str] = {
    "gene deleted": "The change removes the gene's whole message, so this copy makes no product.",
    "splice site": "A gene's message is cut and joined before it is used. This change sits exactly at a cutting "
                   "point, so the message can be joined wrongly.",
    "stop gained": "The change writes a stop signal too early, so the protein is cut short.",
    "frameshift": "Letters are added or removed in a number that is not a multiple of three. A gene is read three "
                  "letters at a time, so everything after the change is read wrongly.",
    "stop lost": "The stop signal is changed, so the protein runs on past its normal end.",
    "start lost": "The start signal is changed, so the protein may not be made from this copy.",
    "in-frame insertion": "Three letters, or a multiple of three, are added: the protein gains one or a few building "
                          "blocks and the rest reads as before.",
    "in-frame deletion": "Three letters, or a multiple of three, are removed: the protein loses one or a few "
                         "building blocks and the rest reads as before.",
    "missense": "One building block (amino acid) of the protein is swapped for another. Some swaps change how the "
                "protein works, many do not.",
    "protein-altering": "The protein's sequence changes in a way that fits none of the other kinds.",
    "near splice site": "Close to a cutting point of the gene's message. Most such changes do nothing; some disturb "
                        "the joining.",
    "silent": "A DNA letter changes but the protein's building block stays the same.",
    "coding": "Inside the part of the gene that codes for protein; the exact effect is not classed.",
    "microRNA": "Inside a microRNA, a short RNA that turns other genes down.",
    "untranslated end": "In the stretch of the gene's message before or after the protein-coding part (often "
                        "written UTR). It can change how much protein is made, not what the protein is.",
    "non-coding RNA": "In a gene whose product is an RNA, not a protein.",
    "intron": "In a stretch that is cut out of the gene's message before the protein is made. Most such changes "
              "mark a region that matters rather than change the protein themselves.",
    "near gene": "Just before or after a gene, where the switches that control it often lie.",
    "regulatory": "In a stretch of DNA that helps switch genes on or off.",
    "between genes": "Far from any gene. Such a position is usually a signpost for something nearby.",
    "exon 3/4": "An exon is a piece of the gene that stays in its message. \"Exon 3/4\" means the third of the "
                "gene's four exons; \"intron 2/3\" the second of its three introns, the stretches between exons.",
}
# Consequences that change the protein: the details then name the amino acids and the predictors.
PROTEIN_CHANGING = frozenset({"stop_gained", "frameshift_variant", "stop_lost", "start_lost", "inframe_insertion",
                              "inframe_deletion", "missense_variant", "protein_altering_variant"})


def _terms(consequence: Optional[str]) -> list[str]:
    """Ensembl joins a transcript's consequence terms with "&" (VEP's form); a list may also use ","."""
    return [t for t in re.split(r"[&,]", consequence or "") if t]


def _most_severe(terms: list[str]) -> Optional[str]:
    known = [t for t in terms if t]
    return min(known, key=lambda t: _RANK.get(t, len(SEVERITY))) if known else None


#: (chrom, start, ref, alt); an empty ref where the row states none.
Locus = tuple[str, int, str, str]

#: Answers already read, per (consequence file, its size and time, locus); None where the snapshot lists no such allele.
#: A comparison asks nearly the same places once per person, and each asking read the whole genome's tables.
_ANSWERED: dict[tuple[tuple[str, int, int], Locus], Optional[dict]] = {}


def consequences_at(
    loci: list[Locus],
    ensembl_cache: Optional[Path] = None,
) -> dict[Locus, dict]:
    """Ensembl's prediction for each (chrom, start, ref, alt) asked, keyed the same way; absent when not found.

    ``start`` is the 1-based position, as the module's lead table and the snapshot's core hold it. One allele
    per key: a multi-allelic site's alleles can differ in consequence, so ``alt`` is matched exactly, and ``ref`` too:
    TGTATG>T and TG>T start at one place and leave one letter, yet are two deletions. A locus with no ``ref`` takes the
    most severe of what is listed there, the first in the snapshot's order among equals.
    """
    cache = ensembl_cache or default_ensembl_cache_dir(load_dotenv_file=False)
    core_dir = cache / "data"
    if not loci or not core_dir.is_dir():
        log_message(message_type="variant_biology_skipped", reason="no Ensembl snapshot", cache=str(cache))
        return {}
    groups, missing = ensembl_group_dirs(cache, ["consequence", "predictors"])
    if "consequence" not in groups:
        log_message(message_type="variant_biology_skipped", reason=missing.get("consequence", "not pulled"))
        return {}
    wanted = pl.DataFrame(
        {"chrom": [normalize_chrom(c) for c, _, _, _ in loci], "start": [int(s) for _, s, _, _ in loci],
         "ref": [r or "" for _, _, r, _ in loci], "alt": [a for _, _, _, a in loci]},
        schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String},
    ).unique()
    result: dict[Locus, dict] = {}
    for chrom in wanted["chrom"].unique().to_list():
        core_file = core_dir / f"homo_sapiens-chr{chrom}.parquet"
        conseq_file = groups["consequence"] / f"homo_sapiens-chr{chrom}.parquet"
        if not core_file.exists() or not conseq_file.exists():
            continue
        stat = conseq_file.stat()
        read_from = (str(conseq_file), stat.st_size, stat.st_mtime_ns)
        asked = wanted.filter(pl.col("chrom") == chrom)
        known = {key: _ANSWERED[(read_from, key)] for key in asked.iter_rows() if (read_from, key) in _ANSWERED}
        result.update({key: dict(answer) for key, answer in known.items() if answer is not None})
        new = [key for key in asked.iter_rows() if key not in known]
        if not new:
            continue
        here = pl.DataFrame(new, orient="row", schema=wanted.schema)
        starts = here["start"].unique().sort()
        core = (pl.scan_parquet(core_file)
                .filter(pl.col("start").is_between(starts[0], starts[-1]) & pl.col("start").is_in(starts.to_list()))
                .rename({"ref": "listed_ref"}).join(here.lazy(), on=["chrom", "start", "alt"], how="inner")
                .filter((pl.col("ref") == "") | (pl.col("ref") == pl.col("listed_ref")))
                .select("chrom", "start", "ref", "alt", "row_idx").collect())
        if core.is_empty():
            _ANSWERED.update({(read_from, key): None for key in new})
            continue
        # The group tables are asked for these rows alone: a join against the whole file read gigabytes a person.
        wanted_rows = pl.col("row_idx").is_in(core["row_idx"].unique().sort().to_list())
        rows = core.lazy().join(pl.scan_parquet(conseq_file).filter(wanted_rows), on=["chrom", "row_idx"], how="inner")
        pred_file = groups.get("predictors", Path("/nonexistent")) / f"homo_sapiens-chr{chrom}.parquet"
        if pred_file.exists():
            rows = rows.join(pl.scan_parquet(pred_file).filter(wanted_rows)
                             .select("chrom", "row_idx", "alphamissense_score", "alphamissense_class", "revel"),
                             on=["chrom", "row_idx"], how="left")
        read = rows.collect().sort("row_idx", maintain_order=True)
        _ANSWERED.update({(read_from, key): None for key in new})
        for key, group in read.group_by(["chrom", "start", "ref", "alt"], maintain_order=True):
            records = group.to_dicts()
            terms = [t for r in records for t in _terms(r.get("consequence"))]
            worst = _most_severe(terms)
            if worst is None:
                continue
            best = next((r for r in records if worst in _terms(r.get("consequence"))), records[0])
            answer = {
                "consequence": worst,
                "label": LABELS.get(worst, worst.replace("_variant", "").replace("_", " ")),
                "protein_changing": worst in PROTEIN_CHANGING,
                "gene": best.get("gene_symbol") or None,
                "gene_id": best.get("gene_id") or None,
                "region": region_of(worst),
                "where": _where(best),
                "impact": best.get("impact") or None,
                "variant_class": best.get("variant_class") or None,
                "hgvsp": best.get("hgvsp") or None,
                "amino_acids": best.get("amino_acids") or None,
                "protein_position": best.get("protein_position") or None,
                "sift": best.get("sift") or None,
                "polyphen": best.get("polyphen") or None,
                "alphamissense": best.get("alphamissense_class") or None,
                "alphamissense_score": best.get("alphamissense_score"),
                "source": "prediction (Ensembl)",
            }
            locus = (key[0], int(key[1]), key[2], key[3])
            _ANSWERED[(read_from, locus)] = answer
            result[locus] = dict(answer)
    return result


def frequencies_on_this_machine(ensembl_cache: Optional[Path] = None) -> bool:
    """Whether the snapshot's `frequency` group is here, so a change without a figure can be told from no check."""
    return "frequency" in ensembl_group_dirs(ensembl_cache or default_ensembl_cache_dir(load_dotenv_file=False), ["frequency"])[0]


def allele_frequencies(loci: list[Locus], ensembl_cache: Optional[Path] = None) -> dict[Locus, float]:
    """The share of chromosomes in gnomAD's genomes carrying each exact change (chrom, start, ref, alt), from the
    snapshot's `frequency` group; absent when the snapshot, the change or its figure is not on this machine."""
    cache = ensembl_cache or default_ensembl_cache_dir(load_dotenv_file=False)
    groups, missing = ensembl_group_dirs(cache, ["frequency"]) if loci else ({}, {})
    if "frequency" not in groups:
        if loci:
            log_message(message_type="allele_frequencies_skipped", reason=missing.get("frequency", "not pulled"))
        return {}
    wanted = pl.DataFrame(
        sorted({(normalize_chrom(c), int(s), r, a) for c, s, r, a in loci}), orient="row",
        schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String})
    found: dict[Locus, float] = {}
    for chrom in wanted["chrom"].unique().sort().to_list():
        core_file = cache / "data" / f"homo_sapiens-chr{chrom}.parquet"
        frequency_file = groups["frequency"] / f"homo_sapiens-chr{chrom}.parquet"
        if not core_file.exists() or not frequency_file.exists():
            continue
        here = wanted.filter(pl.col("chrom") == chrom)
        core = (pl.scan_parquet(core_file).filter(pl.col("start").is_in(here["start"].unique().to_list()))
                .join(here.lazy(), on=["chrom", "start", "ref", "alt"], how="inner")
                .select("chrom", "start", "ref", "alt", "row_idx").collect())
        if core.is_empty():
            continue
        rows = (pl.scan_parquet(frequency_file).filter(pl.col("row_idx").is_in(core["row_idx"].unique().to_list()))
                .select("row_idx", "af_gnomad_genomes").collect().join(core, on="row_idx", how="inner")
                .drop_nulls("af_gnomad_genomes")
                .group_by("chrom", "start", "ref", "alt").agg(pl.col("af_gnomad_genomes").max()))
        found.update({(c, int(s), r, a): float(f) for c, s, r, a, f in rows.iter_rows()})
    return found


# Where in or near a gene the most severe consequence lies, for the badge's colour (Anton, 2026-12-21: "a visual code
# on where the mutation is (intron/exon/etc) and what type it is").
_REGIONS: tuple[tuple[str, frozenset[str]], ...] = (
    ("coding", frozenset({"stop_gained", "frameshift_variant", "stop_lost", "start_lost", "inframe_insertion",
                          "inframe_deletion", "missense_variant", "protein_altering_variant", "synonymous_variant",
                          "stop_retained_variant", "start_retained_variant", "incomplete_terminal_codon_variant",
                          "coding_sequence_variant", "transcript_ablation", "transcript_amplification"})),
    ("splice", frozenset({"splice_acceptor_variant", "splice_donor_variant", "splice_donor_5th_base_variant",
                          "splice_region_variant", "splice_donor_region_variant", "splice_polypyrimidine_tract_variant"})),
    ("utr", frozenset({"5_prime_UTR_variant", "3_prime_UTR_variant"})),
    ("intron", frozenset({"intron_variant"})),
    ("noncoding", frozenset({"non_coding_transcript_exon_variant", "non_coding_transcript_variant",
                             "mature_miRNA_variant", "NMD_transcript_variant"})),
    ("near", frozenset({"upstream_gene_variant", "downstream_gene_variant", "regulatory_region_variant",
                        "TF_binding_site_variant"})),
)


def region_of(consequence: str) -> str:
    """The region a consequence term lies in: coding, splice, utr, intron, noncoding, near, else between (genes)."""
    return next((name for name, terms in _REGIONS if consequence in terms), "between")


def _where(record: dict) -> Optional[str]:
    """ "exon 3 of 4" or "intron 2 of 3" from the transcript's own numbering, else None."""
    for part in ("exon", "intron"):
        value = str(record.get(part) or "")
        if "/" in value:
            number, total = value.split("/", 1)
            return f"{part} {number} of {total}"
    return None


def allele_asked(v: dict) -> Optional[str]:
    """The allele of a row a reference is asked about: the effect allele where it is an ALT of the row, else the row's
    single ALT; None for a row with several ALTs and no effect allele among them, rather than a guess."""
    alts = [a for a in str(v.get("alt") or "").split("/") if a]
    return v["effect_allele"] if v.get("effect_allele") in alts else (alts[0] if len(alts) == 1 else None)


def _loci_asked(variants: list[dict]) -> dict[int, Locus]:
    keys: dict[int, Locus] = {}
    for i, v in enumerate(variants):
        allele = allele_asked(v)
        if v.get("chrom") and v.get("start") and allele:
            keys[i] = (normalize_chrom(str(v["chrom"])), int(v["start"]), str(v.get("ref") or ""), allele)
    return keys


def read_ahead(variants: list[dict], ensembl_cache: Optional[Path] = None) -> None:
    """Read the answers for every section's rows in one pass, so `apply_variant_biology` finds each of them read."""
    consequences_at(sorted(set(_loci_asked(variants).values())), ensembl_cache)


def apply_variant_biology(variants: list[dict], ensembl_cache: Optional[Path] = None) -> int:
    """Stamp `biology` on each row whose position and allele the snapshot knows; returns how many got one.

    The allele asked is `allele_asked`'s; a row where it names none gets none.
    """
    keys = _loci_asked(variants)
    found = consequences_at(sorted(set(keys.values())), ensembl_cache)
    for i, v in enumerate(variants):
        v["biology"] = found.get(keys[i]) if i in keys else None
    return sum(1 for v in variants if v.get("biology"))
