# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "pillow>=11",
#     "typer>=0.15",
# ]
# ///
"""Copy the main-text figures of a manuscript into one folder, named as journals ask.

Reads the master Markdown, takes every embedded image that is followed by a "Figure N."
caption, and writes `Figure_N.png` (the same pixels, with the resolution at its print width
recorded in the file) plus `Figure_N.svg` or `.pdf` where a vector version sits beside the
PNG, and a README.md listing them. The manuscript keeps embedding the original files.

    uv run --script scripts/manuscript_export_figures.py
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import typer
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MASTER = ROOT / "docs" / "manuscript" / "v0.8" / "paper1-just-dna-lite.md"
PAGE_MM = 178.0
# Figures drawn for one column; every other figure is set across the page.
PRINT_WIDTH_MM = {4: 85.0}
MIN_DPI = 300
IMAGE = re.compile(r"^!\[[^\]]*\]\((?P<path>[^)\s]+)\)")
CAPTION = re.compile(r"^\*\*Figure (?P<number>\d+)\.\s*(?P<title>[^*]*)\*\*")

app = typer.Typer(add_completion=False)


def embedded_figures(master: Path) -> dict[int, tuple[Path, str]]:
    """Figure number to (image file, caption title), in the order the master embeds them."""
    figures: dict[int, tuple[Path, str]] = {}
    pending: Path | None = None
    for line in master.read_text().splitlines():
        image = IMAGE.match(line)
        if image:
            pending = master.parent / image["path"]
            continue
        caption = CAPTION.match(line)
        if caption and pending is not None:
            figures[int(caption["number"])] = (pending, caption["title"].strip())
            pending = None
    return figures


@app.command()
def main(
    master: Path = typer.Option(DEFAULT_MASTER, help="The manuscript's master Markdown."),
    out: Path = typer.Option(None, help="Target folder (default: figures/submission beside the master)."),
) -> None:
    """Write Figure_N files and their README."""
    out = out or master.parent / "figures" / "submission"
    out.mkdir(parents=True, exist_ok=True)
    rows: list[str] = []
    notes: list[str] = []
    for number, (source, title) in sorted(embedded_figures(master).items()):
        width_mm = PRINT_WIDTH_MM.get(number, PAGE_MM)
        with Image.open(source) as image:
            pixels = image.size
            dpi = pixels[0] / (width_mm / 25.4)
            image.save(out / f"Figure_{number}.png", dpi=(dpi, dpi), optimize=True)
        names = [f"Figure_{number}.png"]
        for extension in (".svg", ".pdf"):
            vector = source.with_suffix(extension)
            if vector.exists():
                shutil.copyfile(vector, out / f"Figure_{number}{extension}")
                names.append(f"Figure_{number}{extension}")
        height_mm = width_mm * pixels[1] / pixels[0]
        rows.append(
            f"| {number} | {', '.join(names)} | {pixels[0]} × {pixels[1]} | {width_mm:.0f} × {height_mm:.0f} mm | "
            f"{dpi:.0f} | `{source.relative_to(master.parent)}` | {title} |"
        )
        if dpi < MIN_DPI:
            notes.append(
                f"Figure {number} is below {MIN_DPI} dpi at {width_mm:.0f} mm; it reaches {MIN_DPI} dpi at "
                f"{pixels[0] / MIN_DPI * 25.4:.0f} mm wide."
            )
    readme = [
        "# Figures for submission",
        "",
        f"One file per main-text figure of `{master.name}`, copied from the files the manuscript embeds by",
        "`scripts/manuscript_export_figures.py`; rerun it after any figure changes, and do not edit these copies.",
        "A PNG has the pixels of its source, with the resolution at its print width written into the file.",
        "",
        f"| Figure | Files | Pixels (PNG) | Print size | dpi at that width | Source in `{master.parent.name}/` | Title |",
        "|---|---|---|---|---|---|---|",
        *rows,
        "",
        *notes,
        *([""] if notes else []),
        "How each source is made: `../README.md`.",
        "",
    ]
    (out / "README.md").write_text("\n".join(readme))
    typer.echo("\n".join(rows + notes))


if __name__ == "__main__":
    app()
