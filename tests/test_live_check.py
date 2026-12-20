"""The check before a commit is named for the live site (`scripts/ui_bench/live_check.py`, desk #881).

The page half's timing rule is the bench's `--max-ping` (tests/test_ui_bench.py); here: which tag a commit writes,
whether the new code reads the site's tag, the saved scores read back by the real checkpoint code, the data copy,
and the exit codes."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "ui_bench"))

import live_check  # noqa: E402
from bench import Verdict  # noqa: E402
from webui import prs_checkpoint  # noqa: E402

NEW_TAG_SOURCE = 'PRS_ROW_FORMAT = "row-format=7"\n'
OLD_TAG_SOURCE = "def _prs_results_version() -> str:\n    return 'computed from the installed versions'\n"
LOCK = '[[package]]\nname = "prs-ui"\nversion = "0.4.0"\n\n[[package]]\nname = "just-prs"\nversion = "0.11.0"\n'


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, files: dict[str, str]) -> str:
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
        _git(repo, "add", rel)
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-q", "-m", "c")
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def history(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    commits = {"none": _commit(repo, {"README": "no checkpoint code yet"})}
    commits["versions"] = _commit(repo, {live_check.CHECKPOINT_SOURCE: OLD_TAG_SOURCE, "uv.lock": LOCK})
    commits["format"] = _commit(repo, {live_check.CHECKPOINT_SOURCE: NEW_TAG_SOURCE})
    return repo, commits


def test_the_tag_a_commit_writes_is_its_row_format_or_else_its_locked_versions(history) -> None:
    repo, commits = history
    assert live_check.written_tag(repo, commits["none"]) is None
    assert live_check.written_tag(repo, commits["versions"]) == "prs-ui=0.4.0;just-prs=0.11.0"
    assert live_check.written_tag(repo, commits["format"]) == "row-format=7"
    assert live_check.locked_libraries(repo, commits["format"]) == ("0.4.0", "0.11.0")
    assert live_check.locked_libraries(repo, commits["none"]) is None


def test_this_checkouts_running_tag_is_the_one_its_code_writes() -> None:
    assert live_check.written_tag(REPO, "HEAD") == prs_checkpoint.PRS_ROW_FORMAT


NEW = live_check.NewSide(row_format="row-format=2", readable=["row-format=2", "old=1"],
                         reviewed=[("0.5.2", "0.12.2")], installed=("0.5.2", "0.12.2"))


@pytest.mark.parametrize(("tags", "assumed", "installed", "verdict", "hidden"), [
    (["row-format=2"], False, ("0.5.2", "0.12.2"), Verdict.passed, []),
    (["old=1"], False, ("0.5.2", "0.12.2"), Verdict.passed, []),
    (["row-format=2"], True, ("0.5.2", "0.12.2"), Verdict.not_assessed, []),
    ([], True, ("0.5.2", "0.12.2"), Verdict.not_assessed, []),
    (["gone=0"], False, ("0.5.2", "0.12.2"), Verdict.failed, ["gone=0"]),
    (["gone=0"], True, ("0.5.2", "0.12.2"), Verdict.failed, ["gone=0"]),
    (["row-format=2"], False, ("0.5.3", "0.12.2"), Verdict.failed, []),
])
def test_the_gates(tags: list[str], assumed: bool, installed: tuple[str, str], verdict: Verdict,
                   hidden: list[str]) -> None:
    new = NEW.model_copy(update={"installed": installed})
    result = live_check.judge_gates(new, tags, assumed, rows=354, running_libraries=None)
    assert result.verdict is verdict, result.reason
    assert result.hidden == hidden
    if hidden:
        assert "354 saved scores" in result.reason


def test_the_new_side_is_what_its_own_code_says() -> None:
    side = live_check.new_side(Path(sys.executable), REPO)
    assert side.row_format == prs_checkpoint.PRS_ROW_FORMAT
    assert set(side.readable) == set(prs_checkpoint.READABLE_FORMATS)
    assert {tuple(p) for p in side.reviewed} == set(prs_checkpoint.REVIEWED_LIBRARIES)
    assert tuple(side.installed) == prs_checkpoint.installed_prs_libraries()


ROWS = [{"pgs_id": "PGS000001", "sample": ""}, {"pgs_id": "PGS000002"}, {"pgs_id": "PGS000003", "sample": "peer"}]


@pytest.fixture()
def base(tmp_path: Path) -> Path:
    root = tmp_path / "base"
    sample = root / "output" / "anonymous" / "someone"
    sample.mkdir(parents=True)
    (sample / "user_vcf_normalized.parquet").write_bytes(b"parquet bytes")
    (sample / "prs_results.json").write_text("[]", encoding="utf-8")
    (sample / "prs_results.prs-ui=0.4.0.json").write_text("[]", encoding="utf-8")
    users = root / "input" / "users" / "anonymous"
    users.mkdir(parents=True)
    (users / "someone.vcf").write_text("##fileformat=VCFv4.2\n", encoding="utf-8")
    (users / "someone_else.vcf").write_text("another person's genome\n", encoding="utf-8")
    (root / "input" / "users" / "private").mkdir()
    (root / "input" / "users" / "private" / "someone.vcf").write_text("a private genome\n", encoding="utf-8")
    (root / "dagster").mkdir()
    (root / "dagster" / "dagster.yaml").write_text("telemetry:\n  enabled: false\n", encoding="utf-8")
    return root


@pytest.fixture()
def scores(tmp_path: Path) -> Path:
    path = tmp_path / "site_prs_results.json"
    path.write_text(json.dumps(ROWS), encoding="utf-8")
    return path


def test_rows_of_a_comparison_sample_are_not_counted(scores: Path) -> None:
    assert live_check.shown_rows(scores) == sum(1 for r in ROWS if not r.get("sample"))


def test_the_data_copy_carries_the_site_scores_and_leaves_the_base_alone(base: Path, scores: Path,
                                                                         tmp_path: Path) -> None:
    work = tmp_path / "work"
    data, dagster_home, parquet = live_check.prepare_data(base, base / "dagster", "anonymous/someone", scores, work)
    sample = parquet.parent
    assert sorted(p.name for p in sample.glob("prs_results*.json")) == ["prs_results.json"]
    assert json.loads((sample / "prs_results.json").read_text(encoding="utf-8")) == ROWS
    assert (base / "output" / "anonymous" / "someone" / "prs_results.json").read_text(encoding="utf-8") == "[]"
    assert parquet.stat().st_ino != (base / "output" / "anonymous" / "someone" / parquet.name).stat().st_ino
    assert (dagster_home / "dagster.yaml").is_file() and (data / "interim").is_dir()
    # only the sample's own input reaches the page: never another sample's, never another user's
    copied = sorted(str(p.relative_to(data / "input")) for p in (data / "input").rglob("*") if p.is_file())
    assert copied == ["users/anonymous/someone.vcf"]
    # a second run starts from the base again, never from what the first one left
    (sample / "left_by_the_app.json").write_text("{}", encoding="utf-8")
    live_check.prepare_data(base, base / "dagster", "anonymous/someone", scores, work)
    assert not (sample / "left_by_the_app.json").exists()


def test_an_input_kept_directly_under_its_user_is_found(base: Path, scores: Path, tmp_path: Path) -> None:
    flat = base / "input" / "anonymous"
    (base / "input" / "users" / "anonymous" / "someone.vcf").rename(tmp_path / "moved.vcf")
    flat.mkdir()
    (flat / "someone.vcf.gz").write_bytes(b"gz")
    data, _, _ = live_check.prepare_data(base, base / "dagster", "anonymous/someone", scores, tmp_path / "work")
    assert [p.name for p in (data / "input" / "users" / "anonymous").iterdir()] == ["someone.vcf.gz"]


def test_a_sample_without_its_input_is_refused(base: Path, scores: Path, tmp_path: Path) -> None:
    (base / "input" / "users" / "anonymous" / "someone.vcf").unlink()
    with pytest.raises(live_check.typer.BadParameter, match="no input file"):
        live_check.prepare_data(base, base / "dagster", "anonymous/someone", scores, tmp_path / "work")


def test_the_pinning_is_read_back_from_every_process_of_the_group() -> None:
    child = subprocess.Popen([sys.executable, "-c", "import subprocess, sys, time; "
                              "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); time.sleep(30)"],
                             start_new_session=True)
    try:
        os.sched_setaffinity(child.pid, {0})
        deadline = time.monotonic() + 10
        pinning = live_check.group_pinning(child.pid)
        while pinning.processes < 2 and time.monotonic() < deadline:
            time.sleep(0.1)
            pinning = live_check.group_pinning(child.pid)
        # the grandchild started after the pin inherits it; the read covers both
        assert pinning.processes == 2 and pinning.cores == [0]
    finally:
        os.killpg(child.pid, 9)
        child.wait()


def test_the_page_waits_for_the_built_views_after_the_restore() -> None:
    steps = [f"{s.kind.value}:{s.arg}" for s in live_check.page_steps("completed", 220, ["Alpha", "Beta"])]
    restored = steps.index("until:Restored 220 PRS result")
    assert steps[restored + 1:restored + 4] == ["until:Alpha", "until:Beta", "gone:Preparing the summary"]
    assert steps[0] == "click:completed" and steps[-1].startswith("wait:")


@pytest.mark.parametrize("sample", ["anonymous", "anonymous/", "/someone", "a/b/c", "anonymous/nobody"])
def test_a_sample_that_is_not_there_is_refused(base: Path, scores: Path, tmp_path: Path, sample: str) -> None:
    with pytest.raises(live_check.typer.BadParameter):
        live_check.prepare_data(base, base / "dagster", sample, scores, tmp_path / "work")


@pytest.mark.parametrize(("tag", "status", "rows"), [
    (prs_checkpoint.PRS_ROW_FORMAT, "restored", 2),
    (sorted(prs_checkpoint.READABLE_FORMATS - {prs_checkpoint.PRS_ROW_FORMAT})[0], "restored", 2),
    ("prs-ui=9.9.9;just-prs=9.9.9", "stale", 0),
])
def test_the_new_code_reads_the_saved_scores_back_as_the_page_will(base: Path, scores: Path, tmp_path: Path,
                                                                   tag: str, status: str, rows: int) -> None:
    _, dagster_home, parquet = live_check.prepare_data(base, base / "dagster", "anonymous/someone", scores,
                                                       tmp_path / "work")
    got = live_check.seed(Path(sys.executable), REPO, dagster_home, parquet, tag, live_check.shown_rows(scores))
    assert got.partition == "anonymous/someone"
    assert (got.status, got.rows) == (status, rows)


needs_venv = pytest.mark.skipif(not (REPO / ".venv" / "bin" / "python").exists(), reason="no .venv in this checkout")


@needs_venv
@pytest.mark.parametrize(("extra", "code"), [
    ([], 4),
    (["--stored-tag", prs_checkpoint.PRS_ROW_FORMAT], 4),
    (["--stored-tag", "prs-ui=9.9.9;just-prs=9.9.9"], 1),
])
def test_gates_only_never_clears_a_commit(scores: Path, extra: list[str], code: int) -> None:
    result = CliRunner().invoke(live_check.app, [str(REPO), "--running", "HEAD", "--scores", str(scores),
                                                 "--gates-only", *extra])
    assert result.exit_code == code, result.output


@needs_venv
def test_the_page_half_needs_its_data(scores: Path) -> None:
    result = CliRunner().invoke(live_check.app, [str(REPO), "--running", "HEAD", "--scores", str(scores)])
    assert result.exit_code == 2 and "--base" in result.output


def test_an_unknown_running_commit_is_refused(scores: Path) -> None:
    result = CliRunner().invoke(live_check.app, [str(REPO), "--running", "0" * 40, "--scores", str(scores),
                                                 "--gates-only"])
    assert result.exit_code == 2


def test_a_tree_without_its_own_venv_is_refused(scores: Path, tmp_path: Path) -> None:
    result = CliRunner().invoke(live_check.app, [str(tmp_path), "--running", "HEAD", "--scores", str(scores),
                                                 "--gates-only"])
    assert result.exit_code == 2 and ".venv" in result.output
