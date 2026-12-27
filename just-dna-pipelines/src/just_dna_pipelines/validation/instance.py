"""A private instance for a validation run: its own input, output and Dagster folders under a work folder (RM17).

V8 and V9 annotate many files through the app's own path (`annotation_runner.run_annotation`) without touching
the samples, modules or run history of the checkout they run from. The folders a process reads are fixed when its
modules are imported (`module_registry.CUSTOM_MODULES_DIR`, discovery), so each run is a child process started with
the instance's environment, `python -m just_dna_pipelines.validation.instance_worker` (never a console-script wrapper,
never a fork), as the MCP server starts its annotation worker. One child per file also keeps one unreadable file
from ending the cohort.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel

WORKER_MODULE = "just_dna_pipelines.validation.instance_worker"
RUN_RECORDS_DIR = "runs"


class RunRecord(BaseModel):
    """What one file's run left behind, kept so a second invocation skips it."""

    sample: str
    user: str
    vcf: str
    success: bool
    sample_output_dir: str
    error: Optional[str] = None
    skipped_modules: dict[str, str] = {}
    failed_modules: dict[str, str] = {}
    report_path: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None


class Instance(BaseModel):
    """The folders of one private instance. `tag` separates the Dagster history of jobs running side by side."""

    work_dir: Path
    tag: str = "main"

    @property
    def root(self) -> Path:
        return self.work_dir / "instance"

    @property
    def output_dir(self) -> Path:
        return self.root / "output"

    @property
    def input_dir(self) -> Path:
        return self.root / "input"

    @property
    def modules_dir(self) -> Path:
        """Where the instance's modules are installed (`resources.get_registered_modules_dir` under this output)."""
        return self.output_dir / "registered_modules"

    @property
    def modules_yaml(self) -> Path:
        """The instance's own working copy of modules.yaml, so no install here is written into the checkout's."""
        return self.root / "modules.yaml"

    @property
    def dagster_home(self) -> Path:
        return self.root / "dagster" / self.tag

    def environment(self) -> dict[str, str]:
        env = dict(os.environ)
        env["JUST_DNA_PIPELINES_OUTPUT_DIR"] = str(self.output_dir)
        env["JUST_DNA_PIPELINES_INPUT_DIR"] = str(self.input_dir)
        env["DAGSTER_HOME"] = str(self.dagster_home)
        env["JUST_DNA_MODULES_YAML"] = str(self.modules_yaml)
        return env

    def sample_dir(self, user: str, sample: str) -> Path:
        return self.output_dir / user / sample

    def record_path(self, user: str, sample: str) -> Path:
        return self.work_dir / RUN_RECORDS_DIR / user / f"{sample}.json"

    def read_record(self, user: str, sample: str) -> Optional[RunRecord]:
        path = self.record_path(user, sample)
        return RunRecord.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else None

    def _worker(self, args: list[str], log_path: Path) -> int:
        for folder in (self.output_dir, self.input_dir, self.dagster_home, log_path.parent):
            folder.mkdir(parents=True, exist_ok=True)
        with log_path.open("ab") as log:
            return subprocess.run([sys.executable, "-m", WORKER_MODULE, *args], env=self.environment(),
                                  stdout=log, stderr=subprocess.STDOUT, check=False).returncode

    def install_modules(self, modules_from: Optional[Path] = None) -> list[str]:
        """Give the instance its modules and return their local names.

        With `modules_from` (a folder of installed modules, one subfolder each) they are copied; otherwise the
        default modules are installed from the module store, as a fresh checkout installs them. A module already
        in the instance is left as it is, so every file of a cohort is read with the same module versions.
        """
        self.modules_dir.mkdir(parents=True, exist_ok=True)
        if modules_from is not None:
            for source in sorted(p for p in modules_from.iterdir() if p.is_dir()):
                if not (self.modules_dir / source.name).exists():
                    shutil.copytree(source, self.modules_dir / source.name)
            if not self.modules_yaml.exists():
                # What registering a module writes: the instance's module folder as a source for discovery.
                self.modules_yaml.write_text(
                    yaml.safe_dump({"sources": [{"url": str(self.modules_dir), "kind": "collection"}]}), encoding="utf-8")
        else:
            code = self._worker(["install"], self.work_dir / "logs" / "install.log")
            if code != 0 and not any(self.modules_dir.iterdir()):
                raise RuntimeError(f"no module could be installed; see {self.work_dir / 'logs' / 'install.log'}")
        return sorted(p.name for p in self.modules_dir.iterdir() if p.is_dir())

    def annotate(self, vcf: Path, user: str, modules: Optional[list[str]] = None, pgs_ids: Optional[list[str]] = None,
                 rerun: bool = False) -> RunRecord:
        """Annotate one file in the instance, or return the record of the run already made.

        `modules` of None is every module the instance discovers. A failed run is recorded too (the file is then
        "not analysable" for a check); `rerun` runs it again.
        """
        sample = vcf.name.removesuffix(".gz").removesuffix(".vcf")
        existing = None if rerun else self.read_record(user, sample)
        if existing is not None:
            return existing
        record_path = self.record_path(user, sample)
        record_path.parent.mkdir(parents=True, exist_ok=True)
        args = ["annotate", str(vcf), "--user", user, "--record", str(record_path)]
        for name in modules or []:
            args += ["--module", name]
        for pgs_id in pgs_ids or []:
            args += ["--pgs", pgs_id]
        code = self._worker(args, self.work_dir / "logs" / user / f"{sample}.log")
        if not record_path.exists():
            # The child died before writing (out of memory, a native crash): that is this file's result.
            record = RunRecord(sample=sample, user=user, vcf=str(vcf), success=False,
                               sample_output_dir=str(self.sample_dir(user, sample)),
                               error=f"the annotation process ended with code {code} before reporting")
            record_path.write_text(record.model_dump_json(indent=1), encoding="utf-8")
        return RunRecord.model_validate_json(record_path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
