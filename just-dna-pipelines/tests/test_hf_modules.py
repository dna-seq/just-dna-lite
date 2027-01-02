"""
Integration tests for module discovery and annotation on real modules and a real VCF from Zenodo.

The modules came from the just-dna-seq/annotators HuggingFace collection until RM21 retired it (2026-12-20); they
now come from the production module store, installed under the same names for the session (`store_modules`).
"""

import functools
import tempfile
from pathlib import Path

import polars as pl
import pytest
import requests
from huggingface_hub import hf_hub_download

from just_dna_format.integrity import build_artifact
from just_dna_format.manifest import Display, Identity, ModuleManifest, Weighting, write_manifest

from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.annotation.run_progress import listen_to_progress
from just_dna_pipelines.module_config import QualityFilters, find_lead_table, has_lead_table
from just_dna_pipelines.annotation.hf_modules import (
    _attested_files,
    _find_lead_table,
    ModuleInfo,
    ModuleTable,
    ModuleOutputMapping,
    AnnotationManifest,
    local_module_dir,
    read_module_provenance,
    get_module_table_url,
    scan_module_table,
    scan_module_weights,
    HF_REPO_ID,
    DISCOVERED_MODULES,
    MODULE_INFOS,
    module_kind,
    get_all_modules,
    validate_module,
    validate_modules,
)
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.resources import download_vcf_from_zenodo
pytestmark = pytest.mark.usefixtures("store_modules")

from just_dna_pipelines.annotation.hf_logic import (
    UnsupportedLeadTable,
    annotate_vcf_with_module_weights,
)


# ============================================================================
# TEST VCF FROM ZENODO
# ============================================================================

ZENODO_RECORD_URL = "https://zenodo.org/records/18370498"
ZENODO_RECORD_API = "https://zenodo.org/api/records/18370498"
ZENODO_VCF_NAME = "antonkulaga.vcf"


@functools.cache
def _normalized_scan(vcf_path: Path) -> pl.LazyFrame:
    """The VCF as annotation reads it, normalized once per session and unfiltered."""
    out = Path(tempfile.mkdtemp(prefix="hf_modules_normalized_"))
    return pl.scan_parquet(normalize_vcf(vcf_path, QualityFilters(), out, run_tag="test").output_path)


@pytest.fixture(scope="session")
def real_vcf_path(tmp_path_factory) -> Path:
    """
    Download the real VCF from Zenodo for testing.

    This VCF is from Zenodo (https://zenodo.org/records/18370498) and contains
    real genomic data with proper FORMAT fields (GT, GQ, DP, AD, VAF, PL).

    Fetched through the app's own `download_vcf_from_zenodo` (written beside its name, renamed when complete) and
    held to the size the record states: this fixture once streamed straight to its final name and reused any file
    there, so a download cut short at 7.2 MB of 483 MB was read as the whole genome by every later run (relayed from
    just-vcf's data check, 2026-12-25). A cached file of another size is fetched again, once.
    """
    stated = next(f["size"] for f in requests.get(ZENODO_RECORD_API, timeout=30).json()["files"]
                  if f["key"] == ZENODO_VCF_NAME)
    vcf_path = download_vcf_from_zenodo(ZENODO_RECORD_URL, filename=ZENODO_VCF_NAME)
    if vcf_path.stat().st_size != stated:
        vcf_path.unlink()
        vcf_path = download_vcf_from_zenodo(ZENODO_RECORD_URL, filename=ZENODO_VCF_NAME)
    assert vcf_path.stat().st_size == stated, (
        f"{vcf_path} is {vcf_path.stat().st_size} bytes; Zenodo states {stated}: the download was cut short")
    return vcf_path


# ============================================================================
# UNIT TESTS - Dynamic module discovery
# ============================================================================

@pytest.mark.integration
class TestDynamicModuleDiscovery:
    """Test the dynamic module discovery system."""
    
    def test_discovered_modules_not_empty(self):
        """Discovered modules list should not be empty."""
        assert len(DISCOVERED_MODULES) > 0
    
    def test_discovered_modules_contains_known_modules(self):
        """Discovered modules should contain known modules."""
        # These are the expected modules based on static fallback
        expected = {"longevitymap", "lipidmetabolism", "vo2max", "superhuman", "coronary"}
        discovered_set = set(DISCOVERED_MODULES)
        assert expected.issubset(discovered_set), f"Missing modules: {expected - discovered_set}"
    
    def test_get_all_modules_returns_copy(self):
        """get_all_modules should return a copy to prevent mutation."""
        modules = get_all_modules()
        modules.append("fake_module")
        assert "fake_module" not in DISCOVERED_MODULES
    
    def test_validate_module_valid(self):
        """validate_module should return True for valid modules."""
        assert validate_module("longevitymap")
        assert validate_module("LONGEVITYMAP")  # Case-insensitive
        assert validate_module("LongevityMap")
    
    def test_validate_module_invalid(self):
        """validate_module should return False for invalid modules."""
        assert not validate_module("invalid_module")
        assert not validate_module("")
    
    def test_validate_modules_filters_invalid(self):
        """validate_modules should filter out invalid modules."""
        result = validate_modules(["longevitymap", "invalid", "coronary", "fake"])
        assert len(result) == 2
        assert "longevitymap" in result
        assert "coronary" in result
    
    def test_module_names_are_lowercase(self):
        """Module names should be lowercase for HF path compatibility."""
        for module_name in DISCOVERED_MODULES:
            assert module_name == module_name.lower()


class TestModuleTableUrl:
    """Test URL generation for HF modules (offline — uses synthetic ModuleInfo)."""

    @pytest.fixture()
    def sample_module_info(self) -> ModuleInfo:
        base = f"datasets/{HF_REPO_ID}/data/longevitymap"
        return ModuleInfo(
            name="longevitymap",
            repo_id=HF_REPO_ID,
            path=base,
            weights_url=f"hf://{base}/weights.parquet",
            annotations_url=f"hf://{base}/annotations.parquet",
            studies_url=f"hf://{base}/studies.parquet",
        )

    def test_url_format(self, sample_module_info):
        """URLs should follow HF datasets format."""
        url = get_module_table_url("longevitymap", ModuleTable.WEIGHTS, module_info=sample_module_info)
        assert url == f"hf://datasets/{HF_REPO_ID}/data/longevitymap/weights.parquet"

    def test_url_format_with_string_table(self, sample_module_info):
        """URLs should work with string table names too."""
        url = get_module_table_url("longevitymap", "weights", module_info=sample_module_info)
        assert url == f"hf://datasets/{HF_REPO_ID}/data/longevitymap/weights.parquet"

    def test_all_table_types(self):
        """All table types should generate valid URLs for a synthetic module."""
        module_name = "coronary"
        base = f"datasets/{HF_REPO_ID}/data/{module_name}"
        info = ModuleInfo(
            name=module_name,
            repo_id=HF_REPO_ID,
            path=base,
            weights_url=f"hf://{base}/weights.parquet",
            annotations_url=f"hf://{base}/annotations.parquet",
            studies_url=f"hf://{base}/studies.parquet",
            sources_url=f"hf://{base}/sources.parquet",
            concordance_url=f"hf://{base}/clin_sig_concordance.parquet",
            haplotypes_url=f"hf://{base}/haplotypes.parquet",
            diplotypes_url=f"hf://{base}/diplotypes.parquet",
            allele_function_url=f"hf://{base}/allele_function.parquet",
            activity_phenotype_url=f"hf://{base}/activity_phenotype.parquet",
            meta_url=f"hf://{base}/meta.parquet",
            meta_resolved_url=f"hf://{base}/meta_resolved.parquet",
            clinical_assertions_url=f"hf://{base}/clinical_assertions.parquet",
            pgs_url=f"hf://{base}/pgs.parquet",
            model_terms_url=f"hf://{base}/model_terms.parquet",
            score_references_url=f"hf://{base}/score_references.parquet",
            haplotype_open_positions_url=f"hf://{base}/haplotype_open_positions.parquet",
        )
        for table in ModuleTable:
            url = get_module_table_url(module_name, table, module_info=info)
            assert f"/{module_name}/" in url
            # LEAD is an alias for whichever family carries the module's rows, not a file name of
            # its own — for this weights-led module it resolves to weights.parquet.
            expected = "weights" if table is ModuleTable.LEAD else table.value
            assert f"/{expected}.parquet" in url


@pytest.mark.integration
class TestHfModuleAnnotationConfig:
    """Test the HfModuleAnnotationConfig."""
    
    def test_default_modules_is_all(self):
        """Default should include all discovered modules."""
        config = HfModuleAnnotationConfig(vcf_path="/tmp/test.vcf")
        modules = config.get_modules()
        
        assert len(modules) == len(DISCOVERED_MODULES)
        assert set(modules) == set(DISCOVERED_MODULES)
    
    def test_specific_modules_selection(self):
        """Can select specific modules."""
        config = HfModuleAnnotationConfig(
            vcf_path="/tmp/test.vcf",
            modules=["longevitymap", "coronary"]
        )
        modules = config.get_modules()
        
        assert len(modules) == 2
        assert "longevitymap" in modules
        assert "coronary" in modules
    
    def test_invalid_modules_filtered(self):
        """Invalid module names should be filtered out."""
        config = HfModuleAnnotationConfig(
            vcf_path="/tmp/test.vcf",
            modules=["longevitymap", "invalid_module", "coronary"]
        )
        modules = config.get_modules()
        
        assert len(modules) == 2
        assert "invalid_module" not in modules


class TestAnnotationManifest:
    """Test the AnnotationManifest model."""
    
    def test_manifest_serialization(self):
        """Manifest should serialize to JSON correctly."""
        manifest = AnnotationManifest(
            user_name="test_user",
            sample_name="sample1",
            source_vcf="/path/to/sample.vcf",
            modules=[
                ModuleOutputMapping(
                    module="longevitymap",
                    weights_path="/output/longevitymap_weights.parquet",
                ),
                ModuleOutputMapping(
                    module="coronary",
                    weights_path="/output/coronary_weights.parquet",
                ),
            ],
            total_variants_annotated=150,
        )
        
        json_str = manifest.model_dump_json()
        assert "test_user" in json_str
        assert "longevitymap" in json_str
        assert "coronary" in json_str
        
        # Round-trip
        parsed = AnnotationManifest.model_validate_json(json_str)
        assert parsed.user_name == manifest.user_name
        assert len(parsed.modules) == 2

    def test_provenance_absent_from_an_older_manifest_reads_as_not_established(self):
        """A manifest written before provenance existed must parse, with `None` in those fields.

        `None` is the "not established" value the report renders as *Not stated*; a manifest that
        failed to parse would take the whole report's lead-table routing down with it.
        """
        legacy = (
            '{"user_name": "u", "sample_name": "s", "source_vcf": "/x.vcf", '
            '"modules": [{"module": "longevitymap", '
            '"weights_path": "/out/longevitymap_weights.parquet"}]}'
        )
        parsed = AnnotationManifest.model_validate_json(legacy)
        entry = parsed.modules[0]
        assert entry.lead_table == "weights"
        assert (entry.version, entry.digest, entry.source_url) == (None, None, None)


class TestDiscoveryReadsTheAttestedFileList:
    """A module's shape comes from `manifest.artifact.files`, not from what is in the directory.

    just-dna-format INTEGRATION_0_6 § 2.8 — the one change that document asks a consumer to make
    rather than making upstream, because no publisher-side fix can reach modules already published.
    """

    @staticmethod
    def _module(root: Path, name: str, on_disk: list[str], attested: list[str]) -> Path:
        """A published module directory: `on_disk` parquets, of which `attested` are in the manifest.

        `on_disk != attested` is the shape `upload_folder` leaves behind, since it adds and replaces
        but never removes.
        """
        module_dir = root / name
        module_dir.mkdir(parents=True)
        for table in on_disk:
            pl.DataFrame({"rsid": ["rs1"]}).write_parquet(module_dir / table)
        artifact = build_artifact(module_dir, attested)
        write_manifest(
            ModuleManifest(
                identity=Identity(name=name, version="2.0.0"),
                display=Display(title=name, description=f"{name} test", report_title=name),
                artifact=artifact,
            ),
            module_dir / "manifest.json",
        )
        return module_dir

    def test_a_fossil_lead_table_does_not_decide_the_module_kind(self):
        """The concrete failure: a SNP-core module re-authored as a table-only PGx module.

        `weights.parquet` from the previous release is still at the path, and the manifest does not
        attest it. A probe for named files finds a SNP core — the old release's — so the module is
        mis-*typed*. Nothing is mis-hashed and verification passes, which is why probing looks fine.

        `LEAD_TABLES` puts `weights` first, so the probe would answer `weights` here; the attested
        list answers `pharm_variants`, which is what the module now is.
        """
        import fsspec

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module_dir = self._module(
                root,
                "pgx",
                on_disk=["weights.parquet", "pharm_variants.parquet"],
                attested=["pharm_variants.parquet"],
            )
            fs = fsspec.filesystem("file")
            base = str(module_dir)

            attested = _attested_files(fs, base)
            assert attested == frozenset({"pharm_variants.parquet"})
            assert _find_lead_table(fs, base, attested) == "pharm_variants"
            # The demonstration that this is a real difference and not a restatement: the same
            # directory, probed, gives the wrong kind.
            assert _find_lead_table(fs, base, None) == "weights"

    def test_a_module_with_no_manifest_falls_back_to_probing(self):
        """Every module on HuggingFace today predates the manifest, so this is the common path.

        `None` rather than an empty set is what makes that safe: an empty set would read as "this
        module contains nothing" and make all of them undiscoverable.
        """
        import fsspec

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module_dir = root / "coronary"
            module_dir.mkdir()
            pl.DataFrame({"rsid": ["rs1"]}).write_parquet(module_dir / "weights.parquet")
            fs = fsspec.filesystem("file")

            assert _attested_files(fs, str(module_dir)) is None
            assert _find_lead_table(fs, str(module_dir), None) == "weights"

    def test_an_unreadable_manifest_falls_back_instead_of_hiding_the_module(self):
        """A corrupt manifest must not make a real module undiscoverable."""
        import fsspec

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module_dir = root / "coronary"
            module_dir.mkdir()
            pl.DataFrame({"rsid": ["rs1"]}).write_parquet(module_dir / "weights.parquet")
            (module_dir / "manifest.json").write_text("{not json", encoding="utf-8")
            fs = fsspec.filesystem("file")

            assert _attested_files(fs, str(module_dir)) is None
            assert _find_lead_table(fs, str(module_dir), None) == "weights"


class TestModuleProvenance:
    """Which module bytes produced a run — `read_module_provenance` and its lead-table predicate."""

    def _write_manifest(
        self,
        module_dir: Path,
        lead: str,
        identity_version: str | None,
        weighting: "Weighting | None" = None,
    ) -> str:
        """Write a real `manifest.json` for the module dir; return its artifact digest."""
        artifact = build_artifact(module_dir, [f"{lead}.parquet"])
        manifest = ModuleManifest(
            identity=Identity(name=module_dir.name, version=identity_version),
            display=Display(
                title=module_dir.name,
                description=f"{module_dir.name} test module",
                report_title=module_dir.name,
            ),
            artifact=artifact,
            weighting=weighting,
        )
        write_manifest(manifest, module_dir / "manifest.json")
        return artifact.digest

    def _write_module(
        self, root: Path, name: str, lead: str, version: str | None
    ) -> Path:
        module_dir = root / name
        module_dir.mkdir(parents=True)
        pl.DataFrame({"rsid": ["rs1"]}).write_parquet(module_dir / f"{lead}.parquet")
        module_dir.joinpath("module_spec.yaml").write_text(
            "module:\n  name: %s\n  version: %s\n"
            % (name, "null" if version is None else f'"{version}"'),
            encoding="utf-8",
        )
        return module_dir

    def test_a_pharm_variants_module_is_a_module(self):
        """`weights.parquet` is not the test — a drug-response module carries no weights at all."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pgx = self._write_module(root, "pharmgkb", "pharm_variants", "1.0.0")
            snp = self._write_module(root, "coronary", "weights", "2.0.0")
            not_a_module = root / "scratch"
            not_a_module.mkdir()

            assert find_lead_table(pgx) == "pharm_variants"
            assert find_lead_table(snp) == "weights"
            assert find_lead_table(not_a_module) is None
            assert [d.name for d in sorted(root.iterdir()) if has_lead_table(d)] == [
                "coronary",
                "pharmgkb",
            ]

    def test_local_module_provenance_prefers_the_manifest_and_falls_back_to_the_spec(self):
        """Version comes from `identity.version`, else the authored spec; digest from the manifest.

        The compiler leaves `identity.version` null (the registry stamps identity at publish), so
        the spec fallback is the *normal* path for a locally-compiled module, not an edge case.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module_dir = self._write_module(root, "coronary", "weights", "2.1.0")
            expected_digest = self._write_manifest(module_dir, "weights", None)

            info = ModuleInfo(
                name="coronary",
                repo_id=str(root),
                source_url=str(root),
                path=str(module_dir),
                lead_table="weights",
                lead_url=f"file://{module_dir}/weights.parquet",
            )
            version, digest, weighting = read_module_provenance(info)
            assert version == "2.1.0"  # spec fallback, manifest identity is null
            assert digest == expected_digest
            # This manifest carries no `weighting` block, and `None` is the only honest answer:
            # the module has not said what its weights mean, which is not "they are comparable".
            assert weighting is None

            # A stamped identity wins over the spec.
            self._write_manifest(module_dir, "weights", "3.0.0")
            assert read_module_provenance(info)[0] == "3.0.0"

    def test_a_remote_module_states_nothing_rather_than_guessing(self):
        """HF discovery reads the parquet URL and never fetches a manifest, so both are unknown."""
        remote = ModuleInfo(
            name="longevitymap",
            repo_id="just-dna-seq/annotators",
            path="datasets/just-dna-seq/annotators/data/longevitymap",
            weights_url="hf://datasets/just-dna-seq/annotators/data/longevitymap/weights.parquet",
        )
        assert read_module_provenance(remote) == (None, None, None)
        assert local_module_dir(remote) is None

    def test_a_declared_weighting_block_is_rendered_verbatim(self):
        """`manifest.weighting` (format 0.6, RM92) is the only thing that says what `weight` means.

        `weight` is a bare float with no unit column, so before 0.6 the artifact could not state its
        scale at all and a reader had no way to interpret the per-module net weight the report shows.
        All three fields are free text on purpose, so they are joined and shown, never parsed.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module_dir = self._write_module(root, "coronary", "weights", "2.1.0")
            self._write_manifest(
                module_dir,
                "weights",
                "2.1.0",
                weighting=Weighting(
                    scale="log odds ratio",
                    method="fixed-effect meta-analysis",
                    note="not comparable with other modules",
                ),
            )
            info = ModuleInfo(
                name="coronary",
                repo_id=str(root),
                source_url=str(root),
                path=str(module_dir),
                lead_table="weights",
                lead_url=f"file://{module_dir}/weights.parquet",
            )
            weighting = read_module_provenance(info)[2]
            assert weighting == (
                "scale: log odds ratio · method: fixed-effect meta-analysis · "
                "note: not comparable with other modules"
            )

    def test_an_empty_weighting_block_establishes_nothing(self):
        """A block whose every field is blank is not a statement, so it reads as absent.

        Rendering it as present would put an empty "what its weights mean" cell in front of a reader
        as though the module had answered the question.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module_dir = self._write_module(root, "coronary", "weights", "2.1.0")
            self._write_manifest(
                module_dir, "weights", "2.1.0", weighting=Weighting(scale="  ", method=None)
            )
            info = ModuleInfo(
                name="coronary",
                repo_id=str(root),
                source_url=str(root),
                path=str(module_dir),
                lead_table="weights",
                lead_url=f"file://{module_dir}/weights.parquet",
            )
            assert read_module_provenance(info)[2] is None


# ============================================================================
# INTEGRATION TESTS - Require network access to HuggingFace
# ============================================================================

class TestHfModuleLoading:
    """Test loading modules from HuggingFace (integration tests)."""
    
    @pytest.mark.integration
    def test_scan_longevitymap_weights(self):
        """Load longevitymap weights table from HF."""
        lf = scan_module_weights("longevitymap")
        schema = lf.collect_schema()
        
        # Required columns per HF_MODULES.md
        assert "rsid" in schema.names()
        assert "genotype" in schema.names()
        assert "module" in schema.names()
        assert "weight" in schema.names()
        assert "state" in schema.names()
        
        # Position columns for position-based joining
        assert "chrom" in schema.names()
        assert "start" in schema.names()
        
        # Genotype should be List[String]
        assert schema["genotype"] == pl.List(pl.String)
    
    @pytest.mark.integration
    def test_scan_all_modules_have_a_joinable_lead_table(self):
        """Every module's lead table must carry what a VCF join needs.

        `rsid`, `genotype` and `module` are the universal floor: a weights-led module is joined by
        position and a 0.4-led one by rsid, but both need an rsid and a genotype to match on. The
        position columns are asserted separately, against the weights-led modules that must have
        them — this used to demand them of every module, which only passed because no module led by
        a 0.4 table had been published yet.
        """
        required_cols = {"rsid", "genotype", "module"}

        # Asked at run time: the `store_modules` fixture registers modules after this file is imported.
        joined = [n for n in DISCOVERED_MODULES if module_kind(MODULE_INFOS[n]) == "variant"]
        assert joined, "no per-position module is installed, so nothing was checked"
        for module_name in joined:
            lf = scan_module_table(module_name, ModuleTable.LEAD)
            schema = lf.collect_schema()

            missing = required_cols - set(schema.names())
            assert not missing, f"Module {module_name} missing columns: {missing}"
        # Every other installed module is one a caller of its own reads, never an unclassified one.
        others = {n: module_kind(MODULE_INFOS[n]) for n in DISCOVERED_MODULES if n not in joined}
        assert set(others.values()) <= {"phenotype", "model"}, others
    
    @pytest.mark.integration
    def test_genotype_is_sorted_list(self):
        """Genotypes in weights table should be sorted alphabetically."""
        lf = scan_module_weights("longevitymap")
        
        # Check first 100 rows
        df = lf.head(100).collect()
        
        for genotype in df["genotype"].to_list():
            assert genotype == sorted(genotype), f"Genotype not sorted: {genotype}"


class TestVcfPreparation:
    """Test VCF preparation with real VCF from HuggingFace."""
    
    @pytest.mark.integration
    def test_prepare_real_vcf(self, real_vcf_path: Path):
        """Prepare the real VCF and verify genotype computation."""
        lf = _normalized_scan(real_vcf_path)
        
        # Check schema has required columns
        schema = lf.collect_schema()
        assert "chrom" in schema.names()
        assert "start" in schema.names()
        assert "ref" in schema.names()
        assert "alt" in schema.names()
        assert "genotype" in schema.names()
        
        # Genotype should be List[String]
        assert schema["genotype"] == pl.List(pl.String)
    
    @pytest.mark.integration
    def test_genotype_computation(self, real_vcf_path: Path):
        """Verify genotypes are computed correctly."""
        lf = _normalized_scan(real_vcf_path)
        
        # Get first 100 rows
        df = lf.head(100).collect()
        
        # All genotypes should be sorted lists
        for genotype in df["genotype"].drop_nulls().to_list():
            assert isinstance(genotype, list), f"Expected list, got: {type(genotype)}"
            if len(genotype) > 0:
                assert genotype == sorted(genotype), f"Genotype not sorted: {genotype}"
    
    @pytest.mark.integration
    def test_chromosome_normalization(self, real_vcf_path: Path):
        """Verify chromosome names are normalized (no 'chr' prefix)."""
        lf = _normalized_scan(real_vcf_path)
        
        # Check first 1000 rows
        df = lf.head(1000).collect()
        
        chroms = df["chrom"].unique().to_list()
        for chrom in chroms:
            assert not chrom.startswith("chr"), f"Chrom should not have 'chr' prefix: {chrom}"


class TestAnnotationWithRealData:
    """Test annotation with real VCF and HF modules."""
    
    @pytest.mark.integration
    @pytest.mark.slow
    def test_annotate_with_longevitymap(self, real_vcf_path: Path, tmp_path: Path):
        """Annotate real VCF with longevitymap module."""
        # Prepare VCF
        vcf_lf = _normalized_scan(real_vcf_path)
        
        # Annotate with position-based join
        output_path = tmp_path / "longevitymap_weights.parquet"
        result_path, num_rows, _ = annotate_vcf_with_module_weights(
            vcf_lf,
            "longevitymap",
            output_path,
            join_on="position",
        )
        
        assert result_path.exists()
        
        # Check output
        result_df = pl.read_parquet(result_path)
        assert "chrom" in result_df.columns
        assert "start" in result_df.columns
        assert "genotype" in result_df.columns
        
        # If there are matches, weight columns should be present
        if num_rows > 0 and "weight" in result_df.columns:
            # Check that some rows have weight annotations
            has_weights = result_df.filter(pl.col("weight").is_not_null()).height
            print(f"Rows with weight annotations: {has_weights} / {num_rows}")
    
    @pytest.mark.integration
    @pytest.mark.slow
    def test_annotate_with_multiple_modules(self, real_vcf_path: Path, tmp_path: Path):
        """Annotate real VCF with multiple modules."""
        vcf_lf = _normalized_scan(real_vcf_path)
        
        modules_to_test = ["longevitymap", "coronary"]
        
        for module_name in modules_to_test:
            output_path = tmp_path / f"{module_name}_weights.parquet"
            result_path, num_rows, _ = annotate_vcf_with_module_weights(
                vcf_lf,
                module_name,
                output_path,
                join_on="position",
            )
            
            assert result_path.exists(), f"Output not created for {module_name}"
            print(f"{module_name}: {num_rows} variants")


# The weights contract applies to the modules that actually have weights. Splitting the parameter
# list rather than skipping inside the test keeps a 0.4-led module from reporting as "passed" for a
# contract it was never asked to meet.
WEIGHTS_LED_MODULES = [n for n, i in MODULE_INFOS.items() if i.lead_table == "weights"]
# Modules the per-position engine joins by rsID and genotype: led by another table than `weights`, and not a
# gene-pair or prediction-model module. Those two kinds have no per-variant genotype rows at all (a haplotype
# line states one allele, a model term a weight); the diplotype caller and the model caller read them, and
# demanding `rsid` + `genotype` of them failed on `just_dna_seq__drug_response` for as long as it was installed.
TABLE_LED_MODULES = [n for n, i in MODULE_INFOS.items()
                     if i.lead_table != "weights" and module_kind(i) == "variant"]


class TestModuleWeightsSchema:
    """Verify the schema of HF module weights tables."""

    @pytest.mark.integration
    @pytest.mark.parametrize("module_name", WEIGHTS_LED_MODULES)
    def test_module_has_position_columns(self, module_name: str):
        """Each weights-led module should have position columns for joining."""
        lf = scan_module_weights(module_name)
        schema = lf.collect_schema()

        # Position columns
        assert "chrom" in schema.names(), f"{module_name} missing 'chrom'"
        assert "start" in schema.names(), f"{module_name} missing 'start'"

        # Genotype column
        assert "genotype" in schema.names(), f"{module_name} missing 'genotype'"
        assert schema["genotype"] == pl.List(pl.String), f"{module_name} genotype is not List[String]"

    @pytest.mark.integration
    @pytest.mark.parametrize("module_name", WEIGHTS_LED_MODULES)
    def test_module_has_annotation_columns(self, module_name: str):
        """Each weights-led module should have annotation columns."""
        lf = scan_module_weights(module_name)
        schema = lf.collect_schema()

        # Core annotation columns
        assert "weight" in schema.names(), f"{module_name} missing 'weight'"
        assert "state" in schema.names(), f"{module_name} missing 'state'"

    @pytest.mark.integration
    @pytest.mark.parametrize("module_name", TABLE_LED_MODULES)
    def test_table_led_module_is_rsid_joinable(self, module_name: str):
        """A published 0.4-led module must be joinable the one way it can be: rsid + genotype.

        It has no weights, and asking for that table is an error rather than an empty result. Its
        genotype is the authored string, not the list a weights row carries — the report helpers
        accept both for exactly this reason.
        """
        with pytest.raises(ValueError, match="no weights table"):
            scan_module_weights(module_name)

        lf = scan_module_table(module_name, ModuleTable.LEAD)
        schema = lf.collect_schema()
        assert "rsid" in schema.names(), f"{module_name} missing 'rsid'"
        assert schema["genotype"] == pl.String, f"{module_name} genotype is not String"
        # every row must actually carry an rsid, or the only available join matches nothing
        unmatched = lf.select(pl.col("rsid").is_null().sum()).collect().item()
        assert unmatched == 0, f"{module_name} has {unmatched} row(s) with no rsid to join on"


class TestLeadTableDiscovery:
    """Discovery must recognise a module led by a 0.4 table family, not weights alone.

    Ground truth is the real compiled modules under data/interim/v1_port when they are present:
    `coronary` is weights-led, `pharmgkb` is pharm_variants-led with no weights.parquet at all.
    """

    PORT_ROOT = Path("data/interim/v1_port")

    def _probe(self, module: str):
        import fsspec
        from just_dna_pipelines.annotation.hf_modules import _probe_module_at_path

        base = (self.PORT_ROOT / module).resolve()
        if not base.is_dir():
            pytest.skip(f"{base} not built")
        return _probe_module_at_path(
            fsspec.filesystem("file"), str(base), "file", module, str(base), str(base)
        )

    def test_weights_led_module_is_unchanged(self):
        info = self._probe("coronary")
        assert info is not None
        assert info.lead_table == "weights"
        # a weights-led module still answers to weights_url, and lead_url agrees with it
        assert info.weights_url is not None
        assert info.lead_url == info.weights_url

    def test_pharm_variants_led_module_is_discovered(self):
        info = self._probe("pharmgkb")
        assert info is not None, "a pharm_variants-led module must be discoverable"
        assert info.lead_table == "pharm_variants"
        assert info.lead_url.endswith("pharm_variants.parquet")
        # it genuinely has no weights table — that is the point
        assert info.weights_url is None

    def test_a_directory_with_no_lead_table_is_not_a_module(self, tmp_path):
        import fsspec
        from just_dna_pipelines.annotation.hf_modules import _probe_module_at_path

        (tmp_path / "sources.parquet").touch()   # a side table alone is not a module
        info = _probe_module_at_path(
            fsspec.filesystem("file"), str(tmp_path), "file", "x", str(tmp_path), str(tmp_path)
        )
        assert info is None

    def test_lead_url_defaults_to_weights_for_a_hand_built_info(self):
        """Callers predating the lead table build ModuleInfo directly and must keep working."""
        info = ModuleInfo(
            name="coronary", repo_id="org/repo", path="p", weights_url="hf://p/weights.parquet"
        )
        assert info.lead_url == "hf://p/weights.parquet"
        assert get_module_table_url("coronary", ModuleTable.LEAD, module_info=info).endswith(
            "weights.parquet"
        )

    def test_asking_for_weights_on_a_pharm_module_says_what_to_use(self):
        info = ModuleInfo(
            name="pharmgkb", repo_id="org/repo", path="p",
            lead_table="pharm_variants", lead_url="hf://p/pharm_variants.parquet",
        )
        with pytest.raises(ValueError, match="pharm_variants"):
            get_module_table_url("pharmgkb", ModuleTable.WEIGHTS, module_info=info)


def _module_genotypes_as_vcf(genotypes: list[str] | list[list[str]]) -> list[list[str]]:
    """Put a module's authored genotypes into the VCF's representation.

    A real VCF's ``genotype`` is always ``List(String)`` — ``io._compute_genotype_expr`` gathers
    alleles by GT index and sorts them. A ``pharm_variants`` table stores the authored string
    (``"G/G"``). A fixture that hands the engine the *module's* representation on the VCF side is
    testing a join that cannot happen in production, which is how the dtype mismatch shipped.
    """
    return [
        sorted(a for a in g.replace("|", "/").split("/") if a) if isinstance(g, str) else list(g)
        for g in genotypes
    ]


class TestLeadJoinStrategy:
    """How a lead table is classified — by the schema it has, not by its family name."""

    def test_weights_shape_joins_on_position(self):
        from just_dna_pipelines.annotation.hf_logic import _lead_join_strategy

        lf = pl.LazyFrame({"chrom": ["1"], "start": [100], "rsid": ["rs1"], "genotype": [["A", "G"]]})
        assert _lead_join_strategy(lf)[0] == "position"

    def test_coordinates_null_throughout_downgrade_to_rsid(self):
        """An rsid-authored 0.4 table is typed with coordinates but carries none."""
        from just_dna_pipelines.annotation.hf_logic import _lead_join_strategy

        lf = pl.LazyFrame(
            {"chrom": [None], "start": [None], "rsid": ["rs1"], "genotype": ["A/G"]},
            schema={"chrom": pl.String, "start": pl.Int64, "rsid": pl.String, "genotype": pl.String},
        )
        assert _lead_join_strategy(lf)[0] == "rsid"

    def test_a_table_with_no_variant_key_is_unsupported(self):
        """diplotypes / pgs / allele_function carry neither coordinates nor rsid + genotype."""
        from just_dna_pipelines.annotation.hf_logic import _lead_join_strategy

        diplotypes = pl.LazyFrame({
            "module": ["m"], "gene": ["CYP2D6"],
            "haplotype_a": ["*1"], "haplotype_b": ["*4"], "conclusion": ["poor metabolizer"],
        })
        strategy, reason = _lead_join_strategy(diplotypes)
        assert strategy == "unsupported"
        # the reason must name what was missing, or a skipped module is unexplainable
        assert "rsid" in reason and "genotype" in reason


class TestLeadGenotypeNormalization:
    """The 0.4 families store the authored genotype string; the VCF side is always a sorted list."""

    @pytest.mark.parametrize(
        "authored,expected",
        [
            ("C/C", ["C", "C"]),
            ("A/G", ["A", "G"]),          # unphased: the grammar already requires sorted alleles
            ("G|A", ["G", "A"]),          # phased: homolog order, NOT sorted — see below
            ("T", ["T"]),                 # hemizygous / haploid contig
            ("G/", ["G"]),                # a trailing separator is not a third allele
        ],
    )
    def test_string_genotypes_become_lists_in_the_compilers_own_order(self, authored, expected):
        from just_dna_pipelines.annotation.hf_logic import _normalize_lead_genotype

        out = _normalize_lead_genotype(pl.LazyFrame({"genotype": [authored]})).collect()
        assert out["genotype"].to_list() == [expected]

    def test_a_phased_genotype_keeps_homolog_order(self):
        """`A|G` and `G|A` are different rows: phase says which allele sits on which homolog.

        Sorting here would fold them into one join key and manufacture a match the module never
        stated. `weights.parquet` keeps the authored order (the compiler's `_split_genotype` does
        not sort, and carries phase in its own column), so a 0.4 table must too.
        """
        from just_dna_pipelines.annotation.hf_logic import _normalize_lead_genotype

        out = _normalize_lead_genotype(pl.LazyFrame({"genotype": ["A|G", "G|A"]})).collect()
        assert out["genotype"].to_list() == [["A", "G"], ["G", "A"]]

    def test_it_agrees_with_the_compiler_that_materializes_weights(self):
        """Ground truth: our expression must equal `just_dna_compiler`'s own splitter."""
        from just_dna_compiler.compiler import _split_genotype

        from just_dna_pipelines.annotation.hf_logic import _normalize_lead_genotype

        authored = ["A/G", "C/C", "G|A", "A|G", "T", "AT/AT", "C/CT"]
        ours = _normalize_lead_genotype(
            pl.LazyFrame({"genotype": authored})
        ).collect()["genotype"].to_list()
        assert ours == [_split_genotype(g) for g in authored]

    def test_null_survives_and_a_list_column_is_untouched(self):
        from just_dna_pipelines.annotation.hf_logic import _normalize_lead_genotype

        assert _normalize_lead_genotype(
            pl.LazyFrame({"genotype": [None]}, schema={"genotype": pl.String})
        ).collect()["genotype"].to_list() == [None]

        already = pl.LazyFrame({"genotype": [["A", "G"]]})
        assert _normalize_lead_genotype(already).collect()["genotype"].to_list() == [["A", "G"]]

    def test_the_unnormalized_join_is_a_schema_error(self):
        """The premise this function exists for: polars refuses List[str] against String.

        This is the crash `user_hf_module_annotations` hit on every live pharmgkb run — worth
        pinning, because if a future polars silently coerced instead, normalization would look
        redundant while quietly changing which rows match.
        """
        vcf = pl.LazyFrame({"rsid": ["rs1"], "genotype": [["A", "G"]]})
        module = pl.LazyFrame({"rsid": ["rs1"], "genotype": ["A/G"], "drug": ["atorvastatin"]})
        with pytest.raises(pl.exceptions.SchemaError, match="genotype"):
            vcf.join(module, on=["rsid", "genotype"], how="left").collect()

    def test_normalizing_the_module_side_makes_that_join_succeed(self):
        """The other half: after normalization the same join matches, and stays a list.

        Only the module side is normalized — the VCF is already `List(Utf8)` — so the join key
        keeps the artifact's own representation rather than being folded back to a slash string.
        """
        from just_dna_pipelines.annotation.hf_logic import _normalize_lead_genotype

        vcf = pl.LazyFrame({"rsid": ["rs1", "rs2"], "genotype": [["A", "G"], ["C", "C"]]})
        module = pl.LazyFrame({
            "rsid": ["rs1", "rs2"],
            "genotype": ["A/G", "C/C"],
            "drug": ["atorvastatin", "warfarin"],
        })
        # `maintain_order="left"`: since polars 2 a lazy collect runs the streaming engine, which does
        # not keep the left row order through a join unless asked (this test flipped between runs).
        joined = vcf.join(
            _normalize_lead_genotype(module), on=["rsid", "genotype"], how="left", maintain_order="left"
        ).collect()
        assert joined["drug"].to_list() == ["atorvastatin", "warfarin"]
        assert joined.schema["genotype"] == pl.List(pl.String)
        assert joined["genotype"].to_list() == [["A", "G"], ["C", "C"]]


class TestVcfSpellingsTheEngineMustFold:
    """VCF-legal spellings a module never writes. Both were silent losses (format RM60 / RM64)."""

    @pytest.mark.parametrize(
        "vcf_contig,expected",
        [
            ("chrM", "MT"),   # hs38DH: the strip alone made this `M`, which no module has
            ("M", "MT"),
            ("MT", "MT"),
            ("chr1", "1"),
            ("1", "1"),
            ("X", "X"),
        ],
    )
    def test_mitochondrial_contigs_fold_onto_the_module_spelling(self, vcf_contig, expected):
        from just_dna_pipelines.annotation.hf_logic import _normalize_vcf_contigs

        out = _normalize_vcf_contigs(pl.LazyFrame({"chrom": [vcf_contig]})).collect()
        assert out["chrom"].to_list() == [expected]

    def test_an_unrecognized_contig_is_left_alone_rather_than_dropped(self):
        """A scaffold matches no module, but it must survive as a row."""
        from just_dna_pipelines.annotation.hf_logic import _normalize_vcf_contigs

        out = _normalize_vcf_contigs(
            pl.LazyFrame({"chrom": ["chrUn_KI270742v1", "HLA-A*01:01:01:01"]})
        ).collect()
        assert out.height == 2
        assert "HLA-A*01:01:01:01" in out["chrom"].to_list()

    def test_a_multi_id_record_matches_on_every_identifier_it_carries(self, tmp_path):
        """VCF §1.6.1.3: ID is a semicolon-separated list; the authored side names one variant."""
        from just_dna_pipelines.annotation.hf_logic import annotate_vcf_with_module_weights

        lead = tmp_path / "pharm_variants.parquet"
        pl.DataFrame({
            "module": ["pgx"], "rsid": ["rs456"], "chrom": [None], "start": [None],
            "genotype": ["A/G"], "drug": ["warfarin"], "conclusion": ["reduced dose"],
        }, schema_overrides={"chrom": pl.String, "start": pl.Int64}).write_parquet(lead)
        info = ModuleInfo(
            name="pgx", repo_id="org/repo", path=str(tmp_path),
            lead_table="pharm_variants", lead_url=str(lead),
        )
        # the module's rsid is the *second* identifier on the record
        vcf = pl.LazyFrame({
            "chrom": ["1"], "start": [100], "rsid": ["rs123;rs456"], "genotype": [["A", "G"]]
        })

        out, n, _ = annotate_vcf_with_module_weights(
            vcf, "pgx", tmp_path / "out.parquet", module_info=info
        )
        assert n == 1, "a record's second ID must be matchable"
        result = pl.read_parquet(out)
        assert result["drug"].to_list() == ["warfarin"]
        # the record keeps its ID verbatim; the join key is not leaked into the output
        assert result["rsid"].to_list() == ["rs123;rs456"]
        assert not [c for c in result.columns if c.startswith("_rsid")]


class TestPharmVariantsAnnotation:
    """A pharm_variants-led module has no coordinates, so it must join on rsid and still annotate."""

    PORT_ROOT = Path("data/interim/v1_port")

    def test_a_null_coordinate_pgx_module_downgrades_to_rsid_and_matches_real_rows(self, tmp_path):
        import fsspec
        from just_dna_pipelines.annotation.hf_modules import _probe_module_at_path
        from just_dna_pipelines.annotation.hf_logic import (
            _lead_join_strategy,
            _normalize_lead_genotype,
            annotate_vcf_with_module_weights,
        )

        base = (self.PORT_ROOT / "pharmgkb").resolve()
        if not base.is_dir():
            pytest.skip(f"{base} not built")

        # Derived from the shipped module with coordinates stripped: the shipped pharmgkb is placed
        # since the 0.7 rebuild (2026-09-26), so its own strategy is now `position`. A genuinely
        # null-coordinate PGx module (a pre-0.6 rsid-authored one) still exists in the wild and must
        # downgrade to rsid rather than annotate nothing — so we construct that premise here instead
        # of inheriting it from the shipped artifact's era. Dtypes are preserved so the "typed but
        # null throughout" branch of `_lead_join_strategy` fires.
        placed = pl.read_parquet(base / "pharm_variants.parquet")
        table = placed.with_columns(
            chrom=pl.lit(None, dtype=placed.schema["chrom"]),
            start=pl.lit(None, dtype=placed.schema["start"]),
        )
        unplaced_dir = tmp_path / "pharmgkb_unplaced"
        unplaced_dir.mkdir()
        table.write_parquet(unplaced_dir / "pharm_variants.parquet")
        info = _probe_module_at_path(
            fsspec.filesystem("file"), str(unplaced_dir), "file", "pharmgkb",
            str(unplaced_dir), str(unplaced_dir),
        )

        lead = _normalize_lead_genotype(pl.scan_parquet(unplaced_dir / "pharm_variants.parquet"))
        assert _lead_join_strategy(lead)[0] == "rsid"

        picks = table.select("rsid", "genotype").unique().head(3)
        # A real VCF / normalized parquet stores genotype as List[str], not the authored
        # slash-string the 0.4 table carries. Planting strings here used to hide the
        # SchemaError that annotation hits on every live pharmgkb run.
        vcf = pl.DataFrame({
            "chrom": ["1"] * 3 + ["2"],
            "start": [100, 200, 300, 400],
            "rsid": picks["rsid"].to_list() + ["rs_absent_from_module"],
            # the VCF side is List(String), never the module's authored string — joining the two
            # straight is a SchemaError, which is the bug this fixture used to hide
            "genotype": _module_genotypes_as_vcf(picks["genotype"].to_list()) + [["A", "A"]],
        }).lazy()
        assert vcf.collect_schema()["genotype"] == pl.List(pl.String)

        out, n, _ = annotate_vcf_with_module_weights(
            vcf, "pharmgkb", tmp_path / "pgx.parquet", module_info=info
        )
        assert n > 0, "the default position join must downgrade to rsid rather than annotate nothing"

        result = pl.read_parquet(out)
        # every annotated row belongs to one of the three rsids we planted; the absent one is gone
        assert set(result["rsid"].unique()) == set(picks["rsid"].unique())
        # ground truth: the join fans out to exactly the module's rows for those (rsid, genotype)
        expected = table.join(picks, on=["rsid", "genotype"], how="semi").height
        assert n == expected
        # and the pharmacogenomics facts survive the join
        assert {"drug", "evidence_level", "phenotype_category"}.issubset(result.columns)
        assert result["drug"].null_count() == 0

    def test_annotate_joins_vcf_lists_to_authored_strings(self, tmp_path: Path):
        """End-to-end on a synthetic fixture: a pharm_variants-led module annotates a real-shaped VCF.

        The companion above pins the same path against the real pharmgkb module; this one needs no
        network and states the expected rows outright.
        """
        lead = tmp_path / "pharm_variants.parquet"
        pl.DataFrame({
            "rsid": ["rs1", "rs1", "rs2"],
            "genotype": ["A/G", "G/G", "C/C"],
            "drug": ["atorvastatin", "atorvastatin", "warfarin"],
            "evidence_level": ["1A", "1A", "2A"],
            "phenotype_category": ["Dosage", "Dosage", "Metabolism"],
        }).write_parquet(lead)
        info = ModuleInfo(
            name="pgx",
            repo_id="org/repo",
            path=str(tmp_path),
            lead_table="pharm_variants",
            lead_url=str(lead),
        )
        vcf = pl.DataFrame({
            "chrom": ["19", "19", "10"],
            "start": [1, 1, 2],
            "rsid": ["rs1", "rs1", "rs_absent"],
            "genotype": [["A", "G"], ["G", "G"], ["T", "T"]],
        }).lazy()

        out, n, _ = annotate_vcf_with_module_weights(
            vcf, "pgx", tmp_path / "annotated.parquet", module_info=info
        )
        result = pl.read_parquet(out)
        assert n == 2
        assert set(result["rsid"].unique()) == {"rs1"}
        assert set(result["drug"].drop_nulls().to_list()) == {"atorvastatin"}

    def test_resolved_table_matches_an_idless_vcf_by_position(self, tmp_path: Path):
        """Compiler 0.6 fills coordinates onto table-led rows, avoiding an rsID-only false zero."""
        lead = tmp_path / "pharm_variants.parquet"
        pl.DataFrame({
            "module": ["pgx"],
            "rsid": ["rs41423247"],
            "chrom": ["5"],
            "start": [143399010],
            "ref": ["G"],
            "genotype": ["C/C"],
            "drug": ["glucocorticoids"],
            "conclusion": ["response association"],
        }).write_parquet(lead)
        info = ModuleInfo(
            name="pgx", repo_id="local", path=str(tmp_path),
            lead_table="pharm_variants", lead_url=str(lead),
        )
        vcf = pl.DataFrame({
            "chrom": ["5"], "start": [143399010], "rsid": [""],
            "ref": ["G"], "alt": ["C"], "genotype": [["C", "C"]],
        }).lazy()

        out, matched, _ = annotate_vcf_with_module_weights(
            vcf, "pgx", tmp_path / "annotated.parquet", module_info=info
        )

        assert matched == 1
        assert pl.read_parquet(out)["drug"].to_list() == ["glucocorticoids"]

    def test_unresolved_table_is_unassessable_on_an_idless_vcf(self, tmp_path: Path):
        """Missing IDs are missing join keys, not evidence that the genome has no module variants."""
        lead = tmp_path / "pharm_variants.parquet"
        pl.DataFrame({
            "module": ["pgx"], "rsid": ["rs41423247"],
            "chrom": [None], "start": [None], "genotype": ["C/C"],
        }, schema_overrides={"chrom": pl.String, "start": pl.Int64}).write_parquet(lead)
        info = ModuleInfo(
            name="pgx", repo_id="local", path=str(tmp_path),
            lead_table="pharm_variants", lead_url=str(lead),
        )
        vcf = pl.DataFrame({
            "chrom": ["5"], "start": [143399010], "rsid": [""],
            "ref": ["G"], "alt": ["C"], "genotype": [["C", "C"]],
        }).lazy()

        with pytest.raises(UnsupportedLeadTable, match="VCF carries no rsIDs"):
            annotate_vcf_with_module_weights(
                vcf, "pgx", tmp_path / "annotated.parquet", module_info=info
            )
        assert not (tmp_path / "annotated.parquet").exists()

    def test_a_module_with_no_joinable_key_is_skipped_not_fatal(self, tmp_path):
        """A diplotypes-led module must not take the run down; it used to raise ColumnNotFound."""
        from just_dna_pipelines.annotation.hf_logic import (
            UnsupportedLeadTable,
            annotate_vcf_with_module_weights,
        )

        lead = tmp_path / "diplotypes.parquet"
        pl.DataFrame({
            "module": ["cyp"], "gene": ["CYP2D6"],
            "haplotype_a": ["*1"], "haplotype_b": ["*4"], "conclusion": ["intermediate"],
        }).write_parquet(lead)
        info = ModuleInfo(
            name="cyp", repo_id="org/repo", path=str(tmp_path),
            lead_table="diplotypes", lead_url=str(lead),
        )
        vcf = pl.LazyFrame({"chrom": ["1"], "start": [100], "rsid": ["rs1"], "genotype": [["A", "G"]]})

        with pytest.raises(UnsupportedLeadTable, match="diplotypes|rsid"):
            annotate_vcf_with_module_weights(vcf, "cyp", tmp_path / "out.parquet", module_info=info)


class TestOneBadModuleDoesNotSinkTheRun:
    """An unjoinable module used to abort `user_hf_module_annotations` for every selected module."""

    def test_the_good_module_still_annotates_and_the_bad_one_is_recorded(self, tmp_path, monkeypatch):
        import logging

        from just_dna_pipelines.annotation import hf_logic

        good_table = tmp_path / "weights.parquet"
        pl.DataFrame({
            "module": ["good"], "chrom": ["1"], "start": [100],
            "ref": ["T"], "alts": [["C"]], "genotype": [["C", "T"]], "weight": [1.5],
        }).write_parquet(good_table)
        bad_table = tmp_path / "diplotypes.parquet"
        pl.DataFrame({
            "module": ["bad"], "gene": ["CYP2D6"],
            "haplotype_a": ["*1"], "haplotype_b": ["*4"], "conclusion": ["intermediate"],
        }).write_parquet(bad_table)

        # `config.get_modules()` validates the selection against discovery, so the synthetic pair
        # has to be discoverable before the loop can be reached at all
        from just_dna_pipelines.annotation import hf_modules

        monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", ["good", "bad"])
        monkeypatch.setattr(hf_logic, "MODULE_INFOS", {
            "good": ModuleInfo(
                name="good", repo_id="org/repo", path=str(tmp_path / "installed"), weights_url=str(good_table)
            ),
            "bad": ModuleInfo(
                name="bad", repo_id="org/repo", path=str(tmp_path),
                lead_table="diplotypes", lead_url=str(bad_table),
            ),
        })

        vcf = tmp_path / "sample.parquet"
        pl.DataFrame({
            "chrom": ["1"], "start": [100], "ref": ["T"], "alt": ["C"], "genotype": [["C", "T"]],
        }).write_parquet(vcf)

        out_dir = tmp_path / "modules"
        (tmp_path / "installed").mkdir()
        (tmp_path / "installed" / "manifest.json").write_text('{"display": {"title": "Its own title"}}', encoding="utf-8")
        # "bad" first: an exception there must not stop "good" from being reached
        heard: list[tuple[int, int, str, str | None]] = []
        with listen_to_progress(lambda *said: heard.append(said)):
            manifest, metadata = hf_logic.annotate_vcf_with_all_modules(
                logging.getLogger(__name__),
                vcf_path=vcf,
                config=HfModuleAnnotationConfig(
                    modules=["bad", "good"], output_dir=str(out_dir), user_name="u"
                ),
                user_name="u",
                sample_name="s",
                normalized_parquet_path=vcf,
            )

        # the page counts every module the run was asked for, the one it had to leave out too
        assert [(done, total, unit) for done, total, unit, _ in heard] == [(0, 2, "modules"), (1, 2, "modules"), (2, 2, "modules")]
        assert [name for *_, name in heard] == ["Bad", "Its own title", None]
        assert [m.module for m in manifest.modules] == ["good"]
        assert manifest.total_variants_annotated == 1
        assert "bad" in manifest.skipped_modules
        assert "rsid" in manifest.skipped_modules["bad"]
        assert manifest.failed_modules == {}
        # the directory is stated, not reconstructed from a modules[0] that may not exist
        assert manifest.output_dir == str(out_dir)
        assert "modules_skipped" in metadata
        # and the surviving module's rows really are annotated
        assert pl.read_parquet(out_dir / "good_weights.parquet")["weight"].to_list() == [1.5]


class TestOneCopyIsOneStatement:
    """A chromosome a person has one copy of: a file writes the call as `1` or `1/1`, a module as one letter or two.
    A man's `1` on X matched no module, and a mitochondrial `1/1` none either (just-dna-curation, 2026-12-29)."""

    #: chrom, start, the file's GT and its letters, the module's letters, the letters read (None: no result)
    CASES = [
        ("X", 100, "1", ["T"], ["T", "T"], ["T", "T"]),           # a man's X in a file that writes one letter
        ("X", 200, "1/1", ["T", "T"], ["T", "T"], ["T", "T"]),    # the same man in a file that writes two
        ("X", 300, "0", ["C"], ["C", "C"], ["C", "C"]),
        ("MT", 400, "1/1", ["T", "T"], ["T"], ["T"]),             # our mitochondrial rows hold one letter
        ("Y", 500, "1", ["T"], ["T", "T"], ["T", "T"]),
        ("X", 600, "./1", ["T"], ["T", "T"], None),               # half missing is no reading
        ("X", 700, "0/1", ["C", "T"], ["T", "T"], None),
        ("X", 800, "1", ["T"], ["C", "T"], None),
        ("7", 900, "1", ["T"], ["T", "T"], None),                 # one letter where a person has two copies
    ]

    @pytest.mark.parametrize("by", ["position", "rsid"])
    def test_one_copy_matches_however_each_side_writes_it(self, tmp_path, by):
        from just_dna_pipelines.annotation.hf_logic import annotate_vcf_with_module_weights

        chrom, start, gt, letters, authored, _ = map(list, zip(*self.CASES))
        rsid = [f"rs{s}" for s in start]
        placed = by == "position"
        lead = tmp_path / "weights.parquet"
        pl.DataFrame({
            "module": ["panel"] * len(start), "rsid": rsid,
            "chrom": chrom if placed else [None] * len(start), "start": start if placed else [None] * len(start),
            "ref": ["C"] * len(start), "genotype": authored, "conclusion": rsid,
        }, schema_overrides={"chrom": pl.String, "start": pl.Int64}).write_parquet(lead)
        info = ModuleInfo(name="panel", repo_id="org/repo", path=str(tmp_path), weights_url=str(lead))
        vcf = pl.LazyFrame({"chrom": chrom, "start": start, "rsid": rsid, "ref": ["C"] * len(start),
                            "alt": ["T"] * len(start), "GT": gt, "genotype": letters})
        out, matched, _ = annotate_vcf_with_module_weights(vcf, "panel", tmp_path / "out.parquet", module_info=info)
        result = pl.read_parquet(out)
        read = result.filter(pl.col("conclusion").is_not_null())
        assert {r["start"]: r["genotype"] for r in read.iter_rows(named=True)} == {
            c[1]: c[5] for c in self.CASES if c[5] is not None}
        assert matched == read.height
        # The file's own call stays beside it, and a call that met no row keeps its own letters.
        assert dict(result.select("start", "GT").iter_rows()) == dict(zip(start, gt))
        kept = result.filter(pl.col("conclusion").is_null())
        assert {r["start"]: r["genotype"] for r in kept.iter_rows(named=True)} == {
            c[1]: c[3] for c in self.CASES if c[5] is None}

    def test_a_module_that_writes_both_forms_is_read_by_the_files_own(self, tmp_path):
        from just_dna_pipelines.annotation.hf_logic import annotate_vcf_with_module_weights

        lead = tmp_path / "weights.parquet"
        pl.DataFrame({"module": ["panel"] * 2, "rsid": ["rs1"] * 2, "chrom": ["X"] * 2, "start": [100] * 2,
                      "ref": ["C"] * 2, "genotype": [["T"], ["T", "T"]], "conclusion": ["one copy", "two copies"],
                      }).write_parquet(lead)
        info = ModuleInfo(name="panel", repo_id="org/repo", path=str(tmp_path), weights_url=str(lead))
        for gt, letters, expected in (("1", ["T"], "one copy"), ("1/1", ["T", "T"], "two copies")):
            vcf = pl.LazyFrame({"chrom": ["X"], "start": [100], "rsid": ["rs1"], "ref": ["C"], "alt": ["T"],
                                "GT": [gt], "genotype": [letters]})
            out, _, _ = annotate_vcf_with_module_weights(vcf, "panel", tmp_path / "out.parquet", module_info=info)
            assert pl.read_parquet(out)["conclusion"].to_list() == [expected]


class TestReferenceCallUnderAnotherChange:
    """A file may state a place under a longer change than the module tests (`CAATT>C` where the module reads
    `CA>C`): its reference call is the module's reference genotype too (a dog's FGA, 2027-01-02)."""

    #: start, the file's ref, GT and letters, the letters read (None: no result)
    CASES = [
        (100, "CAATT", "0/0", ["CAATT", "CAATT"], ["CA", "CA"]),   # reference under the longer spelling
        (200, "CAATT", "0/1", ["C", "CAATT"], None),                # carries the file's other change
        (300, "CAATT", "1/1", ["C", "C"], None),                    # two copies of it: never the module's C/C
        (400, "CA", "0/0", ["CA", "CA"], ["CA", "CA"]),             # the module's own spelling, as before
        (500, "C", "0/0", ["C", "C"], None),                        # a shorter reference says nothing of the A
        (600, "CGATT", "0/0", ["CGATT", "CGATT"], None),            # other letters: another place in effect
        (700, "CAATT", "0", ["CAATT"], ["CA"]),                     # one copy written once keeps its one letter
    ]

    #: letters equal to the module's `C/C` under a `ref` that is not its `CA`: discarded by the ref rule
    DISCARDED = {300, 500}

    def _run(self, tmp_path, lead_rows):
        from just_dna_pipelines.annotation.hf_logic import annotate_vcf_with_module_weights

        start, ref, gt, letters, _ = map(list, zip(*self.CASES))
        lead = tmp_path / "weights.parquet"
        pl.DataFrame(lead_rows, schema_overrides={"chrom": pl.String, "start": pl.Int64}).write_parquet(lead)
        info = ModuleInfo(name="panel", repo_id="org/repo", path=str(tmp_path), weights_url=str(lead))
        vcf = pl.LazyFrame({"chrom": ["15"] * len(start), "start": start, "rsid": [None] * len(start), "ref": ref,
                            "alt": ["C"] * len(start), "GT": gt, "genotype": letters},
                           schema_overrides={"rsid": pl.String})
        out, matched, _ = annotate_vcf_with_module_weights(vcf, "panel", tmp_path / "out.parquet", module_info=info)
        return pl.read_parquet(out), matched

    def _lead(self, genotypes):
        rows = [(s, g, f"{s}:{'/'.join(g)}") for s in [c[0] for c in self.CASES] for g in genotypes]
        return {"module": ["panel"] * len(rows), "rsid": [f"rs{s}" for s, _, _ in rows], "chrom": ["15"] * len(rows),
                "start": [s for s, _, _ in rows], "ref": ["CA"] * len(rows), "genotype": [g for _, g, _ in rows],
                "conclusion": [c for _, _, c in rows]}

    def test_a_reference_call_under_a_longer_change_reads_as_the_modules_reference(self, tmp_path):
        result, matched = self._run(tmp_path, self._lead([["CA", "CA"], ["C", "CA"], ["C", "C"], ["CA"]]))
        read = result.filter(pl.col("conclusion").is_not_null())
        expected = {c[0]: c[4] for c in self.CASES if c[4] is not None}
        assert {r["start"]: r["genotype"] for r in read.iter_rows(named=True)} == expected
        assert {r["start"]: r["conclusion"] for r in read.iter_rows(named=True)} == {
            s: f"{s}:{'/'.join(g)}" for s, g in expected.items()}
        assert matched == read.height
        # A call that met no row keeps the file's own letters and ref. Two calls are gone: their letters equal
        # the module's two-copy genotype under another ref, which the ref rule discards as it did before.
        kept = result.filter(pl.col("conclusion").is_null())
        assert {r["start"]: (r["ref"], r["genotype"]) for r in kept.iter_rows(named=True)} == {
            c[0]: (c[1], c[3]) for c in self.CASES if c[4] is None and c[0] not in self.DISCARDED}
        assert dict(result.select("start", "GT").iter_rows()) == {
            c[0]: c[2] for c in self.CASES if c[0] not in self.DISCARDED}

    def test_a_module_without_the_reference_genotype_reads_nothing_from_it(self, tmp_path):
        result, matched = self._run(tmp_path, self._lead([["C", "CA"], ["C", "C"]]))
        assert matched == 0 and result["conclusion"].null_count() == result.height
        assert dict(result.select("start", "ref").iter_rows()) == {
            c[0]: c[1] for c in self.CASES if c[0] not in self.DISCARDED}


class TestPositionJoinRequiresRefAgreement:
    """Genotype lists hold allele strings, so a shared ALT alone can collide two variants."""

    def test_a_different_ref_at_the_same_locus_does_not_annotate(self, tmp_path):
        from just_dna_pipelines.annotation.hf_logic import annotate_vcf_with_module_weights

        lead = tmp_path / "weights.parquet"
        pl.DataFrame({
            "module": ["panel", "panel"],
            "chrom": ["10", "1"],
            "start": [102837224, 206773552],
            # first row: a 6bp deletion whose ALT happens to equal the sample's SNV alt
            "ref": ["GTGTCT", "T"],
            "alts": [["A"], ["C"]],
            "genotype": [["A", "A"], ["C", "T"]],
            "clin_sig": ["likely_pathogenic", "pathogenic"],
        }).write_parquet(lead)
        info = ModuleInfo(
            name="panel", repo_id="org/repo", path=str(tmp_path), weights_url=str(lead)
        )
        vcf = pl.LazyFrame({
            "chrom": ["10", "1"],
            "start": [102837224, 206773552],
            "ref": ["G", "T"],          # G>A is not GTGTCT>A, however the genotypes line up
            "alt": ["A", "C"],
            "genotype": [["A", "A"], ["C", "T"]],
        })

        out, _, _ = annotate_vcf_with_module_weights(
            vcf, "panel", tmp_path / "out.parquet", module_info=info
        )
        result = pl.read_parquet(out).filter(pl.col("module").is_not_null())
        # only the locus whose ref agrees survives; the collision is not reported as pathogenic
        assert result["start"].to_list() == [206773552]
        assert result["clin_sig"].to_list() == ["pathogenic"]

    def test_the_rsid_join_requires_ref_agreement_too(self, tmp_path):
        """A lead table with no positions joins on rsID and genotype; a deletion row and an SNV under one rsID
        can spell the same genotype, and the module's `ref` is what tells them apart."""
        from just_dna_pipelines.annotation.hf_logic import annotate_vcf_with_module_weights

        lead = tmp_path / "weights.parquet"
        pl.DataFrame({
            "module": ["panel", "panel", "panel"],
            "rsid": ["rs1", "rs2", "rs3"],
            "chrom": [None, None, None], "start": [None, None, None],
            "ref": ["ATCT", "T", None],                  # rs1 is a deletion ATCT>A; rs3 states no ref
            "genotype": [["A", "A"], ["C", "T"], ["G", "G"]],
            "clin_sig": ["pathogenic", "benign", "benign"],
        }, schema_overrides={"chrom": pl.String, "start": pl.Int64, "ref": pl.String}).write_parquet(lead)
        info = ModuleInfo(name="panel", repo_id="org/repo", path=str(tmp_path), weights_url=str(lead))
        vcf = pl.LazyFrame({
            "chrom": ["7", "1", "2"], "start": [100, 200, 300],
            "rsid": ["rs1", "rs2", "rs3"],
            "ref": ["A", "T", "C"],                       # rs1 here is an A/A reference-like record, no deletion
            "alt": ["G", "C", "G"],
            "genotype": [["A", "A"], ["C", "T"], ["G", "G"]],
        })
        out, _, _ = annotate_vcf_with_module_weights(vcf, "panel", tmp_path / "out.parquet", module_info=info)
        result = pl.read_parquet(out).filter(pl.col("module").is_not_null())
        # rs1 matched on rsID and letters alone and would read as two copies of the deletion; rs3 states no ref.
        assert sorted(result["rsid_panel"].to_list() if "rsid_panel" in result.columns else result["rsid"].to_list()) == ["rs2", "rs3"]
        assert "pathogenic" not in result["clin_sig"].to_list()

    @pytest.mark.parametrize(
        "vcf_ref,vcf_alt,mod_ref,mod_alt,ref_agrees",
        [
            # every real discard measured against `pathogenic` on a live sample...
            ("G", "A", "GTGTCT", "A", False),
            ("T", "C", "TT", "C", False),
            ("G", "T", "GC", "T", False),
            ("CGGCCCCCCA", "C", "CGG", "C", False),
            ("T", "C", "TG", "C", False),
            ("T", "C", "TAG", "C", False),
            # ...and the two it kept
            ("T", "C", "T", "C", True),
            ("AC", "A", "AC", "A", True),
        ],
    )
    def test_ref_equality_agrees_with_the_formats_allele_algebra(
        self, vcf_ref, vcf_alt, mod_ref, mod_alt, ref_agrees
    ):
        """Cheap `ref` equality must not disagree with `just_dna_format.alleles` on what it sees.

        One indel has several valid spellings, so comparing allele strings is the wrong test in
        general. It is the right test on the set this filter reaches — the genotype already
        matched, so a differing `ref` means the two records delete different numbers of bases,
        which `event_profile` calls a positive contradiction rather than a spelling difference.
        If that ever stops holding, this fails and the filter needs the real algebra.
        """
        from just_dna_format.alleles import event_profile, parsimony_reduce

        same_event = parsimony_reduce([vcf_ref, vcf_alt]) == parsimony_reduce([mod_ref, mod_alt])
        assert same_event is ref_agrees

        if not ref_agrees:
            vcf_profile = event_profile([vcf_ref, vcf_alt])
            mod_profile = event_profile([mod_ref, mod_alt])
            # a confident contradiction, never the "unknown" residual a reference would settle
            assert vcf_profile is not None and mod_profile is not None
            assert vcf_profile != mod_profile


def test_pharm_rows_for_one_call_come_out_in_their_identity_order(tmp_path):
    """Rows that tie on position, genotype, variant and evidence level differ by drug, category and
    annotation id: the format's `pharm_variants` row key. The pre-sink sort must reach it, or the
    streaming engine writes them in a different order on every run (seen on pharmgkb)."""
    from just_dna_pipelines.annotation.hf_logic import annotate_vcf_with_module_weights

    drugs = ["warfarin", "simvastatin", "clopidogrel", "atorvastatin"]
    categories = ["Toxicity", "Efficacy", "Dosage", "Efficacy"]
    lead = tmp_path / "pharm_variants.parquet"
    # Authored in reverse of the identity order, so an unordered tie shows up as authored order.
    pl.DataFrame({
        "rsid": ["rs1"] * 4, "chrom": ["1"] * 4, "start": [100] * 4, "ref": ["A"] * 4,
        "alts": ["G"] * 4, "genotype": ["A/G"] * 4, "variant_key": ["rs1"] * 4,
        "drug": drugs, "phenotype_category": categories,
        "annotation_id": ["4", "3", "2", "1"], "evidence_level": ["1A"] * 4,
    }, schema_overrides={"start": pl.UInt32}).write_parquet(lead)
    info = ModuleInfo(name="pgxtest", repo_id="local", path=str(tmp_path),
                      lead_table="pharm_variants", lead_url=str(lead))
    vcf = pl.DataFrame({
        "chrom": ["1"], "start": [100], "ref": ["A"], "alt": ["G"], "rsid": ["rs1"],
        "genotype": [["A", "G"]],
    }, schema_overrides={"start": pl.UInt32}).lazy()

    out, matched, _ = annotate_vcf_with_module_weights(vcf, "pgxtest", tmp_path / "out.parquet", module_info=info)
    rows = pl.read_parquet(out).filter(pl.col("drug").is_not_null())
    assert matched == 4
    expected = sorted(zip(drugs, categories, ["4", "3", "2", "1"]))
    assert list(zip(rows["drug"], rows["phenotype_category"], rows["annotation_id"])) == expected


class TestOneAbsenceWrittenTwice:
    """A module that reads one place as `G>T` and as `GA>TA,T`, and a file with a record for each (a cat's FGF5)."""

    @staticmethod
    def _matched(tmp_path, records, wide_alts=("TA", "T")):
        from just_dna_pipelines.annotation.hf_logic import annotate_vcf_with_module_weights

        lead = tmp_path / "weights.parquet"
        pl.DataFrame({
            "module": ["coat"] * 5, "chrom": ["B1"] * 5, "start": [100] * 5,
            "ref": ["G", "G", "G", "GA", "GA"],
            "alts": [["T"], ["T"], ["T"], list(wide_alts), list(wide_alts)],
            "genotype": [["G", "G"], ["G", "T"], ["T", "T"], ["GA", "GA"], ["G", "GA"]],
        }).write_parquet(lead)
        info = ModuleInfo(name="coat", repo_id="org/repo", path=str(tmp_path), weights_url=str(lead))
        vcf = pl.LazyFrame({
            "chrom": ["B1"] * len(records), "start": [100] * len(records), "ref": [r[0] for r in records],
            "alt": [r[1] for r in records], "genotype": [list(r[2]) for r in records],
        })
        out, count, _ = annotate_vcf_with_module_weights(vcf, "coat", tmp_path / "out.parquet", module_info=info)
        rows = pl.read_parquet(out)
        matched = rows.filter(pl.col("module").is_not_null())
        assert count == matched.height
        return sorted(tuple(g) for g in matched["genotype"].to_list()), rows

    def test_two_reference_records_of_one_place_are_one_result(self, tmp_path):
        found, _ = self._matched(tmp_path, [("G", "T", ("G", "G")), ("GA", "G", ("GA", "GA"))])
        assert found == [("GA", "GA")]

    def test_the_narrow_row_stays_when_it_is_the_only_one_or_says_something_else(self, tmp_path):
        assert self._matched(tmp_path, [("G", "T", ("G", "G"))])[0] == [("G", "G")]
        # a called change is never covered by a reference row
        assert self._matched(tmp_path, [("G", "T", ("G", "T")), ("GA", "G", ("GA", "GA"))])[0] == [("G", "T"), ("GA", "GA")]
        # another change that merely starts at the same base is a finding of its own
        both = [("G", "T", ("G", "G")), ("GA", "G", ("GA", "GA"))]
        assert self._matched(tmp_path, both, wide_alts=("G",))[0] == [("G", "G"), ("GA", "GA")]

    def test_another_record_at_the_place_is_not_dropped_with_it(self, tmp_path):
        _, rows = self._matched(tmp_path, [("G", "T", ("G", "G")), ("GA", "G", ("GA", "GA")), ("G", "C", ("C", "G"))])
        assert ("G", "C", ["C", "G"]) in rows.select("ref", "alt", "genotype").rows()
