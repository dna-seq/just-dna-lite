#!/usr/bin/env python3
"""
Pytest configuration and shared fixtures for just-dna-pipelines tests.
"""

import pytest
import tempfile
import shutil
import os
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
