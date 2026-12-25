"""An Intel Mac installs the app without ONNX Runtime, and a prediction there is refused in words.

ONNX Runtime publishes no build for macOS on x86_64 since 1.24, so with it required the Intel Mac app could not
install at all: `uv sync` stopped at "onnxruntime==1.32.0 ... doesn't have a source distribution or wheel for the
current platform" (the installer trial on GitHub's macos-26-intel runner, 2026-12-25). The dependency now carries a
marker that leaves it out there, scoring imports without it, and `builds.prediction_refusal` says why.
"""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from just_dna_pipelines.predictions.runtime import runtime_refusal
from packaging.requirements import Requirement

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"

PLATFORMS = {
    "intel mac": ({"sys_platform": "darwin", "platform_machine": "x86_64"}, False),
    "apple silicon mac": ({"sys_platform": "darwin", "platform_machine": "arm64"}, True),
    "linux x86_64": ({"sys_platform": "linux", "platform_machine": "x86_64"}, True),
    "linux aarch64": ({"sys_platform": "linux", "platform_machine": "aarch64"}, True),
    "windows": ({"sys_platform": "win32", "platform_machine": "AMD64"}, True),
}


def _onnxruntime_requirement() -> Requirement:
    dependencies = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["dependencies"]
    found = [Requirement(d) for d in dependencies if Requirement(d).name == "onnxruntime"]
    assert len(found) == 1, found
    return found[0]


@pytest.mark.parametrize("platform", sorted(PLATFORMS))
def test_onnxruntime_is_required_everywhere_but_an_intel_mac(platform: str) -> None:
    environment, required = PLATFORMS[platform]
    requirement = _onnxruntime_requirement()
    assert requirement.marker is not None
    assert requirement.marker.evaluate(environment) is required


def test_without_onnxruntime_scoring_imports_and_a_prediction_is_refused_in_words() -> None:
    """Run in a fresh interpreter where `import onnxruntime` fails, as on an Intel Mac."""
    script = """
import sys
sys.modules["onnxruntime"] = None
from pathlib import Path
from just_dna_pipelines.annotation.builds import ParquetBuild, build_refusal, prediction_refusal
from just_dna_pipelines.predictions import scoring
from just_dna_pipelines.predictions.runtime import NO_RUNTIME, runtime_refusal

assert scoring.ort is None
assert runtime_refusal() == NO_RUNTIME
parquet = ParquetBuild(assembly_label="GRCh38")
assert build_refusal("Homo sapiens", "GRCh38", parquet) == ""
assert prediction_refusal("Homo sapiens", "GRCh38", parquet) == NO_RUNTIME
assert prediction_refusal("dog", "GRCh38", parquet) not in ("", NO_RUNTIME)
try:
    scoring.ModelSession(Path("model.onnx")).run(None)
except RuntimeError as error:
    assert str(error) == NO_RUNTIME, error
else:
    raise AssertionError("a session ran without ONNX Runtime")
print("ok")
"""
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=300, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip().endswith("ok")


def test_with_onnxruntime_installed_nothing_is_refused_for_want_of_it() -> None:
    pytest.importorskip("onnxruntime")
    assert runtime_refusal() == ""
