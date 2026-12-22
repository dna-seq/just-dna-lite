"""Compare two renders of one report: the run manifest's rows and the page's visible text.

Used in the module-review loop to show that a new module version, or a change to the report code, moved only what it
meant to move: render the old and the new report on the same sample, then

    uv run python scripts/report_pair_diff.py OLD.html NEW.html [--sub 'FROM=>TO' ...]

Each ``--sub`` is applied to the old side before diffing, so an expected rewording drops out and what remains is the
unexpected. Rows are keyed by (variant key, genotype, call status) from ``<report stem>.manifest.json`` beside each
page; the text is every visible string outside ``<script>`` and ``<style>``, with a comparison's deferred rows restored
first (`deferred_rows.restore_rows`), so a folded row counts like a shown one. A comparison's manifest records no
rows, so for one only the text is compared (Anton and Livia's pair, 742,000 lines: about 4 minutes, 650 MB). Exits 1 when anything differs after the
substitutions, else 0.
"""

from __future__ import annotations

import difflib
import json
from html.parser import HTMLParser
from pathlib import Path
from typing import Annotated

import typer
from just_dna_pipelines.annotation.deferred_rows import restore_rows

app = typer.Typer(add_completion=False)

RowKey = tuple[str | None, str | None, str | None]


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._hidden -= 1

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if text and not self._hidden:
            self.lines.append(text)


def page_lines(page: Path) -> list[str]:
    parser = _VisibleText()
    parser.feed(restore_rows(page.read_text(encoding="utf-8")))
    return parser.lines


def manifest_of(page: Path) -> dict:
    return json.loads(page.with_name(page.name.removesuffix(".html") + ".manifest.json").read_text(encoding="utf-8"))


def rows_by_key(manifest: dict) -> dict[RowKey, dict]:
    return {(r.get("variant_key"), r.get("genotype"), r.get("call_status")): r for r in manifest.get("rows", [])}


def substitute(text: str, subs: list[tuple[str, str]]) -> str:
    for old, new in subs:
        text = text.replace(old, new)
    return text


@app.command()
def main(
    old: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="The earlier render")],
    new: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="The later render")],
    sub: Annotated[list[str] | None, typer.Option(help="FROM=>TO, applied to the old side; repeat")] = None,
    show: Annotated[int, typer.Option(help="How many differing rows and text lines to print")] = 40,
) -> None:
    bad = [s for s in sub or [] if "=>" not in s]
    if bad:
        raise typer.BadParameter(f"each --sub is FROM=>TO, got {bad}")
    pairs = [tuple(s.split("=>", 1)) for s in sub or []]
    manifest_old, manifest_new = manifest_of(old), manifest_of(new)
    only_old: set[RowKey] = set()
    only_new: set[RowKey] = set()
    changed = 0
    coverage_old: dict = {}
    coverage_new: dict = {}
    if "comparison" in (manifest_old.get("kind"), manifest_new.get("kind")):
        # A comparison's manifest records no rows and names its modules only (`compare_report`): text alone is compared.
        typer.echo("a comparison: its manifest records no rows, so only the text is compared")
    else:
        rows_old, rows_new = rows_by_key(manifest_old), rows_by_key(manifest_new)
        only_old, only_new = rows_old.keys() - rows_new.keys(), rows_new.keys() - rows_old.keys()
        typer.echo(f"rows: old {len(rows_old)}, new {len(rows_new)}; only in old {len(only_old)}, only in new {len(only_new)}")
        for key in sorted(only_old, key=str)[:show]:
            typer.echo(f"  only in old: {key}")
        for key in sorted(only_new, key=str)[:show]:
            typer.echo(f"  only in new: {key}")

        changed = 0
        for key in sorted(rows_old.keys() & rows_new.keys(), key=str):
            a, b = rows_old[key], rows_new[key]
            if substitute(json.dumps(a, sort_keys=True), pairs) == json.dumps(b, sort_keys=True):
                continue
            changed += 1
            if changed <= show:
                fields = {f: (a.get(f), b.get(f)) for f in sorted(a.keys() | b.keys()) if a.get(f) != b.get(f)}
                typer.echo(f"  row {key}: {fields}")
        typer.echo(f"rows changed after substitution: {changed}")

        coverage_old = {m.get("name"): m.get("coverage") for m in manifest_old.get("modules", [])}
        coverage_new = {m.get("name"): m.get("coverage") for m in manifest_new.get("modules", [])}
        typer.echo(f"coverage equal: {coverage_old == coverage_new}")

    lines_old = [substitute(line, pairs) for line in page_lines(old)]
    lines_new = page_lines(new)
    diff = [d for d in difflib.unified_diff(lines_old, lines_new, lineterm="", n=0)
            if not d.startswith(("@@", "---", "+++"))]
    typer.echo(f"text lines: old {len(lines_old)}, new {len(lines_new)}; differing after substitution {len(diff)}")
    for line in diff[:show]:
        typer.echo(f"  {line[:220]}")

    if only_old or only_new or changed or coverage_old != coverage_new or diff:
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
