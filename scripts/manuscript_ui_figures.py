# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "playwright==1.66.0",
#     "pillow>=11",
#     "typer>=0.15",
# ]
# ///
"""Photograph the cohort interface for the manuscript and lay each picture out with numbered marks and a legend.

    uv run --script scripts/manuscript_ui_figures.py --base http://127.0.0.1:3951 --user USER --cohort ID --out DIR

The pages are photographed as served. Nothing in them is edited: requests that would change anything are refused in
the browser, and a mark is a numbered disc laid over the picture at the element it names. Every element a mark names
must be on the page, or the script stops. Each figure is written as a PNG at its printed width (178 mm) with a
capture.json saying when, at which commit, on whose genomes and with which module versions it was taken.
"""

from __future__ import annotations

import base64
import datetime
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import typer
from playwright.sync_api import Browser, Locator, Page, Route, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FONTS = Path.home() / ".cache" / "just-dna-lite" / "fonts" / "inter-4.1"
PRINT_MM, DPI = 178.0, 450
SHEET = 1100  # CSS pixels across a finished figure
MARK = "#C2185B"


@dataclass
class Panel:
    letter: str
    title: str
    image: bytes
    width: float
    height: float
    marks: list[tuple[float, float, str, str]] = field(default_factory=list)  # x, y, name, what it is


def refuse_writes(route: Route) -> None:
    route.continue_() if route.request.method == "GET" else route.abort()


def photograph(page: Page, letter: str, title: str, clip: dict[str, float],
               marks: list[tuple[Locator, str, str, str]]) -> Panel:
    """Clip the window; each mark is (element, corner, name, note), its disc centred on that corner
    ("mr" is middle right); a corner ending in "+" sets the disc just past the element's side, clear of its text, and "-" just inside."""
    spots = []
    for element, corner, name, note in marks:
        element.first.wait_for(state="visible", timeout=30000)
        b = element.first.bounding_box()
        assert b, name
        x = b["x"] + {"l": 0, "c": b["width"] / 2, "r": b["width"]}[corner[1]]
        y = b["y"] + {"t": 0, "m": b["height"] / 2, "b": b["height"]}[corner[0]]
        if corner[2:] in ("+", "-"):
            x += 17 if (corner[1] == "r") == (corner[2] == "+") else -17
        x, y = x - clip["x"], y - clip["y"]
        if not (0 <= x <= clip["width"] and 0 <= y <= clip["height"]):
            raise SystemExit(f"panel {letter}: {name!r} lies outside the picture ({x:.0f}, {y:.0f} in {clip})")
        spots.append((min(max(x, 12), clip["width"] - 12), min(max(y, 12), clip["height"] - 12), name, note))
    return Panel(letter, title, page.screenshot(clip=clip), clip["width"], clip["height"], spots)


def lay_out(browser: Browser, panels: list[Panel], out: Path, legends: bool = True) -> None:
    """One sheet: each panel's picture with its marks, its legend under it."""
    face = "".join(
        f"@font-face{{font-family:Sheet;font-weight:{w};src:url(data:font/ttf;base64,"
        f"{base64.b64encode((FONTS / f'Inter-{n}.ttf').read_bytes()).decode()})}}"
        for w, n in ((400, "Regular"), (600, "SemiBold"), (700, "Bold")))
    body, n = "", 0
    for p in panels:
        scale = SHEET / p.width
        discs = legend = ""
        for x, y, name, note in p.marks:
            n += 1
            discs += f'<b class="disc" style="left:{x * scale:.1f}px;top:{y * scale:.1f}px">{n}</b>'
            legend += f'<li><b class="disc">{n}</b><span><strong>{name}</strong> {note}</span></li>'
        heading = f'<h2><i>{p.letter}</i>{p.title}</h2>' if p.title else ''
        body += (f'{heading}<div class="shot" style="height:{p.height * scale:.1f}px">'
                 f'<img src="data:image/png;base64,{base64.b64encode(p.image).decode()}">{discs}</div>' + (f'<ul class="{"two" if len(p.marks) in (2, 4) else "three"}">{legend}</ul>' if legends else '<ul></ul>'))
    html = f"""<meta charset="utf-8"><style>{face}
      *{{box-sizing:border-box}} body{{margin:0;width:{SHEET}px;font:400 15.5px/1.32 Sheet;color:#1B2733;background:#fff}}
      h2{{font-size:19px;margin:0 0 8px;font-weight:700}} h2 i{{font-style:normal;font-size:22px;margin-right:12px}}
      ul+h2{{margin-top:24px}} .shot{{position:relative;border:1.5px solid #9AA7B2;border-radius:6px}}
      .shot img{{width:100%;height:100%;display:block;border-radius:5px}}
      .disc{{display:inline-flex;align-items:center;justify-content:center;width:25px;height:25px;border-radius:50%;
        background:{MARK};color:#fff;font-size:15px;line-height:1;font-weight:700;flex:none;box-shadow:0 0 0 2.5px #fff}}
      .shot .disc{{position:absolute;transform:translate(-50%,-50%)}}
      ul{{list-style:none;margin:11px 0 0;padding:0;display:grid;grid-template-columns:repeat(3,1fr);gap:8px 20px}} ul.two{{grid-template-columns:1fr 1fr}}
      li{{display:flex;gap:9px;align-items:flex-start}} strong{{font-weight:600}}</style>{body}"""
    pixels = PRINT_MM / 25.4 * DPI
    page = browser.new_page(viewport={"width": SHEET, "height": 100}, device_scale_factor=pixels / SHEET)
    page.set_content(html)
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(400)
    page.screenshot(path=str(out), full_page=True)
    page.close()


def main(base: str = "http://127.0.0.1:3951", user: str = "public-genomes", cohort: str = "",
         comparison: Path = typer.Option(..., help="The comparison report's HTML file"),
         modules: Path = typer.Option(..., help="The folder of installed modules the run used"),
         module: str = "Coronary Artery Disease", gene: str = "", shown: int = 2, trait: str = "", out: Path = Path("."),
         chrome: Path = typer.Option(..., envvar="JUST_DNA_CHROMIUM", help="The Chromium to drive"),
         proxy: str = "", only: str = "cohort,scores,ancestry,catalog") -> None:
    out.mkdir(parents=True, exist_ok=True)
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()

    # The published commit the app's code is at: a figure branch's own commits may be rewritten.
    commit = git("merge-base", "HEAD", "origin/main")
    if changed := git("diff", "--name-only", commit, "--", "ui", "src", "just-dna-pipelines", "modules.yaml"):
        raise SystemExit(f"the app's code differs from the published {commit[:9]}: {changed}")
    versions = {m.parent.name.replace("__", "/", 1): json.loads(m.read_text())["identity"]["version"]
                for m in sorted(modules.glob("*/manifest.json"))}
    if not versions:
        raise SystemExit(f"no installed module under {modules}")
    record = {"captured": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"), "commit": commit,
              "samples": {"antonkulaga": "Anton Kulaga, Zenodo 18370498, CC0",
                          "SIMHIFQTILQ.hard-filtered": "Livia Zaharia, Zenodo 19487816, CC-BY-4.0"},
              "modules": versions, "comparison_report": comparison.name}
    errors: list[str] = []
    with sync_playwright() as pw:
        args = ["--no-sandbox"] + ([f"--proxy-server={proxy}", "--proxy-bypass-list=127.0.0.1"] if proxy else [])
        browser = pw.chromium.launch(executable_path=str(chrome), args=args)

        def open_page(url: str, height: int = 900, width: int = SHEET) -> Page:
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=3)
            page.on("pageerror", lambda e: errors.append(str(e)[:300]))
            page.route(f"{base}/api/**", refuse_writes)
            page.goto(url)
            return page

        def cohort_page(tab: str, height: int, width: int) -> Page:
            page = open_page(f"{base}/?user={user}&cohort={cohort}", height, width)
            page.get_by_role("button", name="New analysis").wait_for(timeout=60000)
            page.locator(".ui.tabular.menu .item", has_text=tab).first.click()
            page.wait_for_timeout(5000)
            return page

        def save(name: str, panels: list[Panel], legends: bool = True) -> None:
            lay_out(browser, panels, out / f"{name}.png", legends)
            capture = {"figure": f"{name}.png", **record, "print_width_mm": PRINT_MM, "dpi_at_print_width": DPI, "panels": [
                {"panel": p.letter, "title": p.title, "clip_css_px": [p.width, p.height],
                 "pt_per_css_px": round(PRINT_MM / 25.4 * 72 / p.width, 3), "marks": [f"{a} {b}" for *_, a, b in p.marks]}
                for p in panels], "page_errors": errors}
            (out / f"{name}.capture.json").write_text(json.dumps(capture, indent=1, ensure_ascii=False) + "\n")
            typer.echo(f"{name}: {len(panels)} panels, {sum(len(p.marks) for p in panels)} marks")

        def main_panel(page: Page, bottom: float) -> dict[str, float]:
            """The open cohort without the sidebar and the top bar, down to `bottom`."""
            box = page.locator(".sample-tabs").first.bounding_box()
            assert box
            return {"x": box["x"] - 10, "y": box["y"] - 8, "width": box["width"] + 20, "height": bottom - box["y"] + 8}

        def bottom_of(element: Locator, pad: float = 10) -> float:
            box = element.bounding_box()
            assert box
            return round(box["y"] + box["height"] + pad)

        wanted = set(only.split(","))
        if "cohort" in wanted:
            page = cohort_page("About cohort", 1100, 1090)
            members = page.locator("table", has_text="Licence").first
            tabs = page.locator(".sample-tabs").first
            window = photograph(page, "a", "A cohort open in the web interface",
                                {"x": 0, "y": 0, "width": 1090, "height": bottom_of(members.locator("tbody tr").first, 4)}, [
                (page.locator("aside, .sidebar").get_by_text("samples", exact=False), "mr", "Cohorts.",
                 "Genomes grouped under a name, with an example built in"),
                (page.get_by_role("button", name="New analysis"), "ml+", "New analysis.",
                 "Annotates, scores or compares every member"),
                (tabs.locator(".item", has_text="Analysis runs"), "tr", "Results by kind.",
                 "Reports, scores, ancestry, tables and past runs"),
                (page.get_by_text("Who is in it").last, "mr+", "Members.",
                 "Each file's genome build, licence and modules run"),
            ])
            page.close()
            report = open_page(f"file://{comparison}", 1500, 1490)
            report.wait_for_timeout(2500)
            tab = report.locator(".report-tab", has_text=module)
            if tab.count():
                tab.first.click()
            report.wait_for_timeout(3500)
            grid = report.locator(".tabulator:visible").first
            grid.scroll_into_view_if_needed()
            report.evaluate("el => window.scrollBy(0, el.getBoundingClientRect().top - 260)", grid.element_handle())
            report.wait_for_timeout(2500)
            rows = grid.locator(".tabulator-row:not(.tabulator-group):visible")
            row = rows.filter(has_text=gene).first if gene else rows.first
            head, last = grid.bounding_box(), rows.nth(shown - 1)
            assert head
            table = photograph(report, "b", f"The same cohort compared: {module}",
                               {"x": head["x"] - 6, "y": head["y"] - 2, "width": head["width"] + 12,
                                "height": bottom_of(last, 4) - head["y"] + 2}, [
                (row.get_by_text(re.compile("Different|Same|One inferred|Read for"), exact=False), "mr+", "One row per position.",
                 "The badge says whether the genomes differ there"),
                (row.locator(".tier-badge").first, "mr+", "Evidence tier.", "The module's own grade of the evidence"),
                (row.get_by_text(re.compile(r"\d+ papers?")).last, "mr-", "Sources.",
                 "The studies, their populations, and whether they include each person's ancestry"),
                (grid.locator(".tabulator-col:visible").nth(-2), "br-", "A column per person.",
                 "The genotype, read from the file or inferred, and the finding"),
                (row.locator(".effect-bar:visible, .effect-dot:visible").last, "mr+", "Effect.",
                 "The study's effect per copy times this person's copies; the middle line is no effect"),
            ])
            report.close()
            save("figure-1-cohort-interface", [window, table])
        if "scores" in wanted:
            page = cohort_page("Polygenic scores", 1500, 1440)
            if trait:
                page.get_by_placeholder("Filter by trait or id").fill(trait)
                page.wait_for_timeout(1500)
            chart = page.locator(".vega-embed:visible").first
            if not chart.count():  # since 28 December 2026 a filtered trait's row stays closed
                page.get_by_text(trait or "scores", exact=bool(trait)).first.click()
            chart.wait_for(timeout=120000)
            page.wait_for_timeout(2500)
            save("figure-5-ldl-scores", [photograph(page, "", "", main_panel(page, bottom_of(chart)), [
                (page.get_by_text("Choose from the catalog"), "tr", "Choosing scores.",
                 "By trait or PGS Catalog identifier, scored for every member"),
                (page.get_by_text("Median percentile", exact=False).first, "mr", "Each person's summary.",
                 "Middle percentile, most reliable model and how far the models agree"),
                (page.get_by_text("compared with", exact=False).first, "mr", "Reference group.",
                 "The population each genome is placed in, from its inferred ancestry"),
                (chart, "tl", "Distribution.",
                 "Each dot and its dashed line is one model; a solid line is a person's median; grey dashes are percentiles"),
            ])])
            page.close()
        if "ancestry" in wanted:
            page = cohort_page("Ancestry", 3600, 1400)
            page.get_by_text("Neanderthal share").first.wait_for(timeout=120000)
            page.wait_for_timeout(30000)
            def top_of(text: str) -> float:
                box = max((b for e in page.get_by_text(text, exact=True).all() if e.is_visible() and (b := e.bounding_box())), key=lambda b: b["y"])
                assert box, text
                return box["y"]
            tabs = page.locator(".sample-tabs").first.bounding_box()
            assert tabs
            split = top_of("Mixture over gnomAD's groups") - 22
            end = bottom_of(page.get_by_text("Neanderthal share", exact=True).locator("visible=true").last.locator("xpath=.."), 14)
            x, w = tabs["x"] - 10, tabs["width"] + 20
            save("figure-s-ancestry", [photograph(page, "", "", {"x": x, "y": tabs["y"] - 8, "width": w, "height": split - tabs["y"] + 8}, [
                (page.get_by_text("Not a match for commercial ancestry services", exact=False).first, "tl+", "What it is for.", "The continental group that polygenic scores need; not a match for commercial services"),
                (page.get_by_text("Nearest European reference group", exact=True).locator("visible=true").last, "mr+", "European group.", "The nearest of 11 European reference groups, with how firm the placement is"),
                (page.get_by_text("Continental group", exact=True).locator("visible=true").last, "mr+", "Continental group.", "The nearest of five reference groups"),
                (page.get_by_text("Nearest reference populations", exact=True).locator("visible=true").last, "mr+", "Nearest populations.", "Only the broad group is said where the genome is not close to the panel"),
            ])])
            save("figure-s-ancestry-mixtures", [photograph(page, "", "", {"x": x, "y": split, "width": w, "height": end - split}, [
                (page.get_by_text("Mixture over gnomAD's groups", exact=True).locator("visible=true").last, "mr+", "Mixture.", "Shares that resemble gnomAD's groups; not evidence of that ancestry"),
                (page.get_by_text("Ancient sources of European ancestry", exact=True).locator("visible=true").last, "mr+", "Ancient sources.", "Rough shares of three populations of 5,000 to 9,000 years ago"),
                (page.get_by_text("Neanderthal share", exact=True).locator("visible=true").last, "mr+", "Neanderthal share.", "With its range; people of one group cannot be told apart by it"),
            ])])
            page.close()
        if "catalog" in wanted:
            page = open_page(f"{base}/catalog/", 760, 1200)
            page.get_by_text("just-dna-seq/coronary", exact=True).first.wait_for(timeout=60000)
            page.wait_for_timeout(1500)
            card = page.get_by_text("just-dna-seq/coronary", exact=True).first
            save("figure-s-module-catalog", [photograph(page, "", "", {"x": 0, "y": 64, "width": 1200, "height": 696}, [
                (page.locator(".catalog-sidebar").first, "tr", "Filters.", "By species, publisher and order"),
                (page.get_by_text("On this machine").first, "mr", "Installed modules.", "With their versions"),
                (card, "mr+", "A module.", "Publisher, description, release dates and licence"),
                (page.get_by_text("default", exact=True).first, "mr+", "Version.", "The newest, and the one installed here"),
            ])])
            page.close()
        browser.close()
    typer.echo(f"page errors: {errors}")


if __name__ == "__main__":
    typer.run(main)
