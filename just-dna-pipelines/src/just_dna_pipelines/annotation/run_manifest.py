"""A machine-readable record of what one report showed, written beside it (RM17).

just-dna-curation's model reviewer (2026-12-14) audits reports against pinned module artifacts for the
paper's validation, and asked for this instead of parsing the HTML: per module its registry id,
version and digest; the report code's revision; per row the variant key, genotype, call status and
the displayed fields, the comparison model behind the effect shown, its unit and, where nothing was
drawn, why. Built from the same view models the template renders, so it can never describe another
report.
"""

import importlib.metadata
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


RUN_MANIFEST_SUFFIX = ".manifest.json"
RUN_MANIFEST_VERSION = 1


def run_manifest_path(report_path: Path) -> Path:
    """`report_20261214_010155.html` -> `report_20261214_010155.manifest.json`, beside it."""
    return report_path.with_name(report_path.stem + RUN_MANIFEST_SUFFIX)


def report_code_revision() -> dict[str, Optional[str]]:
    """The package version, and the checkout's commit when this runs from one (read from `.git`, no subprocess)."""
    version: Optional[str]
    try:
        version = importlib.metadata.version("just-dna-pipelines")
    except importlib.metadata.PackageNotFoundError:
        version = None
    return {"package_version": version, "commit": _checkout_commit(_code_checkout())}


def _code_checkout(start: Optional[Path] = None) -> Optional[Path]:
    """The checkout this module's own code runs from: the nearest folder above it holding `.git`, else ``None`` (an
    installed wheel). Never the workspace root, which `$JUST_DNA_PIPELINES_ROOT` may point at another checkout: a
    worktree's renders were recorded under the main clone's commit (2026-12-22)."""
    for folder in (start or Path(__file__).resolve()).parents:
        if (folder / ".git").exists():
            return folder
    return None


def _checkout_commit(root: Optional[Path]) -> Optional[str]:
    if root is None:
        return None
    git = root / ".git"
    if git.is_file():  # a worktree: `gitdir: <path>`
        text = git.read_text(encoding="utf-8").strip()
        if not text.startswith("gitdir:"):
            return None
        git = (root / text.split(":", 1)[1].strip()).resolve()
    head = git / "HEAD"
    if not head.is_file():
        return None
    ref = head.read_text(encoding="utf-8").strip()
    if not ref.startswith("ref:"):
        return ref or None
    name = ref.split(":", 1)[1].strip()
    common = git
    commondir = git / "commondir"
    if commondir.is_file():
        common = (git / commondir.read_text(encoding="utf-8").strip()).resolve()
    for base in (git, common):
        loose = base / name
        if loose.is_file():
            return loose.read_text(encoding="utf-8").strip() or None
    packed = common / "packed-refs"
    if packed.is_file():
        for line in packed.read_text(encoding="utf-8").splitlines():
            parts = line.split(" ", 1)
            if len(parts) == 2 and parts[1] == name:
                return parts[0]
    return None


def _call_status(variant: dict) -> str:
    return "inferred" if variant.get("restored") else "called"


def _effect_record(variant: dict) -> dict:
    """What the row's Effect cell showed, and on which model: `per_copy` (a bar), `as_reported` (a size shown
    without copy arithmetic) or None (nothing shown), with the reason in `missing`."""
    bar = variant.get("effect_bar")
    if bar:
        return {"model": bar.get("model", "per_copy"), "text": bar["text"], "offset": bar["offset"], "tone": bar["tone"],
                "unit": bar.get("unit") or None, "missing": None,
                # The bar stands on an inferred genotype (drawn paler); the row's `call_status` says the same.
                "inferred": bool(bar.get("inferred"))}
    reported = variant.get("effect_reported") or ""
    # What the row showed instead of a bar (`report_logic._study_estimate`): a study dot, the study's direction in
    # words, or nothing about the reader for an unresolved allele.
    study = (variant.get("effect_study") or {}).get("kind")
    return {"model": "as_reported" if reported else None, "text": reported or None, "offset": None,
            "tone": None, "unit": None, "missing": variant.get("effect_missing") or None, "study": study,
            # The study's own digits (up to six); the page shows at most three significant ones.
            "study_value": variant.get("effect_study_value") or None}


def _variant_record(module: str, variant: dict) -> dict:
    return {
        "module": module,
        "rsid": variant.get("rsid") or None,
        "variant_key": variant.get("variant_key") or None,
        "gene": variant.get("gene") or None,
        "genotype": variant.get("genotype_str") or None,
        "call_status": _call_status(variant),
        # Taken from an imputed file, where a genotype may be calculated and not measured.
        "imputed": bool(variant.get("imputed")),
        # The caller's numbers for a read genotype and why its reading is marked weak; None when inferred.
        "caller": variant.get("caller"),
        "effect_allele": variant.get("effect_allele") or None,
        "effect_copies": variant.get("effect_copies"),
        "result": variant.get("phenotype") or None,
        "direction": variant.get("direction") or None,
        # "males" or "females" where the module says the result matters in that sex only and the sample is of the other.
        "matters_only_in": variant.get("other_sex") or None,
        "effect": _effect_record(variant),
        "evidence": variant.get("evidence_summary"),
        "ancestry_match": variant.get("ancestry_match"),
        "tier": variant.get("tier") or None,
        # Set for a common change listed only as a susceptibility, kept out of the higher-risk count.
        "susceptibility_share": (variant.get("susceptibility") or {}).get("share"),
        # How the frequency check of a susceptibility went (common, below_cutoff, no_figure, not_run); None: not asked.
        "frequency_check": (variant.get("frequency_check") or {}).get("state"),
    }


def _uncovered_record(module: str, call: dict) -> dict:
    return {
        "module": module,
        "rsid": ", ".join(call.get("rsids") or []) or None,
        "variant_key": f"{call['chrom']}:{call['start']}",
        "gene": call.get("gene") or None,
        "genotype": call.get("genotype") or None,
        "call_status": "uncovered",
        "module_genotypes": call.get("module_genotypes") or [],
    }


def _score_record(module: str, score: dict) -> dict:
    """One polygenic score a module declares, as its section showed it (`module_prs.module_prs_view`)."""
    return {
        "module": module,
        "pgs_id": score["pgs_id"],
        "trait": score.get("trait") or None,
        "status": score["status"],
        "reason": score.get("reason") or None,
        "percentile": score.get("percentile") or None,
        "reference_panel": score.get("panel") or None,
        "match_rate": score.get("match_rate"),
        "match_rate_floor": score.get("match_rate_floor"),
        "training_ancestry": list(score.get("training_ancestry") or []),
        "ancestry_mismatch": score.get("ancestry_mismatch"),
        "curation_status": score.get("curation_status"),
        "higher_means": score.get("higher_means") if score.get("curated") else None,
        "research_tier": score.get("research_tier"),
        # Asked for by the run (`--pgs`) and shown here for its trait, not declared by the module.
        "requested": bool(score.get("requested")),
    }


def _prediction_records(section: dict) -> list[dict]:
    """One record per prediction model a module's section showed (`report_logic.build_model_report_data`, RM24):
    its status, each outcome's probability with the text shown, and how each position was read."""
    return [
        {
            "module": section["module_name"],
            "model": m["model"],
            "link": m["link"],
            "status": m["status"],
            "reason": m.get("reason") or None,
            # None where outcomes are level on the largest probability, or it is under the module's threshold.
            "most_likely": m["best"]["label"] if m.get("best") else None,
            "calling_threshold": m.get("threshold"),
            "outcomes": [{"outcome": o["label"], "probability": o["probability"], "shown": o["text"]}
                         for o in m.get("outcomes") or []],
            "score": m.get("score"),
            "sites": m["sites"],
            "sites_called": m["sites_called"],
            "sites_inferred": m["sites_inferred"],
            "missing_sites": list(m.get("missing_sites") or []),
            "inputs": [
                {"rsid": p.get("rsid") or None, "variant_key": f"{p.get('chrom')}:{p.get('start')}",
                 "genotype": "/".join(p["observed"]) if p.get("observed") else None,
                 "effect_allele": p["effect_allele"], "effect_copies": p.get("dosage"),
                 "call_status": {"called": "called", "restored_hom_ref": "inferred"}.get(p["evidence"], "not_read")}
                for p in m.get("positions") or []
            ],
        }
        for m in section.get("models") or []
    ]


def _module_rows(section: dict) -> list[dict]:
    if "variants" in section:
        return list(section["variants"])
    return [v for c in (section.get("categories") or {}).values() for v in c["variants"]]


def build_run_manifest(
    *,
    report_path: Path,
    sample_name: str,
    module_provenance: list[dict],
    registry_ids: dict[str, Optional[str]],
    sections: list[dict],
    sample_ancestry: Optional[dict] = None,
    model_sections: Optional[list[dict]] = None,
    other_species: Optional[dict] = None,
    reference_genome: Optional[str] = None,
    confirm_first: Optional[dict] = None,
) -> dict:
    """The manifest for one report. ``sections`` are the per-module view models the template rendered
    (generic, Longevity Map's pathway form, pharmacogenomics); ``registry_ids`` maps a module name to
    `namespace/name@version` where its manifest names a namespace."""
    modules = [
        {
            "name": p["name"],
            "registry_id": registry_ids.get(p["name"]),
            "version": p.get("version") or None,
            "digest": p.get("digest") or None,
            "source": p.get("source_url") or None,
            "files_match": p.get("files_match"),
            # The build the page's texts came from, and whether it is another than the one that read the results.
            "texts_version": p.get("texts_version") or None,
            "texts_digest": p.get("texts_digest") or None,
            "texts_differ": p.get("texts_differ"),
            # The README the report's texts came from (outside the digest): the publisher's hash of it, and
            # whether the file read was that one. Two renders of one digest are told apart by this.
            "readme_sha256": p.get("readme_sha256"),
            "readme_matches": p.get("readme_matches"),
            # How many of its positions the run read and why not the rest (`restoration.site_coverage`),
            # `called` among them: what an empty panel's sentence says, which check-report holds to it.
            "coverage": p.get("coverage"),
        }
        for p in module_provenance
    ]
    rows: list[dict] = []
    scores: list[dict] = []
    heritability: list[dict] = []
    commonness: list[dict] = []
    for section in sections:
        module = section["module_name"]
        rows.extend(_variant_record(module, v) for v in _module_rows(section))
        rows.extend(_uncovered_record(module, c) for c in section.get("uncovered") or [])
        scores.extend(_score_record(module, s) for s in section.get("pgs_scores") or [])
        heritability.extend(_label_records(module, section, "heritability"))
        commonness.extend(_label_records(module, section, "commonness"))
    return {
        "manifest_version": RUN_MANIFEST_VERSION,
        "report": report_path.name,
        "sample": sample_name or None,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "report_code": report_code_revision(),
        "sample_ancestry": sample_ancestry,
        # The assembly the run's positions were read on, and, for a sample of another species, the species
        # and each step the report left out for it with its reason (`report_logic.species_report_notes`);
        # null for a human sample.
        "reference_genome": reference_genome,
        "species": (other_species or {}).get("species_id"),
        "steps_off": (other_species or {}).get("notes") or None,
        "modules": modules,
        "rows": rows,
        # The results that would call for a step, as listed under the warning (`action_steps`).
        "confirm_first": confirm_first or {"steps": [], "open_steps": []},
        # A module's own polygenic scores (its pgs.parquet), as its section showed them; RM16.
        "polygenic_scores": scores,
        # The heritability label beside each variant table, as shown (issue 44).
        "heritability": heritability,
        # How common each table's condition is, as shown, for the modules that say it; [] where none does.
        "commonness": commonness,
        # Each prediction model a module's section showed, with its probabilities and inputs (RM24).
        "predictions": [r for section in model_sections or [] for r in _prediction_records(section)],
    }


def _label_records(module: str, section: dict, label: str) -> list[dict]:
    """One record per variant table the section showed with this label (``heritability`` or ``commonness``): its
    title, and the README row the label read, or ``found: False`` where it said that the module gives none. A
    module without a "How common is it" table shows no such label, so it has no record."""
    if label == "commonness" and not any(
            t.get(label) for t in [section, *(section.get("groups") or [])]):
        return []
    if section.get("categories"):
        return [{"module": module, "table": c["title"], **(section.get(label) or {"found": False})}
                for c in section["categories"].values() if c.get("total_count", 0) > 0]
    if not section.get("variants"):
        return []
    tables = [(g["title"], g.get(label)) for g in section.get("groups") or []] or [
        (section.get("display_name") or module, section.get(label))]
    return [{"module": module, "table": title, **(h or {"found": False})} for title, h in tables]


def write_run_manifest(manifest: dict, report_path: Path) -> Path:
    """Write the manifest beside the report, through a temporary name so a reader never sees half a file."""
    path = run_manifest_path(report_path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(manifest, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, path)
    return path
