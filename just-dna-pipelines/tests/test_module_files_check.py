"""Whether a module's files match its own manifest, and what the report says when they do not (RM7).

The modules are real compiled artifacts (the vendored phenotype specs, compiled at test time), so the
hashes and the digest are the compiler's own. Desk #92's default is built: a mismatch is a warning on
the module, at the top of its section and in "Modules in this report", and its results still show.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import polars as pl
import pytest
from just_dna_format.manifest import MARKETPLACE_COMPILED_BY

import phenotype_fixtures
from phenotype_fixtures import compile_fixture, probe_local
from test_phenotype_report import _card, _run

from just_dna_pipelines.annotation.hf_modules import ModuleInfo, check_module_files, module_source
from just_dna_pipelines.annotation import report_logic
from just_dna_pipelines.annotation.report_logic import report_environment
from just_dna_pipelines.annotation.report_logic import TABLE_PREVIEW_ROWS, builds_differ, generate_longevity_report, texts_of_another_build

MODULE = "hfe_compound_het"
# The two sites test_phenotype_report reads as a phased C282Y / H63D pair.
HFE_RECORDS = [("6", 26092913, "G", "A", "0|1", 26090951), ("6", 26090951, "C", "G", "1|0", 26090951)]


@pytest.fixture(scope="module")
def compiled(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return compile_fixture(MODULE, tmp_path_factory.mktemp("compiled") / MODULE)


def _copy(compiled: Path, tmp_path: Path) -> Path:
    target = tmp_path / MODULE
    shutil.copytree(compiled, target)
    return target


def _manifest(module_dir: Path) -> dict:
    return json.loads((module_dir / "manifest.json").read_text(encoding="utf-8"))


def _write_manifest(module_dir: Path, manifest: dict) -> None:
    (module_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def _artifact_names(module_dir: Path) -> list[str]:
    return [entry["name"] for entry in _manifest(module_dir)["artifact"]["files"]]


def _as_catalog_install(module_dir: Path, compiled_by: str | None) -> None:
    """What a registry download carries: the server's `published_at`, and its `compiled_by` stamp."""
    manifest = _manifest(module_dir)
    manifest["published_at"] = "2026-11-26T00:00:00Z"
    manifest.setdefault("compilation", {})["compiled_by"] = compiled_by
    _write_manifest(module_dir, manifest)


class TestCheckModuleFiles:
    def test_a_fresh_local_compile_matches(self, compiled: Path) -> None:
        info = probe_local(compiled, MODULE)
        assert module_source(info) == "local"
        assert check_module_files(info) == (True, "")

    @pytest.mark.parametrize("damage", ["appended", "truncated", "missing"])
    def test_every_artifact_file_is_checked(self, compiled: Path, tmp_path: Path, damage: str) -> None:
        names = _artifact_names(compiled)
        assert len(names) > 1
        for index, name in enumerate(names):
            module_dir = _copy(compiled, tmp_path / f"{damage}{index}")
            path = module_dir / name
            if damage == "appended":
                path.write_bytes(path.read_bytes() + b"\x00")
            elif damage == "truncated":
                path.write_bytes(path.read_bytes()[:-1])
            else:
                path.unlink()
            ok, reason = check_module_files(probe_local(module_dir, MODULE))
            assert ok is False, name
            assert name in reason

    def test_a_manifest_whose_digest_was_edited_does_not_match(self, compiled: Path, tmp_path: Path) -> None:
        module_dir = _copy(compiled, tmp_path)
        manifest = _manifest(module_dir)
        digest = manifest["artifact"]["digest"]
        manifest["artifact"]["digest"] = digest[:-1] + ("0" if digest[-1] != "0" else "1")
        _write_manifest(module_dir, manifest)
        ok, reason = check_module_files(probe_local(module_dir, MODULE))
        assert ok is False and "digest" in reason

    def test_a_catalog_install_must_say_the_registry_compiled_it(self, compiled: Path, tmp_path: Path) -> None:
        unstamped = _copy(compiled, tmp_path / "unstamped")
        _as_catalog_install(unstamped, None)
        info = probe_local(unstamped, MODULE)
        assert module_source(info) == "catalog"
        ok, reason = check_module_files(info)
        assert ok is False and "compiled_by" in reason

        stamped = _copy(compiled, tmp_path / "stamped")
        _as_catalog_install(stamped, MARKETPLACE_COMPILED_BY)
        info = probe_local(stamped, MODULE)
        assert module_source(info) == "catalog"
        assert check_module_files(info) == (True, "")

    def test_a_remote_module_is_not_checked(self) -> None:
        info = ModuleInfo(name="m", repo_id="org/repo", path="data/m",
                          lead_url="hf://datasets/org/repo/data/m/weights.parquet")
        ok, reason = check_module_files(info)
        assert ok is None and reason
        assert check_module_files(None)[0] is None

    def test_no_manifest_or_an_unreadable_one_is_not_checked(self, compiled: Path, tmp_path: Path) -> None:
        module_dir = _copy(compiled, tmp_path / "unreadable")
        info = probe_local(module_dir, MODULE)
        (module_dir / "manifest.json").write_text("{not json", encoding="utf-8")
        ok, reason = check_module_files(info)
        assert ok is None and "could not be read" in reason
        (module_dir / "manifest.json").unlink()
        ok, reason = check_module_files(info)
        assert ok is None and "no manifest.json" in reason


class TestTheReport:
    def test_an_intact_module_says_its_files_match_and_shows_no_warning(self, tmp_path, monkeypatch) -> None:
        html = _run(tmp_path, monkeypatch, [MODULE], HFE_RECORDS)
        assert "Files match" in html
        assert 'class="files-mismatch"' not in html

    def test_a_mismatch_warns_at_the_top_of_the_section_and_the_results_still_show(
        self, tmp_path, monkeypatch, compiled: Path
    ) -> None:
        # `_run` compiles into tmp_path/compiled/<module> unless the directory is already there; a
        # declared hash that no longer fits its file stands in for an edited file, and keeps the
        # parquet readable so the run can go on.
        module_dir = tmp_path / "compiled" / MODULE
        shutil.copytree(compiled, module_dir)
        manifest = _manifest(module_dir)
        manifest["artifact"]["files"][-1]["sha256"] = "sha256:" + "0" * 64
        _write_manifest(module_dir, manifest)
        monkeypatch.setattr("test_phenotype_report.compile_fixture", lambda name, out: out)

        html = _run(tmp_path, monkeypatch, [MODULE], HFE_RECORDS)

        section = html[html.index(f'id="module-{MODULE}"'):]
        warning = section.index('class="files-mismatch"')
        assert warning < section.index("<article", 1), "the warning comes before the results"
        assert "This module's files do not match its own fingerprint." in section
        assert manifest["artifact"]["files"][-1]["name"] in section[warning:]
        assert "Files do not match the module's fingerprint" in html
        # Warn and go on: the call is still made and shown.
        assert "One C282Y and one H63D change, on different copies" in _card(html, "HFE")


def _render(**context) -> str:
    ctx = {
        "report_title": "t", "report_description": "d", "preview_row_limit": TABLE_PREVIEW_ROWS,
        "user_name": "t", "sample_name": "s", "longevity": None, "other_modules": [],
        "pgx_modules": [], "phenotype_modules": [], "credits": [], "module_provenance": [],
        "module_exclusions": [], "module_display_names": {},
    }
    ctx.update(context)
    return report_environment().get_template("longevity_report.html.j2").render(**ctx)


def _provenance_row(name: str, files_match: bool | None, files_check: str = "") -> dict:
    return {"name": name, "display_name": name.title(), "version": "1.0.0", "digest": "sha256:ab",
            "digest_short": "ab", "lead_table": "weights", "weighting": "", "source_url": "",
            "files_match": files_match, "files_check": files_check}


@pytest.mark.parametrize(
    ("files_match", "label"),
    [(True, "Files match"), (False, "Files do not match the module's fingerprint"), (None, "Files not checked")],
)
def test_the_module_table_keeps_the_three_answers_apart(files_match: bool | None, label: str) -> None:
    html = _render(module_provenance=[_provenance_row("ünïcode_mod", files_match, "why")])
    assert label in html
    others = {"Files match", "Files do not match the module's fingerprint", "Files not checked"} - {label}
    assert not any(other in html for other in others)


@pytest.mark.parametrize("section", ["other_modules", "pgx_modules"])
def test_the_variant_and_drug_sections_carry_the_warning(section: str) -> None:
    mod = {"module_name": "m", "display_name": "M", "variants": [], "drugs": [],
           "summary": {"total_variants": 0, "directional": False, "weighted": False,
                       "total_positive": 0, "total_negative": 0, "total_weight": 0.0}}
    reason = "artifact hash mismatch for weights.parquet"
    html = _render(**{section: [mod]}, files_mismatch={"m": reason})
    start = html.index('id="module-m"')
    assert reason in html[start:html.index("</section>", start)]
    # No entry for the module, or no dict at all (a template caller from before RM7), means no warning.
    assert 'class="files-mismatch"' not in _render(**{section: [mod]}, files_mismatch={"other": reason})
    assert 'class="files-mismatch"' not in _render(**{section: [mod]})


def test_the_readme_is_named_by_the_publishers_hash_and_checked_against_the_file(tmp_path: Path) -> None:
    """Two downloads of one digest carried different READMEs (2026-12-24); the record must tell them apart."""
    import hashlib
    import json

    from just_dna_pipelines.annotation.hf_modules import module_readme_hash

    module = tmp_path / "m"
    module.mkdir()
    assert module_readme_hash(None) == (None, None)
    assert module_readme_hash(module) == (None, None)                       # no manifest
    (module / "README.md").write_text("# Bones\n\nFirst text.\n", encoding="utf-8")
    first = hashlib.sha256((module / "README.md").read_bytes()).hexdigest()
    (module / "manifest.json").write_text(json.dumps({"artifact": {"digest": "sha256:aa"}, "readme": None}))
    assert module_readme_hash(module) == (None, None)                       # a manifest that states none
    (module / "manifest.json").write_text(json.dumps(
        {"artifact": {"digest": "sha256:aa"}, "readme": {"name": "README.md", "sha256": f"sha256:{first}", "size": 22}}))
    assert module_readme_hash(module) == (first, True)
    # The same digest, another README: the recorded hash no longer matches the file read.
    (module / "README.md").write_text("# Bones\n\nWhole-sentence intros.\n", encoding="utf-8")
    assert module_readme_hash(module) == (first, False)
    (module / "README.md").unlink()
    assert module_readme_hash(module) == (first, None)                      # nothing to compare: not checked


@pytest.mark.parametrize("installed", ["0.0.1", "99.0.0", None])
def test_results_and_texts_of_two_builds_are_never_mixed_without_saying_so(tmp_path: Path, monkeypatch, installed: str | None) -> None:
    """A page drawn later takes its texts from the module installed then (Thrombophilia, 2026-12-28: a result of
    3.0.13 beside a study figure of 3.0.14). An older, a newer, and another build of the same version are all said."""
    html = _run(tmp_path, monkeypatch, [MODULE], HFE_RECORDS)
    assert "texts-moved" not in html[html.index("</style>"):]            # one build: nothing to say
    module_dir = tmp_path / "compiled" / MODULE
    manifest = _manifest(module_dir)
    ran = manifest["identity"]["version"]
    manifest["identity"]["version"] = installed or ran
    manifest["artifact"]["digest"] = "sha256:" + "0" * 64
    _write_manifest(module_dir, manifest)

    page = generate_longevity_report(tmp_path / "modules", tmp_path / "later.html", module_names=[MODULE])
    html = page.read_text()
    section = html[html.index(f'id="module-{MODULE}"'):]
    said = section[section.index("texts-moved"):]
    said = said[:said.index("</div>")]
    assert section.index("texts-moved") < section.index('id="phenotype-HFE"'), "before the results"
    assert "another version of this module" in said
    # The result stands as it was read, and the installed build's rules are not put beside it.
    assert "The module's rules for this gene are not available" in section and "reference in every version" not in section
    for version in (ran, installed):
        assert not version or f"version {version}" in said
    assert "build 000000000000" in said if installed is None else "build" not in said
    entry = json.loads(page.with_suffix(".manifest.json").read_text())["modules"][0]
    assert entry["texts_differ"] is True and entry["texts_version"] == (installed or ran) and entry["version"] == ran


@pytest.mark.parametrize(("run", "texts", "differ"), [
    (("1", "a"), ("1", "a"), False), (("1", "a"), ("1", "b"), True), (("1", "a"), ("2", "a"), False),
    (("1", ""), ("2", "b"), True), (("1", None), ("1", "b"), None), (("1", "a"), ("1", None), None), (("", ""), ("1", "b"), None), ((None, "a"), ("1", None), None)])
def test_builds_are_compared_by_digest_and_by_version_only_without_one(run: tuple, texts: tuple, differ: bool | None) -> None:
    assert builds_differ(run, texts) is differ


@pytest.mark.parametrize("section", ["other_modules", "pgx_modules"])
def test_the_variant_and_drug_sections_say_their_texts_are_of_another_build(section: str) -> None:
    mod = {"module_name": "m", "display_name": "M", "variants": [], "drugs": [],
           "summary": {"total_variants": 0, "directional": False, "weighted": False,
                       "total_positive": 0, "total_negative": 0, "total_weight": 0.0}}
    row = {**_provenance_row("m", True), "texts_version": "2.0.0", "texts_digest": "sha256:cd", "texts_differ": True}
    html = _render(**{section: [mod]}, texts_moved=texts_of_another_build([row]))
    start = html.index('id="module-m"')
    assert "results read with version 1.0.0; installed now: version 2.0.0" in html[start:html.index("</section>", start)]


def test_one_version_without_both_digests_is_said_to_be_unchecked_never_a_match() -> None:
    """A module can be built again under its version, so an equal version alone proves nothing (the model reviewer)."""
    row = {**_provenance_row("m", True), "version": "1.0.0", "digest": "", "texts_version": "1.0.0", "texts_digest": "sha256:cd",
           "texts_differ": builds_differ(("1.0.0", ""), ("1.0.0", "sha256:cd"))}
    said = texts_of_another_build([row])
    assert said["m"][0]["unchecked"] is True
    mod = {"module_name": "m", "display_name": "M", "variants": [], "drugs": [],
           "summary": {"total_variants": 0, "directional": False, "weighted": False,
                       "total_positive": 0, "total_negative": 0, "total_weight": 0.0}}
    html = _render(other_modules=[mod], texts_moved=said)
    section = html[html.index('id="module-m"'):]
    assert "could not be checked whether the results and the explanations below come from the same build" in section
    assert "left out here" not in section


@pytest.mark.parametrize("same_version", [True, False])
def test_a_results_own_text_stays_and_another_builds_explanation_is_left_out(tmp_path: Path, monkeypatch, same_version: bool) -> None:
    """The row, its opened details and the question for an assistant: none carries the installed build's wording, its
    studies or a genotype list of its own, and the place says so (the model reviewer, 2026-12-28)."""
    module = "pleiotropy_tradeoff"
    monkeypatch.setattr(phenotype_fixtures, "FIXTURES_DIR", Path(__file__).parent / "fixtures" / "meta")
    before = _run(tmp_path, monkeypatch, [module], [("12", 111446804, "T", "C", "0|1", None)])
    module_dir = tmp_path / "compiled" / module
    own = pl.read_parquet(module_dir / "weights.parquet").filter(
        (pl.col("variant_key") == "rs3184504") & (pl.col("genotype").list.len() == 2) & (pl.col("genotype").list.n_unique() == 2)
    )["conclusion"][0]
    first = own.split(":")[0]
    paper = "20560212"
    assert first in before and paper in before and "texts-withheld" not in before[before.index("</style>"):]

    changed = "WORDING OF THE INSTALLED BUILD"
    for name, column in (("annotations", "phenotype"), ("studies", "population")):
        table = pl.read_parquet(module_dir / f"{name}.parquet")
        table.with_columns(pl.lit(changed).alias(column)).write_parquet(module_dir / f"{name}.parquet")
    manifest = _manifest(module_dir)
    manifest["artifact"]["digest"] = "sha256:" + "0" * 64
    if not same_version:
        manifest["identity"]["version"] = "99.0.0"
    _write_manifest(module_dir, manifest)
    info = probe_local(module_dir, module)
    monkeypatch.setattr(report_logic, "discover_hf_modules", lambda: {module: info})

    after = generate_longevity_report(tmp_path / "modules", tmp_path / "later.html", module_names=[module]).read_text()
    section = after[after.index(f'id="module-{module}"'):]
    assert first in section and "SH2B3" in section, "the result itself stays"
    assert changed not in after and changed.replace(" ", "%20") not in after and paper not in section
    assert "The matching text is not available" in section
    asked = section[section.index('data-q="'):]
    assert "SH2B3" in asked[:asked.index('"', 8)]
