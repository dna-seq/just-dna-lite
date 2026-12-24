"""The analysis picker's source tag: HF, Catalog or Local.

Two copies of one module (a local build beside its Catalog install, or an HF module beside the same
module installed from the Catalog) rendered as identical cards, because the card showed only a title
and a repo badge that was a folder path for anything on this machine. `module_source` tells them
apart. A Catalog install and a local compile are both directories here; what separates them is the
`published_at` the registry stamps on the manifest it serves. The install key `{namespace}__{name}`
cannot, because `__` is legal inside a module name.
"""

import json
import shutil
from pathlib import Path

import polars as pl
import pytest
from fsspec.implementations.local import LocalFileSystem

from just_dna_pipelines.annotation.hf_modules import (
    ModuleInfo,
    _probe_module_at_path,
    module_source,
)

PHARMGKB = Path("data/interim/v1_port/pharmgkb")


def _probe(path: Path) -> ModuleInfo | None:
    return _probe_module_at_path(LocalFileSystem(), str(path), "file", path.name, str(path), str(path))


@pytest.fixture
def local_build(tmp_path: Path) -> Path:
    """A real local compile, copied so the test can stamp its manifest."""
    if not (PHARMGKB / "manifest.json").is_file():
        pytest.skip("v1_port pharmgkb artifact not built in this checkout")
    dest = tmp_path / "pharmgkb"
    shutil.copytree(PHARMGKB, dest)
    manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("published_at"):
        pytest.skip("this pharmgkb build carries a published_at, so it is not a local compile")
    return dest


def _stamp_as_served(module_dir: Path, namespace: str) -> None:
    """Add what the registry adds to a manifest it serves, and nothing else."""
    path = module_dir / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["published_at"] = "2026-09-27T05:00:00Z"
    manifest["identity"]["namespace"] = namespace
    path.write_text(json.dumps(manifest), encoding="utf-8")


class TestLocalDirectoriesAreToldApartByTheManifest:
    def test_a_local_compile_is_local(self, local_build: Path) -> None:
        info = _probe(local_build)
        assert info is not None
        assert info.manifest_published_at is None
        assert module_source(info) == "local"

    def test_the_same_bytes_as_served_by_the_registry_are_catalog(self, local_build: Path) -> None:
        _stamp_as_served(local_build, "just-dna-seq")
        info = _probe(local_build)
        assert info is not None
        assert module_source(info) == "catalog"
        # The namespace the tag shows is the manifest's own spelling, not the sanitized install key.
        assert info.manifest_namespace == "just-dna-seq"

    def test_a_namespace_alone_does_not_make_a_catalog_install(self, local_build: Path) -> None:
        """A local build may state its namespace before it is ever published."""
        path = local_build / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["identity"]["namespace"] = "just-dna-seq"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        assert module_source(_probe(local_build)) == "local"


class TestRemoteSources:
    def _remote(self, lead_url: str, **kw: object) -> ModuleInfo:
        return ModuleInfo(name="m", repo_id="org/repo", path="data/m", lead_url=lead_url, **kw)  # type: ignore[arg-type]

    def test_huggingface_is_hf_even_when_its_manifest_was_published(self) -> None:
        """HF copies of registry modules carry `published_at` too; being remote decides first."""
        info = self._remote(
            "hf://datasets/org/repo/data/m/weights.parquet",
            manifest_published_at="2026-09-26T23:45:05Z",
            manifest_namespace="just-dna-seq",
        )
        assert module_source(info) == "hf"

    @pytest.mark.parametrize(
        "lead_url",
        ["https://example.org/m/weights.parquet", "s3://bucket/m/weights.parquet"],
    )
    def test_other_remote_schemes_are_not_labelled_hf(self, lead_url: str) -> None:
        assert module_source(self._remote(lead_url)) == "remote"

    def test_an_unknown_module_has_no_source(self) -> None:
        assert module_source(None) is None


@pytest.mark.parametrize(("stated", "expected"), [
    ({"species": 9615, "genome_build": "CanFam3.1"}, ("canis_lupus_familiaris", "CanFam3.1", "manifest")),
    ({"identity": {"species": "Felis catus"}, "genome_build": "Felis_catus_9.0"}, ("felis_catus", "Felis_catus_9.0", "manifest")),
    ({"genome_build": "GRCh38"}, ("homo_sapiens", "GRCh38", "manifest")),
], ids=["dog-number", "cat-under-identity", "human-build-only"])
def test_a_manifest_this_app_cannot_validate_still_says_whom_the_module_is_for(tmp_path, stated, expected) -> None:
    """A dog module's manifest carrying one code a 0.13 reader refuses was discovered as human on GRCh38 and
    offered to a person (2026-12-24). Species and build are read from the file as written."""
    from just_dna_pipelines.annotation.hf_modules import _probe_module_at_path, _remote_manifest

    module = tmp_path / "m"
    module.mkdir()
    pl.DataFrame({"rsid": ["rs1"], "chrom": ["1"], "start": [100], "ref": ["A"], "genotype": [["A", "G"]],
                  "module": ["m"]}).write_parquet(module / "weights.parquet")
    # Valid JSON that is no valid manifest for this reader: fields it requires are missing or of another shape.
    (module / "manifest.json").write_text(json.dumps({**stated, "manifest_version": "9.9", "warnings_from_the_future": ["x"]}))
    fs = LocalFileSystem()
    assert _remote_manifest(fs, str(module)) is None                       # it cannot be validated here
    info = _probe_module_at_path(fs, str(module), "file", "m", str(module), str(module))
    assert info is not None                                                # and the module is still discovered
    assert (info.species, info.assembly, info.species_source) == expected


def test_a_manifest_that_is_not_json_states_nothing(tmp_path) -> None:
    from just_dna_pipelines.annotation.hf_modules import _manifest_as_written

    module = tmp_path / "m"
    module.mkdir()
    assert _manifest_as_written(LocalFileSystem(), str(module)) is None    # none published
    (module / "manifest.json").write_text("{ not json")
    assert _manifest_as_written(LocalFileSystem(), str(module)) is None
    (module / "manifest.json").write_text("[1, 2]")
    assert _manifest_as_written(LocalFileSystem(), str(module)) is None
