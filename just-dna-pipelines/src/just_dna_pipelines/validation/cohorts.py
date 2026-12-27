"""The cohorts V8 can read (RM17): for each, where its survey answers and its people's files are.

A cohort is a small adapter: a function from a data folder to `Person`s (a participant code, the answers as a flat
question-to-answer row in the source's own words, and one file). What an answer means is not decided here: the
trait file maps each cohort's questions and words (`phenotype_traits.yaml`, a trait's `survey` block under the
cohort's `survey_key`). A cohort without a mapping for a trait was not asked it.

Cohorts are never pooled: one run reads one cohort, and its tables name it, the assembly its files were called on
and the terms its data are under. A cohort of files lifted from GRCh37 and one called on GRCh38 answer different
questions about the app (a lifted file is never restored).
"""

import csv
import json
import re
from pathlib import Path
from typing import Callable, Optional

from pydantic import BaseModel, Field

from just_dna_pipelines.validation.phenotype_concordance import Person, load_cohort

#: Not yet read by anyone on the project; replaced per cohort when its terms are checked.
TERMS_NOT_CHECKED = "terms not yet checked"


class Cohort(BaseModel):
    """What a table about a cohort must say beside its numbers."""

    id: str
    title: str
    survey_key: str = Field(description="The key of a trait's `survey` block that maps this cohort's answers")
    source: str = Field(description="Where the survey and the files come from")
    files: str = Field(description="What the people's files are: the assembly they were called on and by whom")
    terms: str = TERMS_NOT_CHECKED
    survey_default: str = Field(description="The survey source under --data-dir, when --survey is not given")
    vcf_default: str = Field(description="The folder of files under --data-dir, when --vcf-dir is not given")
    samples_default: Optional[str] = None


class CohortSource(BaseModel):
    """The paths one run reads a cohort from."""

    survey: Path
    vcf_dir: Path
    samples: Optional[Path] = None


def is_callset(path: Path) -> bool:
    """A VCF of calls. A g.VCF beside it is the same person's file with reference blocks, not a second person."""
    name = path.name
    return (name.endswith(".vcf.gz") or name.endswith(".vcf")) and ".g.vcf" not in name


def files_by_participant(vcf_dir: Path, names: list[str], samples: Optional[Path] = None,
                         participant_column: str = "participant_id") -> dict[str, Optional[Path]]:
    """Each participant's one file in `vcf_dir`, or None.

    With a samples table (tab-separated, the participant column and `file`), the file it names. Without one, the
    callset whose name is the participant's code, or begins with it followed by `.`, `_` or `-`
    (`uk35C650.vcf.gz`, `HG002_ensembl116.vcf.gz`); a g.VCF is never chosen. Two such files for one person are
    refused by name: which one is the person's is the caller's to say, in a samples table.
    """
    if samples is not None:
        with samples.open(encoding="utf-8", newline="") as handle:
            named = {row[participant_column]: (row.get("file") or "").strip() for row in csv.DictReader(handle, delimiter="\t")}
        return {n: (vcf_dir / named[n] if named.get(n) and (vcf_dir / named[n]).is_file() else None) for n in names}
    on_disk = sorted(p for p in vcf_dir.iterdir() if p.is_file() and is_callset(p)) if vcf_dir.is_dir() else []
    chosen: dict[str, Optional[Path]] = {}
    for name in names:
        pattern = re.compile(re.escape(name) + r"([._-].*)?\.vcf(\.gz)?", re.IGNORECASE)
        matches = [p for p in on_disk if pattern.fullmatch(p.name)]
        if len(matches) > 1:
            raise ValueError(f"{name} has {len(matches)} files in {vcf_dir} ({', '.join(p.name for p in matches)}); "
                             "name one per participant in a samples table (--samples)")
        chosen[name] = matches[0] if matches else None
    return chosen


def _people(rows: dict[str, dict[str, str]], source: CohortSource) -> list[Person]:
    """`rows` (participant to answers) as people sorted by code, each with their file."""
    files = files_by_participant(source.vcf_dir, sorted(rows), source.samples)
    return [Person(name, rows[name], files[name]) for name in sorted(rows)]


# --- Harvard Personal Genome Project ---------------------------------------------------------------------------------


def pgp_hms_people(source: CohortSource) -> list[Person]:
    """The Harvard project's catalogue: a trait table by participant and a table of each participant's files."""
    if source.samples is None:
        raise ValueError("the Harvard cohort needs its samples table (participant and file)")
    return load_cohort(source.survey, source.samples, source.vcf_dir)


# --- Genome in a Bottle ----------------------------------------------------------------------------------------------

#: The Genome in a Bottle people who are participants of the Harvard Personal Genome Project, by the project's own
#: participant code (HG001 / NA12878 is not one). Their survey answers are rows of the Harvard trait table.
#: Source: the Coriell catalogue page of each sample (NA24385, NA24149, NA24143, NA24631, NA24694, NA24695, read
#: 2026-12-26) names the participant in its remarks, "Participant (huAA53E0) in the Personal Genome Project".
GIAB_PARTICIPANTS = {
    "HG002": "huAA53E0", "HG003": "hu6E4515", "HG004": "hu8E87A9",
    "HG005": "hu91BD69", "HG006": "huCA017E", "HG007": "hu38168C",
}


def giab_people(source: CohortSource) -> list[Person]:
    """HG002 to HG007 with their rows of the Harvard trait table; files are found by the HG name."""
    with source.survey.open(encoding="utf-8", newline="") as handle:
        survey = {row["participant_id"]: row for row in csv.DictReader(handle, delimiter="\t")}
    rows = {name: survey.get(code, {}) for name, code in GIAB_PARTICIPANTS.items()}
    return _people(rows, source)


# --- Personal Genome Project UK --------------------------------------------------------------------------------------


def pgp_uk_answers(listing: Path) -> dict[str, dict[str, str]]:
    """Every participant of the UK project's listing with their answers, question to answer.

    The listing (`/api/v1/all_participants`) is one JSON object per line: `hex_id`, and under `data` a `phenotype`
    of nested lists of `{question, answer}` (`[null]` for the many who answered nothing). A question answered in
    two surveys keeps its last answer. A participant without answers has an empty row, so they are still a person
    of the cohort ("no survey answer"), never dropped.
    """
    rows: dict[str, dict[str, str]] = {}
    with listing.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            entry = json.loads(line)
            rows[entry["hex_id"]] = {q: a for q, a in _question_answers((entry.get("data") or {}).get("phenotype"))}
    return rows


def _question_answers(node: object) -> list[tuple[str, str]]:
    if isinstance(node, dict):
        if "question" in node and node.get("answer") is not None:
            return [(str(node["question"]).strip(), str(node["answer"]).strip())]
        return []
    if isinstance(node, list):
        return [pair for child in node for pair in _question_answers(child)]
    return []


def pgp_uk_people(source: CohortSource) -> list[Person]:
    return _people(pgp_uk_answers(source.survey), source)


# --- Genom Austria ---------------------------------------------------------------------------------------------------

#: A person's heading on the project's page: `PGA 1: Männlich, etwa 50 Jahre alt`.
_AUSTRIA_HEADING = re.compile(r"^PGA\s*(\d+):\s*(.+?)\s*$", re.MULTILINE)
_AUSTRIA_SEX = ("Männlich", "Weiblich")
_AUSTRIA_HAIR = re.compile(r"\b(\w+?)(?:e|es|er|en)?\s+Haare?\b")
_AUSTRIA_EYES = re.compile(r"\b(\w+?)(?:e|en)?\s+Augen\b")


def genom_austria_answers(page_text: str) -> dict[str, dict[str, str]]:
    """What each of Genom Austria's people says about themselves in their heading line, and nothing else.

    The page (`/unser-genom/`, as text) gives each person one line of self-description, `PGA <n>: ...`: the sex,
    often an approximate age, and for a few a hair or eye colour. The rest of a person's block is the project's own
    reading of their genome (carrier findings, lines such as "Laktose-Toleranz: rs4988235(C;T)"): one genotype
    reading, which checked against ours would not be a person's answer. It is never read here.

    The answers keep the page's German words, in their stem (`braune Haare`, `braunes Haar` are both `braun`), under
    the questions `Geschlecht`, `Haare`, `Augen`; `heading` keeps the whole line.
    """
    rows: dict[str, dict[str, str]] = {}
    for number, text in _AUSTRIA_HEADING.findall(page_text):
        row = {"heading": text}
        parts = [part.strip() for part in text.split(",")]
        if parts and parts[0] in _AUSTRIA_SEX:
            row["Geschlecht"] = parts[0]
        hair, eyes = _AUSTRIA_HAIR.search(text), _AUSTRIA_EYES.search(text)
        if hair:
            row["Haare"] = hair.group(1).lower()
        if eyes:
            row["Augen"] = eyes.group(1).lower()
        rows[f"PGA{int(number)}"] = row
    return rows


def genom_austria_people(source: CohortSource) -> list[Person]:
    return _people(genom_austria_answers(source.survey.read_text(encoding="utf-8")), source)


# --- the list --------------------------------------------------------------------------------------------------------

COHORTS: dict[str, tuple[Cohort, Callable[[CohortSource], list[Person]]]] = {
    "pgp_hms": (Cohort(
        id="pgp_hms", title="Harvard Personal Genome Project, 43 whole genomes", survey_key="pgp_hms",
        source="The project's public participant survey and the whole-genome VCFs participants published (CC0).",
        files="Called on hg19 by the project's pipeline (freeBayes and VarScan2, merged); lifted to GRCh38 by the app.",
        terms="CC0 (the project's open-consent release)",
        survey_default="catalog/traits.tsv", vcf_default="cohort43", samples_default="cohort43.tsv",
    ), pgp_hms_people),
    "giab": (Cohort(
        id="giab", title="Genome in a Bottle HG002 to HG007", survey_key="pgp_hms",
        source="Six Genome in a Bottle people are Harvard Personal Genome Project participants; their answers are "
               "rows of that project's survey.",
        files="Either Genome in a Bottle's GRCh38 benchmark VCFs (v4.2.1: the variants of the confident regions of "
              "chromosomes 1 to 22 only, not a full call set, so a position outside those regions is absent without "
              "being reference) or a new call set on GRCh38 from the reads. The two are never pooled.",
        survey_default="catalog/traits.tsv", vcf_default="giab_grch38",
    ), giab_people),
    "pgp_uk": (Cohort(
        id="pgp_uk", title="Personal Genome Project UK", survey_key="pgp_uk",
        source="The project's listing of all participants (/api/v1/all_participants), one JSON object per line.",
        files="Either the project's own calls (GATK HaplotypeCaller on b37, PASS records only; lifted to GRCh38 by the "
              "app) or a new call set on GRCh38 from the project's reads (not lifted). The table of files says which "
              "this run read; the two are never pooled.",
        survey_default="all_participants.json", vcf_default="vcf",
    ), pgp_uk_people),
    "genom_austria": (Cohort(
        id="genom_austria", title="Genom Austria", survey_key="genom_austria",
        source="The heading line of each person on the project's page (/unser-genom/), saved as text.",
        files="Either the project's own calls on b37 (lifted to GRCh38 by the app) or a new call set on GRCh38 (not "
              "lifted). The table of files says which this run read; the two are never pooled.",
        survey_default="unser-genom.txt", vcf_default="vcf",
    ), genom_austria_people),
}


def load(cohort_id: str, data_dir: Optional[Path], survey: Optional[Path] = None, samples: Optional[Path] = None,
         vcf_dir: Optional[Path] = None) -> tuple[Cohort, list[Person]]:
    """A cohort and its people. Each path is the option given, else the cohort's default under `data_dir`."""
    if cohort_id not in COHORTS:
        raise ValueError(f"unknown cohort {cohort_id!r}; known: {', '.join(sorted(COHORTS))}")
    cohort, adapter = COHORTS[cohort_id]

    def under(given: Optional[Path], default: Optional[str], what: str, required: bool = True) -> Optional[Path]:
        if given is not None:
            return given
        if default is not None and data_dir is not None:
            return data_dir / default
        if required:
            raise ValueError(f"cohort {cohort_id}: give --data-dir or {what}")
        return None

    source = CohortSource(survey=under(survey, cohort.survey_default, "--survey"),
                          vcf_dir=under(vcf_dir, cohort.vcf_default, "--vcf-dir"),
                          samples=under(samples, cohort.samples_default, "--samples", required=False))
    return cohort, adapter(source)
