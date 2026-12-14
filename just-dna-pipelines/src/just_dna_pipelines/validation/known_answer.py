"""V7, known-answer synthetic genomes: does the real engine find every genotype a module authors? (RM17)

For the paper's validation of published modules (Anton, 2026-12-14; split agreed with just-dna-curation, whose
V1 to V4 check what a module states). This check is about our pipeline: each authored genotype at a placed site
is written into a synthetic callset, the callset goes through `hf_logic.annotate_vcf_with_all_modules` exactly
as a sample does, and the genotype must come back matched to its own row.

A site with several authored genotypes needs several samples (one genotype per site per sample), so sample k
carries the k-th genotype of every site that has one. Rows the engine cannot place by position are
`not_assessed` with the reason, never counted as agreeing: no coordinates, an expansion member
(`locus_count > 1`), a phased genotype, an allele the site's REF and ALTs do not spell.
"""

import logging
import math
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import polars as pl
from eliot import start_action
from fsspec.implementations.local import LocalFileSystem

from just_dna_pipelines.annotation import hf_logic, hf_modules
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.hf_modules import _probe_module_at_path

WILSON_Z = 1.959963984540054


def wilson_interval(agree: int, n: int) -> tuple[Optional[float], Optional[float]]:
    """The 95% Wilson score interval for agree/n; (None, None) when n is 0."""
    if n == 0:
        return None, None
    p = agree / n
    denom = 1 + WILSON_Z**2 / n
    centre = (p + WILSON_Z**2 / (2 * n)) / denom
    half = WILSON_Z * math.sqrt(p * (1 - p) / n + WILSON_Z**2 / (4 * n * n)) / denom
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


@dataclass
class CheckResult:
    check: str
    module: str
    n: int = 0
    agreeing: int = 0
    disagreeing: int = 0
    not_assessed: dict[str, int] = field(default_factory=dict)
    disagreements: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        low, high = wilson_interval(self.agreeing, self.n)
        return {"check": self.check, "module": self.module, "n": self.n, "agreeing": self.agreeing,
                "disagreeing": self.disagreeing, "unknown": sum(self.not_assessed.values()),
                "not_assessed": self.not_assessed, "wilson_95": [low, high],
                "disagreements": self.disagreements[:50]}


def _authored_sites(lead: pl.DataFrame) -> tuple[dict[tuple[str, int, str], list[tuple[str, ...]]], dict[str, int]]:
    """Each placed site's authored genotypes (sorted alleles, as the engine compares unphased ones)."""
    skipped: dict[str, int] = {}

    def skip(reason: str) -> None:
        skipped[reason] = skipped.get(reason, 0) + 1

    sites: dict[tuple[str, int, str], list[tuple[str, ...]]] = {}
    for row in lead.iter_rows(named=True):
        genotype = row.get("genotype") or []
        if row.get("chrom") is None or row.get("start") is None or not row.get("ref"):
            skip("no coordinates")
        elif (row.get("locus_count") or 1) > 1:
            skip("expansion member (locus_count > 1)")
        elif row.get("phased"):
            skip("phased genotype")
        elif len(genotype) != 2:
            skip("not a diploid genotype")
        else:
            key = (str(row["chrom"]), int(row["start"]), str(row["ref"]))
            alleles = tuple(sorted(genotype))
            if alleles not in sites.setdefault(key, []):
                sites[key].append(alleles)
    return sites, skipped


def _callsets(sites: dict[tuple[str, int, str], list[tuple[str, ...]]]) -> list[list[dict]]:
    """Sample k: the k-th authored genotype of each site that has one, as a normalized-parquet record."""
    depth = max((len(g) for g in sites.values()), default=0)
    samples = []
    for k in range(depth):
        records = []
        for (chrom, start, ref), genotypes in sites.items():
            if k >= len(genotypes):
                continue
            alleles = genotypes[k]
            alts = [a for a in dict.fromkeys(alleles) if a != ref]
            pool = [ref, *alts]
            gt = "/".join(str(i) for i in sorted(pool.index(a) for a in alleles))
            records.append({"chrom": chrom, "start": start, "rsid": None, "ref": ref,
                            "alt": ",".join(alts) if alts else None, "filter": "PASS", "GT": gt,
                            "genotype": list(alleles)})
        samples.append(records)
    return samples


def known_answer_check(module_dir: Path, module_name: Optional[str] = None) -> CheckResult:
    """Run V7 on one compiled module directory (a verified download, or a local compile)."""
    module_dir = module_dir.resolve()
    name = module_name or module_dir.name
    info = _probe_module_at_path(LocalFileSystem(), str(module_dir), "file", name, str(module_dir), str(module_dir))
    result = CheckResult("V7 known-answer synthetic genomes", name)
    if info is None or info.lead_table != "weights" or not (module_dir / "weights.parquet").exists():
        result.not_assessed["not a weights-led module"] = 1
        return result
    sites, skipped = _authored_sites(pl.read_parquet(module_dir / "weights.parquet"))
    result.not_assessed.update(skipped)
    with start_action(action_type="known_answer_check", module=name, sites=len(sites)), \
            tempfile.TemporaryDirectory() as tmp:
        # Discovery must know the module too: `validate_modules` drops an unknown name without an error.
        previous = hf_logic.MODULE_INFOS.get(name)
        previous_discovered = list(hf_modules.DISCOVERED_MODULES)
        hf_logic.MODULE_INFOS[name] = info
        if name not in hf_modules.DISCOVERED_MODULES:
            hf_modules.DISCOVERED_MODULES.append(name)
        try:
            for k, records in enumerate(_callsets(sites)):
                sample = Path(tmp) / f"sample{k}"
                sample.mkdir()
                parquet = sample / "user_vcf_normalized.parquet"
                pl.DataFrame(records, schema_overrides={"start": pl.UInt32, "genotype": pl.List(pl.String)}
                             ).write_parquet(parquet)
                config = HfModuleAnnotationConfig(vcf_path=str(parquet), user_name="v7", modules=[name],
                                                  output_dir=str(sample / "modules"))
                hf_logic.annotate_vcf_with_all_modules(logging.getLogger("v7"), parquet, config, "v7",
                                                       f"sample{k}", parquet)
                out = sample / "modules" / f"{name}_weights.parquet"
                matched = set()
                if out.exists():
                    hits = pl.read_parquet(out).filter(pl.col("variant_key").is_not_null())
                    matched = {(str(r["chrom"]), int(r["start"]), tuple(sorted(r["genotype"])))
                               for r in hits.iter_rows(named=True)}
                for rec in records:
                    result.n += 1
                    if (rec["chrom"], rec["start"], tuple(sorted(rec["genotype"]))) in matched:
                        result.agreeing += 1
                    else:
                        result.disagreeing += 1
                        result.disagreements.append({"chrom": rec["chrom"], "start": rec["start"],
                                                     "ref": rec["ref"], "genotype": "/".join(rec["genotype"])})
        finally:
            hf_modules.DISCOVERED_MODULES[:] = previous_discovered
            if previous is None:
                hf_logic.MODULE_INFOS.pop(name, None)
            else:
                hf_logic.MODULE_INFOS[name] = previous
    return result
