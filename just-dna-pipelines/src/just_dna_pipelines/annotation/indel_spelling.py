"""One definition of "the same indel, spelled elsewhere", for both engines.

Inside a repeat one deletion or insertion has several valid spellings: the dog's ABCB1 deletion is
`14:13726593 GCTAT>G` left-aligned and `14:13726595 TATCT>T` two bases on; CYP2C9 *25 is ten bases removed at
any of eight placements. Their letters are rotations of each other, so comparing positions and letters never
matches them. A caller left-aligns, a paper or a module may not, and a person who carries the change then read
as not carrying it.

`same_event` is the proof: two spellings are the same change when each turns the reference into the same
sequence over the stretch both cover. No FASTA is read: the two `ref` strings are the reference, so they must
agree where they overlap and leave no base between them unknown; otherwise nothing is proven and the answer is
no. The phenotype caller (`phenotype_caller.collect_site_evidence`) has matched its haplotype sites this way
since it was written; the per-position engine (`hf_logic.annotate_vcf_with_module_weights`) joined on position
and `ref` alone and missed every such carrier. Both now ask here.

`find_respellings` is the per-position engine's use of it: for a module's indel sites that the sample does not
write in the module's spelling, the sample's indel records within `INDEL_WINDOW_BP` that are the same event,
rewritten into the module's spelling (`translate`), with the file's own spelling kept beside them. Exactly one
record may qualify for a site: two is a refusal, recorded, never a pick.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import polars as pl
from eliot import log_message
from just_dna_format.alleles import parsimony_reduce

# A structural allele is one whose spelling is not plain bases: a symbolic `<DEL>`/`<CN0>`, or anything
# outside the nucleotide alphabet. An SNV VCF cannot confirm it.
_BASE_ALLELE = re.compile(r"^[ACGTN]+$", re.IGNORECASE)

# A haplotype may carry "either of these letters" at a position (`[AG]`, the phenotype caller's own spelling
# for two lines of one haplotype and position; see `phenotype_caller._with_alternative`). A bare IUPAC letter
# is NOT read as either: `D` is how some sources spell a deletion.
_EITHER = re.compile(r"^\[([ACGT]{2,4})\]$")

_ALT_SPLIT = re.compile(r"[,|]")

#: How far from an indel site the same event is looked for under another spelling. An indel in a repeat has
#: several valid VCF spellings (ABO's A2 c.1061delC is `GGG>GG` at 133255670 in Ensembl and `CG>C` at
#: 133255669 left-normalized), and a reference cache can place an rsID one base off. ±10 bp covers both.
INDEL_WINDOW_BP = 10

#: Columns a respelled row carries beside the module's spelling: the record as the file wrote it.
FILE_START, FILE_REF, FILE_ALT, FILE_GENOTYPE = "file_start", "file_ref", "file_alt", "file_genotype"
FILE_SPELLING_COLUMNS: tuple[str, ...] = (FILE_START, FILE_REF, FILE_ALT, FILE_GENOTYPE)


def either_letters(allele: Optional[str]) -> Optional[frozenset[str]]:
    """The letters an either-allele (`[AG]`) stands for, or None for any other allele."""
    found = _EITHER.match(allele) if allele is not None else None
    return frozenset(found[1]) if found is not None else None


def is_structural_allele(allele: Optional[str]) -> bool:
    if allele is None or allele == "":
        return False
    if either_letters(allele) is not None:
        return False
    return not bool(_BASE_ALLELE.match(allele))


def split_alt(alt: Optional[str]) -> list[str]:
    """Split a multi-allelic ALT string delimited by ``,`` (VCF) or ``|`` (the normalized parquet)."""
    if not alt:
        return []
    return [allele for allele in _ALT_SPLIT.split(alt) if allele]


def same_event(site_start: int, site_ref: str, site_allele: str,
               record_start: int, record_ref: str, record_alt: str) -> bool:
    """Whether two indel spellings at different anchors change the reference into the same sequence.

    Apply each spelling to the reference over the stretch both cover and compare. The two ``ref`` strings
    are the reference, so they must agree where they overlap and leave no gap between them; otherwise
    nothing is proven and the answer is no.
    """
    if is_structural_allele(site_allele) or is_structural_allele(record_alt):
        return False
    if len(site_allele) - len(site_ref) != len(record_alt) - len(record_ref) or len(site_allele) == len(site_ref):
        return False
    low = min(site_start, record_start)
    high = max(site_start + len(site_ref), record_start + len(record_ref))
    reference: list[Optional[str]] = [None] * (high - low)
    for start, ref in ((site_start, site_ref), (record_start, record_ref)):
        for offset, base in enumerate(ref.upper()):
            index = start - low + offset
            if reference[index] not in (None, base):
                return False
            reference[index] = base
    if None in reference:
        return False
    whole = "".join(reference)

    def applied(start: int, ref: str, allele: str) -> str:
        return whole[: start - low] + allele.upper() + whole[start - low + len(ref):]

    return applied(site_start, site_ref, site_allele) == applied(record_start, record_ref, record_alt)


def site_allele_for(meta: dict, site_start: int, record_start: int, record_ref: str,
                    record_alt: str) -> Optional[str]:
    """The site's non-ref allele a record's ALT stands for: same trimmed letters, or the same result.

    ``meta`` is the site: ``ref`` and ``alleles`` (every allele the site names, its ref among them).
    """
    site_ref = meta["ref"]
    event = parsimony_reduce([record_ref, record_alt])
    for allele in sorted(meta["alleles"]):
        if allele == site_ref or is_structural_allele(allele):
            continue
        if parsimony_reduce([site_ref, allele]) == event or same_event(
                site_start, site_ref, allele, record_start, record_ref, record_alt):
            return allele
    return None


def translate(alleles: list[str], record_ref: str, record_alts: list[str], meta: dict,
              site_start: int, record_start: int) -> list[str]:
    """Rewrite a record's alleles into the site's spelling, for a record matched in the indel window.

    The record's ref becomes the site's ref, and each record ALT that represents the same event as
    one of the site's non-ref alleles becomes that allele. An ALT that represents none of them is kept
    verbatim: it then matches nothing, which is the honest outcome (a different event was seen).
    Where its verbatim letters happen to spell one of the site's own alleles (a deletion `AT>A` under the
    rsID of an `A>G` site: its `A` is not the site's reference `A`), it is written as `ref>alt` instead, so
    another event is never read as one of the site's alleles.
    """
    site_ref = meta["ref"]
    mapping = {record_ref: site_ref}
    for alt in record_alts:
        allele = site_allele_for(meta, site_start, record_start, record_ref, alt)
        if allele is not None:
            mapping[alt] = allele
        elif alt in meta["alleles"] or alt == site_ref:
            mapping[alt] = f"{record_ref}>{alt}"
    return [mapping.get(a, a) for a in alleles]


@dataclass(frozen=True)
class Respellings:
    """What `find_respellings` found for one module on one sample.

    ``respelled``: the sample records that are a module indel site's event under another spelling, one row
    per site, in the sample frame's own columns with ``chrom``/``start``/``end``/``ref``/``alt``/``genotype``
    rewritten into the module's spelling and ``FILE_SPELLING_COLUMNS`` holding the record as the file wrote
    it. ``ambiguous``: the sites (``chrom``, ``start``, ``candidates``) where more than one record
    qualified, so none was taken.
    """

    respelled: pl.DataFrame
    ambiguous: pl.DataFrame

    @property
    def sites(self) -> pl.DataFrame:
        """Every site an event of its shape was seen at under another spelling: ``chrom``, ``start``.
        The file has a call for each, so none may be read as absent."""
        return pl.concat([self.respelled.select("chrom", "start"), self.ambiguous.select("chrom", "start")]).unique()


def _is_indel_record() -> pl.Expr:
    """A sample record with an ALT of another length than its REF (ALTs joined with `|`)."""
    lengths = pl.col("alt").str.split("|").list.eval(pl.element().str.len_chars())
    ref = pl.col("ref").str.len_chars()
    return pl.col("alt").is_not_null() & pl.col("ref").is_not_null() & ((lengths.list.max() != ref) | (lengths.list.min() != ref))


def _indel_sites(lead_lf: pl.LazyFrame) -> list[dict]:
    """The module's indel sites, one per ``(chrom, start, ref)``: its ``ref`` and every allele it names."""
    names = set(lead_lf.collect_schema().names())
    if not {"chrom", "start", "ref", "alts"} <= names:
        return []
    lengths = pl.col("alts").list.eval(pl.element().str.len_chars())
    ref = pl.col("ref").str.len_chars()
    rows = (
        lead_lf.filter(pl.col("chrom").is_not_null() & pl.col("start").is_not_null() & pl.col("ref").is_not_null())
        .filter((lengths.list.max() != ref) | (lengths.list.min() != ref))
        .select("chrom", "start", "ref", "alts")
        .unique()
        .collect()
    )
    sites: dict[tuple[str, int, str], set[str]] = {}
    for chrom, start, site_ref, alts in rows.iter_rows():
        sites.setdefault((str(chrom), int(start), site_ref), {site_ref}).update(a for a in alts or [] if a)
    return [
        {"chrom": chrom, "start": start, "ref": site_ref, "alleles": alleles}
        for (chrom, start, site_ref), alleles in sorted(sites.items())
        if any(len(a) != len(site_ref) for a in alleles if not is_structural_allele(a))
    ]


def find_respellings(vcf_lf: pl.LazyFrame, lead_lf: pl.LazyFrame, window_bp: int = INDEL_WINDOW_BP) -> Optional[Respellings]:
    """The sample's indel records that are a module indel site's event under another spelling.

    ``vcf_lf`` is the normalized sample frame (contigs already folded onto the module's), ``lead_lf`` the
    module's lead table with ``chrom``, ``start``, ``ref`` and ``alts``. None when the module has no indel
    site or the frames lack the columns, so a module of SNVs costs nothing.

    Only the sample's indel records within ``window_bp`` of a module indel site are collected: an equi-join
    on the window's positions, never the whole sample. A site the sample already writes in the module's own
    spelling (a record at its position with its ``ref``) is left to the exact join. For each other site, the
    records one of whose ALTs is the site's event (`site_allele_for`) are counted: one is respelled, more
    than one is refused and recorded with its candidates.
    """
    vcf_names = vcf_lf.collect_schema().names()
    if not {"chrom", "start", "ref", "alt", "genotype"} <= set(vcf_names):
        return None
    sites = _indel_sites(lead_lf)
    if not sites:
        return None
    start_type = vcf_lf.collect_schema()["start"]
    window = pl.DataFrame(
        {
            "chrom": [site["chrom"] for site in sites for _ in range(-window_bp, window_bp + 1)],
            "start": [site["start"] + offset for site in sites for offset in range(-window_bp, window_bp + 1)],
            "_site": [index for index, _ in enumerate(sites) for _ in range(-window_bp, window_bp + 1)],
        }
    ).filter(pl.col("start") > 0).with_columns(pl.col("start").cast(start_type))
    near = (
        vcf_lf.filter(_is_indel_record())
        .join(window.lazy(), on=["chrom", "start"], how="inner")
        .collect()
    )
    respelled: list[dict] = []
    ambiguous: list[dict] = []
    for index, site in enumerate(sites):
        records = near.filter(pl.col("_site") == index).drop("_site")
        if not records.height:
            continue
        rows = records.to_dicts()
        if any(row["start"] == site["start"] and row["ref"] == site["ref"] for row in rows):
            continue
        hits = [
            row for row in rows
            if any(site_allele_for(site, site["start"], int(row["start"]), row["ref"], alt) is not None
                   for alt in split_alt(row["alt"]))
        ]
        if len(hits) > 1:
            candidates = [f"{site['chrom']}:{h['start']} {h['ref']}>{h['alt']}" for h in hits]
            ambiguous.append({"chrom": site["chrom"], "start": site["start"], "candidates": "; ".join(candidates)})
            log_message(message_type="indel_spelling", step="respelling_not_unique",
                        site=f"{site['chrom']}:{site['start']} {site['ref']}", candidates=candidates)
        elif hits:
            respelled.append(_respelled_row(hits[0], site))
    if not respelled and not ambiguous:
        return None
    file_types = {FILE_START: start_type, FILE_REF: pl.String, FILE_ALT: pl.String, FILE_GENOTYPE: pl.List(pl.String)}
    schema = {**{name: near.schema[name] for name in vcf_names}, **file_types}
    return Respellings(
        respelled=pl.DataFrame(respelled, schema=schema),
        ambiguous=pl.DataFrame(ambiguous, schema={"chrom": near.schema["chrom"], "start": start_type, "candidates": pl.String}),
    )


def _respelled_row(record: dict, site: dict) -> dict:
    """A sample record written in the site's spelling, with the file's own spelling kept beside it."""
    alts = split_alt(record["alt"])
    args = (record["ref"], alts, site, site["start"], int(record["start"]))
    row = dict(record)
    row.update({
        "start": site["start"],
        "ref": site["ref"],
        "alt": "|".join(translate(alts, *args)),
        # The normalized frame's genotype is the called alleles sorted; kept so after the rewrite.
        "genotype": sorted(translate(list(record["genotype"] or []), *args)),
        FILE_START: record["start"],
        FILE_REF: record["ref"],
        FILE_ALT: record["alt"],
        FILE_GENOTYPE: record["genotype"],
    })
    if "end" in row:
        row["end"] = site["start"] + len(site["ref"]) - 1
    return row


def with_respellings(vcf_lf: pl.LazyFrame, found: Optional[Respellings]) -> pl.LazyFrame:
    """The sample frame with its respelled records added at the module's positions.

    The records stay where the file wrote them as well: a record is not moved, it is also read at the site
    it is the event of. The file-spelling columns are added only when something was respelled, null on
    every other row, so a run with no respelling writes the frame it always wrote.
    """
    if found is None or not found.respelled.height:
        return vcf_lf
    return pl.concat([vcf_lf, found.respelled.lazy()], how="diagonal_relaxed")
