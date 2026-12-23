"""Evaluate a module's prediction model (format 0.12 ``model_terms``) for one sample (RM24).

A model such as an eye-colour predictor is neither a per-position match nor a pair of gene versions: it
counts one allele at each of a few positions, multiplies each count by a published coefficient, adds an
intercept, and turns the totals into a probability per outcome. The format carries it in two tables:

* ``model_terms.parquet``: one row per position per outcome (``model``, ``phenotype``, the locus,
  ``effect_allele``, ``coefficient``), and one intercept per outcome as ``covariate == "constant"``;
* ``meta.parquet``: one *scored* row per outcome (``members == "model_terms[model=X]"``) that states the
  ``link`` and, for ``multinomial_logit``, the reference class as the row whose ``versus`` is empty.

The two links are the format's own (``just_dna_format.scoring.VALID_LINKS``):

* ``multinomial_logit``: one softmax. Each non-reference outcome has a linear predictor (its constant plus
  coefficient times dosage over its terms); the reference outcome's is 0. Every term is needed.
* ``identity``: the sum of coefficient times dosage is the score itself, with no constant and no outcome
  class. ``weight_coverage_floor`` (empty means 1.0) is the share of the absolute weight that must be read.

Positions are read exactly as the diplotype caller reads its defining sites
(:func:`phenotype_caller.gather_site_evidence`): by position with an agreeing ``ref``, by rsID, an indel
respelled nearby, then a reference genotype restored under the restoration gates. A position that is
neither called nor restorable is never counted as zero: the model is ``not_assessed`` and names it.

The result is one row per outcome in ``{module}_model.parquet`` with a three-valued ``status``: ``called``
(every position read from the file), ``inferred`` (at least one restored reference genotype) or
``not_assessed`` (with ``reason``).
"""

import math
from pathlib import Path
from typing import Literal, Optional

import polars as pl
from eliot import start_action
from just_dna_format.keys import cell_key, key_text
from just_dna_format.meta import MODEL_TERMS_MEMBER_TABLE, MetaRow, parse_members
from just_dna_format.scoring import ModelTermRow
from just_dna_format.vrs import normalize_chrom
from pydantic import BaseModel

from just_dna_pipelines.annotation.hf_modules import ModuleInfo, ModuleTable, scan_module_table
from just_dna_pipelines.annotation.phenotype_caller import (
    GeneDefinition,
    SiteEvidence,
    _is_structural_allele,
    gather_site_evidence,
)
from just_dna_pipelines.annotation.restoration import RestorationContext

ModelStatus = Literal["called", "inferred", "not_assessed"]
MULTINOMIAL = "multinomial_logit"
IDENTITY = "identity"
# Dosage on these contigs depends on sex and on how the model coded a single copy, which the format does
# not state (the compiler: "sex and X dosage coding have no reference columns yet").
_HAPLOID_CONTIGS = frozenset({"X", "Y", "MT"})


class ModelTerm(BaseModel):
    """One position of a model with the coefficient each outcome gives it."""

    key: str
    rsid: Optional[str]
    chrom: Optional[str]
    start: Optional[int]
    ref: Optional[str]
    alts: list[str]
    gene: Optional[str]
    effect_allele: str
    # outcome label -> coefficient; an identity model has the single key "".
    coefficients: dict[str, float]

    @property
    def name(self) -> str:
        return self.rsid or self.key


class ModelDefinition(BaseModel):
    """One model of a module: its link, its outcomes in the module's order, and its terms."""

    module: str
    model: str
    link: str
    # Outcome labels as the meta rows state them; the reference class among them. Empty for identity.
    outcomes: list[str]
    reference: Optional[str]
    constants: dict[str, float]
    terms: list[ModelTerm]
    sex: Optional[str] = None
    training_ancestry: list[str] = []
    weight_coverage_floor: Optional[float] = None
    pmid: Optional[str] = None
    doi: Optional[str] = None
    # Set where the model cannot be evaluated whatever the sample shows.
    unusable: Optional[str] = None


class TermReading(BaseModel):
    """What the sample shows at one position of a model, and what it adds to one outcome."""

    rsid: Optional[str]
    chrom: Optional[str]
    start: Optional[int]
    ref: Optional[str]
    gene: Optional[str]
    effect_allele: str
    observed: Optional[list[str]]
    dosage: Optional[int]
    evidence: str
    matched_by: Optional[str]
    restored_flank_bp: Optional[int]
    coefficient: Optional[float]
    contribution: Optional[float]


class OutcomePrediction(BaseModel):
    """One row of ``{module}_model.parquet``: one outcome of one model (one row for an identity model)."""

    module: str
    model: str
    link: str
    status: ModelStatus
    reason: Optional[str]
    outcome: Optional[str]
    is_reference: bool
    probability: Optional[float]
    linear_predictor: Optional[float]
    most_likely: bool
    inputs: list[TermReading]
    missing_sites: list[str]
    sites: int
    sites_called: int
    sites_inferred: int
    training_ancestry: list[str]
    sex: Optional[str]
    weight_coverage: Optional[float]
    weight_coverage_floor: Optional[float]
    pmid: Optional[str]
    doi: Optional[str]


def _model_handle(members: str) -> Optional[str]:
    """The canonical model handle a scored meta row binds, or None for any other meta row."""
    parsed = parse_members(members)
    if len(parsed) != 1 or parsed[0].table != MODEL_TERMS_MEMBER_TABLE:
        return None
    return parsed[0].as_stored().conditions[0][1]


def _outcome_key(model: type[BaseModel], label: Optional[str]) -> object:
    return cell_key(model, "phenotype", label)


def bound_models(info: ModuleInfo, module_name: str) -> set[str]:
    """Model handles a ``pgs.parquet`` row binds to a PGS Catalog score: their terms are the Catalog's, and the
    module's ``model_terms`` rows only correct them, so they are scored as polygenic scores, never here."""
    if info.pgs_url is None:
        return set()
    pgs = scan_module_table(module_name, ModuleTable.PGS, module_info=info)
    if "model" not in pgs.collect_schema().names():
        return set()
    return {key_text(m) for m in pgs.select("model").collect()["model"].drop_nulls().to_list()}


def load_model_definitions(module_name: str, info: ModuleInfo) -> list[ModelDefinition]:
    """Every model the module's ``meta`` table gives a link, with its terms from ``model_terms``."""
    meta = scan_module_table(module_name, ModuleTable.META, module_info=info).collect()
    terms = scan_module_table(module_name, ModuleTable.MODEL_TERMS, module_info=info).collect()
    if "link" not in meta.columns:
        return []
    bound = bound_models(info, module_name)
    by_model: dict[str, list[dict]] = {}
    for row in meta.filter(pl.col("link").is_not_null()).iter_rows(named=True):
        handle = _model_handle(row["members"])
        if handle is not None:
            by_model.setdefault(handle, []).append(row)
    terms_by_model: dict[str, list[dict]] = {}
    for row in terms.iter_rows(named=True):
        terms_by_model.setdefault(key_text(row["model"]), []).append(row)

    definitions: list[ModelDefinition] = []
    for handle, rows in by_model.items():
        link = rows[0]["link"]
        identity = link == IDENTITY
        outcomes = [] if identity else [r["phenotype"] for r in rows]
        references = [r["phenotype"] for r in rows if r.get("versus") is None] if not identity else []
        # Term outcome labels are matched to the meta rows' the way the compiler matches them.
        label_of = {_outcome_key(MetaRow, label): label for label in outcomes}
        constants: dict[str, float] = {}
        sites: dict[str, ModelTerm] = {}
        unusable: Optional[str] = None
        if handle in bound:
            unusable = ("this model is bound to a PGS Catalog score, so its terms are the Catalog's and it is "
                        "scored with the polygenic scores, not here")
        elif not identity and len(references) != 1:
            unusable = f"the module names {len(references)} reference outcomes for this model; exactly one is needed"
        for term in terms_by_model.get(handle, []):
            label = "" if identity else label_of.get(_outcome_key(ModelTermRow, term.get("phenotype")))
            if label is None:
                unusable = unusable or f"a term names the outcome {term.get('phenotype')!r}, which the model does not list"
                continue
            if term.get("covariate") is not None:
                constants[label] = float(term["coefficient"])
                continue
            chrom = normalize_chrom(term["chrom"]) if term.get("chrom") is not None else None
            key = f"{chrom}:{term['start']}" if chrom is not None and term.get("start") is not None else (
                term.get("variant_key") or term.get("rsid") or "?")
            effect = str(term["effect_allele"]).upper()
            site = sites.get(key)
            if site is None:
                site = sites[key] = ModelTerm(
                    key=key, rsid=term.get("rsid"), chrom=chrom, start=term.get("start"),
                    ref=term["ref"].upper() if term.get("ref") else None,
                    alts=[a.strip().upper() for a in (term.get("alts") or "").split(",") if a.strip()],
                    gene=term.get("gene"), effect_allele=effect, coefficients={},
                )
            elif site.effect_allele != effect:
                unusable = unusable or (f"the terms at {site.name} count different alleles "
                                        f"({site.effect_allele} and {effect}), which this reader does not combine")
            site.coefficients[label] = float(term["coefficient"])
        if not sites and unusable is None:
            unusable = "the module lists no position for this model"
        floor = rows[0].get("weight_coverage_floor")
        definitions.append(ModelDefinition(
            module=module_name, model=handle, link=link, outcomes=outcomes,
            reference=references[0] if len(references) == 1 else None, constants=constants,
            terms=list(sites.values()), sex=rows[0].get("sex"),
            training_ancestry=list(rows[0].get("training_ancestry") or []),
            weight_coverage_floor=float(floor) if floor is not None else None,
            pmid=next((r["pmid"] for r in rows if r.get("pmid")), None),
            doi=next((r["doi"] for r in rows if r.get("doi")), None), unusable=unusable,
        ))
    return definitions


def sample_sex(value: Optional[str]) -> Optional[str]:
    """The sample's recorded sex in the format's vocabulary (``male`` | ``female``), else None."""
    word = (value or "").strip().lower()
    return word if word in ("male", "female") else None


def _unreadable_terms(definition: ModelDefinition) -> Optional[str]:
    """Why the model's positions cannot be read from any small-variant file, or None."""
    unplaced = [t.name for t in definition.terms if t.chrom is None or t.start is None or t.ref is None]
    if unplaced:
        return ("the module does not place every position of this model on the genome (chromosome, position "
                f"and reference letter): {', '.join(unplaced)}")
    haploid = [t.name for t in definition.terms if t.chrom in _HAPLOID_CONTIGS]
    if haploid:
        return ("the model reads a position on a sex chromosome or the mitochondrial genome "
                f"({', '.join(haploid)}), and the module format does not say how one copy is counted there")
    symbolic = [t.name for t in definition.terms if _is_structural_allele(t.effect_allele)]
    if symbolic:
        return f"the model counts a structural allele a small-variant file cannot show: {', '.join(symbolic)}"
    return None


def read_terms(
    vcf_lf: pl.LazyFrame, definition: ModelDefinition, context: RestorationContext
) -> dict[str, SiteEvidence]:
    """Each position of the model as the callset shows it, through the diplotype caller's own site reader."""
    site_meta = {
        t.key: {"rsid": t.rsid, "ref": t.ref, "requires_callable": None,
                "alleles": {t.ref, *t.alts, t.effect_allele}}
        for t in definition.terms
    }
    sites = GeneDefinition(gene=definition.model, haplotype_alleles={}, site_meta=site_meta, structural_alleles=set())
    return {f"{e.chrom}:{e.start}": e for e in gather_site_evidence(vcf_lf, sites, context)}


def softmax_probabilities(predictors: dict[str, float]) -> dict[str, float]:
    """One softmax over the outcomes' linear predictors (the reference outcome's is 0)."""
    top = max(predictors.values())
    weights = {k: math.exp(v - top) for k, v in predictors.items()}
    total = sum(weights.values())
    return {k: w / total for k, w in weights.items()}


def _dosage(evidence: SiteEvidence, effect_allele: str) -> Optional[int]:
    if evidence.observed is None:
        return None
    return sum(1 for allele in evidence.observed if allele.upper() == effect_allele)


def predict_model(
    definition: ModelDefinition, evidence: dict[str, SiteEvidence], sex: Optional[str] = None
) -> list[OutcomePrediction]:
    """The model's rows for one sample: one per outcome, or one for an identity model."""
    identity = definition.link == IDENTITY
    labels = [""] if identity else definition.outcomes
    readings: dict[str, tuple[ModelTerm, Optional[SiteEvidence], Optional[int]]] = {}
    for term in definition.terms:
        site = evidence.get(term.key)
        readings[term.key] = (term, site, _dosage(site, term.effect_allele) if site is not None else None)
    missing = [term.name for term, _site, dosage in readings.values() if dosage is None]
    called = sum(1 for _t, site, dosage in readings.values() if dosage is not None and site.evidence == "called")
    inferred = sum(1 for _t, site, dosage in readings.values()
                   if dosage is not None and site.evidence == "restored_hom_ref")

    total_weight = sum(abs(c) for t in definition.terms for c in t.coefficients.values())
    read_weight = sum(abs(c) for t, _s, dosage in readings.values() if dosage is not None
                      for c in t.coefficients.values())
    coverage = read_weight / total_weight if total_weight else None
    floor = definition.weight_coverage_floor if definition.weight_coverage_floor is not None else 1.0

    reason: Optional[str] = definition.unusable
    if reason is None and definition.link not in (MULTINOMIAL, IDENTITY):
        reason = f"the module states the link {definition.link!r}, which this reader does not know"
    if reason is None and definition.sex is not None and sex is None:
        reason = (f"the model is for {definition.sex} samples only, and the sample's sex is not recorded, "
                  "so it cannot be applied")
    if reason is None and definition.sex is not None and sex != definition.sex:
        reason = f"the model is for {definition.sex} samples only, and the sample is recorded as {sex}"
    if reason is None and not identity:
        without = [o for o in definition.outcomes if o != definition.reference and o not in definition.constants]
        if without:
            reason = f"the module states no constant for the outcome(s) {', '.join(without)}"
    if reason is None and missing and (not identity or coverage is None or coverage < floor):
        needed = ("every one of its positions" if not identity or floor >= 1.0
                  else f"at least {floor:.0%} of its weight (the file gives {coverage:.0%})")
        reason = (f"the model needs {needed}, and {len(missing)} of {len(definition.terms)} could not be read "
                  f"from the file or inferred: {', '.join(missing)}")

    predictors: dict[str, float] = {}
    probabilities: dict[str, float] = {}
    if reason is None:
        for label in labels:
            if label == definition.reference and not identity:
                predictors[label] = 0.0
                continue
            predictors[label] = definition.constants.get(label, 0.0) + sum(
                t.coefficients.get(label, 0.0) * dosage for t, _s, dosage in readings.values() if dosage is not None)
        if not identity:
            probabilities = softmax_probabilities(predictors)
    status: ModelStatus = "not_assessed" if reason is not None else ("inferred" if inferred else "called")
    best = max(probabilities, key=probabilities.get) if probabilities else None

    rows: list[OutcomePrediction] = []
    for label in labels:
        inputs = []
        for term, site, dosage in readings.values():
            coefficient = term.coefficients.get(label)
            inputs.append(TermReading(
                rsid=term.rsid, chrom=term.chrom, start=term.start, ref=term.ref, gene=term.gene,
                effect_allele=term.effect_allele, observed=site.observed if site is not None else None,
                dosage=dosage, evidence=site.evidence if site is not None else "no_call",
                matched_by=site.matched_by if site is not None else None,
                restored_flank_bp=site.restored_flank_bp if site is not None else None,
                coefficient=coefficient,
                contribution=coefficient * dosage if coefficient is not None and dosage is not None else None,
            ))
        rows.append(OutcomePrediction(
            module=definition.module, model=definition.model, link=definition.link, status=status, reason=reason,
            outcome=None if identity else label, is_reference=not identity and label == definition.reference,
            probability=probabilities.get(label), linear_predictor=predictors.get(label),
            most_likely=best is not None and label == best, inputs=inputs, missing_sites=missing,
            sites=len(definition.terms), sites_called=called, sites_inferred=inferred,
            training_ancestry=definition.training_ancestry, sex=definition.sex, weight_coverage=coverage,
            weight_coverage_floor=definition.weight_coverage_floor, pmid=definition.pmid, doi=definition.doi,
        ))
    return rows


def call_model_module(
    vcf_lf: pl.LazyFrame,
    module_name: str,
    info: ModuleInfo,
    context: RestorationContext,
    output_path: Path,
    sex: Optional[str] = None,
) -> tuple[Path, int]:
    """Evaluate every model of a module and write ``{module}_model.parquet``.

    Returns ``(path, n_predicted)``, the number of models whose status is not ``not_assessed``.
    """
    with start_action(action_type="call_model_module", module=module_name):
        rows: list[OutcomePrediction] = []
        predicted = 0
        for definition in load_model_definitions(module_name, info):
            unreadable = definition.unusable or _unreadable_terms(definition)
            if unreadable is not None:
                definition = definition.model_copy(update={"unusable": unreadable})
                evidence: dict[str, SiteEvidence] = {}
            else:
                evidence = read_terms(vcf_lf, definition, context)
            model_rows = predict_model(definition, evidence, sample_sex(sex))
            predicted += int(bool(model_rows) and model_rows[0].status != "not_assessed")
            rows.extend(model_rows)
        write_predictions(rows, output_path)
        return output_path, predicted


_INPUT_STRUCT = pl.Struct(
    {
        "rsid": pl.String,
        "chrom": pl.String,
        "start": pl.Int64,
        "ref": pl.String,
        "gene": pl.String,
        "effect_allele": pl.String,
        "observed": pl.List(pl.String),
        "dosage": pl.Int64,
        "evidence": pl.String,
        "matched_by": pl.String,
        "restored_flank_bp": pl.Int64,
        "coefficient": pl.Float64,
        "contribution": pl.Float64,
    }
)
# Stated, not inferred: a not_assessed row has null numbers, and an empty module still writes typed columns.
MODEL_PREDICTION_SCHEMA: dict[str, pl.DataType] = {
    "module": pl.String,
    "model": pl.String,
    "link": pl.String,
    "status": pl.String,
    "reason": pl.String,
    "outcome": pl.String,
    "is_reference": pl.Boolean,
    "probability": pl.Float64,
    "linear_predictor": pl.Float64,
    "most_likely": pl.Boolean,
    "inputs": pl.List(_INPUT_STRUCT),
    "missing_sites": pl.List(pl.String),
    "sites": pl.Int64,
    "sites_called": pl.Int64,
    "sites_inferred": pl.Int64,
    "training_ancestry": pl.List(pl.String),
    "sex": pl.String,
    "weight_coverage": pl.Float64,
    "weight_coverage_floor": pl.Float64,
    "pmid": pl.String,
    "doi": pl.String,
}


def write_predictions(rows: list[OutcomePrediction], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame([r.model_dump() for r in rows], schema=MODEL_PREDICTION_SCHEMA).write_parquet(output_path)


def prediction_status_counts(model_path: Path) -> dict[str, int]:
    """Models by status from a written ``{module}_model.parquet`` (a model counts once, whatever its outcomes)."""
    if not model_path.exists():
        return {}
    frame = pl.read_parquet(model_path).select("model", "status").unique()
    return {row["status"]: int(row["len"]) for row in frame.group_by("status").len().iter_rows(named=True)}
