"""Build `annotation/condition_facts.tsv.gz`: for each disease name ClinVar uses, how it is inherited and how common it is.

    python scripts/build_condition_facts.py DISEASE_NAMES GENCC_TSV FREQUENCY_TSV CLINVAR_DIR

DISEASE_NAMES: https://ftp.ncbi.nlm.nih.gov/pub/clinvar/disease_names (ClinVar's names with their MONDO and OMIM numbers).
GENCC_TSV: https://thegencc.org/download/action/submissions-export-tsv (GenCC, CC0).
FREQUENCY_TSV: just-dna-curation's `scout/leads/rare-condition-frequency.tsv` (Orphanet, CC BY 4.0).

CLINVAR_DIR: the enricher's ClinVar snapshot (`data/*.parquet`); its records use names DISEASE_NAMES lacks.

Diseases meet by MONDO or OMIM number, else by their full name, never by gene: BRCA1's rare Fanconi anaemia is not its breast cancer.
A disease several GenCC submitters inherit differently keeps every mode. Modes graded below moderate are left out.
"""

import csv
import gzip
import re
import sys
from collections import defaultdict
from pathlib import Path

import polars as pl

OUT = Path(__file__).parents[1] / "just-dna-pipelines/src/just_dna_pipelines/annotation/condition_facts.tsv.gz"
MODES = {"Autosomal recessive": "recessive", "Autosomal dominant": "dominant", "X-linked": "x_linked",
         "X-linked recessive": "x_linked"}
_ROMAN = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8"}
GRADES = {"Definitive", "Strong", "Moderate"}


#: Common inherited conditions Orphanet has no figure for: just-dna-curation's `scout/leads/inherited-condition-frequency.tsv`,
#: the sequenced UK Biobank volunteers of each. They count people who carry the change, most of whom may never be ill.
#: Only names of the whole condition: a figure for all its genes is not the figure of one ("Lynch syndrome 5").
_UKB = "UK Biobank volunteers"
CARRIED: dict[str, tuple[str, str, str]] = {
    "Lynch syndrome": ("about 150 in 100,000", "Lynch syndrome", "PMID 32347951"),
    "Hereditary nonpolyposis colon cancer": ("about 150 in 100,000", "Lynch syndrome", "PMID 32347951"),
    "Hereditary nonpolyposis colorectal neoplasms": ("about 150 in 100,000", "Lynch syndrome", "PMID 32347951"),
    "Hereditary breast ovarian cancer syndrome": (
        "about 470 in 100,000", "Inherited breast and ovarian cancer (BRCA1, BRCA2)", "PMID 32347951"),
    "Familial hypercholesterolemia": ("about 260 in 100,000", "High cholesterol inherited in one copy", "PMID 32347951"),
    "Hypertrophic cardiomyopathy": ("about 250 in 100,000", "Inherited thick heart muscle", "PMID 34503678"),
}


def rows(path: str, quoting: int = csv.QUOTE_MINIMAL) -> list[dict[str, str]]:
    csv.field_size_limit(sys.maxsize)
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t", quoting=quoting))


def words(name: str) -> str:
    """A name's words in any order, so "Neurofibromatosis, type 1" meets "neurofibromatosis type 1"."""
    return " ".join(sorted(_ROMAN.get(w, w) for w in re.findall(r"[a-z0-9]+", name.lower())))


def frequency_for(name: str, ids: list[str], by_id: dict[str, dict], by_name: dict[str, dict]) -> dict | None:
    """The figure for the disease itself: by name, by MONDO number, else by OMIM number where the two do not carry
    different MONDO numbers (Orphanet files semantic dementia under frontotemporal dementia's OMIM number). None for a
    susceptibility: how many people have malaria is not how many are prone to it."""
    if "susceptib" in name.lower():
        return None
    mondo = [i for i in ids if i.startswith("MONDO:")]
    found = by_name.get(words(name)) or next((by_id[i] for i in mondo if i in by_id), None)
    if found is None and (row := next((by_id[i] for i in ids if i in by_id), None)):
        found = None if mondo and row["mondo"] else row
    return found


def main(names_path: str, gencc_path: str, frequency_path: str, clinvar_dir: str) -> None:
    modes: dict[str, set[str]] = defaultdict(set)
    same: dict[str, set[str]] = defaultdict(set)
    titled: dict[str, set[str]] = defaultdict(set)
    for r in rows(gencc_path):
        ids = {r["disease_curie"], r["disease_original_curie"], r["submitted_as_disease_id"]} - {""}
        for title in {words(r["disease_title"]), words(r["disease_original_title"]), words(r["submitted_as_disease_name"])} - {""}:
            titled[title].add(r["disease_curie"])
        for i in ids:
            same[i].add(r["disease_curie"])
            if r["classification_title"] in GRADES and r["moi_title"] in MODES:
                modes[i].add(f"{r['gene_symbol']}:{MODES[r['moi_title']]}")
    frequency: dict[str, dict[str, str]] = {}
    # `omim_subtypes` are narrower diseases: a figure for the group is not theirs.
    for r in rows(frequency_path):
        for i in [f"MONDO:{m}" for m in r["mondo"].split()] + [f"OMIM:{m}" for m in r["omim"].split()]:
            frequency[i] = r

    ids_of: dict[str, set[str]] = defaultdict(set)
    # ClinVar's file quotes nothing: a name that opens with a quotation mark is not the start of a quoted cell.
    for r in rows(names_path, csv.QUOTE_NONE):
        found = set(re.findall(r"MONDO:\d+", r["SourceID"] or ""))
        if re.fullmatch(r"\d{6}", r["DiseaseMIM"] or ""):
            found.add(f"OMIM:{r['DiseaseMIM']}")
        ids_of[r["#DiseaseName"]] |= found

    used = pl.scan_parquet(f"{clinvar_dir}/data/*.parquet").select(pl.col("condition").str.split("|")).explode("condition", empty_as_null=False)
    for name in used.unique().collect()["condition"].drop_nulls():
        ids_of[name.strip()]
    named = {}
    for r in rows(frequency_path):
        named[words(r["condition"])] = r
    for name, ids in ids_of.items():
        ids |= titled.get(words(name), set())
        ids |= set().union(*(same.get(i, set()) for i in ids))

    kept = 0
    with gzip.GzipFile(OUT, "wb", mtime=0) as handle:
        handle.write(b"name\tids\tmodes\thow_common\tmeaning\twhere\tcounted\tsource\n")
        for name, ids in sorted(ids_of.items()):
            ordered = sorted(ids)
            its_modes = sorted(set().union(*(modes.get(i, set()) for i in ordered)))
            f = frequency_for(name, ordered, frequency, named)
            carried = CARRIED.get(name)
            if not its_modes and f is None and carried is None:
                continue
            kept += 1
            cells = [name, ",".join(ordered), ",".join(its_modes)] + ([f["how_common"], f["meaning"], f["where"], f["condition"], "Orphanet"] if f else [""] * 5)
            if carried:
                cells[3:] = [carried[0], "carry the change", _UKB, carried[1], carried[2]]
            handle.write(("\t".join(c.replace("\t", " ") for c in cells) + "\n").encode())
    print(kept, "names", OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main(*sys.argv[1:])
