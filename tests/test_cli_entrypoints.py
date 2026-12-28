"""The console entry points import and answer `--help`.

Two breaks in one session arrived as "the whole CLI is dead at import" and nothing pinned it: a
relock floated agno to 3.x against an mcp cap written for agno 2 (taking `webui.state` and
`pipelines` down together), and enricher 0.7.1's Typer app raised a protobuf gencode/runtime error
that the enricher's own guard did not catch (S107). Upstream's 0.7.1 note says the same about their
side — "a test imports the console entrypoint, which nothing did before". This is ours.
"""

from __future__ import annotations

import ast
import importlib.util
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

import just_dna_lite.cli
import just_dna_lite.process
import webui.run
from just_dna_lite.cli import app as pipelines_app
from just_dna_lite.process import api_argv, dg_dev_argv, lite_mcp_http_argv, webui_dev_argv
from just_dna_pipelines.cli import app as library_app


def test_the_installed_pipelines_entrypoint_answers_help() -> None:
    result = CliRunner().invoke(pipelines_app, ["--help"])
    assert result.exit_code == 0, result.output
    for command in ("annotate", "module", "enrich", "registry", "prepare-caches", "mcp", "api"):
        assert command in result.output, command


def test_the_library_entrypoint_answers_help() -> None:
    """`just-dna-pipelines`, the library's own script for an install without the root package."""
    result = CliRunner().invoke(library_app, ["--help"])
    assert result.exit_code == 0, result.output


def test_every_library_command_is_reachable_through_the_installed_pipelines() -> None:
    """`validate-module`, `check-report` and `show-manifest` lived only in the library's app, so the
    documented `uv run pipelines check-report` answered "No such command" wherever the root script won."""
    installed = set(typer.main.get_command(pipelines_app).commands)
    library = set(typer.main.get_command(library_app).commands)
    assert library - installed == set()


def test_no_script_name_means_two_things_in_the_workspace() -> None:
    """Both packages installed `pipelines`, and the last one installed won: on a fresh server that was the
    library's, so `pipelines prepare-caches` answered "No such command". One target under two owners is fine
    (`serve`): whichever wins runs the same function."""
    root = Path(__file__).resolve().parent.parent
    targets: dict[str, set[str]] = {}
    for manifest in (root / "pyproject.toml", *sorted(root.glob("*/pyproject.toml"))):
        project = tomllib.loads(manifest.read_text(encoding="utf-8")).get("project", {})
        for script, target in project.get("scripts", {}).items():
            targets.setdefault(script, set()).add(target)
    assert "pipelines" in targets
    assert {script: found for script, found in targets.items() if len(found) > 1} == {}


@pytest.mark.parametrize("app", [pipelines_app, library_app], ids=["installed", "library"])
def test_the_enricher_app_is_mounted_whole_with_its_cache_commands(app: typer.Typer) -> None:
    """`pipelines enrich` is just-dna-enricher's own Typer app, imported directly.

    It sat behind a guarded import and a stub while dagster capped protobuf below the Atlas
    gencode's runtime (S107). That cap is gone (dagster 1.13.28 allows protobuf<8), so the import
    is plain and the Ensembl snapshot commands (`cache pull --only ensembl`, `cache status`) are
    reachable here rather than duplicated by our own downloader.
    """
    result = CliRunner().invoke(app, ["enrich", "cache", "--help"])
    assert result.exit_code == 0, result.output
    for command in ("pull", "status", "prepare"):
        assert command in result.output, command


def test_launcher_children_never_start_through_a_console_script_wrapper() -> None:
    """Every hop the launchers spawn is `<this interpreter> -m <module>`.

    uv's `.venv/Scripts/<name>.exe` wrappers are unsigned executables in a user-writable folder,
    which locked-down Windows laptops (AppLocker, Smart App Control) refuse to run. A user reported
    exactly that for `start.exe`; `run.exe` and `dg.exe` sat behind it on the same path.
    """
    for argv in (
        webui_dev_argv(),
        dg_dev_argv(Path("definitions.py"), 3005, "127.0.0.1"),
        lite_mcp_http_argv("127.0.0.1", 3006),
        api_argv("127.0.0.1", 3007),
    ):
        assert argv[:2] == [sys.executable, "-m"], argv
        assert importlib.util.find_spec(argv[2]) is not None, argv[2]


@pytest.mark.parametrize(
    "module_args",
    [
        ["just_dna_lite.dg", "dev", "--help"],
        ["just_dna_lite.cli", "start", "--help"],
        ["just_dna_lite.cli", "start-old", "--help"],
        ["just_dna_pipelines.lite_mcp", "--help"],
        ["just_dna_lite.api", "--help"],
    ],
    ids=["dg-shim", "start-without-wrapper", "start-old-without-wrapper", "mcp-server", "api-server"],
)
def test_the_wrapperless_entry_modules_answer_help(module_args: list[str]) -> None:
    """The `python -m` forms the launchers and the Windows `.bat` rely on really run."""
    result = subprocess.run(
        [sys.executable, "-m", *module_args],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "Usage" in result.stdout


_WRAPPER_NAMES = frozenset({"uv", "uv.exe", "dg", "dg.exe", "run", "run.exe", "start", "start.exe"})


def wrapper_launches(source: str) -> list[str]:
    """Places *source* names a console-script wrapper as a program to start.

    Two shapes: an argv list literal opening with the name (`["uv", "run", ...]`), and a path built
    to it (`Path(sys.executable).parent / "dg"`). Both are how the three blocked hops were written.
    """
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.List) and node.elts:
            first = node.elts[0]
            if isinstance(first, ast.Constant) and first.value in _WRAPPER_NAMES:
                found.append(f"line {node.lineno}: argv starting {first.value!r}")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            right = node.right
            if isinstance(right, ast.Constant) and right.value in _WRAPPER_NAMES:
                found.append(f"line {node.lineno}: path ending {right.value!r}")
    return found


@pytest.mark.parametrize(
    "module", [just_dna_lite.cli, just_dna_lite.process, webui.run], ids=lambda m: m.__name__
)
def test_no_launcher_module_starts_a_wrapper(module: object) -> None:
    """The helpers are fenced above; this fences their callers, which is where a regression lands."""
    source = Path(module.__file__).read_text(encoding="utf-8")
    assert wrapper_launches(source) == []


def test_the_wrapper_scan_catches_the_launcher_it_replaced() -> None:
    """The pre-fix `start_all` spawned all three hops through wrappers; the scan must see them."""
    old = """
ui_proc = subprocess.Popen(["uv", "run", "--package", "webui", "run"], cwd=root)
dg_path = Path(sys.executable).parent / "dg"
"""
    assert sorted(wrapper_launches(old)) == [
        "line 2: argv starting 'uv'",
        "line 3: path ending 'dg'",
    ]


def test_start_opens_the_cohort_interface_and_the_previous_one_is_start_old() -> None:
    """Anton, 2026-12-28 (D21): the cohort interface runs on `uv run start`. `start-next` is the same command."""
    scripts = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts["start"] == scripts["start-next"] == "just_dna_lite.cli:_start_all_cli"
    assert scripts["start-old"] == "just_dna_lite.cli:_start_old_cli"
    commands = {command.name: command.callback.__name__ for command in pipelines_app.registered_commands if command.name}
    assert (commands["start"], commands["start-next"], commands["start-old"]) == ("start_all", "start_all", "start_old")
