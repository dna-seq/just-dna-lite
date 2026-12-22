"""S4's curator type from a manifest's method and authorship, on synthetic manifests (no module builds needed).

The cases are the registry's shapes of 2026-12-22 that the writer found misread: an expert selection an AI
agent rebuilt, authorship kinds `ai` and `agent` together, a literature module naming the GWAS Catalog or CPIC on
its annotation layer, and a manifest naming no author.
"""

from __future__ import annotations

import pytest

from just_dna_format.manifest import Contribution, ModuleManifest
from just_dna_lite.manuscript.s4 import SourceRow, classify_curator, declared_authorship, drafted_from_database

EXPERT = Contribution(who="An Expert", role="created", kind=["human_expert"])
AGENT = Contribution(who="claude-opus-5-5", role="edited", kind=["ai", "agent"])
AGENT_CREATOR = Contribution(who="claude-opus-5-5", role="created", kind=["ai", "agent"])


def annotation(source: str, name: str) -> SourceRow:
    return SourceRow(source=source, name=name, layer="annotation", license=None, dataset=None)


RESOLUTION = SourceRow(source="clinvar", name="ClinVar", layer="resolution", license=None, dataset="clinvar_2026-12-08")


def manifest_with(method: str, authorship: list[Contribution]) -> ModuleManifest:
    base = ModuleManifest.model_construct(curator="someone", method=method, authorship=authorship)
    return base


@pytest.mark.parametrize(
    ("method", "authorship", "sources", "expected"),
    [
        ("expert-curated", [EXPERT], [RESOLUTION], "Expert"),
        ("expert-curated", [], [RESOLUTION], "Expert"),
        ("expert-curated", [EXPERT, AGENT], [RESOLUTION], "Expert selection, rebuilt by an AI agent"),
        ("gwas-lead", [AGENT_CREATOR], [RESOLUTION], "AI-generated"),
        ("literature-review", [AGENT_CREATOR, AGENT], [annotation("gwas_catalog", "GWAS Catalog")], "AI-generated"),
        ("literature-review", [AGENT_CREATOR], [annotation("cpic", "CPIC")], "AI-generated"),
        ("lead variants of the source GWAS", [], [RESOLUTION], "Authorship not stated"),
        ("clinvar-aggregate", [EXPERT], [annotation("clinvar", "ClinVar"), RESOLUTION], "Database-derived (ClinVar)"),
        ("literature-review", [AGENT_CREATOR], [annotation("clinpgx", "ClinPGx")], "Database-derived (ClinPGx)"),
        ("literature-review", [EXPERT, AGENT_CREATOR], [RESOLUTION], "Undetermined"),
    ],
)
def test_curator_type_reads_method_and_authorship(
        method: str, authorship: list[Contribution], sources: list[SourceRow], expected: str) -> None:
    manifest = manifest_with(method, authorship)
    assert classify_curator(manifest, sources)[0] == expected
    assert bool(drafted_from_database(manifest, sources)) == expected.startswith("Database-derived")


def test_a_resolution_layer_database_never_makes_a_module_database_derived() -> None:
    assert drafted_from_database(manifest_with("literature-review", [AGENT_CREATOR]), [RESOLUTION]) == []


def test_declared_authorship_keeps_every_entry_as_written() -> None:
    assert declared_authorship(manifest_with("x", [EXPERT, AGENT])) == [
        "An Expert (created; human_expert)", "claude-opus-5-5 (edited; ai, agent)"]
    assert declared_authorship(manifest_with("x", [])) == []
