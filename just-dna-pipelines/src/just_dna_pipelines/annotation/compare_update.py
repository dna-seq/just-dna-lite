"""Which samples of a comparison are annotated again first, so that everyone is on the modules installed now.

Two people annotated weeks apart carry different versions of a module, and a comparison of those results shows the
modules' differences as if they were the people's. The app holds the genomes and the modules, so it settles this
itself (Anton, 2026-12-25: "the system must be smart about it"): every sample that is not on the modules installed now
is annotated again with its own modules, and all of them are then on one version. Samples that agree with each other on
an older version are annotated again too: a comparison is drawn anew, and takes each result's text, studies and
descriptions from the module installed now, so old results stood beside new texts (Thrombophilia 3.0.13 and 3.0.14,
2026-12-28: a corrected spot read 0.96 in its study figure and 1.04 in its result).

A module annotated under a bare name, as the retired HuggingFace collection had it (``cancer``), is the installed
store module of that name (``just_dna_seq__cancer``).

A sample nothing was run on yet is annotated first, with the modules the others have (every installed module when nobody
has any), so a person added to a cohort is compared without being sent away to run something (Anton, 2026-12-26).

An annotation replaces the sample's previous one, so a sample is redone only when nothing of it would be lost: with a
module that is no longer installed, it keeps what it has, and the comparison says where versions differ.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.hf_modules import (
    AnnotationManifest,
    ModuleInfo,
    ModuleOutputMapping,
    read_module_provenance,
)


class SampleUpdate(BaseModel):
    """One sample's new annotation: the installed modules to run, and what changes, for the reader."""

    modules: list[str]
    changes: list[str]
    first: bool = Field(False, description="Nothing was run on this sample before")


class UpdatePlan(BaseModel):
    """By each sample's place in the comparison. With anyone ``blocked`` no existing result is updated: a comparison of
    new results with old ones is no better than the one there was. A ``first`` annotation is due either way."""

    updates: dict[int, SampleUpdate] = Field(default_factory=dict)
    blocked: dict[int, str] = Field(default_factory=dict)

    def __bool__(self) -> bool:
        """Whether there is anything to settle."""
        return bool(self.updates or self.blocked)


def installed_module(name: str, infos: Mapping[str, ModuleInfo]) -> Optional[str]:
    """The installed module *name* is, or became: itself, else the one store module of that bare name. None when
    there is none, or when several namespaces have one and nothing says which."""
    if name in infos:
        return name
    renamed = [key for key in infos if key.endswith(f"__{name}")]
    return renamed[0] if len(renamed) == 1 else None


def has_results(sample_dir: Path) -> bool:
    """Whether an annotation run of this sample ended with something to compare: it wrote its manifest."""
    return (sample_dir / "modules" / "manifest.json").is_file()


def _run_modules(sample_dir: Path) -> list[ModuleOutputMapping]:
    if not has_results(sample_dir):
        return []
    path = sample_dir / "modules" / "manifest.json"
    return AnnotationManifest.model_validate_json(path.read_text(encoding="utf-8")).modules


def plan_updates(sample_dirs: list[Path], infos: Mapping[str, ModuleInfo]) -> UpdatePlan:
    """Who has to be annotated, for the first time or again, before *sample_dirs* are compared; an empty plan when all are on the modules installed now."""
    runs = [_run_modules(d) for d in sample_dirs]
    plan = UpdatePlan()
    installed = [now for modules in runs for m in modules if (now := installed_module(m.module, infos)) is not None]
    wanted = list(dict.fromkeys(installed)) or list(infos)
    seen: dict[str, dict[int, set[tuple[Optional[str], Optional[str]]]]] = {}
    for i, modules in enumerate(runs):
        if wanted and not has_results(sample_dirs[i]):
            plan.updates[i] = SampleUpdate(modules=wanted, changes=[], first=True)
            for name in wanted:    # it will have what is installed now, and the others are held to that
                version, digest, _ = read_module_provenance(infos[name])
                seen.setdefault(name, {})[i] = {(version, digest)}
        for m in modules:
            seen.setdefault(installed_module(m.module, infos) or m.module, {}).setdefault(i, set()).add((m.version, m.digest))
    differing = {name for name, per in seen.items() if len(per) > 1 and len(set().union(*per.values())) > 1}
    for i, modules in enumerate(runs):
        targets: list[str] = []
        changes: list[str] = []
        gone: list[str] = []
        outdated = False
        for m in modules:
            now = installed_module(m.module, infos)
            if now is None:
                gone.append(m.module)
                outdated = outdated or m.module in differing
                continue
            if now not in targets:
                targets.append(now)
            version, digest, _ = read_module_provenance(infos[now])
            if (m.module, m.version, m.digest) != (now, version, digest):
                outdated = True
                if m.version != version:
                    changes.append(f"{m.module} {m.version or 'of no stated version'} → {version or 'no stated version'}")
        if not outdated:
            continue
        if gone:
            plan.blocked[i] = (f"{', '.join(gone)} {'is' if len(gone) == 1 else 'are'} no longer installed, and "
                               "annotating again would lose those results")
        else:
            plan.updates[i] = SampleUpdate(modules=targets, changes=changes)
    return plan
