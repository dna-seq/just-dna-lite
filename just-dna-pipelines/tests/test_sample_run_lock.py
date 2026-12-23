"""Two runs of one sample never overlap; runs of different samples do not wait for each other.

2026-12-23: two `annotate` runs of one sample started together (two modules for a curation review) wrote one
`modules/` folder, and a report showed the other run's module: 9 rows where 746 were due.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from just_dna_pipelines.annotation import annotation_runner
from just_dna_pipelines.annotation.annotation_runner import AnnotationRequest, run_annotation

HOLD_S = 0.4


class _Instance:
    def get_dynamic_partitions(self, _name: str) -> list[str]:
        return []

    def add_dynamic_partitions(self, _name: str, _keys: list[str]) -> None:
        return None


class _Job:
    def __init__(self, spans: list[tuple[str, float, float]], key: str) -> None:
        self.spans, self.key = spans, key

    def execute_in_process(self, **_kwargs: object) -> None:
        start = time.monotonic()
        time.sleep(HOLD_S)
        self.spans.append((self.key, start, time.monotonic()))
        raise RuntimeError("stub job: nothing to execute")


class _Defs:
    def __init__(self, spans: list[tuple[str, float, float]], key: str) -> None:
        self.spans, self.key = spans, key

    def resolve_job_def(self, _name: str) -> _Job:
        return _Job(self.spans, self.key)


def _run_two(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, samples: tuple[str, str]) -> list[tuple[str, float, float]]:
    monkeypatch.setattr(annotation_runner, "get_user_output_dir", lambda: tmp_path / "out")
    monkeypatch.setattr(annotation_runner, "species_refusal", lambda _species, _modules: "")
    monkeypatch.setattr(annotation_runner, "select_job", lambda _request, _instance: (annotation_runner.FULL_JOB, False))
    monkeypatch.setattr(annotation_runner, "build_run_config", lambda _request, _job: {})
    spans: list[tuple[str, float, float]] = []
    outcomes = []

    def one(sample: str) -> None:
        request = AnnotationRequest(vcf_path=tmp_path / f"{sample}.vcf", user_name="test", modules=["m"])
        outcomes.append(run_annotation(request, _Instance(), _Defs(spans, sample)))

    threads = [threading.Thread(target=one, args=(sample,)) for sample in samples]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert len(spans) == 2, "both runs must have reached their job"
    assert all(outcome.success is False and "stub job" in (outcome.error or "") for outcome in outcomes)
    return sorted(spans, key=lambda span: span[1])


def test_two_runs_of_one_sample_take_turns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = _run_two(tmp_path, monkeypatch, ("same", "same"))
    assert second[1] >= first[2], f"the second run started {first[2] - second[1]:.2f} s before the first ended"


def test_runs_of_different_samples_do_not_wait(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = _run_two(tmp_path, monkeypatch, ("one", "other"))
    assert second[1] < first[2], "runs of two samples ran one after the other: the lock is not per sample"
