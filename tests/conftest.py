"""Shared fixtures for the workspace-level tests."""
import os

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
