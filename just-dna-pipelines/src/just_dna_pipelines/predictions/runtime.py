"""Whether this machine has ONNX Runtime, which every prediction model runs on.

ONNX Runtime publishes no build for Intel Macs since 1.24, so the dependency is left out there (its marker in
`just-dna-pipelines/pyproject.toml`) and the rest of the app installs; a prediction is refused in words instead.
Asked without importing it, so the web UI and its workers stay cheap to load.
"""

from __future__ import annotations

from importlib.util import find_spec

NO_RUNTIME = (
    "Prediction models need ONNX Runtime, which publishes no build for this computer "
    "(Intel Macs have none since version 1.24). Every other analysis works here."
)


def runtime_refusal() -> str:
    """Why no prediction model can run on this machine, or `""` when ONNX Runtime is installed."""
    return "" if find_spec("onnxruntime") is not None else NO_RUNTIME
