"""V5, direction replication in public summary statistics: does a module's effect allele move its trait the same way
in FinnGen R12 and Pan-UKB? (RM17)

Wraps just-dna-curation's module seat's `replicate.py` (handed over 2026-12-14). Each module effect (a placed variant,
its effect allele, the sign of its effect for its trait) is looked up by position in a cohort GWAS of a matching trait,
read remotely by tabix byte ranges (nothing large is downloaded; the indexes are cached): FinnGen R12 on GRCh38, Pan-UKB
flat files on GRCh37 through UCSC's hg38ToHg19 chain. The cohort row must carry the module's own two alleles (taken from
the module's genotypes, never the site's first ALT: a multi-allelic site lists every known ALT). The effect allele's
beta, flipped when it is the file's REF and multiplied by the target's sign, is compared with the module's sign.

Pan-UKB is UK Biobank, the cohort most source studies were run on, so its agreement is reported as overlap, apart from
FinnGen's independent replication. A trait with no public cohort here is `not_assessed` with that reason, as is every
lookup that did not compare (not in the cohort, no liftover, alleles not the module's, no estimate, a failed read).
"""

import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import polars as pl
from eliot import start_action
from just_dna_format.vocab import EFFECT_MEASURE_NULLS
from pyliftover import LiftOver

from just_dna_pipelines.annotation.resources import get_cache_dir
from just_dna_pipelines.validation.remote_tabix import RemoteTabix, TabixIndex, cached_index, http_range_reader
from just_dna_pipelines.validation.result import CheckResult, wilson_interval

FINNGEN, PAN_UKB = "FinnGen R12", "Pan-UKB"
FINNGEN_URL = "https://storage.googleapis.com/finngen-public-data-r12/summary_stats/release/finngen_R12_{}.gz"
PAN_UKB_URL = "https://pan-ukb-us-east-1.s3.amazonaws.com/sumstats_flat_files{}/{}.tsv.bgz{}"
CHAIN_URL = "https://hgdownload.soe.ucsc.edu/goldenPath/hg38/liftOver/hg38ToHg19.over.chain.gz"
CACHE_SUBDIR = "replication"
# (beta column, standard error column, p column, whether the p column is -log10 p)
COLUMNS = {FINNGEN: ("beta", "sebeta", "pval", False), PAN_UKB: ("beta_EUR", "se_EUR", "neglog10_pval_EUR", True)}


@dataclass(frozen=True)
class Target:
    """A module trait (by EFO id, by category text, or both) and the cohort GWAS that measures it.

    `sign` is +1 when a higher value or case status in the cohort means more of the module's trait, -1 when reversed.
    """
    trait: str
    efo: Optional[str]
    category: Optional[str]
    cohort: str
    phenotype: str
    sign: int
    independent: bool

    def matches(self, efo: Optional[str], category: Optional[str]) -> bool:
        cat_ok = self.category is None or bool(category and re.search(self.category, category, re.IGNORECASE))
        if self.efo is not None:
            return efo == self.efo and cat_ok
        return self.category is not None and cat_ok


# From the handoff's TARGETS, keyed by the EFO ids the modules carry (checked on sleep 1.0.x and Big Five 3.2.x).
# Handedness shares one id between its two traits, and walking pace carries none, so those match on the category.
TARGETS: tuple[Target, ...] = (
    Target("Insomnia", "EFO_0007876", None, FINNGEN, "F5_INSOMNIA", 1, True),
    Target("Insomnia", "EFO_0007876", None, PAN_UKB, "continuous-1200-both_sexes", 1, False),
    Target("Restless legs", "MONDO_0005391", None, FINNGEN, "G6_RLS", 1, True),
    Target("Napping", "EFO_0009818", None, PAN_UKB, "continuous-1190-both_sexes", 1, False),
    Target("Walking pace", None, r"^walking pace", PAN_UKB, "continuous-924-both_sexes", 1, False),
    Target("Left-handedness", "EFO_0009902", r"left", PAN_UKB, "categorical-1707-both_sexes-2", 1, False),
    Target("Ambidexterity", "EFO_0009902", r"ambidex", PAN_UKB, "categorical-1707-both_sexes-3", 1, False),
    Target("Neuroticism", "EFO_0007660", None, PAN_UKB, "continuous-20127-both_sexes-irnt", 1, False),
    Target("Worry", "EFO_0009589", None, PAN_UKB, "categorical-1980-both_sexes-1980", 1, False),
    Target("Loneliness", "EFO_0007865", None, PAN_UKB, "categorical-2020-both_sexes-2020", 1, False),
    Target("Mood instability", "EFO_0008475", None, PAN_UKB, "categorical-1920-both_sexes-1920", 1, False),
    # UK Biobank 4526: 1 extremely happy ... 6 extremely unhappy, so more wellbeing is a lower value.
    Target("Wellbeing", "EFO_0007869", None, PAN_UKB, "continuous-4526-both_sexes", -1, False),
)

CohortOpener = Callable[[str, str], RemoteTabix]
Lifter = Callable[[str, int], Optional[int]]


@dataclass(frozen=True)
class Effect:
    variant: str
    rsid: Optional[str]
    chrom: Optional[str]
    start: Optional[int]
    pair: Optional[tuple[str, str]]
    effect_allele: str
    efo: Optional[str]
    category: Optional[str]
    sign: int
    size: Optional[float] = None
    measure: Optional[str] = None


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def effect_sign(size: object, measure: Optional[str]) -> Optional[int]:
    """The sign of an effect against its measure's no-effect value; None when it cannot be read."""
    null = EFFECT_MEASURE_NULLS.get((measure or "").strip())
    if null is None or not isinstance(size, (int, float)) or isinstance(size, bool):
        return None
    return _sign(size - null) or None


def allele_pair(ref: Optional[str], genotypes: list[list[str]], effect_allele: str) -> Optional[tuple[str, str]]:
    """The module's own two alleles at the site, from its genotypes; never the site's first ALT.

    One allele seen (a module naming only homozygotes) pairs with the reference when the effect allele is the other.
    """
    seen = sorted({a for g in genotypes for a in (g or []) if a})
    if len(seen) == 2:
        return seen[0], seen[1]
    if len(seen) == 1 and ref and effect_allele and ref != effect_allele and seen[0] in (ref, effect_allele):
        low, high = sorted((ref, effect_allele))
        return low, high
    return None


def module_effects(module_dir: Path) -> tuple[list[Effect], dict[str, int]]:
    """One effect per variant and trait: the first lead row with an effect allele and a readable sign, else the
    module's studies for that variant and trait (the handoff's gap: mood-trait rows state their effect only there)."""
    lead = pl.read_parquet(module_dir / "weights.parquet")
    category: dict[str, str] = {}
    annotations = module_dir / "annotations.parquet"
    if annotations.exists() and "category" in pl.read_parquet_schema(annotations):
        for r in pl.read_parquet(annotations, columns=["variant_key", "category"]).iter_rows(named=True):
            if r["category"]:
                category.setdefault(r["variant_key"], r["category"])
    studies: dict[tuple, list[dict]] = defaultdict(list)
    if (module_dir / "studies.parquet").exists():
        for s in pl.read_parquet(module_dir / "studies.parquet").iter_rows(named=True):
            studies[(s.get("rsid"), s.get("trait_efo_id"))].append(s)
    by_variant: dict[str, list[dict]] = defaultdict(list)
    for row in lead.iter_rows(named=True):
        by_variant[row["variant_key"]].append(row)
    effects: list[Effect] = []
    skipped: dict[str, int] = defaultdict(int)
    for key, rows in by_variant.items():
        first = rows[0]
        efo = first.get("trait_efo_id") or None
        chosen = next(((r.get("effect_allele"), effect_sign(r.get("effect_size"), r.get("effect_measure")),
                        r.get("effect_size"), r.get("effect_measure"))
                       for r in rows if r.get("effect_allele") and effect_sign(r.get("effect_size"),
                                                                              r.get("effect_measure"))), None)
        if chosen is None:
            chosen = next(((s.get("effect_allele"), effect_sign(s.get("effect_size"), s.get("effect_measure")),
                            s.get("effect_size"), s.get("effect_measure"))
                           for s in studies.get((first.get("rsid"), efo), [])
                           if s.get("effect_allele") and effect_sign(s.get("effect_size"), s.get("effect_measure"))),
                          None)
        if chosen is None:
            skipped["no effect allele with a signed effect, in the row or its studies"] += 1
            continue
        allele, sign, size, measure = chosen
        if first.get("chrom") is None or first.get("start") is None:
            skipped["no coordinates"] += 1
            continue
        effects.append(Effect(key, first.get("rsid"), str(first["chrom"]), int(first["start"]),
                              allele_pair(first.get("ref"), [r.get("genotype") for r in rows], allele),
                              allele, efo, category.get(key), sign, size, measure))
    return effects, dict(skipped)


def default_opener(cache_dir: Optional[Path] = None) -> CohortOpener:
    directory = (cache_dir or get_cache_dir() / CACHE_SUBDIR).resolve()
    opened: dict[tuple[str, str], RemoteTabix] = {}

    def open_cohort(cohort: str, phenotype: str) -> RemoteTabix:
        if (cohort, phenotype) not in opened:
            if cohort == FINNGEN:
                url = FINNGEN_URL.format(phenotype)
                index_url = url + ".tbi"
            else:
                url = PAN_UKB_URL.format("", phenotype, "")
                index_url = PAN_UKB_URL.format("_tabix", phenotype, ".tbi")
            opened[(cohort, phenotype)] = RemoteTabix(http_range_reader(url),
                                                      TabixIndex.parse(cached_index(index_url, directory)))
        return opened[(cohort, phenotype)]
    return open_cohort


def default_lifter(cache_dir: Optional[Path] = None) -> Lifter:
    directory = (cache_dir or get_cache_dir() / CACHE_SUBDIR).resolve()
    state: dict[str, LiftOver] = {}

    def lift(chrom: str, pos: int) -> Optional[int]:
        if "lo" not in state:
            cached_index(CHAIN_URL, directory)
            state["lo"] = LiftOver(str(directory / CHAIN_URL.rsplit("/", 1)[-1]))
        hits = state["lo"].convert_coordinate("chr" + chrom.removeprefix("chr"), pos - 1)
        return hits[0][1] + 1 if hits else None
    return lift


def sign_test_p(k: int, n: int) -> Optional[float]:
    """One-sided exact binomial P(X >= k) for n trials at 0.5."""
    if n == 0:
        return None
    return sum(math.comb(n, i) for i in range(k, n + 1)) / 2**n


def lookup(table: RemoteTabix, header: list[str], cohort: str, chrom: str, pos: int, effect: Effect
           ) -> tuple[str, Optional[float], Optional[float], Optional[float]]:
    """(status, the effect allele's beta in the cohort, its standard error, p) at the module's own allele pair."""
    col = {name: i for i, name in enumerate(header)}
    beta_col, se_col, p_col, neglog = COLUMNS[cohort]
    for f in table.fetch(chrom, pos):
        ref, alt = f[col["ref"]], f[col["alt"]]
        if {ref, alt} != set(effect.pair or ()):
            continue
        b, p = f[col[beta_col]], f[col[p_col]]
        if b in ("NA", "", "nan") or p in ("NA", "", "nan"):
            return "no estimate in the cohort", None, None, None
        beta = float(b) if effect.effect_allele == alt else -float(b)
        se_text = f[col[se_col]] if se_col in col else ""
        se = float(se_text) if se_text not in ("NA", "", "nan") else None
        return "found", beta, se, 10 ** -float(p) if neglog else float(p)
    return "not in the cohort", None, None, None


def replication_check(module_dir: Path, open_cohort: Optional[CohortOpener] = None, lift: Optional[Lifter] = None,
                      targets: tuple[Target, ...] = TARGETS, module_name: Optional[str] = None) -> list[CheckResult]:
    """Run V5 on one compiled module: one result for the independent cohort, one for the overlapping one."""
    module_dir = module_dir.resolve()
    name = module_name or module_dir.name
    independent = CheckResult("V5 replication, independent cohort (FinnGen R12)", name)
    overlap = CheckResult("V5 replication, overlapping cohort (Pan-UKB)", name)
    if not (module_dir / "weights.parquet").exists():
        for r in (independent, overlap):
            r.skip("not a weights-led module")
        return [independent, overlap]
    effects, skipped = module_effects(module_dir)
    for reason, count in skipped.items():
        for r in (independent, overlap):
            r.skip(f"row: {reason}", count)
    open_cohort = open_cohort or default_opener()
    lift = lift or default_lifter()
    groups: dict[tuple, dict] = {}
    untested: dict[str, int] = defaultdict(int)
    headers: dict[tuple[str, str], list[str]] = {}
    with start_action(action_type="replication_check", module=name, effects=len(effects)):
        for effect in effects:
            mine = [t for t in targets if t.matches(effect.efo, effect.category)]
            if not mine:
                untested[effect.category or effect.efo or "no trait"] += 1
            for t in mine:
                result = independent if t.independent else overlap
                g = groups.setdefault((t.trait, t.cohort, t.phenotype), {
                    "trait": t.trait, "cohort": t.cohort, "phenotype": t.phenotype, "independent": t.independent,
                    "found": 0, "same_direction": 0, "same_direction_p05": 0, "statuses": defaultdict(int)})
                if effect.pair is None or effect.effect_allele not in effect.pair:
                    status, beta, se, p = "allele pair not known from the module's genotypes", None, None, None
                else:
                    pos = effect.start if t.cohort == FINNGEN else lift(effect.chrom, effect.start)
                    if pos is None:
                        status, beta, se, p = "no liftover to GRCh37", None, None, None
                    else:
                        try:
                            table = open_cohort(t.cohort, t.phenotype)
                            header = headers.setdefault((t.cohort, t.phenotype), table.header())
                            status, beta, se, p = lookup(table, header, t.cohort, effect.chrom, pos, effect)
                        except OSError as e:
                            status, beta, se, p = f"read failed: {type(e).__name__}", None, None, None
                if status != "found" or not beta:
                    status = status if status != "found" else "zero beta in the cohort"
                    g["statuses"][status] += 1
                    result.skip(f"comparison: {status}")
                    continue
                same = _sign(beta * t.sign) == effect.sign
                g["found"] += 1
                g["same_direction"] += same
                g["same_direction_p05"] += same and p is not None and p < 0.05
                result.n += 1
                if same:
                    result.agreeing += 1
                else:
                    result.disagreeing += 1
                    result.disagreements.append({"rsid": effect.rsid, "chrom": effect.chrom, "start": effect.start,
                                                 "effect_allele": effect.effect_allele, "trait": t.trait,
                                                 "cohort": t.cohort, "phenotype": t.phenotype,
                                                 "module_sign": effect.sign, "module_effect_size": effect.size,
                                                 "module_effect_measure": effect.measure, "module_pair": "/".join(effect.pair or ()),
                                                 "cohort_beta": beta * t.sign, "cohort_se": se, "p": p})
    for reason, count in sorted(untested.items()):
        for r in (independent, overlap):
            r.skip(f"effect: no public cohort for the trait ({reason})", count)
    rows = []
    for g in sorted(groups.values(), key=lambda x: (x["trait"], x["cohort"])):
        low, high = wilson_interval(g["same_direction"], g["found"])
        rows.append({**g, "statuses": dict(g["statuses"]), "wilson_95": [low, high],
                     "sign_test_p": sign_test_p(g["same_direction"], g["found"])})
    for r, independent_rows in ((independent, True), (overlap, False)):
        mine = [x for x in rows if x["independent"] is independent_rows]
        r.extra = {"effects": len(effects), "by_trait": mine,
                   "sign_test_p": sign_test_p(r.agreeing, r.n)}
    return [independent, overlap]
