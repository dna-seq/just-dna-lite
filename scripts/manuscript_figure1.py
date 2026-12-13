# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "playwright==1.66.0",
#     "pillow>=11",
#     "typer>=0.15",
# ]
# ///
"""Capture and assemble Figure 1 of the manuscript (Module Catalog and report section).

Panel a is the public demonstration's Module Catalog with Details opened on Longevity Map;
panel b is a stored Longevity Variants report opened as a local file, with the rs2802292 row
open and four of its detail lines shown (`--study` adds the first supporting study). Nothing in either page is edited: panel b is a stack of clips of the page, so rows
between the clips are left out, and a thin white gap marks every place where rows are skipped.

Run from the repository root (the proxy must be in the environment on the cluster):

    nice -n 15 uv run --script scripts/manuscript_figure1.py

The browser is Playwright's headless Chromium shell (`uv run --with playwright==1.66.0
playwright install chromium-headless-shell` once). The report's CSS asks for Inter, which the
report does not ship; the script fetches Inter 4.1 into the user's cache and points fontconfig
at it for the browser alone, so no font is installed on the machine.
"""

from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import subprocess
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import typer
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import Browser, Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FIGURES = ROOT / "docs" / "manuscript" / "v0.7" / "figures"
DEFAULT_REPORT = (
    ROOT / "data" / "output" / "users" / "release-check" / "antonkulaga" / "reports"
    / "longevity_variants_20261213_005008.html"
)
DEFAULT_OUT = FIGURES / "figure-1-catalog-and-report.png"
CATALOG_URL = "https://lite.just-dna.life/registry/"
INTER_URL = "https://github.com/rsms/inter/releases/download/v4.1/Inter-4.1.zip"
INTER_SHA256 = "9883fdd4a49d4fb66bd8177ba6625ef9a64aa45899767dde3d36aa425756b11e"
# The static files: their family name is "Inter", which is what the report's CSS asks for
# (the variable files call themselves "Inter Variable" and are not matched).
INTER_FILES = (
    "LICENSE.txt",
    *(f"extras/ttf/Inter-{style}.ttf" for style in
      ("Regular", "Italic", "Medium", "SemiBold", "Bold", "BoldItalic", "ExtraBold")),
)

PRINT_WIDTH_MM = 178.0
# The report's variant table has a least width (its header cells do not wrap); below it the
# table scrolls sideways. The capture measures that width at this probe viewport and then
# uses the narrowest viewport in which the whole table shows.
REPORT_PROBE_VIEWPORT = 800
REPORT_SCALE = 3.0
CATALOG_VIEWPORT = 860
GUTTER_PX = 104          # left margin that carries the panel labels, in output pixels
PANEL_GAP_PX = 54        # between panel a and panel b
SKIP_GAP_PX = 18         # white gap where rows of the report are left out
DETAIL_ROWS = ("Conclusion", "Direction", "Possible downsides", "Flags")
ROW_TOGGLE = "button[aria-controls=longevitymapGroup3TBodyDetail8]"
DETAIL_ID = "longevitymapGroup3TBodyDetail8"

app = typer.Typer(add_completion=False)


def ensure_inter(cache: Path) -> Path:
    """Fetch Inter into `cache` and return a fontconfig file that adds it."""
    cache.mkdir(parents=True, exist_ok=True)
    if not all((cache / Path(name).name).exists() for name in INTER_FILES):
        with urllib.request.urlopen(INTER_URL, timeout=120) as response:
            payload = response.read()
        digest = hashlib.sha256(payload).hexdigest()
        if digest != INTER_SHA256:
            raise typer.BadParameter(f"Inter archive has SHA-256 {digest}, expected {INTER_SHA256}")
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            for name in INTER_FILES:
                (cache / Path(name).name).write_bytes(archive.read(name))
    config = cache / "fonts.conf"
    config.write_text(
        '<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n<fontconfig>\n'
        '  <include ignore_missing="yes">/etc/fonts/fonts.conf</include>\n'
        f"  <dir>{cache}</dir>\n  <cachedir>{cache / 'fc-cache'}</cachedir>\n</fontconfig>\n"
    )
    return config


def proxy_settings() -> dict[str, str] | None:
    server = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
    return {"server": server} if server else None


def shot(page: Page, box: dict[str, float]) -> Image.Image:
    """Screenshot one rectangle of the page, given in page (not viewport) CSS pixels."""
    data = page.screenshot(clip=box, full_page=True)
    return Image.open(io.BytesIO(data)).convert("RGB")


TEXT_SIZES_JS = """(clips) => {
  const sizes = {};
  for (const el of document.querySelectorAll('body *')) {
    if (![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    for (const rect of el.getClientRects()) {
      const x = rect.x + scrollX, y = rect.y + scrollY;
      if (!rect.width || !rect.height) continue;
      const inside = clips.some(c => x >= c.x - 1 && y >= c.y - 1 &&
        x + rect.width <= c.x + c.width + 1 && y + rect.height <= c.y + c.height + 1);
      if (!inside || !el.innerText.trim()) continue;
      const key = parseFloat(style.fontSize).toFixed(2) + ' ' + style.fontFamily.split(',')[0];
      (sizes[key] = sizes[key] || new Set()).add(el.innerText.trim().slice(0, 30));
      break;
    }
  }
  return Object.entries(sizes).map(([k, v]) => [k, [...v].slice(0, 3)]);
}"""

REPORT_BOXES_JS = """([detailId, wanted]) => {
  const box = el => { const r = el.getBoundingClientRect();
    return {x: r.x + scrollX, y: r.y + scrollY, width: r.width, height: r.height}; };
  const detail = document.getElementById(detailId);
  const table = detail.closest('table');
  const shell = table.closest('.table-shell');
  const section = detail.closest('section');
  const rows = [...detail.querySelectorAll(':scope > td > table > tbody > tr')];
  const named = Object.fromEntries(rows.map(r => [r.firstElementChild.innerText.trim(), r]));
  const studies = named['Supporting studies'];
  const studyRows = [...studies.querySelectorAll('.nested-table-shell tbody tr')];
  return {
    section: box(section), title: box(section.querySelector('h2')),
    titleText: section.querySelector('h2').innerText.trim(),
    cards: box(section.querySelector('.summary-card')),
    heading: box(shell.previousElementSibling.matches('h3') ? shell.previousElementSibling
      : [...section.querySelectorAll('h3')].filter(h => h.compareDocumentPosition(shell) & 4).pop()),
    headingText: [...section.querySelectorAll('h3')]
      .filter(h => h.compareDocumentPosition(shell) & 4).pop().innerText.trim(),
    shell: box(shell), thead: box(table.tHead), row: box(detail.previousElementSibling),
    rowText: detail.previousElementSibling.innerText.trim().split(/\\s*\\t\\s*|\\n+/).filter(Boolean),
    detailRows: rows.map(r => [r.firstElementChild.innerText.trim(), box(r)]),
    wanted: wanted.map(name => [name, box(named[name])]),
    studies: box(studies), firstStudy: box(studyRows[0]), studyCount: studyRows.length,
    firstStudyText: studyRows[0].innerText.trim().split(/\\s*\\t\\s*/),
    intro: section.querySelector('.section-intro').innerText.trim(),
    cardsText: [...section.querySelectorAll('.summary-card .stat-box')].map(b => b.innerText.trim().replace(/\\n+/g, ': ')),
    scrolls: table.offsetWidth > table.parentElement.clientWidth + 1,
    fonts: [...document.fonts].length,
    bodyFont: getComputedStyle(detail.querySelector('td')).fontFamily,
  };
}"""


def capture_report(browser: Browser, report: Path, study: bool) -> tuple[list[Image.Image], dict[str, Any]]:
    """Clips of the report, top to bottom, and what the page said where they were cut."""
    page = browser.new_page(
        viewport={"width": REPORT_PROBE_VIEWPORT, "height": 1000}, device_scale_factor=REPORT_SCALE
    )
    page.goto(report.resolve().as_uri())
    page.evaluate("document.fonts.ready")
    least = page.evaluate(
        """(id) => { const table = document.getElementById(id).closest('table');
          const shell = table.closest('.table-shell').getBoundingClientRect();
          return table.offsetWidth + (shell.width - table.parentElement.clientWidth)
            + 2 * shell.x; }""",
        DETAIL_ID,
    )
    viewport = int(least) + 1
    page.set_viewport_size({"width": viewport, "height": 1000})
    page.add_style_tag(content="#toTop { visibility: hidden !important; }")
    page.locator(ROW_TOGGLE).click()
    page.wait_for_timeout(500)
    boxes = page.evaluate(REPORT_BOXES_JS, [DETAIL_ID, list(DETAIL_ROWS)])
    if boxes["scrolls"]:
        raise typer.BadParameter("the report's table scrolls sideways at this viewport")
    left, width = boxes["section"]["x"], boxes["section"]["width"]

    def band(top: float, bottom: float) -> dict[str, float]:
        return {"x": left, "y": top, "width": width, "height": bottom - top}

    order = [name for name, _ in boxes["detailRows"]]
    clips: list[dict[str, float]] = [
        # the section's title, its opening sentence and the summary cards
        band(boxes["title"]["y"] - 4, boxes["cards"]["y"] + boxes["cards"]["height"] + 4),
        # heading of the category's table and its header row
        band(boxes["heading"]["y"] - 2, boxes["thead"]["y"] + boxes["thead"]["height"]),
        # the open variant row; its detail rows follow it in the page
        band(boxes["row"]["y"], boxes["row"]["y"] + boxes["row"]["height"]),
    ]
    adjacent = [True, False, False]  # whether a clip continues the one above it without a skip
    previous = -1
    for name, row in boxes["wanted"]:
        index = order.index(name)
        clips.append(band(row["y"], row["y"] + row["height"]))
        adjacent.append(index == previous + 1 or (previous == -1 and index == 0))
        previous = index
    if study:
        first = boxes["firstStudy"]
        clips.append(band(boxes["studies"]["y"], first["y"] + first["height"] + 1))
        adjacent.append(order.index("Supporting studies") == previous + 1)
    images = [shot(page, clip) for clip in clips]
    facts = {
        "viewport_css_px": viewport,
        "device_scale_factor": REPORT_SCALE,
        "clip_width_css_px": width,
        "section_title": boxes["titleText"],
        "intro": boxes["intro"],
        "summary_cards": boxes["cardsText"],
        "table_heading": boxes["headingText"],
        "open_row": boxes["rowText"],
        "detail_rows_in_report": order,
        "detail_rows_shown": [*DETAIL_ROWS, *(["Supporting studies (header and first row)"] if study else [])],
        "study_rows_in_report": boxes["studyCount"],
        "first_study": boxes["firstStudyText"],
        "body_font_family": boxes["bodyFont"],
        "text_sizes_css_px": page.evaluate(TEXT_SIZES_JS, clips),
        "continues_previous_clip": adjacent,
    }
    page.close()
    return images, facts


CATALOG_STATE_JS = """() => {
  const box = el => { const r = el.getBoundingClientRect();
    return {x: r.x, y: r.y, width: r.width, height: r.height, bottom: r.bottom}; };
  const pane = [...document.querySelectorAll('div')].find(e =>
    /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.querySelector('input[placeholder^="Search modules"]'));
  const selects = [...document.querySelectorAll('select')];
  const show = selects.find(s => [...s.options].some(o => o.text === 'All modules'));
  const version = selects.find(s => [...s.options].every(o => /^\\d+\\.\\d+\\.\\d+/.test(o.text)));
  const heading = [...document.querySelectorAll('*')].find(e => e.children.length === 0 &&
    e.innerText && e.innerText.trim() === 'Selected Module');
  let panel = heading;
  while (panel && !/Get from catalog/.test(panel.innerText)) panel = panel.parentElement;
  const details = [...pane.querySelectorAll('button')].filter(b => b.innerText.trim() === 'Details');
  let card = details[0];
  while (card && card.getBoundingClientRect().height < 120) card = card.parentElement;
  const pager = [...pane.querySelectorAll('button')].find(b => /Next/.test(b.innerText));
  return {
    pane: box(pane), paneScroll: pane.scrollTop, filterTop: show.getBoundingClientRect().top,
    panel: panel ? box(panel) : null, panelText: panel ? panel.innerText.trim().split(/\\n+/) : null,
    versions: version ? [...version.options].map(o => o.text) : null,
    versionShown: version ? version.options[version.selectedIndex].text : null,
    cards: details.length, card: card ? box(card) : null,
    cardText: card ? card.innerText.trim().split(/\\n+/) : null,
    pager: pager ? box(pager) : null,
    store: (s => s.options[s.selectedIndex].text)(selects.find(s => [...s.options].some(o => o.value === 'prod'))),
  };
}"""


def capture_catalog(browser: Browser, content_px: int, header: bool) -> tuple[Image.Image, dict[str, Any]]:
    """One real viewport of the public Module Catalog: read-only, nothing installed."""
    scale = content_px / CATALOG_VIEWPORT
    page = browser.new_page(
        viewport={"width": CATALOG_VIEWPORT, "height": 900}, device_scale_factor=scale
    )
    page.goto(CATALOG_URL, wait_until="networkidle", timeout=120_000)
    page.get_by_role("button", name="Details").first.wait_for(timeout=60_000)
    all_cards = page.get_by_role("button", name="Details").count()
    page.get_by_placeholder("Search modules").fill("Longevity")
    page.get_by_role("button", name="Search", exact=True).click()
    page.wait_for_function(
        "() => [...document.querySelectorAll('button')].filter(b => b.innerText.trim() === 'Details').length === 1",
        timeout=30_000,
    )
    page.locator(
        "xpath=//*[normalize-space(text())='Longevity Map']"
        "/ancestor::*[.//button[contains(., 'Details')]][1]//button[contains(., 'Details')]"
    ).first.click()
    page.get_by_role("button", name="Get from catalog").wait_for(timeout=30_000)
    page.wait_for_function(
        "() => /Selected Module\\s+Longevity Map/.test(document.body.innerText)", timeout=30_000
    )
    page.wait_for_timeout(1500)
    state = page.evaluate(CATALOG_STATE_JS)
    # Show the newest version in the picker, the one the card names.
    newest = state["versions"][-1]
    page.locator("select").filter(has=page.locator(f"option[value='{newest}']")).select_option(newest)
    page.wait_for_timeout(2500)
    state = page.evaluate(CATALOG_STATE_JS)
    # Cut the viewport just under the selected-module panel, then scroll the catalog pane
    # (it scrolls on its own) to its filter row, so that the filters, the search, the card
    # and the pager all show and nothing is cut through.
    scroll_js = """(delta) => { const pane = [...document.querySelectorAll('div')].find(e =>
      /(auto|scroll)/.test(getComputedStyle(e).overflowY) &&
      e.querySelector('input[placeholder^="Search modules"]')); pane.scrollTop += delta; }"""
    # Both columns end a fixed distance above the viewport's bottom edge and scroll inside.
    margin = 900 - state["pane"]["bottom"]
    scroll = state["filterTop"] - state["pane"]["y"] - 6
    lowest = (state["pager"] or state["card"])["bottom"] - scroll
    height = int(max(state["panel"]["bottom"], lowest) + 6 + margin)
    page.set_viewport_size({"width": CATALOG_VIEWPORT, "height": height})
    page.wait_for_timeout(800)
    page.evaluate(scroll_js, scroll)
    page.wait_for_timeout(500)
    state = page.evaluate(CATALOG_STATE_JS)
    lowest = (state["pager"] or state["card"])["bottom"]
    if lowest > state["pane"]["bottom"] or state["filterTop"] < state["pane"]["y"]:
        raise typer.BadParameter("the catalog pane cuts its filter row or its pager")
    top = 0 if header else int(state["pane"]["y"] - 10)
    clip = {"x": 0, "y": top, "width": CATALOG_VIEWPORT, "height": height - top}
    image = Image.open(io.BytesIO(page.screenshot(clip=clip))).convert("RGB")
    viewport_clip = [clip]
    facts = {
        "url": page.url,
        "viewport_css_px": [CATALOG_VIEWPORT, height],
        "clip_css_px": clip,
        "page_header_shown": header,
        "filter_row_top_css_px": state["filterTop"],
        "catalog_pane_top_css_px": state["pane"]["y"],
        "device_scale_factor": round(scale, 4),
        "store": state["store"],
        "cards_before_search": all_cards,
        "search": "Longevity",
        "cards_after_search": state["cards"],
        "card": state["cardText"],
        "selected_module_panel": state["panelText"],
        "version_picker_options": state["versions"],
        "version_picker_shows": state["versionShown"],
        "text_sizes_css_px": page.evaluate(TEXT_SIZES_JS, viewport_clip),
    }
    page.close()
    return image, facts


def label_font(size: int) -> ImageFont.FreeTypeFont:
    path = subprocess.run(
        ["fc-match", "-f", "%{file}", "DejaVu Sans:bold"], capture_output=True, text=True, check=True
    ).stdout
    return ImageFont.truetype(path, size)


def assemble(catalog: Image.Image, clips: list[Image.Image], continues: list[bool]) -> Image.Image:
    content = clips[0].width
    if catalog.width != content:
        catalog = catalog.resize((content, round(catalog.height * content / catalog.width)), Image.LANCZOS)
    gaps = [0] + [0 if cont else SKIP_GAP_PX for cont in continues[1:]]
    report_height = sum(clip.height for clip in clips) + sum(gaps)
    canvas = Image.new("RGB", (GUTTER_PX + content, catalog.height + PANEL_GAP_PX + report_height), "white")
    canvas.paste(catalog, (GUTTER_PX, 0))
    y = catalog.height + PANEL_GAP_PX
    panel_b_top = y
    for clip, gap in zip(clips, gaps, strict=True):
        y += gap
        canvas.paste(clip, (GUTTER_PX, y))
        y += clip.height
    draw = ImageDraw.Draw(canvas)
    font = label_font(84)
    draw.text((14, 4), "a", font=font, fill="black")
    draw.text((14, panel_b_top + 4), "b", font=font, fill="black")
    return canvas


@app.command()
def main(
    report: Path = typer.Option(DEFAULT_REPORT, help="Stored HTML report for panel b."),
    out: Path = typer.Option(DEFAULT_OUT, help="Where the figure is written."),
    header: bool = typer.Option(
        True, help="Keep the site's navigation bar above panel a (about 17 mm of the height at 178 mm)."
    ),
    study: bool = typer.Option(
        False,
        help="Add the row's Supporting studies line down to the end of its first study "
        "(about 49 mm more at 178 mm, which takes the figure past a page).",
    ),
    font_cache: Path = typer.Option(
        Path.home() / ".cache" / "just-dna-lite" / "fonts" / "inter-4.1",
        help="Where Inter is kept for the browser.",
    ),
) -> None:
    """Capture both panels and write the figure and its capture record."""
    fontconfig = ensure_inter(font_cache)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            proxy=proxy_settings(), env={**os.environ, "FONTCONFIG_FILE": str(fontconfig)}
        )
        clips, report_facts = capture_report(browser, report, study)
        catalog, catalog_facts = capture_catalog(browser, clips[0].width, header)
        browser.close()
    figure = assemble(catalog, clips, report_facts["continues_previous_clip"])
    dpi = figure.width / (PRINT_WIDTH_MM / 25.4)
    out.parent.mkdir(parents=True, exist_ok=True)
    figure.save(out, dpi=(dpi, dpi), optimize=True)

    content_mm = PRINT_WIDTH_MM * (figure.width - GUTTER_PX) / figure.width

    def in_points(sizes: list[list[Any]], css_width: float) -> list[dict[str, Any]]:
        rows = [
            {"font": key.split(" ", 1)[1], "css_px": float(key.split(" ", 1)[0]),
             "pt_at_print_width": round(float(key.split(" ", 1)[0]) * content_mm / css_width / 25.4 * 72, 2),
             "examples": examples}
            for key, examples in sizes
        ]
        return sorted(rows, key=lambda row: row["pt_at_print_width"])

    report_facts["text_sizes"] = in_points(report_facts.pop("text_sizes_css_px"), report_facts["clip_width_css_px"])
    catalog_facts["text_sizes"] = in_points(catalog_facts.pop("text_sizes_css_px"), CATALOG_VIEWPORT)
    record = {
        "figure": out.name,
        "captured": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "pixels": list(figure.size),
        "print_width_mm": PRINT_WIDTH_MM,
        "print_height_mm": round(PRINT_WIDTH_MM * figure.height / figure.width, 1),
        "dpi_at_print_width": round(dpi),
        "panel_a": catalog_facts,
        "panel_b": {
            "report": str(report.resolve().relative_to(ROOT)) if report.resolve().is_relative_to(ROOT) else report.name,
            "report_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
            **report_facts,
        },
        "fonts": {"inter": INTER_URL, "inter_sha256": INTER_SHA256},
    }
    record_path = out.with_suffix(".capture.json")
    record_path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    typer.echo(f"{out}: {figure.width} x {figure.height} px, {record['print_height_mm']} mm tall at "
               f"{PRINT_WIDTH_MM:.0f} mm, {record['dpi_at_print_width']} dpi; record in {record_path.name}")


if __name__ == "__main__":
    app()
