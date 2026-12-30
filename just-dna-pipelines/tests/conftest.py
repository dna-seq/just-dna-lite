#!/usr/bin/env python3
"""
Pytest configuration and shared fixtures for just-dna-pipelines tests.
"""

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

import pytest
import tempfile
import shutil
import tarfile
from pathlib import Path
from pycomfort.logging import to_nice_stdout


def pytest_addoption(parser):
    """Add CLI flags."""
    parser.addoption(
        "--clean-cache",
        action="store_true",
        default=False,
        help="Clean the cache directory before running tests"
    )


@pytest.fixture(scope="session")
def test_data_dir():
    """Create a temporary directory for test data that persists across tests in a session."""
    temp_dir = tempfile.mkdtemp(prefix="just_dna_pipelines_test_data_")
    yield Path(temp_dir)
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def temp_dir():
    """Create a temporary directory for a single test."""
    temp_dir = tempfile.mkdtemp(prefix="just_dna_pipelines_test_")
    yield Path(temp_dir)
    # Cleanup after test
    shutil.rmtree(temp_dir, ignore_errors=True)


def pytest_configure(config):
    """Configure pytest with custom markers."""
    config.addinivalue_line(
        "markers", "integration: marks tests as integration tests (may be slow)"
    )
    config.addinivalue_line(
        "markers", "large_download: marks tests that download large files (multi-GB)"
    )
    config.addinivalue_line(
        "markers", "slow: marks tests that take a long time to run"
    )
    config.addinivalue_line(
        "markers", "download: marks tests that perform downloads"
    )


def pytest_collection_modifyitems(config, items):
    """Automatically mark tests based on their characteristics."""
    for item in items:
        # Mark tests with 'large' in name as potentially slow
        if 'large' in item.name.lower():
            item.add_marker(pytest.mark.slow)


@pytest.fixture(scope="session", autouse=True)
def enable_eliot_stdout(tmp_path_factory):
    """Ensure Eliot logs are pretty-printed to stdout during the test session.

    The JSON copy goes to pytest's own temp dir: pycomfort's default is a fixed
    `/tmp/just_semantic_search_logs`, which on a shared host may belong to another account, and
    then every test in this package errors at setup with `PermissionError`.
    """
    to_nice_stdout(output_file=tmp_path_factory.mktemp("eliot") / "log.json")
    yield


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


# Modules the legacy HuggingFace collection used to supply under bare names (RM21 retired it): installed for the
# session from the production module store, under the same bare names, and registered with discovery in place, so
# tests that imported DISCOVERED_MODULES / MODULE_INFOS see them. Skipped when the store cannot be reached, as the
# HuggingFace downloads these tests made before were.
STORE_TEST_MODULES = ("longevitymap", "lipidmetabolism", "vo2max", "superhuman", "coronary")


@pytest.fixture(scope="session")
def store_module_dirs(tmp_path_factory):
    """The test modules downloaded once per session from the production store, by bare name."""
    # Imported here, not at the top: importing them runs module discovery, which must not happen when pytest loads
    # this conftest (the session's environment fixtures run first).
    from just_dna_pipelines.module_config import default_registry_store
    from just_dna_pipelines import module_store

    root = tmp_path_factory.mktemp("store_modules")
    url = default_registry_store().url
    try:
        with module_store.RegistryClient(url) as client:
            versions = {n: client.get_module("just-dna-seq", n)["latest_version"] for n in STORE_TEST_MODULES}
        for name, version in versions.items():
            dest = root / name
            with tempfile.TemporaryDirectory() as td:
                tarball = Path(td) / f"{name}.tar.gz"
                with module_store.RegistryClient(url) as client:
                    client.get_tarball("just-dna-seq", name, version, tarball)
                dest.mkdir()
                with tarfile.open(tarball, "r:gz") as tf:
                    tf.extractall(dest, filter="data")
    except Exception as e:  # noqa: BLE001 — offline or the store refused: these tests cannot run here
        pytest.skip(f"the production module store is not reachable for test modules: {e}")
    return {n: root / n for n in STORE_TEST_MODULES}


@pytest.fixture
def store_modules(store_module_dirs):
    """The store's test modules registered with discovery for one test. Per test, because a test that refreshes
    discovery in place (an install, an uninstall) clears whatever was added before it."""
    from just_dna_pipelines.annotation import hf_modules
    from phenotype_fixtures import probe_local

    added: list[str] = []
    for name, path in store_module_dirs.items():
        if name not in hf_modules.MODULE_INFOS:
            hf_modules.MODULE_INFOS[name] = probe_local(path, name)
            added.append(name)
        if name not in hf_modules.DISCOVERED_MODULES:
            hf_modules.DISCOVERED_MODULES.append(name)
    yield store_module_dirs
    for name in added:
        hf_modules.MODULE_INFOS.pop(name, None)
        if name in hf_modules.DISCOVERED_MODULES:
            hf_modules.DISCOVERED_MODULES.remove(name)


@pytest.fixture(autouse=True)
def no_panel_rows_download(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scoring asks Hugging Face for just-prs's table of counted rows; a test never does."""
    scoring = sys.modules.get("just_dna_pipelines.annotation.module_prs")
    if scoring is not None:     # never imported from here: a test may need its own environment first
        monkeypatch.setattr(scoring, "ensure_panel_rows", lambda folder, build: None)
