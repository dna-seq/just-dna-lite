"""
v1 module source registry and data-file fetching.

Each portable Gen-I module maps to a ``just_*`` repo in the ``dna-seq`` GitHub org and a data file
inside it. Files are fetched from GitHub's plain file address (default branch), never through its API: fsspec's
``github`` filesystem asks the API, whose limit without a login is 60 requests an hour for everyone behind one address
(a build behind the university's proxy failed with a 403, 2026-12-29). Display metadata (title/description/icon/color) is
pulled from the repo's canonical ``modules.yaml`` overrides via ``module_config.get_module_meta`` so
the ported spec matches what the app already shows for these modules.
"""

import shutil
from pathlib import Path
from typing import Literal, Optional

import requests
from pydantic import BaseModel, Field

from just_dna_pipelines.module_config import get_module_meta

AdapterKind = Literal["coronary", "three_table", "longevitymap", "superhuman", "gene_panel"]

_RAW = "https://raw.githubusercontent.com/dna-seq"

# Who made the database-derived Gen-I modules (cancer, cardio, pathogenic, pharmacogenomics): Olga
# Borysova designed them, Alex Karmazin and Maria Koval coded them; the port rebuilds them from a current
# ClinVar or ClinPGx snapshot. No AI authored them. This list once read `just-dna-seq, kind [human, ai]`,
# which reached the published manifests and Paper 1's Table S4 as "ai;human".
GENERATION_I_PANEL_AUTHORSHIP: list[dict[str, object]] = [
    {"who": "Olga Borysova", "role": "created", "kind": ["human_expert"]},
    {"who": "Alex Karmazin", "role": "created", "kind": ["human"]},
    {"who": "Maria Koval", "role": "created", "kind": ["human"]},
    {"who": "just-dna-seq", "role": "edited", "kind": ["human"]},
]


class V1Module(BaseModel):
    """One portable Gen-I module: where its curated data lives and how to read it."""

    name: str = Field(description="Canonical module name (machine name, matches modules.yaml key)")
    repo: str = Field(description="GitHub repo in the dna-seq org, e.g. just_coronary")
    data_path: str = Field(description="Path to the data file inside the repo")
    adapter: AdapterKind = Field(description="Which adapter reads this module's SQLite shape")
    version: str = Field(
        description="SemVer to author into `module_spec.yaml`, from docs/V1_PARITY.md's "
        "'Republish as' column — the authoritative table for what each port publishes as. "
        "A **string**: an unquoted decimal in YAML is refused outright (1.10 reads as 1.1), and "
        "leaving it unset authored `version: null` on all six curated ports, which the registry "
        "cannot stamp and the report renders as *Not stated*."
    )
    has_studies_table: bool = Field(
        default=False, description="three_table modules: whether a dedicated studies table exists"
    )
    needs_ensembl: bool = Field(
        default=True,
        description="Whether variants need Ensembl position resolution. Gene panels carry ClinVar "
        "positions already, so they skip the (expensive) resolver.",
    )


# The six variant-backed modules. cardio/cancer/pathogenic/drugs/lnewco are documented in GAPS.md
# rather than registered here — they don't carry per-variant curated weights.
REGISTRY: dict[str, V1Module] = {
    "coronary": V1Module(
        name="coronary", version="1.1.0", repo="just_coronary", data_path="data/coronary.sqlite", adapter="coronary"
    ),
    "thrombophilia": V1Module(
        name="thrombophilia", version="1.1.0", repo="just_thrombophilia",
        data_path="data/thrombophilia.sqlite", adapter="three_table", has_studies_table=True,
    ),
    "lipidmetabolism": V1Module(
        name="lipidmetabolism", version="1.1.0", repo="just_lipidmetabolism",
        data_path="data/lipid_metabolism.sqlite", adapter="three_table", has_studies_table=True,
    ),
    "vo2max": V1Module(
        name="vo2max", version="1.1.0", repo="just_vo2max",
        data_path="data/vo2max.sqlite", adapter="three_table", has_studies_table=False,
    ),
    "longevitymap": V1Module(
        name="longevitymap", version="1.2.0", repo="just_longevitymap",
        data_path="data/longevitymap.sqlite", adapter="longevitymap",
    ),
    "superhuman": V1Module(
        name="superhuman", version="2.5.0", repo="just_superhuman",
        data_path="data/superhuman.sqlite", adapter="superhuman",
    ),
    # Gene panels: authored source is just a gene list; ClinVar supplies the pathogenic variants.
    # Require the local ClinVar VCF (see clinvar.py DEFAULT_CLINVAR_VCF); skip cleanly if absent.
    "cardio": V1Module(
        name="cardio", version="2.1.0", repo="just_cardio", data_path="data/genes.txt",
        adapter="gene_panel", needs_ensembl=False,
    ),
    "cancer": V1Module(
        name="cancer", version="2.1.0", repo="just_cancer", data_path="data/genes.txt",
        adapter="gene_panel", needs_ensembl=False,
    ),
    # pathogenic has no gene list (just_pathogenic ships no data) — it's a genome-wide ClinVar
    # pathogenicity flag. Empty data_path → runner skips the fetch and the adapter keeps every
    # pathogenic variant. This resolves the "no gene list" blocker by deriving it from ClinVar.
    "pathogenic": V1Module(
        name="pathogenic", version="2.1.0", repo="just_pathogenic", data_path="",
        adapter="gene_panel", needs_ensembl=False,
    ),
}


def fetch_data_file(module: V1Module, cache_dir: Path) -> Path:
    """Download a module's curated data file into ``cache_dir`` (idempotent). Returns local path."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    local_path = cache_dir / f"{module.repo}__{Path(module.data_path).name}"
    if local_path.exists() and local_path.stat().st_size > 0:
        return local_path
    answer = requests.get(f"{_RAW}/{module.repo}/HEAD/{module.data_path}", timeout=60)
    answer.raise_for_status()
    local_path.write_bytes(answer.content)
    return local_path


# Logo filenames discovery/publish already understand (hf_modules scans these; HF/registry
# publish upload them). Gen-I repos ship a root-level logo image; carry it into the ported module.
LOGO_NAMES = ("logo.png", "logo.jpg", "logo.jpeg")

# Bundled fallback logos for modules whose Gen-I repo ships none (e.g. vo2max — an AI-generated
# lungs+DNA logo). Tracked in the package so the port stays reproducible.
_BUNDLED_LOGO_DIR = Path(__file__).parent / "data" / "logos"


def fetch_logo(repo: str, name: str, dest_dir: Path) -> Optional[Path]:
    """Place the Gen-I repo's logo (``logo.png``) into ``dest_dir``.

    Takes the repo and module name rather than a ``V1Module`` because not every ported module has
    one: pharmgkb is drafted from a ClinPGx snapshot and never goes through the adapter machinery,
    but it still carries ``dna-seq/just_drugs``'s logo.

    Prefers the source repo's root ``logo.{png,jpg,jpeg}``; falls back to a bundled
    ``data/logos/<name>.png`` for modules whose repo ships no logo. Returns the local path, or
    ``None`` if none exists. The logo is optional metadata, so failures never break a port.
    """
    try:
        for logo_name in LOGO_NAMES:
            answer = requests.get(f"{_RAW}/{repo}/HEAD/{logo_name}", timeout=60)
            if answer.status_code == 404:
                continue
            answer.raise_for_status()
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / logo_name
            dest.write_bytes(answer.content)
            return dest
    except requests.RequestException:
        pass  # network/repo issue — try the bundled fallback below

    bundled = _BUNDLED_LOGO_DIR / f"{name}.png"
    if bundled.exists():
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / "logo.png"
        shutil.copyfile(bundled, dest)
        return dest
    return None


def display_meta(name: str) -> dict[str, str]:
    """Canonical title/description/report_title/icon/color for a module (YAML override or default)."""
    meta = get_module_meta(name)
    return {
        "title": meta.title or name.replace("_", " ").title(),
        "description": meta.description or f"Annotation module: {name}",
        "report_title": meta.report_title or (meta.title or name),
        "icon": meta.icon,
        "color": meta.color,
    }
