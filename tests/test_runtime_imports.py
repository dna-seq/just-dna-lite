"""Every third-party module the shipped code imports at load comes from a runtime dependency, never a dev group.

2026-12-23: `score_chart` imported `vl_convert`, which only the pipelines' dev group installed, so on a user's install
(no dev group) `compare_report`, the MCP server and the API could not be imported. The closure is read from `uv.lock`:
the packages reachable from the three workspace members' runtime dependencies (optional extras excluded, since an
import guarded by `try/except ImportError` is the one allowed exception and is skipped below).
"""

from __future__ import annotations

import ast
import sys
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEMBERS = ("just-dna-lite", "just-dna-pipelines", "webui")
SOURCES = (ROOT / "src", ROOT / "just-dna-pipelines" / "src", ROOT / "webui" / "src")


def _canonical(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def runtime_closure() -> set[str]:
    """Package names a no-dev install of the workspace has, from the lock."""
    packages = {_canonical(p["name"]): p for p in tomllib.loads((ROOT / "uv.lock").read_text())["package"]}
    seen: set[str] = set()
    todo = list(MEMBERS)
    while todo:
        name = _canonical(todo.pop())
        if name in seen or name not in packages:
            continue
        seen.add(name)
        todo.extend(dep["name"] for dep in packages[name].get("dependencies", []))
    return seen


def guarded(tree: ast.Module) -> set[int]:
    """Line numbers of imports inside a `try` that catches ImportError: optional by design."""
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Try) and any(
                isinstance(h.type, ast.Name) and h.type.id in ("ImportError", "ModuleNotFoundError")
                or isinstance(h.type, ast.Tuple) for h in node.handlers):
            lines.update(n.lineno for n in ast.walk(node) if isinstance(n, (ast.Import, ast.ImportFrom)))
    return lines


def top_level_imports(path: Path) -> set[str]:
    """Module roots imported at module level (inline imports are against the house rules and not loaded at import)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip = guarded(tree)
    roots: set[str] = set()
    for node in tree.body:
        for sub in ast.walk(node) if isinstance(node, (ast.Try, ast.If, ast.With)) else [node]:
            if getattr(sub, "lineno", None) in skip:
                continue
            if isinstance(sub, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in sub.names)
            elif isinstance(sub, ast.ImportFrom) and sub.level == 0 and sub.module:
                roots.add(sub.module.split(".")[0])
    return roots


def test_every_module_level_import_is_a_runtime_dependency() -> None:
    closure = runtime_closure()
    providers = packages_distributions()
    own = {"just_dna_lite", "just_dna_pipelines", "webui"}
    missing: dict[str, set[str]] = {}
    for source in SOURCES:
        for path in source.rglob("*.py"):
            for root in top_level_imports(path) - own - set(sys.stdlib_module_names) - {"__future__"}:
                dists = {_canonical(d) for d in providers.get(root, [])}
                if dists and not dists & closure:
                    missing.setdefault(root, set()).add(str(path.relative_to(ROOT)))
    assert not missing, f"imported at load but only a dev or absent dependency: {missing}"
