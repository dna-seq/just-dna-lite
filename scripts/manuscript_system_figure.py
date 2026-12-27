# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "cairosvg>=2.8",
#     "fonttools>=4.60",
#     "typer>=0.15",
# ]
# ///
"""Draw the manuscript's system figure: how the software components work together.

    uv run --script scripts/manuscript_system_figure.py

The drawing is laid out in points at its printed size (178 mm wide). Text is set in Inter 4.1, measured with the
font's own widths (a line wider than its box stops the script) and written as outlines, so the SVG looks the same
in every viewer and journal system. The small pictures inside the boxes are schematic: they show no one's data.
"""

from __future__ import annotations

import hashlib
import io
import math
import urllib.request
import zipfile
from pathlib import Path

import cairosvg
import typer
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "manuscript" / "v0.8" / "figures" / "figure-system-overview.svg"
INTER_URL = "https://github.com/rsms/inter/releases/download/v4.1/Inter-4.1.zip"
INTER_SHA256 = "9883fdd4a49d4fb66bd8177ba6625ef9a64aa45899767dde3d36aa425756b11e"
W, H = 504.6, 460.0  # 178 mm in points

INK, MUTED, LINE, WHITE = "#1B2733", "#52616E", "#8795A1", "#FFFFFF"
MODULE, FILE, SCORE, ANCESTRY, MODEL, OUTPUT = "#6A4C93", "#0B7A75", "#1F6FB2", "#B3541E", "#A3245B", "#2F6B3A"
TINT = {MODULE: "#F3EFF8", FILE: "#E6F3F2", SCORE: "#E9F1F9", ANCESTRY: "#FBEFE7", MODEL: "#FAEAF1", OUTPUT: "#EBF4EC"}


def load_fonts(cache: Path) -> dict[str, TTFont]:
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / "Inter-4.1.zip"
    if not archive.exists():
        with urllib.request.urlopen(INTER_URL, timeout=120) as response:
            archive.write_bytes(response.read())
    payload = archive.read_bytes()
    if hashlib.sha256(payload).hexdigest() != INTER_SHA256:
        raise typer.BadParameter(f"{archive} is not Inter 4.1")
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        return {w: TTFont(io.BytesIO(z.read(f"extras/ttf/Inter-{n}.ttf")))
                for w, n in {"r": "Regular", "s": "SemiBold", "b": "Bold"}.items()}


class Drawing:
    def __init__(self, fonts: dict[str, TTFont]) -> None:
        self.fonts, self.parts = fonts, []
        self.maps = {w: (f.getBestCmap(), f.getGlyphSet(), f["hmtx"]) for w, f in fonts.items()}
        self.smallest = 99.0

    def add(self, markup: str) -> None:
        self.parts.append(markup)

    def width(self, text: str, size: float, weight: str) -> float:
        cmap, _, hmtx = self.maps[weight]
        return sum(hmtx[cmap[ord(c)]][0] for c in text) * size / self.fonts[weight]["head"].unitsPerEm

    def text(self, x: float, y: float, text: str, size: float = 7, weight: str = "r", fill: str = INK,
             anchor: str = "l", fit: float | None = None) -> float:
        width = self.width(text, size, weight)
        if fit is not None and width > fit + 0.01:
            raise SystemExit(f"{text!r} is {width:.1f} pt wide, its box holds {fit:.1f}")
        self.smallest = min(self.smallest, size)
        x -= {"l": 0, "m": width / 2, "r": width}[anchor]
        cmap, glyphs, hmtx = self.maps[weight]
        scale, pen_x, out = size / self.fonts[weight]["head"].unitsPerEm, 0, []
        for char in text:
            name = cmap[ord(char)]
            pen = SVGPathPen(glyphs)
            glyphs[name].draw(pen)
            if pen.getCommands():
                out.append(f'<path transform="translate({pen_x} 0)" d="{pen.getCommands()}"/>')
            pen_x += hmtx[name][0]
        self.add(f'<g fill="{fill}" transform="translate({x:.2f} {y:.2f}) scale({scale:.6f} {-scale:.6f})">{"".join(out)}</g>')
        return width

    def box(self, x: float, y: float, w: float, h: float, fill: str = WHITE, stroke: str = LINE, r: float = 4,
            sw: float = 0.8, dash: str = "") -> None:
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{extra}/>')

    def path(self, d: str, stroke: str = LINE, sw: float = 1, fill: str = "none", dash: str = "", extra: str = "") -> None:
        dashes = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round" stroke-linecap="round"{dashes} {extra}/>')

    def arrow(self, points: list[tuple[float, float]], colour: str = MUTED, sw: float = 1.3, dash: str = "") -> None:
        (x0, y0), (x1, y1) = points[-2:]
        a, s = math.atan2(y1 - y0, x1 - x0), 5.2
        tip = [(x1, y1)] + [(x1 - s * math.cos(a + d), y1 - s * math.sin(a + d)) for d in (0.42, -0.42)]
        line = points[:-1] + [(x1 - 4 * math.cos(a), y1 - 4 * math.sin(a))]
        self.path("M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in line), colour, sw, dash=dash)
        self.path("M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in tip) + "Z", colour, 0.3, fill=colour)

    def store(self, x: float, y: float, colour: str) -> None:
        """A small data cylinder: reference data fetched to the computer."""
        self.path(f"M{x} {y + 1.6} v5 a3.6 1.6 0 0 0 7.2 0 v-5", colour, 0.8, fill=WHITE)
        self.add(f'<ellipse cx="{x + 3.6}" cy="{y + 1.6}" rx="3.6" ry="1.6" fill="{WHITE}" stroke="{colour}" stroke-width="0.8"/>')


def panel_head(d: Drawing, letter: str, title: str, x: float, y: float) -> None:
    d.text(x, y, letter, 10, "b")
    d.text(x + 12, y, title, 9, "b")


def modules_panel(d: Drawing) -> None:
    d.box(0.5, 0.5, W - 1, 118, TINT[MODULE], "none", 6)
    panel_head(d, "a", "Making and sharing an annotation module", 9, 15)
    steps = [
        ("Published evidence", None, ["Papers, ClinVar,", "CPIC and other", "open sources"]),
        ("just-module-creator", "s", ["An AI assistant drafts", "the tables, or a person", "writes them by hand"]),
        ("just-dna-enricher", "s", ["Finds each variant's", "position and alleles", "in Ensembl"]),
        ("just-dna-compiler", "s", ["Checks the tables and", "packs them with version", "and checksums"]),
        ("just-dna-registry", "s", ["Publishes a fixed", "version anyone can", "install"]),
    ]
    w, gap, y, h = 86.0, 13.6, 24.0, 56.0
    for i, (name, weight, lines) in enumerate(steps):
        x = 9 + i * (w + gap)
        ours = weight is not None
        d.box(x, y, w, h, WHITE, MODULE if ours else LINE, 4, 1 if ours else 0.8)
        d.text(x + w / 2, y + 13, name, 7.3, "b", MODULE if ours else INK, "m", w - 4)
        for k, line in enumerate(lines):
            d.text(x + w / 2, y + 26 + k * 9.6, line, 7, "r", INK, "m", w - 5)
        if i:
            d.arrow([(x - gap + 1, y + h / 2), (x - 1, y + h / 2)], MODULE)
    x0, x1 = 9 + w + gap, 9 + 5 * w + 4 * gap
    d.box(x0, 89, x1 - x0, 18, "#DDD2EC", "none", 4)
    label = "just-dna-format"
    rest = "the shared rules for a module's tables, versions and file checks"
    lw, rw = d.width(label, 7.3, "b"), d.width(rest, 7, "r")
    x = (x0 + x1 - lw - rw - 6) / 2
    d.text(x, 100.6, label, 7.3, "b", MODULE)
    d.text(x + lw + 6, 100.6, rest, 7)
    for i in range(1, 5):
        cx = 9 + i * (w + gap) + w / 2
        d.path(f"M{cx} 80.6 V88.6", MODULE, 1)


def file_icon(d: Drawing, x: float, y: float) -> None:
    d.path(f"M{x} {y} h20 l8 8 v26 h-28 Z", FILE, 1, fill=WHITE)
    d.path(f"M{x + 20} {y} v8 h8", FILE, 1)
    for k, letters in enumerate(("A G", "C T", "G G")):
        d.text(x + 14, y + 17 + k * 7.2, letters, 6.5, "s", FILE, "m")


def schematic_annotation(d: Drawing, x: float, y: float) -> None:
    for k in range(4):
        hit = k == 1
        d.box(x, y + k * 8, 25, 6.4, TINT[MODULE] if hit else WHITE, MODULE if hit else LINE, 1.2, 0.7)
        d.box(x + 37, y + k * 8, 25, 6.4, TINT[MODULE] if hit else WHITE, MODULE if hit else LINE, 1.2, 0.7)
        for ox in (3, 40):
            d.path(f"M{x + ox} {y + k * 8 + 3.2} h{(11, 17, 8, 14)[k]}", MODULE if hit else LINE, 1.1)
    d.path(f"M{x + 25} {y + 11.2} h12", MODULE, 1.4)


def schematic_scores(d: Drawing, x: float, y: float) -> None:
    pts = [(x + 62 * i / 40, y + 29 - 26 * math.exp(-(((i - 20) / 7.5) ** 2) / 2)) for i in range(41)]
    curve = "M" + " L".join(f"{a:.2f} {b:.2f}" for a, b in pts)
    d.path(curve + f" L{x + 62} {y + 29} L{x} {y + 29}Z", "none", 0, fill="#CFE0F1")
    d.path(curve, SCORE, 1.2)
    d.path(f"M{x} {y + 29} h62", LINE, 0.8)
    px, py = pts[27]
    d.path(f"M{px:.2f} {y + 29} V{py:.2f}", INK, 1.2)
    d.add(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="2.3" fill="{INK}"/>')


def schematic_ancestry(d: Drawing, x: float, y: float) -> None:
    dots = {"#B3541E": [(8, 7), (13, 4), (15, 10), (9, 12)], "#E3A77F": [(47, 6), (53, 9), (50, 13), (56, 4)],
            "#7D8B96": [(30, 24), (36, 27), (27, 28), (33, 31)]}
    for colour, spots in dots.items():
        for a, b in spots:
            d.add(f'<circle cx="{x + a}" cy="{y + b}" r="1.9" fill="{colour}"/>')
    d.path(f"M{x + 20} {y + 9.5} L{x + 16.5} {y + 8.6}", INK, 0.8)
    d.add(f'<path d="M{x + 23} {y + 6.4} l3.4 3.4 l-3.4 3.4 l-3.4 -3.4Z" fill="{INK}"/>')


def schematic_model(d: Drawing, x: float, y: float) -> None:
    for row, (letter, peak) in enumerate((("A", 11.0), ("G", 3.5))):
        base = y + 13 + row * 17
        pts = [(x + 11 + 51 * i / 40, base - peak * math.exp(-(((i - 20) / 4) ** 2) / 2)) for i in range(41)]
        curve = "M" + " L".join(f"{a:.2f} {b:.2f}" for a, b in pts)
        d.path(curve + "Z", "none", 0, fill="#EFC3D5")
        d.path(curve, MODEL, 1.2)
        d.text(x + 1, base, letter, 7, "b", MODEL)


def reading_panel(d: Drawing) -> None:
    top, height = 130.0, 268.0
    d.box(0.5, top, W - 1, height, "#F5F7F8", "none", 6)
    panel_head(d, "b", "Reading a genome on the user's own computer", 9, top + 15)

    # The file and just-vcf.
    file_icon(d, 41, top + 28)
    d.text(55, top + 73, "Genome file (VCF)", 7.3, "b", INK, "m", 92)
    d.arrow([(55, top + 78), (55, top + 93)], FILE)
    d.box(9, top + 95, 92, 53, WHITE, FILE, 4, 1)
    d.text(55, top + 108, "just-vcf", 7.3, "b", FILE, "m")
    for k, line in enumerate(("Reads the file; lifts", "GRCh37 positions", "to GRCh38")):
        d.text(55, top + 119.5 + k * 9.6, line, 7, "r", INK, "m", 88)
    d.arrow([(55, top + 149), (55, top + 164)], FILE)
    d.box(9, top + 166, 92, 53, TINT[FILE], FILE, 4, 1)
    d.text(55, top + 179, "Prepared genome", 7.3, "b", INK, "m", 88)
    for k, line in enumerate(("just-dna-pipelines", "filters it for quality;", "all four steps use it")):
        d.text(55, top + 190.5 + k * 9.6, line, 7, "r", INK, "m", 88)

    # Four ways of reading it.
    lanes = [
        (MODULE, "just-dna-pipelines", ["Matches genotypes to installed", "modules; combines positions", "into gene types"],
         "modules, Ensembl", schematic_annotation),
        (SCORE, "just-prs", ["Adds up polygenic scores and", "places them in the reference", "group of nearest ancestry"],
         "PGS Catalog, 1000 Genomes", schematic_scores),
        (ANCESTRY, "Ancestry models", ["Find the nearest reference", "populations, with just-prs", "and just-vcf"],
         "HGDP, 1000 Genomes, gnomAD", schematic_ancestry),
        (MODEL, "KronGenome 64bp 10x6h", ["Predicts how a single-letter", "change found above alters", "splicing and open chromatin"],
         "model file, GRCh38 sequence", schematic_model),
    ]
    x, w, h, gap = 126.0, 225.0, 55.5, 5.0
    y0 = top + 23
    mids = [y0 + i * (h + gap) + h / 2 for i in range(4)]
    trunk = 113.5
    d.path(f"M101 {top + 192.5} H{trunk}", FILE, 1.3)
    d.path(f"M{trunk} {mids[0]} V{mids[-1]}", FILE, 1.3)
    for mid in mids:
        d.arrow([(trunk, mid), (x - 1, mid)], FILE)
    for i, (colour, name, lines, data, picture) in enumerate(lanes):
        y = y0 + i * (h + gap)
        d.box(x, y, w, h, TINT[colour], colour, 4, 1, "3 2" if colour == MODEL else "")
        d.text(x + 8, y + 11.5, name, 7.6, "b", colour)
        for k, line in enumerate(lines):
            d.text(x + 8, y + 21.5 + k * 8.4, line, 7, "r", INK, fit=136)
        d.store(x + 8, y + 43.2, colour)
        d.text(x + 18.5, y + 49.6, data, 6.5, "s", colour, fit=126)
        picture(d, x + 153, y + 12)

    # What comes out.
    ox, ow, join = 379.0, 117.0, 365.0
    for mid in mids[:3]:
        d.path(f"M{x + w + 0.6} {mid} H{join}", OUTPUT, 1.3)
    d.path(f"M{join} {mids[0]} V{mids[2]}", OUTPUT, 1.3)
    d.arrow([(join, mids[1]), (ox - 1, mids[1])], OUTPUT)
    outs = [("Report for one person", ["Each result links to its", "evidence and its limits"]),
            ("Cohort comparison", ["People side by side,", "one row per position"]),
            ("Files", ["Annotated tables", "and VCF export"])]
    oh = 47.0
    d.box(ox, y0, ow, 3 * h + 2 * gap, WHITE, OUTPUT, 4, 1)
    for i, ((title, lines), mid) in enumerate(zip(outs, mids[:3])):
        d.text(ox + ow / 2, mid - 7.5, title, 7.3, "b", OUTPUT, "m", ow - 6)
        for k, line in enumerate(lines):
            d.text(ox + ow / 2, mid + 4.5 + k * 9.6, line, 7, "r", INK, "m", ow - 6)
        if i:
            cut = mid - (h + gap) / 2
            d.path(f"M{ox + 10} {cut} H{ox + ow - 10}", "#B9D3BE", 0.8)
    mid = mids[3]
    d.arrow([(x + w, mid), (ox - 1, mid)], MODEL, dash="3 2")
    d.box(ox, mid - oh / 2, ow, oh, WHITE, MODEL, 4, 1, "3 2")
    d.text(ox + ow / 2, mid - 7.5, "Prediction report", 7.3, "b", MODEL, "m", ow - 6)
    for k, line in enumerate(("Research output, kept", "apart from the others")):
        d.text(ox + ow / 2, mid + 4.5 + k * 9.6, line, 7, "r", INK, "m", ow - 6)

    # Installed modules come down from the registry.
    rx = W - 5.3
    d.arrow([(W - 11, 52), (rx, 52), (rx, 124.2), (238.5, 124.2), (238.5, y0 - 1)], MODULE)
    lw = d.width("installed modules", 7, "s")
    d.box(330 - lw / 2 - 4, 118.6, lw + 8, 11, WHITE, "none", 2)
    d.text(330, 126.7, "installed modules", 7, "s", MODULE, "m")


def access_panel(d: Drawing) -> None:
    y = 409.0
    d.arrow([(W / 2, y), (W / 2, 399.5)], MUTED)
    d.box(0.5, y, W - 1, 34, "#E9EDF0", "none", 6)
    d.text(9, y + 14.5, "c", 10, "b")
    d.text(21, y + 14.5, "Three ways", 9, "b")
    d.text(21, y + 26, "to start a run", 9, "b")
    items = [("Web interface", "every step, in the browser"), ("AI assistants (MCP)", "annotation, scores, comparison"),
             ("Command line", "and Python libraries")]
    for i, (name, note) in enumerate(items):
        x = 104 + i * 131
        d.box(x, y + 4, 126, 26, WHITE, MUTED, 4, 0.8)
        d.text(x + 63, y + 15, name, 7.3, "b", INK, "m")
        d.text(x + 63, y + 25, note, 7, "r", INK, "m", 122)


def legend(d: Drawing) -> None:
    y = 455.0
    d.store(9, y - 7, MUTED)
    x = 20 + d.text(20, y, "reference data kept on the computer", 6.5, "r", MUTED)
    d.path(f"M{x + 14} {y - 2.4} h16", MODEL, 1.2, dash="3 2")
    x += 34 + d.text(x + 34, y, "research model, separate output", 6.5, "r", MUTED)
    d.text(W - 9, y, "Small pictures are schematic, not data", 6.5, "r", MUTED, "r")


def main(out: Path = OUT, dpi: int = 600, cache: Path = Path.home() / ".cache" / "just-dna-lite" / "inter-4.1") -> None:
    d = Drawing(load_fonts(cache))
    modules_panel(d)
    reading_panel(d)
    access_panel(d)
    legend(d)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="178mm" height="{H * 178 / W:.2f}mm" viewBox="0 0 {W} {H}">'
           f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>{"".join(d.parts)}</svg>\n')
    out.write_text(svg)
    pixels = round(178 / 25.4 * dpi)
    cairosvg.svg2png(bytestring=svg.encode(), write_to=str(out.with_suffix(".png")), output_width=pixels)
    cairosvg.svg2pdf(bytestring=svg.encode(), write_to=str(out.with_suffix(".pdf")))
    typer.echo(f"{out.name}: 178 x {H * 178 / W:.0f} mm, {pixels} px wide, smallest text {d.smallest} pt")


if __name__ == "__main__":
    typer.run(main)
