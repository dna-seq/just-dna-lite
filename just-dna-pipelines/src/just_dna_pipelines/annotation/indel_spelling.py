"""One definition of "the same indel, spelled elsewhere", for both engines.

Inside a repeat one deletion or insertion has several valid spellings: the dog's ABCB1 deletion is
`14:13726593 GCTAT>G` left-aligned and `14:13726595 TATCT>T` two bases on; CYP2C9 *25 is ten bases removed at
any of eight placements. Their letters are rotations of each other, so comparing positions and letters never
matches them. A caller left-aligns, a paper or a module may not, and a person who carries the change then read
as not carrying it.

`compare_events` is the one definition: each spelling is applied to the reference over the stretch both cover
and the results are compared. No FASTA is read: the two `ref` strings are the reference, so a base neither
names is unknown, and the answer is `same` only when the results are equal whatever those bases are,
`different` when they cannot be equal, `unproven` otherwise. `window_candidates` and `window_verdict` turn the
records near a site into one record to read or a refusal with its reason. The phenotype caller
(`phenotype_caller.gather_site_evidence`) and the per-position engine
(`hf_logic.annotate_vcf_with_module_weights`, which joined on position and `ref` alone and missed every such
carrier) both ask here. They differ in one stated thing: the caller also takes a record that inserts or
removes the same letters without the proof (`letters_suffice`, its behaviour since it was written), and the
per-position engine takes proof alone.

`find_respellings` is the per-position engine's use of it: for a module's indel sites that the sample does not
write in the module's spelling, the sample's indel records within `INDEL_WINDOW_BP` that are the same event,
rewritten into the module's spelling (`translate`), with the file's own spelling kept beside them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Literal, Optional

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


Verdict = Literal["same", "different", "unproven"]


def compare_events(site_start: int, site_ref: str, site_allele: str,
                   record_start: int, record_ref: str, record_alt: str) -> Verdict:
    """Whether two indel spellings change the reference into the same sequence: yes, no, or not shown.

    Each spelling is applied to the reference over the stretch both cover, and the two results are compared
    base by base. The two ``ref`` strings are all the reference there is, so a base neither names is unknown.
    ``same``: the results are equal whatever the unknown bases are. ``different``: the sizes differ, the two
    ``ref`` strings disagree where they overlap, or the results can be equal for no value of the unknown bases
    (one T removed at 100 and one at 108 of `AT......AT` would need the A at 108 to be a T). ``unproven``:
    equal for some values of the unknown bases and not for others; a one-base deletion written at both ends of
    a long run of one letter is the usual case, and only the reference itself could settle it.
    """
    if is_structural_allele(site_allele) or is_structural_allele(record_alt):
        return "different"
    if len(site_allele) - len(site_ref) != len(record_alt) - len(record_ref) or len(site_allele) == len(site_ref):
        return "different"
    low = min(site_start, record_start)
    high = max(site_start + len(site_ref), record_start + len(record_ref))
    known: dict[int, str] = {}
    for start, ref in ((site_start, site_ref), (record_start, record_ref)):
        for offset, base in enumerate(ref.upper()):
            if known.setdefault(start + offset, base) != base:
                return "different"

    # A result is a row of tokens: a reference position (its base known or not) or a written base.
    def applied(start: int, ref: str, allele: str) -> list[tuple[str, object]]:
        return ([("ref", p) for p in range(low, start)] + [("base", b) for b in allele.upper()]
                + [("ref", p) for p in range(start + len(ref), high)])

    def base_of(token: tuple[str, object]) -> Optional[str]:
        return known.get(token[1]) if token[0] == "ref" else str(token[1])

    # Tokens that must be equal for the results to be equal, gathered into classes; a class naming two
    # different bases is a contradiction, and a class that joins an unknown base to anything else is unproven.
    parent: dict[tuple[str, object], tuple[str, object]] = {}

    def find(token: tuple[str, object]) -> tuple[str, object]:
        while parent.setdefault(token, token) != token:
            token = parent[token]
        return token

    pairs = list(zip(applied(site_start, site_ref, site_allele), applied(record_start, record_ref, record_alt)))
    for left, right in pairs:
        parent[find(left)] = find(right)
    bases: dict[tuple[str, object], set[str]] = {}
    for token in list(parent):
        base = base_of(token)
        if base is not None:
            bases.setdefault(find(token), set()).add(base)
    if any(len(found) > 1 for found in bases.values()):
        return "different"
    proven = all(left == right or (base_of(left) is not None and base_of(right) is not None) for left, right in pairs)
    return "same" if proven else "unproven"


def _plain_alternatives(meta: dict) -> list[str]:
    """The site's alleles an indel record could be: plain bases, not its ref, not an either-allele
    (`[AG]` is four characters and one base; read as letters it would pass for an insertion)."""
    return [a for a in sorted(meta["alleles"])
            if a != meta["ref"] and not is_structural_allele(a) and either_letters(a) is None]


def same_event(site_start: int, site_ref: str, site_allele: str,
               record_start: int, record_ref: str, record_alt: str) -> bool:
    """Whether two indel spellings at different anchors are shown to be the same change (`compare_events`)."""
    return compare_events(site_start, site_ref, site_allele, record_start, record_ref, record_alt) == "same"


def site_allele_for(meta: dict, site_start: int, record_start: int, record_ref: str, record_alt: str,
                    letters_suffice: bool = False) -> Optional[str]:
    """The site's non-ref allele a record's ALT is shown to be.

    ``meta`` is the site: ``ref`` and ``alleles`` (every allele the site names, its ref among them). A record
    must be shown to be the same change (`same_event`). With ``letters_suffice`` the same inserted or removed
    letters are taken too, proof or not: the phenotype caller's older tolerance, kept for a module that
    spells a site one base off its real anchor (ABO's rs8176719 is `133257520 G>GC` in one reference cache
    and `133257521 T>TC` in a caller's file, which no reading of the reference makes equal) and for a record
    found by the site's rsID. It also takes one T removed eight bases from another for the same change, so
    the per-position engine never sets it.
    """
    site_ref = meta["ref"]
    event = parsimony_reduce([record_ref, record_alt])
    for allele in _plain_alternatives(meta):
        if same_event(site_start, site_ref, allele, record_start, record_ref, record_alt) or (
                letters_suffice and parsimony_reduce([site_ref, allele]) == event):
            return allele
    return None


def possible_allele_for(meta: dict, site_start: int, record_start: int, record_ref: str,
                        record_alt: str) -> Optional[str]:
    """The site's non-ref allele a record's ALT may be without being shown to be (`compare_events` unproven)."""
    for allele in _plain_alternatives(meta):
        if compare_events(site_start, meta["ref"], allele, record_start, record_ref, record_alt) == "unproven":
            return allele
    return None


def window_candidates(meta: dict, site_start: int, records: Iterable[dict],
                      letters_suffice: bool = False) -> tuple[list[dict], list[dict]]:
    """The records near an indel site that are its event under another spelling: ``(shown, possible)``.

    ``shown`` are the records one of whose ALTs `site_allele_for` takes; ``possible`` those that may be the
    event without being shown to be. `window_verdict` decides from the two lists.
    """
    shown: list[dict] = []
    possible: list[dict] = []
    for row in records:
        alts = split_alt(row.get("alt"))
        if not alts or row.get("ref") is None:
            continue
        args = (meta, site_start, int(row["start"]), row["ref"])
        if any(site_allele_for(*args, alt, letters_suffice=letters_suffice) is not None for alt in alts):
            shown.append(row)
        elif any(possible_allele_for(*args, alt) is not None for alt in alts):
            possible.append(row)
    return shown, possible


#: Why a site whose event may be nearby was not read from that record.
NOT_UNIQUE, NOT_SHOWN = "not_unique", "not_shown"
#: A record the quality filter dropped may be the site's event without being shown to be.
DROPPED_NOT_SHOWN = "dropped_not_shown"


def window_verdict(shown: list[dict], possible: list[dict]) -> tuple[Optional[dict], str]:
    """The one record to read a site from, or why none: ``(record, "")`` or ``(None, reason)``.

    Exactly one candidate, and it shown to be the event, is read. More than one candidate is a refusal
    (`NOT_UNIQUE`), never a pick; a single candidate that is only possible is a refusal too (`NOT_SHOWN`).
    No candidate at all is ``(None, "")``: nothing of the site's shape is near.
    """
    if len(shown) + len(possible) > 1:
        return None, NOT_UNIQUE
    if shown:
        return shown[0], ""
    return None, NOT_SHOWN if possible else ""


def translate(alleles: list[str], record_ref: str, record_alts: list[str], meta: dict,
              site_start: int, record_start: int, letters_suffice: bool = False) -> list[str]:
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
        allele = site_allele_for(meta, site_start, record_start, record_ref, alt, letters_suffice=letters_suffice)
        if allele is not None:
            mapping[alt] = allele
        elif alt in meta["alleles"] or alt == site_ref:
            mapping[alt] = f"{record_ref}>{alt}"
    return [mapping.get(a, a) for a in alleles]


def is_indel_site(meta: dict) -> bool:
    return any(len(a) != len(meta["ref"]) for a in _plain_alternatives(meta))


@dataclass(frozen=True)
class Respellings:
    """What `find_respellings` found for one module on one sample.

    ``respelled``: the sample records that are a module indel site's event under another spelling, one row
    per site, in the sample frame's own columns with ``chrom``/``start``/``end``/``ref``/``alt``/``genotype``
    rewritten into the module's spelling and ``FILE_SPELLING_COLUMNS`` holding the record as the file wrote
    it; None when there is none. ``refused``: the sites (``chrom``, ``start``, ``reason``, ``candidates``)
    where a record may be the event but was not read: more than one candidate (`NOT_UNIQUE`), or one that
    is not shown to be it (`NOT_SHOWN`), or no passing candidate and a dropped record that is only possibly
    the event (`DROPPED_NOT_SHOWN`). ``set_aside``: the sites (``chrom``, ``start``) with no passing
    candidate whose event a record the quality filter dropped is shown to be, written at another position.
    """

    respelled: Optional[pl.DataFrame]
    refused: pl.DataFrame
    set_aside: pl.DataFrame

    @property
    def respelled_sites(self) -> pl.DataFrame:
        if self.respelled is None:
            return self.set_aside.head(0)
        return self.respelled.select("chrom", pl.col("start").cast(pl.Int64)).unique()

    @property
    def sites(self) -> pl.DataFrame:
        """Every site an event of its shape was seen at under another spelling: ``chrom``, ``start``.
        The file has a record for each, so none may be read as absent."""
        return pl.concat([self.respelled_sites, self.refused.select("chrom", "start"), self.set_aside]).unique()


_REFUSED_SCHEMA = {"chrom": pl.String, "start": pl.Int64, "reason": pl.String, "candidates": pl.String}
_SITE_SCHEMA = {"chrom": pl.String, "start": pl.Int64}

NO_RESPELLINGS = Respellings(
    respelled=None, refused=pl.DataFrame(schema=_REFUSED_SCHEMA), set_aside=pl.DataFrame(schema=_SITE_SCHEMA)
)


def _is_indel_record() -> pl.Expr:
    """A sample record with an ALT of another length than its REF (ALTs joined with `|`)."""
    lengths = pl.col("alt").str.split("|").list.eval(pl.element().str.len_chars())
    ref = pl.col("ref").str.len_chars()
    return pl.col("alt").is_not_null() & pl.col("ref").is_not_null() & ((lengths.list.max() != ref) | (lengths.list.min() != ref))


def _indel_sites(lead_lf: pl.LazyFrame) -> pl.DataFrame:
    """The module's indel sites, one per ``(chrom, start, ref)``: ``_site``, and every allele it names
    (its ``alts`` and the alleles of its genotypes)."""
    schema = lead_lf.collect_schema()
    named = [name for name in ("alts", "genotype") if schema.get(name) == pl.List(pl.String)]
    if not {"chrom", "start", "ref"} <= set(schema.names()) or not named:
        return pl.DataFrame()
    lengths = pl.col("alleles").list.eval(pl.element().str.len_chars())
    ref = pl.col("ref").str.len_chars()
    return (
        lead_lf.filter(pl.col("chrom").is_not_null() & pl.col("start").is_not_null() & pl.col("ref").is_not_null())
        .select("chrom", pl.col("start").cast(pl.Int64), "ref",
                pl.concat_list([pl.col(name).fill_null([]) for name in named]).alias("alleles"))
        .explode("alleles", empty_as_null=True)
        .filter(pl.col("alleles").is_not_null() & (pl.col("alleles") != ""))
        .unique()
        .group_by("chrom", "start", "ref")
        .agg(pl.col("alleles").sort())
        .filter((lengths.list.max() != ref) | (lengths.list.min() != ref))
        .sort("chrom", "start", "ref")
        .with_row_index("_site")
        .collect()
    )


def _records_near(records_lf: pl.LazyFrame, sites: pl.DataFrame, window_bp: int) -> dict[int, list[dict]]:
    """The indel records within ``window_bp`` of each site, by site: an equi-join on the windows' positions,
    so only those records are collected, never the whole sample."""
    start_type = records_lf.collect_schema()["start"]
    window = (
        sites.lazy()
        .select("chrom", "_site", pl.int_ranges(pl.col("start") - window_bp, pl.col("start") + window_bp + 1).alias("start"))
        .explode("start", empty_as_null=True)
        .filter(pl.col("start") > 0)
        .with_columns(pl.col("start").cast(start_type))
    )
    near = records_lf.filter(_is_indel_record()).join(window, on=["chrom", "start"], how="inner").collect()
    # Sorted: the join's row order is not kept, and the candidates are named in the refusal.
    near = near.sort("_site", "start", "ref", "alt")
    return {int(key[0]): frame.drop("_site").to_dicts() for key, frame in near.partition_by("_site", as_dict=True).items()}


def _spelled(row: dict) -> str:
    return f"{row['chrom']}:{row['start']} {row['ref']}>{row['alt']}"


def find_respellings(vcf_lf: pl.LazyFrame, lead_lf: pl.LazyFrame, dropped_calls: Optional[pl.LazyFrame] = None,
                     window_bp: int = INDEL_WINDOW_BP) -> Respellings:
    """The sample's indel records that are a module indel site's event under another spelling.

    ``vcf_lf`` is the normalized sample frame (contigs already folded onto the module's), ``lead_lf`` the
    module's lead table with ``chrom``, ``start``, ``ref`` and its alleles, ``dropped_calls`` the records the
    quality filter set aside. `NO_RESPELLINGS` when the module has no indel site or the frames lack the
    columns, so a module of SNVs costs nothing.

    A site the sample already writes in the module's own spelling (a record at its position with its
    ``ref``) is left to the exact join. For each other site the nearby records are judged by
    `window_candidates` and `window_verdict`, the phenotype caller's own rule: one record shown to be the
    event is respelled; anything less is refused with its reason. A site with no passing candidate whose
    event a dropped record is shown to be is ``set_aside``: read by the caller of the file, not clearly
    enough. Where the dropped record is only possibly the event, the site is refused instead.
    """
    vcf_names = vcf_lf.collect_schema().names()
    if not {"chrom", "start", "ref", "alt", "genotype"} <= set(vcf_names):
        return NO_RESPELLINGS
    sites = _indel_sites(lead_lf)
    if not sites.height:
        return NO_RESPELLINGS
    metas = {int(row["_site"]): {"chrom": row["chrom"], "start": int(row["start"]), "ref": row["ref"],
                                 "alleles": set(row["alleles"]) | {row["ref"]}}
             for row in sites.iter_rows(named=True)}
    near = _records_near(vcf_lf, sites, window_bp)
    dropped_near: dict[int, list[dict]] = {}
    if dropped_calls is not None and {"chrom", "start", "ref", "alt"} <= set(dropped_calls.collect_schema().names()):
        dropped_near = _records_near(dropped_calls.select("chrom", "start", "ref", "alt"), sites, window_bp)

    respelled: list[dict] = []
    refused: list[dict] = []
    set_aside: list[dict] = []
    for index in sorted(set(near) | set(dropped_near)):
        site = metas[index]
        rows = near.get(index, [])
        if any(row["start"] == site["start"] and row["ref"] == site["ref"] for row in rows):
            continue
        shown, possible = window_candidates(site, site["start"], rows)
        record, reason = window_verdict(shown, possible)
        where = {"chrom": site["chrom"], "start": site["start"]}
        if record is not None:
            respelled.append(_respelled_row(record, site))
        elif reason:
            candidates = [_spelled(row) for row in shown + possible]
            refused.append({**where, "reason": reason, "candidates": "; ".join(candidates)})
            log_message(message_type="indel_spelling", step=f"respelling_{reason}",
                        site=f"{site['chrom']}:{site['start']} {site['ref']}", candidates=candidates)
        else:
            # A dropped record at the site's own position is already the filter's (`filtered_out_sites`);
            # only one written elsewhere is news.
            elsewhere = [row for row in dropped_near.get(index, []) if row["start"] != site["start"]]
            dropped_shown, dropped_possible = window_candidates(site, site["start"], elsewhere)
            if dropped_shown:
                set_aside.append(where)
            elif dropped_possible:
                # Only possibly the event: "read here, not clearly enough" would claim more than is known.
                refused.append({**where, "reason": DROPPED_NOT_SHOWN,
                                "candidates": "; ".join(_spelled(row) for row in dropped_possible)})
    if not respelled and not refused and not set_aside:
        return NO_RESPELLINGS
    schema = vcf_lf.collect_schema()
    file_types = {FILE_START: schema["start"], FILE_REF: pl.String, FILE_ALT: pl.String, FILE_GENOTYPE: pl.List(pl.String)}
    return Respellings(
        respelled=pl.DataFrame(respelled, schema={**dict(schema), **file_types}) if respelled else None,
        refused=pl.DataFrame(refused, schema=_REFUSED_SCHEMA),
        set_aside=pl.DataFrame(set_aside, schema=_SITE_SCHEMA),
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


def with_respellings(vcf_lf: pl.LazyFrame, found: Respellings) -> pl.LazyFrame:
    """The sample frame with its respelled records added at the module's positions.

    The records stay where the file wrote them as well: a record is not moved, it is also read at the site
    it is the event of. The file-spelling columns are added only when something was respelled, null on
    every other row, so a run with no respelling writes the frame it always wrote.
    """
    if found.respelled is None:
        return vcf_lf
    return pl.concat([vcf_lf, found.respelled.lazy()], how="diagonal_relaxed")
