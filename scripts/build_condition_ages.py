"""Build the ages behind the report's *Ages and risks* tab (`annotation/condition_ages.tsv`).

    uv run python scripts/build_condition_ages.py CONDITION_FACTS_CSV COMMIT

CONDITION_FACTS_CSV is just-dna-curation's `index/condition_facts.csv` and COMMIT the commit it was read at. `TERMS` gives
each condition the ontology terms its module rows carry; a condition of the file it lacks stops the build, so none is
left out without a word. `NOTES` says, for a reader, where the records or the studies count something else.
"""

import csv
import sys
from pathlib import Path

OUT = Path(__file__).parents[1] / "just-dna-pipelines/src/just_dna_pipelines/annotation/condition_ages.tsv"

TERMS: dict[str, str] = {
    "Osteoarthritis": "MONDO_0005178", "Osteoarthritis of the hip": "MONDO_0006629",
    "Osteoarthritis of the knee": "MONDO_0005416", "Long-lasting back pain": "EFO_0022861",
    "Migraine": "MONDO_0005277", "Carpal tunnel syndrome": "MONDO_0007275", "Breaking any bone": "MONDO_0005315",
    "Broken wrist or forearm": "HP_0003961", "Broken hip": "MONDO_0005327", "Weak grip in later life": "HP_0033466",
    "Trigger finger": "EFO_0010822", "Dupuytren's disease": "EFO_0004229",
    "Alzheimer's disease": "EFO_0000249|MONDO_0004975", "Parkinson's disease": "MONDO_0005180",
    "Stroke, any kind": "MONDO_0005098", "Stroke from a clot": "MONDO_1060198|MONDO_0005490|EFO_1001504",
    "Stroke from a clot in the heart": "EFO_1001976", "Prostate cancer": "MONDO_0008315",
    "Coronary heart disease": "MONDO_0005010", "Atrial fibrillation": "MONDO_0004981",
    "Blood clots in the veins": "EFO_0004286", "Type 2 diabetes": "MONDO_0005148", "Kidney stones": "MONDO_0008171",
    "Glaucoma": "MONDO_0005338", "Keratoconus": "MONDO_0015486", "Fuchs corneal dystrophy": "MONDO_0005321",
    "Otosclerosis": "MONDO_0005349", "Vertigo": "HP_0002321", "Barrett's oesophagus": "MONDO_0013662",
    "Eosinophilic oesophagitis": "MONDO_0005361", "Gallstones": "MONDO_0005346", "Diverticular disease": "EFO_0009959",
    "Haemorrhoids": "MONDO_0004872", "Groin hernia": "HP_0000023", "Irritable bowel syndrome": "MONDO_0005052",
    "Primary biliary cholangitis": "MONDO_0005388", "Liver scarring from alcohol": "MONDO_0006644",
    "Acne": "MONDO_0011438", "Eczema (atopic dermatitis)": "MONDO_0004980", "Hand eczema": "EFO_0022959",
    "Rough sun patches (actinic keratosis)": "MONDO_0005173", "Melanoma": "MONDO_0005012",
    "Insomnia": "EFO_0007876", "Restless legs": "MONDO_0005391",
}
NOTES: dict[str, str] = {
    "Broken wrist or forearm": "ages and count: the wrist alone",
    "Alzheimer's disease": "ages and count: any dementia",
    "Coronary heart disease": "ages and count: heart attack",
    "Blood clots in the veins": "ages and count: without clots in the lung",
    "Kidney stones": "ages and count: any urinary stone",
    "Groin hernia": "ages and count: any hernia of the belly wall",
    "Primary biliary cholangitis": "ages and count: any autoimmune liver disease",
    "Liver scarring from alcohol": "ages and count: any liver disease from alcohol",
    "Eczema (atopic dermatitis)": "ages and count: any dermatitis",
    "Glaucoma": "studies counted open-angle glaucoma",
    "Barrett's oesophagus": "studies counted cancer of the gullet too",
    "Prostate cancer": "men only",
    "Long-lasting back pain": "ages: any low back pain seen in hospital",
    "Stroke, any kind": "ages: without one kind of bleed",
    "Fuchs corneal dystrophy": "ages: any inherited disease of the cornea",
}
COLUMNS = ("condition", "trait_ids", "note", "per_100000", "age_median", "age_q1", "age_q3", "finland_women", "finland_men")


def table_row(row: dict[str, str]) -> dict[str, str]:
    """One condition: England's ages where they were printed, else Finland's, else none."""
    name = row["condition"]
    english = bool(row["england_age_first_record"])
    if not english and row["england_per_100000"]:
        raise SystemExit(f"{name}: a count from England without an age")
    broader = row["england_fit"] if english else row["finland_fit"]
    if broader not in ("", "same") and name not in NOTES:
        raise SystemExit(f"{name}: the records count something else ({broader}) and NOTES does not say so")
    low, high = row["england_age_middle_half"].split(" to ") if english else ("", "")
    return {"condition": name, "trait_ids": TERMS[name], "note": NOTES.get(name, ""),
            "per_100000": row["england_per_100000"], "age_median": row["england_age_first_record"], "age_q1": low,
            "age_q3": high, "finland_women": "" if english else row["finland_age_first_women"],
            "finland_men": "" if english else row["finland_age_first_men"]}


def main(source: Path, commit: str) -> None:
    with source.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if unknown := {row["condition"] for row in rows} ^ set(TERMS):
        raise SystemExit(f"TERMS and the file differ on: {', '.join(sorted(unknown))}")
    with OUT.open("w", encoding="utf-8", newline="") as handle:
        handle.write(f"# just-dna-curation {commit}, index/condition_facts.csv, by scripts/build_condition_ages.py. England: "
                     "Kuan et al. 2019, PMID 31650125, CC BY 4.0. Finland: hospital registers, median age at first event, "
                     "Risteys (risteys.finngen.fi), kept only where England has no age.\n")
        writer = csv.DictWriter(handle, COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(table_row(row) for row in rows)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
