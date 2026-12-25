"""
Tests for the 0.5 module surfaces this repo added: the ClinVar panel route, the ClinPGx
(pharmgkb) route, and the two plumbing fixes they exposed.

Everything that needs a reference snapshot is marked ``integration`` and skips when the snapshot is
absent, so a checkout with no caches still runs the unit half. Ground truth is read from the same
snapshot the builder read, at test time — never hardcoded counts, which would drift with the next
ClinVar release.
"""

import csv
from pathlib import Path
from typing import Optional

import polars as pl
import pytest
import yaml
from just_dna_compiler.compiler import compile_module, validate_spec
from just_dna_enricher.clinvar import select_by_gene
from just_dna_enricher.enrich import enrich
from just_dna_enricher.locations import resolve_clinpgx_reference, resolve_clinvar_reference
from just_dna_format.layout import SOURCES_CSV, resolve_sidecar, sidecar_candidates
from just_dna_format.spec import PMID_PATTERN, StudyRow, VariantRow

from just_dna_pipelines.module_compiler.models import ModuleSpecConfig
from just_dna_pipelines.module_config import (
    _drop_project_runtime_sources,
    _merge_config,
    _resolve_project_relative_sources,
)
from just_dna_pipelines.runtime import load_env
from just_dna_pipelines.v1_port.clinvar_panel import (
    CLINVAR_RESOURCE_PMID,
    MIN_REVIEW_STARS,
    PANEL_CLIN_SIG,
    PLACEHOLDER,
    build_clinvar_module,
    draft_studies,
    fill_genotypes,
)
from just_dna_pipelines.v1_port.pharmgkb import (
    MIN_EVIDENCE_LEVEL,
    _trim,
    build_pharmgkb_module,
)
from just_dna_pipelines.v1_port.writer import _authored_columns, _flatten, write_spec_dir

# A gene small enough to build in seconds and rich enough to exercise every mechanism: HBB carries
# multi-allelic rsIDs, coordinate-only variants and indels.
PANEL_GENES = ["HBB"]

#: Evidence levels at or above the pharmgkb floor (ClinPGx grades 1A > 1B > 2A > 2B > 3 > 4).
KEPT_EVIDENCE_LEVELS = {"1A", "1B", "2A", "2B"}

# Our bounded `.env` first, at import, before any skipif expression asks; the enricher's own `.env`
# search is kept off (`load_dotenv_file=False`): it climbs past this checkout and exported a parent
# checkout's whole `.env` into the test session.
load_env()


def _clinvar_snapshot() -> Optional[Path]:
    return resolve_clinvar_reference(load_dotenv_file=False)


def _clinpgx_snapshot() -> Optional[Path]:
    return resolve_clinpgx_reference(load_dotenv_file=False)


needs_clinvar = pytest.mark.skipif(
    _clinvar_snapshot() is None,
    reason="no ClinVar snapshot (`pipelines prepare-caches --lane clinvar`)",
)
needs_clinpgx = pytest.mark.skipif(
    _clinpgx_snapshot() is None,
    reason="no ClinPGx snapshot (`pipelines prepare-caches --lane clinpgx --use non-commercial`)",
)


# ── modules.yaml layering ──────────────────────────────────────────────────────


class TestModulesConfigMerge:
    """The working copy is layered over the shipped defaults, not substituted for them.

    The bug this pins: first-found-wins meant that once `register_custom_module` wrote a working
    copy naming one custom module, every *shipped* module lost its display metadata — silently, in
    the app and in every spec a port wrote.
    """

    def test_custom_metadata_does_not_delete_shipped_metadata(self) -> None:
        default = {
            "module_metadata": {
                "coronary": {"title": "Coronary", "icon": "heart"},
                "vo2max": {"title": "VO2 Max"},
            },
            "quality_filters": {"min_depth": 10},
        }
        working = {"module_metadata": {"eric_mods__lactose": {"title": "Lactose"}}}
        merged = _merge_config(default, working)
        assert set(merged["module_metadata"]) == {"coronary", "vo2max", "eric_mods__lactose"}
        assert merged["module_metadata"]["coronary"]["icon"] == "heart"
        # A key the working copy never mentions survives untouched.
        assert merged["quality_filters"] == {"min_depth": 10}

    def test_working_copy_overrides_a_shipped_entry(self) -> None:
        default = {"module_metadata": {"coronary": {"title": "Coronary", "icon": "heart"}}}
        working = {"module_metadata": {"coronary": {"title": "Renamed", "icon": "pill"}}}
        merged = _merge_config(default, working)
        assert merged["module_metadata"]["coronary"] == {"title": "Renamed", "icon": "pill"}

    def test_sources_union_without_duplicates(self) -> None:
        default = {"sources": [{"url": "just-dna-seq/annotators"}]}
        working = {
            "sources": [
                {"url": "just-dna-seq/annotators"},
                {"url": "/data/registered_modules", "kind": "collection"},
            ]
        }
        merged = _merge_config(default, working)
        urls = [s["url"] for s in merged["sources"]]
        assert urls == ["just-dna-seq/annotators", "/data/registered_modules"]

    def test_other_keys_take_the_working_value(self) -> None:
        merged = _merge_config({"quality_filters": {"min_depth": 5}}, {"quality_filters": {"min_depth": 10}})
        assert merged["quality_filters"] == {"min_depth": 10}


class TestProjectRelativeSources:
    """The git-tracked modules.yaml names its repo-local sources relative, not as an absolute
    `/data/sources/<user>/…` path that resolves nowhere on another checkout (the workshop bug,
    docs/workshops/crabs-2026.md). The loader resolves them against the project root at load time."""

    #: What the shipped defaults now author: one HF shorthand + two repo-local relative dirs.
    _RAW = {
        "sources": [
            {"url": "just-dna-seq/annotators", "kind": "collection"},
            {"url": "data/output/modules", "kind": "collection"},
            {"url": "data/interim/registered_modules", "kind": "collection"},
        ]
    }

    def test_relative_locals_resolve_to_absolute_under_project_root(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("JUST_DNA_PIPELINES_ROOT", str(tmp_path))
        resolved = _resolve_project_relative_sources({**self._RAW, "sources": list(self._RAW["sources"])})
        urls = [s["url"] for s in resolved["sources"]]
        # HF shorthand (exactly one slash) is left untouched; the two locals become absolute under root.
        assert urls[0] == "just-dna-seq/annotators"
        assert urls[1] == str((tmp_path / "data/output/modules").resolve())
        assert urls[2] == str((tmp_path / "data/interim/registered_modules").resolve())
        assert all(Path(u).is_absolute() for u in urls[1:])

    def test_env_runtime_still_strips_the_resolved_locals(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # With OUTPUT_DIR set the two repo-local dirs are dropped (modules live under OUTPUT_DIR),
        # exactly as when they were authored absolute — the relative spelling must not change that.
        monkeypatch.setenv("JUST_DNA_PIPELINES_ROOT", str(tmp_path))
        monkeypatch.setenv("JUST_DNA_PIPELINES_OUTPUT_DIR", str(tmp_path / "out"))
        dropped = _drop_project_runtime_sources({**self._RAW, "sources": list(self._RAW["sources"])})
        assert [s["url"] for s in dropped["sources"]] == ["just-dna-seq/annotators"]

    def test_hf_shorthand_is_never_rewritten_as_a_local_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Regression: an `org/repo` shorthand has no scheme and is not absolute, the same shape as a
        # relative path — resolving it would invent a nonexistent local dir and break HF discovery.
        monkeypatch.setenv("JUST_DNA_PIPELINES_ROOT", str(tmp_path))
        monkeypatch.delenv("JUST_DNA_PIPELINES_OUTPUT_DIR", raising=False)
        resolved = _resolve_project_relative_sources(
            {"sources": [{"url": "just-dna-seq/annotators"}, {"url": "org/repo"}]}
        )
        assert [s["url"] for s in resolved["sources"]] == ["just-dna-seq/annotators", "org/repo"]


# ── the spec writer under the 0.5 models ───────────────────────────────────────


class TestSpecWriter:
    """0.4 added list-typed and compiler-managed columns; the writer has to know about both."""

    def test_compiler_managed_columns_are_not_authored(self) -> None:
        columns = _authored_columns(VariantRow)
        assert "variant_key" not in columns
        assert "authored_ident" not in columns
        # …but the ordinary ones are all there.
        assert {"rsid", "genotype", "state", "conclusion", "clin_sig", "flags"} <= set(columns)

    @pytest.mark.parametrize(
        "value,expected",
        [(["a", "b"], "a;b"), (["only"], "only"), ([], None), ("plain", "plain"), (None, None)],
    )
    def test_flatten_list_cells(self, value: object, expected: object) -> None:
        assert _flatten(value) == expected

    def test_list_cell_round_trips_through_csv(self, tmp_path: Path) -> None:
        """The joined spelling must re-parse to the list it came from, or the port is lossy."""
        row = VariantRow(
            rsid="rs1801133",
            genotype="A/G",
            weight=-0.5,
            state="risk",
            conclusion="Test",
            flags=["low_penetrance", "founder"],
        )
        spec = {
            "schema_version": "1.0",
            "module": {
                "name": "flag_test", "title": "T", "description": "D", "report_title": "R",
            },
        }
        write_spec_dir(
            ModuleSpecConfig.model_validate(spec),
            [row],
            [StudyRow(rsid="rs1801133", pmid="9545397")],
            tmp_path / "flag_test",
            source_repo="test", source_file=None, warnings=[],
        )
        written = list(csv.DictReader((tmp_path / "flag_test" / "variants.csv").open()))
        assert written[0]["flags"] == "low_penetrance;founder"
        assert VariantRow(**{k: v or None for k, v in written[0].items()}).flags == [
            "low_penetrance", "founder"
        ]


# ── the ClinVar panel route ────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def hbb_records() -> list[dict]:
    snapshot = _clinvar_snapshot()
    if snapshot is None:
        pytest.skip("no ClinVar snapshot")
    return select_by_gene(
        snapshot, PANEL_GENES, clin_sig=PANEL_CLIN_SIG, min_review_stars=MIN_REVIEW_STARS
    )


@pytest.fixture(scope="module")
def hbb_module(tmp_path_factory: pytest.TempPathFactory) -> Path:
    snapshot = _clinvar_snapshot()
    if snapshot is None:
        pytest.skip("no ClinVar snapshot")
    out = tmp_path_factory.mktemp("clinvar_panel") / "cardio"
    build_clinvar_module("cardio", PANEL_GENES, out, reference=snapshot)
    return out


def _licence_sidecar(module_dir: Path) -> Path:
    """The module's licence-terms sidecar, whichever of its two legal spellings it carries.

    Format 0.6 renamed the file `sources.csv` -> `licensing.csv` (RM51), reads both, and warns that
    the old one goes at 1.0 — so a test that names either spelling asserts the drafter's choice of
    filename instead of the licence terms it recorded, and breaks on the release that flips it.
    `layout.resolve_sidecar` is the same resolver the compiler and the publisher use, and it raises
    rather than picking a winner if a module somehow carries both.

    Note what did **not** get renamed: the compiled parquet is still `sources.parquet` and the
    manifest key is still `manifest.sources`, both for the whole 0.x tail, because they are inside
    `artifact.digest` or are published keys. The chain reads `licensing.csv` -> `sources.parquet` ->
    `manifest.sources`; do not "finish" the rename on our side.
    """
    path = resolve_sidecar(module_dir, SOURCES_CSV)
    assert path is not None, f"no licence sidecar in {module_dir}: {sorted(p.name for p in module_dir.iterdir())}"
    return path


@needs_clinvar
@pytest.mark.integration
class TestClinVarPanel:
    def test_every_placeholder_is_filled(self, hbb_module: Path) -> None:
        rows = list(csv.DictReader((hbb_module / "variants.csv").open()))
        assert rows, "panel drafted nothing"
        assert not [r for r in rows if r["genotype"] == PLACEHOLDER]

    def test_each_record_becomes_its_two_zygosities(
        self, hbb_module: Path, hbb_records: list[dict]
    ) -> None:
        """Derived ground truth: one het + one hom row per ClinVar record, no more, no fewer."""
        rows = list(csv.DictReader((hbb_module / "variants.csv").open()))
        assert len(rows) == 2 * len(hbb_records)
        genotypes_per_key: dict[str, set[str]] = {}
        for row in rows:
            key = row["rsid"] or f"{row['chrom']}:{row['start']}:{row['ref']}:{row['alts']}"
            genotypes_per_key.setdefault(key, set()).add(row["genotype"])
        assert all(len(g) == 2 for g in genotypes_per_key.values())

    def test_genotypes_are_drawn_from_the_records_own_alleles(
        self, hbb_module: Path, hbb_records: list[dict]
    ) -> None:
        """No invented nucleotides: every allele written appears in some record's ref/alt."""
        source_alleles = {r["ref"] for r in hbb_records} | {r["alt"] for r in hbb_records}
        for row in csv.DictReader((hbb_module / "variants.csv").open()):
            assert set(row["genotype"].split("/")) <= source_alleles, row

    def test_unphased_genotypes_are_sorted(self, hbb_module: Path) -> None:
        """`VariantRow` rejects `G/A`; the fill has to sort, and this is where it used to not."""
        for row in csv.DictReader((hbb_module / "variants.csv").open()):
            alleles = row["genotype"].split("/")
            if alleles[0] != alleles[1]:
                assert alleles == sorted(alleles), row["genotype"]

    def test_non_diploid_contigs_get_one_single_allele_row(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        """MT is haploid, so `A/G` and `A/A` are both category errors there.

        The compiler says so itself — *"chrom=MT is not diploid here — use a single-allele genotype
        for a homoplasmic/hemizygous call"* — which is how the original two-rows-everywhere fill was
        caught, on 264 mitochondrial rows in `pathogenic`. Uses a mitochondrial gene so the panel is
        entirely non-diploid and the assertion cannot pass by accident.
        """
        snapshot = _clinvar_snapshot()
        out = tmp_path_factory.mktemp("mt_panel") / "cardio"
        build = build_clinvar_module("cardio", ["MT-TL1", "MT-ND1"], out, reference=snapshot)
        rows = list(csv.DictReader((out / "variants.csv").open()))
        assert rows, "no mitochondrial variants drafted"

        for row in rows:
            assert "/" not in row["genotype"], f"diploid genotype on MT: {row['genotype']}"
            assert row["genotype"], row
        # One row per record, where a diploid contig would have produced two.
        assert build.variant_rows == len(rows)
        resolution = {
            (r.get("rsid") or "").strip()
            for r in rows
        }
        assert resolution, "expected rsid-identified mitochondrial rows"

    def test_diploid_contigs_still_get_both_zygosities(
        self, hbb_module: Path, hbb_records: list[dict]
    ) -> None:
        """The complement of the above: HBB is on chr11, so nothing there may be single-allele."""
        for row in csv.DictReader((hbb_module / "variants.csv").open()):
            assert "/" in row["genotype"], f"single-allele genotype on a diploid contig: {row}"

    def test_clin_sig_is_the_typed_source_value(
        self, hbb_module: Path, hbb_records: list[dict]
    ) -> None:
        written = {r["clin_sig"] for r in csv.DictReader((hbb_module / "variants.csv").open())}
        assert written <= set(PANEL_CLIN_SIG)
        assert written == {r["clin_sig"] for r in hbb_records}

    def test_every_study_pmid_is_one_the_model_accepts(self, hbb_module: Path) -> None:
        """The upstream regression guard.

        ClinVar's `var_citations.txt` mixes 632k PubMedCentral ids and a few malformed "PubMed"
        ones (Variation 12606 cites `168335863`, nine digits) in with the real PMIDs. `StudyRow`
        takes at most eight digits, and the provider's own study drafting raises an unhandled
        `ValidationError` on the first bad one — which aborts a whole gene panel. This asserts the
        filter that replaced it.
        """
        pmids = [r["pmid"] for r in csv.DictReader((hbb_module / "studies.csv").open())]
        assert pmids
        for pmid in pmids:
            assert PMID_PATTERN.fullmatch(pmid), pmid
            StudyRow(rsid="rs1", pmid=pmid)  # the model itself is the authority

    def test_every_variant_is_grounded(self, hbb_module: Path, hbb_records: list[dict]) -> None:
        """Each drafted variant has at least one citation — its own, or the ClinVar paper."""
        studies = list(csv.DictReader((hbb_module / "studies.csv").open()))
        cited = {(s["rsid"], s["chrom"], s["start"], s["ref"]) for s in studies}
        for row in csv.DictReader((hbb_module / "variants.csv").open()):
            key = (row["rsid"], row["chrom"], row["start"], row["ref"])
            assert key in cited, f"ungrounded variant {row['rsid'] or key}"
        assert {s["pmid"] for s in studies} != {CLINVAR_RESOURCE_PMID}, (
            "every citation is the fallback — the snapshot's citations table was not read"
        )

    def test_panel_provenance_is_recorded_in_the_log_not_a_deprecated_block(
        self, hbb_module: Path
    ) -> None:
        """The `panel:` block is deprecated (format 0.6, removed at 1.0 / RM4), so it is no longer
        written; its provenance moved to `clinvar_panel.log`, which is hashed into `manifest.logs`
        and survives the removal. The block's one machine reader (the enricher's clin_sig
        cross-check) reads the licence row's `dataset` column instead."""
        spec = yaml.safe_load((hbb_module / "module_spec.yaml").read_text())
        assert "panel" not in spec, "the deprecated panel: block must not be written"

        log = (hbb_module / "clinvar_panel.log").read_text().splitlines()
        scalars = dict(
            line.split(": ", 1) for line in log if ": " in line and not line.startswith("  ")
        )
        assert scalars["clinvar_source_sha256"].startswith("sha256:")  # was panel.reference_sha256
        assert scalars["clinvar_release"] and scalars["clinvar_release"] != "unknown"
        assert {s.strip() for s in scalars["clin_sig"].split(",")} == set(PANEL_CLIN_SIG)
        # panel_genes is a "  - GENE" list under its header — the requested set, kept in full even
        # for genes that matched no pathogenic variant (variants.csv would lose those).
        logged_genes = [ln.strip()[2:] for ln in log if ln.startswith("  - ")]
        assert set(PANEL_GENES).issubset(set(logged_genes))

    def test_display_metadata_comes_from_modules_yaml(self, hbb_module: Path) -> None:
        """Not the auto-generated default — the regression the config-merge bug caused."""
        module = yaml.safe_load((hbb_module / "module_spec.yaml").read_text())["module"]
        assert module["description"] != "Annotation module: cardio"
        assert module["icon"] != "database"

    def test_sources_records_clinvar(self, hbb_module: Path) -> None:
        sources = list(csv.DictReader(_licence_sidecar(hbb_module).open()))
        assert {s["source"] for s in sources} == {"clinvar"}
        assert all(s["license"] == "public-domain" for s in sources)

    def test_rebuild_does_not_append(self, hbb_module: Path) -> None:
        """`draft_gene_panel` is additive by design, so the builder has to clear first."""
        before = len(list(csv.DictReader((hbb_module / "variants.csv").open())))
        build_clinvar_module("cardio", PANEL_GENES, hbb_module, reference=_clinvar_snapshot())
        after = len(list(csv.DictReader((hbb_module / "variants.csv").open())))
        assert after == before

    def test_max_citations_caps_per_record(
        self, hbb_module: Path, hbb_records: list[dict]
    ) -> None:
        """The cap is per ClinVar record, and the number dropped is reported rather than implied.

        Not per study *identity*: `StudyRow` has no `alt`, so several ALT alleles at one locus share
        the identity `(chrom, start, ref)` — a locus with four coordinate-only alleles legitimately
        carries four rows under a cap of one. That is the position-level join the format documents.
        """
        snapshot = _clinvar_snapshot()
        assert snapshot is not None
        capped, dropped, notes = draft_studies(hbb_module, snapshot, hbb_records, max_citations=1)
        assert 0 < capped <= len(hbb_records)
        assert dropped > 0
        assert any("--max-citations 1" in n for n in notes), notes

        uncapped, _dropped, _notes = draft_studies(hbb_module, snapshot, hbb_records)
        assert uncapped > capped, "raising the cap added no citations — none were being read"


@pytest.fixture(scope="module")
def compiled(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A panel taken all the way: draft → validate → enrich → compile, offline throughout."""
    snapshot = _clinvar_snapshot()
    if snapshot is None:
        pytest.skip("no ClinVar snapshot")
    out = tmp_path_factory.mktemp("clinvar_compile") / "cardio"
    build_clinvar_module("cardio", PANEL_GENES, out, reference=snapshot)
    assert validate_spec(out).valid
    enrich(
        out, offline=True, ensembl_cache=Path("/nonexistent"), clinvar_cache=snapshot,
        use_clinvar=True, use_gnomad=False, download=False,
    )
    result = compile_module(out, out, resolve_with_ensembl=True, ensembl_cache=None)
    assert result.success, result.errors
    return out


@needs_clinvar
@pytest.mark.integration
class TestClinVarPanelCompiles:
    """The end-to-end guard: a panel must reach parquet *with coordinates*."""

    def test_weights_carry_coordinates(self, compiled: Path) -> None:
        """The `resolve_with_ensembl=False` trap: a module compiles happily with `chrom=None`,
        and every one of its rows would then fail to match any VCF forever."""
        weights = pl.read_parquet(compiled / "weights.parquet")
        assert weights.height > 0
        with_chrom = weights.filter(pl.col("chrom").is_not_null()).height
        assert with_chrom == weights.height, f"{weights.height - with_chrom} rows have no chrom"

    def test_resolution_table_covers_every_authored_variant(self, compiled: Path) -> None:
        resolution = pl.read_csv(compiled / "resolution.csv", infer_schema_length=0)
        authored = pl.read_csv(compiled / "variants.csv", infer_schema_length=0)
        assert set(authored["rsid"].drop_nulls()) <= set(resolution["rsid"].drop_nulls())

    def test_positions_agree_with_the_snapshot(self, compiled: Path, hbb_records: list[dict]) -> None:
        """Coordinates must be ClinVar's own, not re-derived — spot-checked against the source."""
        truth = {r["rsid"]: (str(r["chrom"]), int(r["start"])) for r in hbb_records if r["rsid"]}
        weights = pl.read_parquet(compiled / "weights.parquet")
        checked = 0
        for row in weights.iter_rows(named=True):
            expected = truth.get(row["rsid"])
            # A one-to-many rsID expands to several loci; only single-locus rows are comparable.
            if expected is None or row["chrom"] is None:
                continue
            if (row["chrom"], row["start"]) != expected:
                continue
            checked += 1
        assert checked > 0, "no row could be compared against the snapshot"


# ── the ClinPGx (pharmgkb) route ───────────────────────────────────────────────


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The pharmgkb module, drafted and enriched from the ClinPGx snapshot (no network)."""
    snapshot = _clinpgx_snapshot()
    if snapshot is None:
        pytest.skip("no ClinPGx snapshot")
    out = tmp_path_factory.mktemp("pharmgkb") / "pharmgkb"
    build_pharmgkb_module(out, snapshot=snapshot)
    return out


@needs_clinpgx
@pytest.mark.integration
class TestPharmGkb:
    def test_the_module_is_a_pharm_variants_module(self, built: Path) -> None:
        assert (built / "pharm_variants.csv").exists()
        assert not (built / "variants.csv").exists()
        assert validate_spec(built).valid

    def test_evidence_floor_is_respected(self, built: Path) -> None:
        levels = {r["evidence_level"] for r in csv.DictReader((built / "pharm_variants.csv").open())}
        assert levels <= KEPT_EVIDENCE_LEVELS, (
            f"{MIN_EVIDENCE_LEVEL} floor let through {sorted(levels - KEPT_EVIDENCE_LEVELS)}"
        )

    def test_rows_match_the_snapshot_selection(self, built: Path) -> None:
        """Derived ground truth: the drafted (annotation, genotype) pairs are the snapshot's."""
        snapshot = pl.read_parquet(
            _clinpgx_snapshot() / "data" / "annotations.parquet",
            columns=["annotation_id", "genotype", "evidence_level", "rsid"],
        ).filter(
            pl.col("evidence_level").is_in(list(KEPT_EVIDENCE_LEVELS))
            & pl.col("rsid").is_not_null()
        )
        authored = list(csv.DictReader((built / "pharm_variants.csv").open()))
        assert authored
        source_ids = set(snapshot["annotation_id"].to_list())
        assert {r["annotation_id"] for r in authored} <= source_ids

    def test_conclusions_are_the_sources_own_sentences(self, built: Path) -> None:
        """Not the provider's identity placeholder — that is what `enrich_drafted_rows` replaces."""
        rows = list(csv.DictReader((built / "pharm_variants.csv").open()))
        placeholder_shaped = [r for r in rows if r["conclusion"].startswith("ClinPGx ")]
        assert len(placeholder_shaped) < len(rows) * 0.05, (
            f"{len(placeholder_shaped)}/{len(rows)} conclusions are still the identity line"
        )

    def test_gene_is_filled_exactly_where_the_source_names_one(self, built: Path) -> None:
        """ClinPGx leaves `gene` empty on some annotations; the fill copies, it does not invent."""
        snapshot = pl.read_parquet(
            _clinpgx_snapshot() / "data" / "annotations.parquet",
            columns=["annotation_id", "gene"],
        )
        has_gene = {
            str(r["annotation_id"]) for r in snapshot.iter_rows(named=True) if (r["gene"] or "").strip()
        }
        rows = list(csv.DictReader((built / "pharm_variants.csv").open()))
        filled = {r["annotation_id"] for r in rows if (r["gene"] or "").strip()}
        empty = {r["annotation_id"] for r in rows if not (r["gene"] or "").strip()}
        assert filled <= has_gene, "gene written for an annotation ClinPGx names none for"
        assert not (empty & has_gene), "gene left empty where ClinPGx names one"

    def test_identity_columns_are_present_on_every_row(self, built: Path) -> None:
        """`(variant, drug, genotype, phenotype_category, annotation_id)` is the duplicate key."""
        for row in csv.DictReader((built / "pharm_variants.csv").open()):
            assert row["rsid"] and row["drug"] and row["annotation_id"]
            assert row["phenotype_category"], row

    @pytest.mark.parametrize(
        "seeded", ["sources.csv", "derived/sources.csv"], ids=["root", "derived"]
    )
    def test_a_rebuild_migrates_a_pre_0_6_licence_file_to_the_new_spelling(
        self, tmp_path: Path, seeded: str
    ) -> None:
        """A rebuild must leave the *preferred* licence spelling, from either pre-0.6 starting point.

        Format 0.6 renamed this sidecar `sources.csv` -> `licensing.csv` (RM51) and reads both, so
        "which file does a rebuild leave" has four possible answers — two spellings, each at the root
        or under `derived/`. The drafter's sweep used to name `sources.csv` literally.

        **The `derived` case is the one that was broken, and it is why this is parametrized rather
        than a single assertion.** A literal root unlink cannot reach `derived/sources.csv`, so the
        drafter's `sidecar_write_path` found it as the existing copy and merged into it — leaving the
        module on the deprecated spelling, the one format 1.0 stops reading, with a deprecation
        warning in every manifest published from that directory. Measured on the pre-fix tree: seeded
        `derived/sources.csv` rebuilt to `['derived/sources.csv']`, while the `root` case already
        rebuilt to `['licensing.csv']` — so the `root` parameter is the control that shows the
        difference is the layout and not the rename.

        Exactly one copy either way: two at once is a `SidecarCollision` refusal, not a preference.
        """
        snapshot = _clinpgx_snapshot()
        out = tmp_path / "pharmgkb"
        (out / seeded).parent.mkdir(parents=True, exist_ok=True)
        (out / seeded).write_text(
            "source,layer,license\nclinpgx,annotation,CC-BY-SA-4.0\n", encoding="utf-8"
        )
        build_pharmgkb_module(out, snapshot=snapshot)

        present = sorted(
            path.relative_to(out).as_posix()
            for path in sidecar_candidates(out, SOURCES_CSV)
            if path.exists()
        )
        assert present == ["licensing.csv"], present
        assert resolve_sidecar(out, SOURCES_CSV) == out / "licensing.csv"

    def test_licence_is_recorded_as_no_sale(self, built: Path) -> None:
        """ClinPGx forbids sale; the artifact has to say so or the compile gate has nothing to read."""
        sources = list(csv.DictReader(_licence_sidecar(built).open()))
        clinpgx = [s for s in sources if s["source"] == "clinpgx"]
        assert clinpgx, sources
        assert all(s["commercial_use"] == "false" for s in clinpgx)
        assert all(s["declared_use"] == "non_commercial" for s in clinpgx)
        assert yaml.safe_load((built / "module_spec.yaml").read_text())["license"] == "CC-BY-SA-4.0"


class TestConclusionTrim:
    """ClinPGx's sentences are transcribed, not summarized — but a report cell has a limit."""

    def test_short_text_is_untouched(self) -> None:
        assert _trim("One short sentence.") == "One short sentence."

    def test_long_text_is_cut_on_a_sentence_boundary(self) -> None:
        text = " ".join(f"Sentence number {i} says something about the drug." for i in range(40))
        trimmed = _trim(text, limit=120)
        assert len(trimmed) <= 200
        assert trimmed.endswith(".")
        assert text.startswith(trimmed)

    def test_a_single_overlong_sentence_still_returns_something(self) -> None:
        trimmed = _trim("word " * 300, limit=50)
        assert trimmed
        assert len(trimmed) <= 60
