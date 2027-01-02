"""Another change at a place a module tests, in plain words.

A file may show a change at a tested place that is not the one the module tests: a letter added (`A>AT`) where the
module tests a letter removed (`AT>A`), or `T>C` where it tests `T>G`. The engine gives such a call no row. Its letters
alone mislead, since `A/AT` reads the same for the letter added and the letter removed: a comparison showed the added
letter as "A/AT, no result in the module" above a module that lists A/AT (Bones 0.1.11, just-dna-curation's model
reviewer, 2027-01-02). So both changes are named.
"""

from __future__ import annotations

from typing import Iterable, Optional

import polars as pl
from just_dna_format.alleles import split_genotype
from just_dna_format.vrs import normalize_chrom

from just_dna_pipelines.annotation.ensembl_lookup import trimmed
from just_dna_pipelines.annotation.hf_modules import ModuleInfo, ModuleTable, scan_module_table

Site = tuple[str, int]
#: A change as written: the reference letters, then the letters in their place.
Change = tuple[str, str]

_NUMBERS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
#: Longer alleles are cut: a deletion can be written with hundreds of letters.
_LONGEST_SHOWN = 12


def changes(ref: Optional[str], genotype: object) -> list[Change]:
    """The changes a genotype carries against ``ref``, each once; alleles that are no letters (`*`, `<DEL>`) left out."""
    if not ref or genotype is None:
        return []
    alleles = split_genotype(genotype) if isinstance(genotype, str) else list(genotype)
    return [(ref, a) for a in dict.fromkeys(alleles) if a and a != ref and set(a) <= set("ACGTN")]


def _same(change: Change) -> tuple[int, str, str]:
    """The change alone, equal for two spellings of it that start at one place (`AT>A` and `ATT>AT`)."""
    return trimmed(0, *change)


def _shown(letters: str) -> str:
    return letters if len(letters) <= _LONGEST_SHOWN else f"{letters[:_LONGEST_SHOWN // 2]}… ({len(letters)} letters)"


def change_words(change: Change) -> str:
    """`one letter added (A to AT)`, `two letters removed (ATT to A)`, `T changed to C`."""
    ref, alt = change
    _, short_ref, short_alt = trimmed(0, ref, alt)
    size = abs(len(ref) - len(alt))
    if size and (short_ref.startswith(short_alt) or short_alt.startswith(short_ref)):
        number = _NUMBERS[size] if size < len(_NUMBERS) else str(size)
        return f"{number} letter{'' if size == 1 else 's'} {'added' if len(alt) > len(ref) else 'removed'} ({_shown(ref)} to {_shown(alt)})"
    return f"{_shown(ref)} changed to {_shown(alt)}"


def other_change(in_file: Iterable[Change], tested: Iterable[Change]) -> Optional[dict[str, str]]:
    """``file`` and ``module``: the change the module has no entry for, and the ones it tests here, in words
    (``tests`` says whether that is one change or several). None when the file shows no other change, or nothing is known of what the module tests."""
    known = {_same(c): c for c in tested}
    new = {_same(c): c for c in in_file if _same(c) not in known}
    if not known or not new:
        return None
    return {"file": " and ".join(change_words(c) for c in new.values()),
            "module": " and ".join(change_words(c) for c in known.values()),
            "tests": "a different change" if len(known) == 1 else "other changes"}


def tested_changes(module_name: str, module_info: Optional[ModuleInfo], sites: Iterable[Site]) -> dict[Site, list[Change]]:
    """The changes a module's lead table names at each of ``sites``, in the table's order of their letters. Empty for
    a module whose table states no reference letters, or whose texts this report may not show."""
    wanted = set(sites)
    if not wanted or module_info is None or module_info.texts_withheld:
        return {}
    lead = scan_module_table(module_name, ModuleTable.LEAD, module_info=module_info)
    if not {"chrom", "start", "ref", "genotype"} <= set(lead.collect_schema().names()):
        return {}
    rows = (lead.select("chrom", "start", "ref", "genotype")
            .filter(pl.col("start").is_in(sorted({s for _, s in wanted})) & pl.col("chrom").is_not_null())
            .collect())
    found: dict[Site, set[Change]] = {}
    for chrom, start, ref, genotype in rows.iter_rows():
        site = (normalize_chrom(str(chrom)), start)
        if site in wanted:
            found.setdefault(site, set()).update(changes(ref, genotype))
    return {site: sorted(named) for site, named in found.items()}
