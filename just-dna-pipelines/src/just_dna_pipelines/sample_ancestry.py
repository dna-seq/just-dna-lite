"""The sample's inferred ancestry, kept beside the sample, and how a report row's studies relate to it.

Anton, 2026-12-14 (through just-dna-curation): "why did you not highlight correspondence with it in
reports?" The web UI's PRS tab already infers a superpopulation with just-prs; the report now reads the
same inference, computed once per normalized file and cached as ``sample_ancestry.json`` beside it.

A row's match is about the evidence, never about the person: ``included`` when a coded study's ancestry
is the sample's, ``not_included`` when the studies are coded and none is, ``unknown`` when the studies
carry no codes or the sample's ancestry could not be inferred with enough confidence. Nothing here says a
result holds or fails for the reader.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import polars as pl
from eliot import start_action
from just_prs import resolve_cache_dir
from just_prs.prs_catalog import PRSCatalog

from just_dna_pipelines.prs_files import shared_catalog

SAMPLE_ANCESTRY_FILENAME = "sample_ancestry.json"
NORMALIZED_PARQUET_NAME = "user_vcf_normalized.parquet"
# Below this the superpopulation is not used for matching: the rows say "unknown" instead.
MIN_ANCESTRY_CONFIDENCE = 0.8
# Raise it when just-prs would now answer differently for the same file. 2: just-prs 0.12.1 makes no call from
# a file that does not cover the genome, where it once named an ancestry with confidence.
# Version 3 keeps the source panel for the finer match. 4: just-vcf 0.2.2 no longer pulls a file that misses panel
# sites toward the panel's centre (its RM346), so such a file can get another answer (GitHub issue 58).
# 5: just-prs 0.12.11 makes no call from a file that leaves out its reference calls (GitHub issue 72).
SAMPLE_ANCESTRY_VERSION = 5

# The 1000 Genomes super-population codes the format's `ancestry` column uses, in words.
ANCESTRY_WORDS: dict[str, str] = {
    "EUR": "European", "EAS": "East Asian", "SAS": "South Asian", "AFR": "African",
    "AMR": "admixed American", "MID": "Middle Eastern", "OCE": "Oceanian",
}


def ancestry_text(code: str) -> str:
    """A super-population code in words; anything else as written."""
    return ANCESTRY_WORDS.get(code.strip().upper(), code.strip())


Inferrer = Callable[[pl.LazyFrame], Optional[dict]]


def _just_prs_inferrer(genotypes_lf: pl.LazyFrame) -> Optional[dict]:
    """just-prs's superpopulation inference, the call the web UI's PRS tab makes."""
    result = shared_catalog(PRSCatalog, resolve_cache_dir()).infer_sample_ancestry(
        genotypes_lf=genotypes_lf, sample_build="GRCh38"
    )
    if result is None:
        return None
    return {
        "superpopulation": result.superpopulation,
        "confidence": float(result.confidence or 0.0),
        "fine_panel": result.fine_panel or None,
        "fine_population": result.fine_population or None,
        "fine_confidence": float(result.fine_confidence) if result.fine_confidence is not None else None,
    }


def _genotypes_for_ancestry(normalized: Path) -> pl.LazyFrame:
    """The normalized parquet as just-prs reads genotypes: polars-bio ``start`` as ``pos``, no ``end``."""
    lf = pl.scan_parquet(normalized)
    cols = lf.collect_schema().names()
    if "pos" not in cols and "start" in cols:
        lf = lf.rename({"start": "pos"})
    if "end" in lf.collect_schema().names():
        lf = lf.drop("end")
    return lf


def _source_key(normalized: Path) -> dict:
    stat = normalized.stat()
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def sample_ancestry(sample_dir: Path, inferrer: Optional[Inferrer] = None) -> Optional[dict]:
    """The sample's ancestry record, inferring and caching it when the normalized file changed.

    None when the sample has no normalized parquet. A failed or inconclusive inference is cached too
    (``superpopulation`` None), so a report is never slowed twice for the same file.
    """
    normalized = sample_dir / NORMALIZED_PARQUET_NAME
    if not normalized.exists():
        return None
    cache = sample_dir / SAMPLE_ANCESTRY_FILENAME
    key = _source_key(normalized)
    if cache.exists():
        record = json.loads(cache.read_text(encoding="utf-8"))
        if record.get("source") == key and record.get("version") == SAMPLE_ANCESTRY_VERSION:
            return record
    with start_action(action_type="infer_sample_ancestry", sample_dir=str(sample_dir)) as action:
        inferred = (inferrer or _just_prs_inferrer)(_genotypes_for_ancestry(normalized))
        action.add_success_fields(superpopulation=(inferred or {}).get("superpopulation"))
    record = {
        "version": SAMPLE_ANCESTRY_VERSION,
        "source": key,
        "method": "just-prs infer_sample_ancestry (superpopulation consensus over 1000G and HGDP panels)",
        "computed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "superpopulation": None,
        "confidence": None,
        "fine_panel": None,
        "fine_population": None,
        "fine_confidence": None,
        **(inferred or {}),
    }
    tmp = cache.with_name(cache.name + ".tmp")
    tmp.write_text(json.dumps(record, indent=1), encoding="utf-8")
    os.replace(tmp, cache)
    return record


def usable_superpopulation(record: Optional[dict]) -> Optional[str]:
    """The superpopulation code to match rows against, or None when absent, UNKNOWN or under the floor."""
    if not record:
        return None
    code = (record.get("superpopulation") or "").strip().upper()
    if not code or code == "UNKNOWN" or (record.get("confidence") or 0.0) < MIN_ANCESTRY_CONFIDENCE:
        return None
    return code


def ancestry_match(evidence: Optional[dict], superpopulation: Optional[str]) -> str:
    """How one row's studies relate to the sample's ancestry (the model reviewer, 2026-12-14):

    - ``included``: a coded study's ancestry is the sample's;
    - ``not_included``: every study is coded and none is the sample's;
    - ``no_match_coded``: some studies are coded and none of those is the sample's, the rest uncoded,
      so nothing is known of the uncoded ones;
    - ``unknown``: no coded study, or the sample's ancestry was not inferred with enough confidence.
    """
    if superpopulation is None or not evidence or not evidence.get("ancestry_codes"):
        return "unknown"
    if superpopulation in evidence["ancestry_codes"]:
        return "included"
    return "not_included" if evidence.get("uncoded", 0) == 0 else "no_match_coded"
