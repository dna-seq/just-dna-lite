"""Shared fixtures for the workspace-level tests."""
import os
import sys

# Thread pools share the physical cores with every other test run on the machine (winternewt, 2026-12-25: "48
# threads is not speedup, it is slowdown"; then, with many agents' runs stacked, "add yet another 1/2 multiplier").
# Each pytest process, an xdist worker included, gets physical cores / workers / 2, at least 1. Set before anything
# imports polars, rayon or a BLAS, which read these once; a value already in the environment is kept.
import psutil

_TEST_WORKERS = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "1"))
_TEST_THREADS = str(max(1, (psutil.cpu_count(logical=False) or 1) // _TEST_WORKERS // 2))
for _name in ("POLARS_MAX_THREADS", "RAYON_NUM_THREADS", "TOKIO_WORKER_THREADS", "OMP_NUM_THREADS",
              "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, _TEST_THREADS)

# A developer's own local model must not reach the tests: with one in `.env`, served reports gain its button and differ
# from the file on disk. Empty, not removed: `load_env` fills a missing name from `.env` and leaves an empty one alone.
for _name in ("LOCAL_LLM_BASE_URL", "LOCAL_LLM_MODEL", "LOCAL_LLM_API_KEY"):
    os.environ[_name] = ""

import pytest


@pytest.fixture(scope="session", autouse=True)
def just_vcf_cache_in_temp(tmp_path_factory):
    """just-vcf spills every VCF normalization reads (`JUST_VCF_CACHE_DIR`); a test run's spill goes to
    pytest's temp dir, never the user cache or the machine's data cache."""
    before = os.environ.get("JUST_VCF_CACHE_DIR")
    os.environ["JUST_VCF_CACHE_DIR"] = str(tmp_path_factory.mktemp("just-vcf-cache"))
    yield
    if before is None:
        os.environ.pop("JUST_VCF_CACHE_DIR", None)
    else:
        os.environ["JUST_VCF_CACHE_DIR"] = before


@pytest.fixture(autouse=True)
def no_panel_rows_download(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scoring asks Hugging Face for just-prs's table of counted rows; a test never does."""
    scoring = sys.modules.get("just_dna_pipelines.annotation.module_prs")
    if scoring is not None:     # never imported from here: a test may need its own environment first
        monkeypatch.setattr(scoring, "ensure_panel_rows", lambda folder, build: None)
