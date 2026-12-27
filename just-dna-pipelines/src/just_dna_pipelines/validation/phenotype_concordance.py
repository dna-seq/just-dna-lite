"""V8, results against what people report about themselves (RM17).

V5 to V7 show that a module agrees with other studies and with itself; none shows a report's result matching what
a person actually has. Here each person of a cohort with a survey (`validation.cohorts`: the Harvard Personal Genome
Project first; cohorts are never pooled) is annotated through the app's own path in a private instance (`validation.instance`), the result a
report would show is read from the run's output, and it is compared with the person's own answer.

`phenotype_traits.yaml` is the whole definition of what is compared: per trait and cohort the survey question and how
an answer becomes a category, the module result and how it becomes a category, and the rule in words. Only traits with one
clear genetic answer; no disease-risk rows.

Each person and trait is one of three, never forced into two:

* `agrees` / `disagrees`: the person answered, and the run read a result that decides the trait;
* `not_assessed`, with the reason: no usable survey answer, the position not read (with the engine's own reason
  from `{module}_unread_sites.parquet`), a genotype that does not decide, a file that could not be analysed.

A result read from the file (`called`) and one the app inferred (`restored_hom_ref`) are counted apart. Per trait
the output gives two numbers side by side: how many of the people who answered got a result at all (and why not the
rest), and how many of those matched. The second is never shown without the first: where the common answer is the
reference genotype (no persistence allele, blood group O), a variant-only file the app does not restore gives a
result to carriers only, and a concordance over those alone describes a biased sample.

A named sensitivity analysis, "absent positions read as reference", says what the concordance would be if a position
the file has no record at (neither a call nor a call the quality filter dropped) were homozygous reference. It
changes nothing in the app and is reported in its own columns.
"""

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Callable, Literal, Optional, Union

import polars as pl
import yaml
from eliot import start_action
from pydantic import BaseModel, Field

from just_dna_pipelines.validation.instance import Instance, RunRecord
from just_dna_pipelines.validation.result import CheckResult, wilson_interval

CHECK = "V8 results against self-reported traits"
TRAITS_FILE = Path(__file__).parent / "phenotype_traits.yaml"
#: `restoration.VCF_FACET_NAME`, named here so that reading a finished run does not import the annotation engine.
FACET_NAME = "user_vcf_facet.json"
EVIDENCE_CALLED = "called"
EVIDENCE_RESTORED = "restored_hom_ref"
SENSITIVITY_NAME = "absent positions read as reference"
#: `restoration.COVERAGE_REASONS` that mean the file has no record at the position at all. `other_genotype` and
#: `quality_filtered` are records the file does hold, so the sensitivity analysis never reads them as reference.
FILE_HAS_NO_RECORD = frozenset({"restoration_off", "no_reference_row", "hard_region", "requires_callable", "no_nearby_call"})


class SurveyAnswer(BaseModel):
    """Where a trait's answer is in the survey table and what each value means."""

    columns: list[str] = Field(description="The questions an answer is read from")
    read: Literal["first", "all"] = Field(
        "first", description="`first`: the first column answered, in order of preference. `all`: every column "
        "answered, which must name one category between them (a right and a left eye)")
    separator: Optional[str] = Field(None, description="Splits an answer naming several values")
    answers: dict[str, str] = Field(description="Survey value to category, compared without regard to case; a "
                                    "value not listed is no answer")


class GenotypeResult(BaseModel):
    """One position's genotype as a module's row states it."""

    kind: Literal["genotype"]
    module: str = Field(description="Registry id, namespace/name")
    rsid: str
    categories: dict[str, Optional[str]] = Field(description="Genotype to category; null: does not decide the trait")


class CountedSite(BaseModel):
    rsid: str
    allele: str


class AlleleCountResult(BaseModel):
    """Copies of the named alleles added over several positions of one module."""

    kind: Literal["allele_count"]
    module: str
    sites: list[CountedSite]
    at_least: int
    met: str
    unmet: str


class Threshold(BaseModel):
    value: float
    category: str


class SampleQcResult(BaseModel):
    """A number of the sample's quality record (`lite_mcp.sample_qc`), read against two thresholds."""

    kind: Literal["sample_qc"]
    field: str
    below: Threshold
    above: Threshold


TraitResult = Annotated[Union[GenotypeResult, AlleleCountResult, SampleQcResult], Field(discriminator="kind")]


class Trait(BaseModel):
    id: str
    title: str
    survey: dict[str, SurveyAnswer] = Field(description="Per cohort survey (`cohorts.Cohort.survey_key`): where its "
                                            "answer is and what each value means. A cohort not named was not asked.")
    result: TraitResult
    rule: str
    limits: str


class NotTestable(BaseModel):
    id: str
    why: str


class TraitTable(BaseModel):
    traits: list[Trait]
    not_testable: list[NotTestable] = []

    def modules(self) -> list[str]:
        """The local names of the modules the traits read, as the instance installs them."""
        return sorted({local_module_name(t.result.module) for t in self.traits if not isinstance(t.result, SampleQcResult)})


def load_traits(path: Optional[Path] = None) -> TraitTable:
    return TraitTable.model_validate(yaml.safe_load((path or TRAITS_FILE).read_text(encoding="utf-8")))


def local_module_name(registry_id: str) -> str:
    """`namespace/name` as the module store installs it (`module_store.local_key`): `namespace__name`, sanitized."""
    namespace, _, name = registry_id.partition("/")
    if not name:
        return registry_id
    return "".join(c if c.isalnum() else "_" for c in namespace.lower()) + "__" + name


def genotype_text(alleles: list[str] | tuple[str, ...]) -> str:
    """Alleles as the mapping file writes a genotype: sorted, joined with `/`."""
    return "/".join(sorted(str(a) for a in alleles))


# --- the survey ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Answer:
    category: Optional[str]
    raw: str = ""
    reason: str = ""


def survey_answer(survey: SurveyAnswer, row: dict[str, str]) -> Answer:
    """A person's answer as a category, or why there is none. An empty cell is never read as a "no"."""
    answered = [row[c].strip() for c in survey.columns if (row.get(c) or "").strip()]
    if not answered:
        return Answer(None, reason="no survey answer")
    read = answered if survey.read == "all" else answered[:1]
    raw = " / ".join(dict.fromkeys(read))
    tokens = [t.strip() for text in read for t in (text.split(survey.separator) if survey.separator else [text])]
    known = {value.casefold(): category for value, category in survey.answers.items()}
    if any(t.casefold() not in known for t in tokens):
        return Answer(None, raw, "survey answer outside the compared categories")
    categories = {known[t.casefold()] for t in tokens}
    if len(categories) > 1:
        return Answer(None, raw, "survey answer names more than one compared category")
    return Answer(categories.pop(), raw)


# --- the result a report shows --------------------------------------------------------------------------------------


@dataclass
class SiteReading:
    """One module position in one run: the genotype its row carries, or why the run has no row there."""

    rsid: str
    genotype: Optional[str] = None
    evidence: str = ""
    text: str = ""
    reason: str = ""
    reference: Optional[str] = None  # the reference genotype there, where the file holds no record at all


@dataclass
class Reading:
    """A trait's result for one person. `category` None means not assessed, with `reason`."""

    category: Optional[str] = None
    inferred: bool = False
    genotype: str = ""
    text: str = ""
    reason: str = ""
    if_absent_reference: Optional[str] = None  # the category under the sensitivity analysis, where it differs in kind
    sites: list[SiteReading] = field(default_factory=list)


class ModuleFiles:
    """The installed modules' own tables, read from their folder (`{modules_dir}/{name}/weights.parquet`)."""

    def __init__(self, modules_dir: Path) -> None:
        self.modules_dir = modules_dir
        self._tables: dict[tuple[str, str], Optional[pl.DataFrame]] = {}

    def table(self, module: str, name: str) -> Optional[pl.DataFrame]:
        key = (module, name)
        if key not in self._tables:
            path = self.modules_dir / module / f"{name}.parquet"
            self._tables[key] = pl.read_parquet(path) if path.exists() else None
        return self._tables[key]

    def site(self, module: str, rsid: str) -> Optional[dict]:
        """The position a module places `rsid` at: `chrom`, `start`, `ref`, and the genotypes it has rows for."""
        lead = self.table(module, "weights")
        if lead is None or "rsid" not in lead.columns:
            return None
        rows = lead.filter((pl.col("rsid") == rsid) & pl.col("chrom").is_not_null() & pl.col("start").is_not_null())
        if rows.is_empty():
            return None
        first = rows.row(0, named=True)
        return {"chrom": str(first["chrom"]), "start": int(first["start"]), "ref": first.get("ref"),
                "genotypes": sorted({genotype_text(g) for g in rows["genotype"].to_list() if g is not None})}

    def phenotype(self, module: str, rsid: str, genotype: str) -> str:
        """The module's own label for a genotype (`annotations.parquet`), as the report's Finding column shows it."""
        notes = self.table(module, "annotations")
        if notes is None or not {"rsid", "genotype", "phenotype"}.issubset(notes.columns):
            return ""
        for row in notes.filter(pl.col("rsid") == rsid).iter_rows(named=True):
            alleles = row["genotype"] if isinstance(row["genotype"], list) else str(row["genotype"]).replace("|", "/").split("/")
            if genotype_text(alleles) == genotype:
                return row["phenotype"] or ""
        return ""


def read_site(sample_dir: Path, module: str, rsid: str, modules: ModuleFiles, record: Optional[RunRecord] = None) -> SiteReading:
    """What a run's output holds for one module position.

    The row is the one the report shows: in `{module}_weights.parquet`, matched to the module (`module` not null)
    under the module's own key for the position. No row: the reason the engine wrote for the position in
    `{module}_unread_sites.parquet`, verbatim.
    """
    reading = SiteReading(rsid=rsid)
    site = modules.site(module, rsid)
    if site is None:
        reading.reason = f"{module} has no placed row for {rsid}"
        return reading
    output = sample_dir / "modules" / f"{module}_weights.parquet"
    if not output.exists():
        why = ((record.skipped_modules.get(module) or record.failed_modules.get(module)) if record else None)
        reading.reason = f"module not read in this run: {why}" if why else "module output missing"
        return reading
    rows = pl.read_parquet(output)
    matched = rows.filter(pl.col("module").is_not_null() & (pl.col("variant_key") == rsid)) if "module" in rows.columns else rows.clear()
    if matched.height == 1:
        row = matched.row(0, named=True)
        reading.genotype = genotype_text(row["genotype"])
        reading.evidence = row.get("genotype_evidence") or EVIDENCE_CALLED
        label = modules.phenotype(module, rsid, reading.genotype)
        conclusion = (row.get("conclusion") or "").strip()
        reading.text = " | ".join(t for t in (label, conclusion) if t)
        return reading
    if matched.height > 1:
        reading.reason = f"{matched.height} rows matched one position"
        return reading
    unread = sample_dir / "modules" / f"{module}_unread_sites.parquet"
    reason = ""
    if unread.exists():
        hit = pl.read_parquet(unread).filter((pl.col("chrom").cast(pl.String) == site["chrom"]) & (pl.col("start") == site["start"]))
        reason = hit["reason"][0] if hit.height else ""
    reading.reason = f"position not read: {reason or 'no reason recorded'}"
    if reason in FILE_HAS_NO_RECORD and site["ref"]:
        reading.reference = genotype_text([site["ref"], site["ref"]])
    return reading


def _genotype_reading(result: GenotypeResult, sample_dir: Path, modules: ModuleFiles, record: Optional[RunRecord]) -> Reading:
    site = read_site(sample_dir, local_module_name(result.module), result.rsid, modules, record)
    reading = Reading(sites=[site], genotype=site.genotype or "", text=site.text)
    if site.genotype is None:
        reading.reason = site.reason
        if site.reference is not None:
            reading.if_absent_reference = result.categories.get(site.reference)
        return reading
    if site.genotype not in result.categories:
        reading.reason = f"genotype {site.genotype} is not in the trait's mapping"
    elif result.categories[site.genotype] is None:
        reading.reason = f"genotype {site.genotype} does not decide the trait"
    else:
        reading.category = result.categories[site.genotype]
        reading.inferred = site.evidence != EVIDENCE_CALLED
    return reading


def _allele_count_reading(result: AlleleCountResult, sample_dir: Path, modules: ModuleFiles, record: Optional[RunRecord]) -> Reading:
    module = local_module_name(result.module)
    sites = [read_site(sample_dir, module, s.rsid, modules, record) for s in result.sites]
    counted = {s.rsid: s.allele for s in result.sites}

    def copies(site: SiteReading, genotype: Optional[str]) -> int:
        return (genotype or "").split("/").count(counted[site.rsid])

    read = [s for s in sites if s.genotype is not None]
    unread = [s for s in sites if s.genotype is None]
    total = sum(copies(s, s.genotype) for s in read)
    reading = Reading(sites=sites, genotype="; ".join(f"{s.rsid} {s.genotype or 'not read'}" for s in sites),
                      text=" | ".join(s.text.split(" | ")[0] for s in read if copies(s, s.genotype)))
    if total >= result.at_least:
        # Enough copies among the positions that were read decides it whatever the others hold.
        reading.category = result.met
        reading.inferred = any(s.evidence != EVIDENCE_CALLED for s in read if copies(s, s.genotype))
    elif not unread:
        reading.category = result.unmet
        reading.inferred = any(s.evidence != EVIDENCE_CALLED for s in read)
    else:
        reading.reason = "; ".join(sorted({s.reason for s in unread})) + f" ({len(unread)} of {len(sites)} positions)"
        if all(s.reference is not None for s in unread):
            with_reference = total + sum(copies(s, s.reference) for s in unread)
            reading.if_absent_reference = result.met if with_reference >= result.at_least else result.unmet
    return reading


#: The sample's quality record, `lite_mcp.sample_qc.sample_qc(sample_id, sample_dir)`. The caller hands it in:
#: that module loads the annotation runner and module discovery, which reading finished runs must not start.
QualityRecord = Callable[[str, Path], object]


def _sample_qc_reading(result: SampleQcResult, sample_dir: Path, sample_id: str, quality_record: Optional[QualityRecord]) -> Reading:
    if quality_record is None:
        return Reading(reason="no reader of the sample's quality record was given")
    qc = quality_record(sample_id, sample_dir)
    value = getattr(qc, result.field, None)
    if qc.status != "ready" or value is None:
        return Reading(reason=f"the sample's quality record has no {result.field}")
    reading = Reading(genotype=f"{result.field} {value:.3f}", text=f"{result.field} = {value:.3f}")
    if value < result.below.value:
        reading.category = result.below.category
    elif value > result.above.value:
        reading.category = result.above.category
    else:
        reading.reason = f"{result.field} {value:.3f} is between the thresholds"
    return reading


def read_trait(trait: Trait, sample_dir: Path, modules: ModuleFiles, record: Optional[RunRecord] = None,
               sample_id: str = "", quality_record: Optional[QualityRecord] = None) -> Reading:
    """The result of one trait in one finished run."""
    if isinstance(trait.result, GenotypeResult):
        return _genotype_reading(trait.result, sample_dir, modules, record)
    if isinstance(trait.result, AlleleCountResult):
        return _allele_count_reading(trait.result, sample_dir, modules, record)
    return _sample_qc_reading(trait.result, sample_dir, sample_id or f"{sample_dir.parent.name}/{sample_dir.name}", quality_record)


# --- the cohort -----------------------------------------------------------------------------------------------------


@dataclass
class Person:
    participant: str
    survey: dict[str, str]
    vcf: Optional[Path] = None


def load_cohort(survey_path: Path, samples_path: Path, vcf_dir: Path, participant_column: str = "participant_id") -> list[Person]:
    """The people of a cohort: each participant of the samples table with their survey row and one file.

    The samples table is tab-separated with the participant column and either `file` (a name in `vcf_dir`) or
    `keepweb_url` (whose last path part is the name). A participant with several files is read from the most
    recently uploaded one that is on disk (`upload_date`, then the name), so one person is never counted twice.
    Sorted by participant code, so `--limit` and `--shard` choose the same people every time.
    """
    with survey_path.open(encoding="utf-8", newline="") as handle:
        survey = {row[participant_column]: row for row in csv.DictReader(handle, delimiter="\t")}
    files: dict[str, list[tuple[str, str]]] = {}
    with samples_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            name = (row.get("file") or "").strip() or (row.get("keepweb_url") or "").rstrip("/").rsplit("/", 1)[-1]
            files.setdefault(row[participant_column], []).append(((row.get("upload_date") or "").strip(), name))
    people = []
    for participant in sorted(files):
        on_disk = [(date, name) for date, name in sorted(files[participant]) if name and (vcf_dir / name).is_file()]
        people.append(Person(participant, survey.get(participant, {}), vcf_dir / on_disk[-1][1] if on_disk else None))
    return people


def shard_of(people: list[Person], shard: Optional[str]) -> list[Person]:
    """`K/N`: every N-th person starting at the K-th, for N jobs running side by side on one work folder."""
    if not shard:
        return people
    k, n = (int(x) for x in shard.split("/"))
    if not 1 <= k <= n:
        raise ValueError(f"shard {shard!r}: K must be between 1 and N")
    return [p for i, p in enumerate(people) if i % n == k - 1]


USER = "v8"


def run_cohort(people: list[Person], instance: Instance, modules: list[str], rerun: bool = False) -> None:
    """Annotate each person's file in the instance on `modules`; a person already run is skipped."""
    for person in people:
        if person.vcf is None:
            continue
        with start_action(action_type="v8_annotate", participant=person.participant, vcf=person.vcf.name):
            instance.annotate(person.vcf, USER, modules=modules, rerun=rerun)


# --- the comparison -------------------------------------------------------------------------------------------------


def _tally() -> dict[str, int]:
    return {"n": 0, "agreeing": 0, "disagreeing": 0}


def _with_interval(tally: dict[str, int]) -> dict:
    return {**tally, "wilson_95": list(wilson_interval(tally["agreeing"], tally["n"]))}


ASSEMBLY_UNNAMED = "the file names no assembly (the app read it as GRCh38 unchecked)"


def assembly_unnamed(sample_dir: Path) -> bool:
    """Whether normalization could not name the file's assembly (`assembly_label` null in its facet record).

    A run folder without the record (written by a test, or before the record existed) is not judged.
    """
    facet = sample_dir / FACET_NAME
    if not facet.exists():
        return False
    return json.loads(facet.read_text(encoding="utf-8")).get("assembly_label") is None


def compare_trait(trait: Trait, people: list[Person], instance: Instance, modules: ModuleFiles,
                  survey_key: str = "pgp_hms", quality_record: Optional[QualityRecord] = None) -> CheckResult:
    """One trait over the cohort.

    `n`, `agreeing` and `disagreeing` count results read from the file only. `extra` carries what must be read
    beside them: `answered` (people with a usable answer, whether or not their file is here), `asked` (those of
    them with a file), `with_result` (those the run gave a result,
    read or inferred), `inferred` (its own tally), `sensitivity` (the tally with absent positions read as
    reference added) and `people` (every person's row, for the table read by hand).
    """
    result = CheckResult(CHECK, trait.id)
    inferred, sensitivity = _tally(), _tally()
    answered = asked = with_result = added = 0
    rows = []
    for person in people:
        answer = survey_answer(trait.survey[survey_key], person.survey)
        row = {"participant": person.participant, "survey": answer.raw, "survey_category": answer.category}
        rows.append(row)
        if answer.category is None:
            row.update(outcome="not_assessed", reason=answer.reason)
            result.skip(answer.reason)
            continue
        answered += 1
        if person.vcf is None:
            row.update(outcome="not_assessed", reason="no file on disk")
            result.skip("no file on disk")
            continue
        asked += 1
        sample = person.vcf.name.removesuffix(".gz").removesuffix(".vcf")
        record = instance.read_record(USER, sample)
        if record is None or not record.success:
            reason = "file not analysed yet" if record is None else "file not analysable"
            row.update(outcome="not_assessed", reason=reason, error=(record.error or "")[:500] if record else "")
            result.skip(reason)
            continue
        if assembly_unnamed(instance.sample_dir(USER, sample)):
            # The app reads such a file as GRCh38 on trust. One of the 43 Harvard files has no header at all and is
            # on hg19: every position the run "read" in it is another position, so nothing of it is compared.
            row.update(outcome="not_assessed", reason=ASSEMBLY_UNNAMED)
            result.skip(ASSEMBLY_UNNAMED)
            continue
        reading = read_trait(trait, instance.sample_dir(USER, sample), modules, record, f"{USER}/{sample}", quality_record)
        row.update(genotype=reading.genotype, report_text=reading.text, result_category=reading.category)
        if reading.category is None:
            row.update(outcome="not_assessed", reason=reading.reason)
            result.skip(reading.reason)
            if reading.if_absent_reference is not None:
                added += 1
                agrees = reading.if_absent_reference == answer.category
                row["if_absent_reference"] = "agrees" if agrees else "disagrees"
                sensitivity["n"] += 1
                sensitivity["agreeing" if agrees else "disagreeing"] += 1
            continue
        with_result += 1
        agrees = reading.category == answer.category
        row.update(outcome="agrees" if agrees else "disagrees", evidence="inferred" if reading.inferred else "read")
        tally = inferred if reading.inferred else None
        if tally is None:
            result.n += 1
            result.agreeing += agrees
            result.disagreeing += not agrees
        else:
            tally["n"] += 1
            tally["agreeing" if agrees else "disagreeing"] += 1
        sensitivity["n"] += 1
        sensitivity["agreeing" if agrees else "disagreeing"] += 1
        if not agrees:
            result.disagreements.append({k: row.get(k) for k in ("participant", "survey", "genotype", "evidence", "report_text")})
    result.extra = {
        "title": trait.title, "rule": " ".join(trait.rule.split()), "limits": " ".join(trait.limits.split()),
        "people_with_file": sum(p.vcf is not None for p in people), "answered": answered, "asked": asked,
        "with_result": with_result,
        "inferred": _with_interval(inferred),
        "sensitivity": {"name": SENSITIVITY_NAME, "added": added, **_with_interval(sensitivity)},
        "people": rows,
    }
    return result


def compare_cohort(table: TraitTable, people: list[Person], instance: Instance, trait_ids: Optional[list[str]] = None,
                   survey_key: str = "pgp_hms", quality_record: Optional[QualityRecord] = None) -> list[dict]:
    """Every trait this cohort's survey asked (`not_asked` names the others), each over the whole cohort."""
    known = {t.id for t in table.traits}
    unknown = sorted(set(trait_ids or []) - known)
    if unknown:
        raise ValueError(f"unknown trait(s): {', '.join(unknown)}; known: {', '.join(sorted(known))}")
    modules = ModuleFiles(instance.modules_dir)
    return [compare_trait(t, people, instance, modules, survey_key, quality_record).as_dict() for t in table.traits
            if survey_key in t.survey and (not trait_ids or t.id in trait_ids)]


def without_people(results: list[dict]) -> list[dict]:
    """`results` as they may be published when nobody said the participants' rows may be: no `people`, and each
    disagreement without its participant code (the answer, the genotype and the report's text stay, since a
    disagreement nobody can read is no check). Counts and reasons are untouched."""
    return [{**{k: v for k, v in r.items() if k != "people"},
             "disagreements": [{k: v for k, v in d.items() if k != "participant"} for d in r["disagreements"]]}
            for r in results]


def not_asked(table: TraitTable, survey_key: str) -> list[str]:
    """The traits a cohort's survey has no question for: left out of its tables, and said so."""
    return [t.id for t in table.traits if survey_key not in t.survey]


# --- the written result ---------------------------------------------------------------------------------------------


def _interval(pair: list) -> str:
    return "n/a" if pair[0] is None else f"{pair[0]:.3f} to {pair[1]:.3f}"


def _cell(text: object) -> str:
    return str(text if text is not None else "").replace("|", "/").replace("\n", " ")


def facet_summary(people: list[Person], instance: Instance) -> list[dict]:
    """What normalization recorded for the analysed files (`user_vcf_facet.json`), grouped: the build each was read
    on, the build it was lifted from, what just-vcf says an absent position means, and the caller."""
    groups: dict[tuple[str, str, str, str], int] = {}
    for person in people:
        if person.vcf is None:
            continue
        facet = instance.sample_dir(USER, person.vcf.name.removesuffix(".gz").removesuffix(".vcf")) / FACET_NAME
        if not facet.exists():
            continue
        record = json.loads(facet.read_text(encoding="utf-8"))
        key = (str(record.get("assembly_label")), str(record.get("lifted_from") or "not lifted"),
               str(record.get("absence_means")), str(record.get("caller")))
        groups[key] = groups.get(key, 0) + 1
    return [{"build": k[0], "lifted_from": k[1], "absence_means": k[2], "caller": k[3], "files": n}
            for k, n in sorted(groups.items())]


def markdown(results: list[dict], table: TraitTable, header: str, files: list[dict], unasked: Optional[list[str]] = None) -> str:
    """The table a reader checks by hand: both numbers per trait, the reasons, every disagreement, the limits."""
    lines = [header.rstrip(), "", "## How many got a result, and how many of those matched", "",
             "| trait | usable answers in the survey | people answered | got a result | read: agree / n | Wilson 95% | inferred: agree / n | not assessed |",
             "|---|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['module']} | {r['answered']} | {r['asked']} | {r['with_result']} | {r['agreeing']} / {r['n']} | "
                     f"{_interval(r['wilson_95'])} | {r['inferred']['agreeing']} / {r['inferred']['n']} | {r['unknown']} |")
    lines += ["", "*usable answers in the survey*: people whose answer is one of the compared categories, whether or not their file is here. *people answered*: those of them with a file. *got a result*: those of them the run "
              "gave a result that decides the trait, read from the file or inferred. The agreement is over results read "
              "from the file; inferred ones are counted apart. Never quote the agreement without the two columns before it.",
              "", f"## Sensitivity analysis: {SENSITIVITY_NAME}", "",
              "Not what the app does. A position the file has no record at (no call, and no call the quality filter "
              "dropped) is read here as homozygous reference, to show what the comparison would be if these files' "
              "absent positions were reference calls.", "",
              "| trait | people answered | compared | added by the assumption | agree / n | Wilson 95% |", "|---|---|---|---|---|---|"]
    for r in results:
        s = r["sensitivity"]
        lines.append(f"| {r['module']} | {r['asked']} | {s['n']} | {s['added']} | {s['agreeing']} / {s['n']} | {_interval(s['wilson_95'])} |")
    lines += ["", "## Why a person has no result", ""]
    for r in results:
        reasons = "; ".join(f"{reason}: {count}" for reason, count in sorted(r["not_assessed"].items())) or "none"
        lines.append(f"- **{r['module']}**: {reasons}")
    lines += ["", "## Every disagreement", ""]
    if any(r["disagreements"] for r in results):
        lines += ["| trait | participant | survey answer | genotype | read or inferred | the report's text |", "|---|---|---|---|---|---|"]
        for r in results:
            for d in r["disagreements"]:
                lines.append(f"| {r['module']} | {d.get('participant', 'not written')} | {_cell(d['survey'])} | {_cell(d['genotype'])} | "
                             f"{_cell(d.get('evidence'))} | {_cell((d.get('report_text') or '')[:300])} |")
    else:
        lines.append("None.")
    lines += ["", "## What is compared", ""]
    for r in results:
        lines += [f"### {r['module']}: {r['title']}", "", f"Rule: {r['rule']}", "", f"Limits: {r['limits']}", ""]
    if unasked:
        lines += ["## Not asked in this cohort", "", f"This cohort's survey has no question for: {', '.join(unasked)}.", ""]
    lines += ["## Not testable with these modules", ""]
    lines += [f"- **{n.id}**: {' '.join(n.why.split())}" for n in table.not_testable]
    if files:
        lines += ["", "## The files", "", "| build read | lifted from | an absent position means | caller | files |", "|---|---|---|---|---|"]
        lines += [f"| {_cell(f['build'])} | {_cell(f['lifted_from'])} | {_cell(f['absence_means'])} | {_cell(f['caller'])} | {f['files']} |" for f in files]
    return "\n".join(lines) + "\n"
