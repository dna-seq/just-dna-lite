# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright", "typer"]
# ///
"""Click every in-page link of a rendered report's trait indexes, and each tab's "What inferred means" inside an opened
row, and say whether each one lands on its target.

    uv run --script scripts/report_links_land.py REPORT.html [--width 1280 --width 390] [--wait 6]

A trait index link ("Traits in this module: ...") points at a table further down a module's tab. Tables above the
target are drawn as they come near the window and grow, so a link once stopped 893 to 6,138 px short, inside an
earlier section, with no test seeing it (the module seat's substitute reviewer on a cohort page, 2026-12-24). For
each link this opens the page afresh, opens the link's tab, clicks the link, waits for the tables to draw and
measures how far the target stands from its place under the tab bar (its `scroll-margin-top`). A link off by more
than 4 px fails, unless the page is scrolled to its end with the target in view. It also clicks a fixed-seed
sample of the links to single rows (`--row-links`, 12 a width; the chips in "Each person's counts..." and the like),
which must end with the row's top in the window: 11 of 86 stood up to 51,485 px off on the seven-person Bones page
(2026-12-25). Where such a link stands in one person's block of a comparison, the row must also be open on that person,
with their column in view and the row's top clear of the column heads: at 1280 px the last four of seven people's columns lie off the screen. Exit 0 every link landed, 1 one missed, 4 not assessed (no Chromium, or no such link in the page).
Chromium: `$JUST_DNA_CHROMIUM`, else the newest one Playwright downloaded.
"""
import os
import random
import sys
from pathlib import Path
from typing import Annotated, Optional

import typer
from playwright.sync_api import sync_playwright

TOLERANCE_PX = 4
CHROMIUM_ENV = "JUST_DNA_CHROMIUM"
# Every trait index link names a table of its own module: `module-<name>-<title as a slug>`.
INDEX_LINKS = "p.trait-index a[href^='#module-'], .trait-index a[href^='#module-']"

# Every link to one row goes through the page's `revealRow`.
ROW_LINKS = 'a[onclick^="revealRow"]'
# Open the tab and the folds a link sits in, as a reader does before clicking it, and give the row it names.
OPEN_AROUND_LINK = """([links, nth]) => { const a = document.querySelectorAll(links)[nth];
    const tabbed = a.closest('[data-tab-label], [data-tab="overview"]');
    const label = tabbed && tabbed.dataset.tabLabel;
    const tab = label && [...document.querySelectorAll('.report-tab')].find(t => t.textContent.trim().startsWith(label));
    if (tab) tab.click();
    for (let f = a.closest('details'); f; f = f.parentElement.closest('details')) f.open = true;
    a.scrollIntoView({block: 'center'}); return a.getAttribute('href').slice(1); }"""

# Whose block of a comparison a link stands in, and where the row it opened shows that person: "" when all is well.
LINK_PERSON = """([links, nth]) => { const b = document.querySelectorAll(links)[nth].closest('[data-person]');
    return b ? b.getAttribute('data-person') : null; }"""
PERSON_FAULT = """([id, person]) => { const row = document.getElementById(id);
    const detail = row.querySelector(':scope > .grid-detail') || (row.nextElementSibling && !row.nextElementSibling.hidden ? row.nextElementSibling : null);
    const focus = detail && detail.querySelector('.detail-group.group-focus');
    if (!focus) return 'the row is not open on ' + person;
    if (!focus.querySelector('.group-head').textContent.includes(person)) return 'the row is open on someone else than ' + person;
    const holder = row.closest('.tabulator-tableholder');
    if (!holder) return '';
    const under = row.closest('.tabulator').querySelector('.tabulator-header').getBoundingClientRect().bottom - row.getBoundingClientRect().top;
    if (under > 2) return 'the column heads cover the top ' + Math.round(under) + ' px of the row';
    const heads = [...row.closest('.tabulator').querySelectorAll('.tabulator-col')];
    const head = heads.find(h => h.textContent.trim().startsWith(person));
    const cell = head && row.querySelector('.tabulator-cell[tabulator-field="' + head.getAttribute('tabulator-field') + '"]');
    if (!cell) return 'no column for ' + person;
    const c = cell.getBoundingClientRect(), v = holder.getBoundingClientRect();
    const left = Math.max(v.left, ...[...row.querySelectorAll('.tabulator-frozen')].map(f => f.getBoundingClientRect().right));
    return c.left >= left - 2 && c.right <= v.left + holder.clientWidth + 2 ? '' : person + "'s column is out of view (" + Math.round(c.left) + ' to ' + Math.round(c.right) + ' px)'; }"""

cli = typer.Typer(add_completion=False, help=__doc__)


def find_chromium() -> Optional[Path]:
    named = os.getenv(CHROMIUM_ENV)
    if named:
        return Path(named) if Path(named).is_file() else None
    cache = Path(os.getenv("PLAYWRIGHT_BROWSERS_PATH", Path.home() / ".cache" / "ms-playwright"))
    found = sorted(cache.glob("chromium-*/chrome-linux*/chrome"), reverse=True)
    return found[0] if found else None


def link_targets(page) -> list[str]:
    """Each distinct target of a link in a trait index, else of any `#module-...-...` link (older pages)."""
    ids = page.evaluate(f"""() => Array.from(document.querySelectorAll("{INDEX_LINKS}")).map(a => a.getAttribute('href').slice(1))""")
    if not ids:
        ids = page.evaluate(r"""() => Array.from(document.querySelectorAll('a[href^="#module-"]'))
            .map(a => a.getAttribute('href').slice(1)).filter(id => /^module-.+-.+/.test(id) && document.getElementById(id))""")
    return list(dict.fromkeys(ids))


@cli.command()
def main(
    report: Annotated[Path, typer.Argument(help="A rendered report or comparison page")],
    width: Annotated[list[int], typer.Option(help="Window widths, px")] = [1280, 390],
    wait: Annotated[float, typer.Option(help="Seconds to wait after a click for the tables to draw")] = 6.0,
    row_links: Annotated[int, typer.Option(help="How many links to single rows to click per width, a fixed-seed sample")] = 12,
    rows_only: Annotated[bool, typer.Option(help="Click only the links inside opened rows, not the trait indexes")] = False,
) -> None:
    chromium = find_chromium()
    if chromium is None:
        print(f"not assessed: no Chromium (set ${CHROMIUM_ENV})")
        raise typer.Exit(4)
    url = report.resolve().as_uri()
    missed, checked = 0, 0
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=str(chromium), args=["--no-sandbox"])
        for w in width:
            page = browser.new_page(viewport={"width": w, "height": 844 if w < 600 else 900})
            page.goto(url)
            page.wait_for_timeout(1500)
            targets = [] if rows_only else link_targets(page)
            for target in targets:
                page.goto(url)
                page.wait_for_timeout(1500)
                tab = page.evaluate(f"""() => {{ const s = document.getElementById({target!r}); const t = s && s.closest('[data-tab-label]');
                    return t ? t.getAttribute('data-tab-label') : null; }}""")
                # A page of one module draws no tab bar.
                if tab and page.locator(".report-tab").count():
                    page.locator(".report-tab", has_text=tab).first.click()
                    page.wait_for_timeout(800)
                # The index's own link: the "In this tab" row may hold the same one.
                page.evaluate("() => document.querySelectorAll('.trait-index details').forEach((d) => { d.open = true; })")
                page.locator(f'.trait-index a[href="#{target}"]').first.click()
                page.wait_for_timeout(int(wait * 1000))
                off, at_end = page.evaluate(f"""() => {{ const e = document.getElementById({target!r}); const top = e.getBoundingClientRect().top;
                    const room = document.documentElement.scrollHeight - window.scrollY - window.innerHeight;
                    return [Math.round(top - (parseFloat(getComputedStyle(e).scrollMarginTop) || 0)), room <= 1 && top >= 0 && top < window.innerHeight]; }}""")
                checked += 1
                # A target near the page's end cannot reach the top: the page is scrolled as far as it goes and the
                # target is in view (the seven-person page's last Eyes table stood 370 px down).
                landed = abs(off) <= TOLERANCE_PX or at_end
                missed += not landed
                print(f"{w}px {target}: {'landed' if landed else f'MISSED by {off} px'}", flush=True)
            page.goto(url)
            page.wait_for_timeout(1500)
            found = page.locator(ROW_LINKS).count()
            for nth in sorted(random.Random(1).sample(range(found), min(row_links, found))):
                page.goto(url)
                page.wait_for_timeout(1000)
                row_id = page.evaluate(OPEN_AROUND_LINK, [ROW_LINKS, nth])
                page.wait_for_timeout(700)
                person = page.evaluate(LINK_PERSON, [ROW_LINKS, nth])
                page.locator(ROW_LINKS).nth(nth).click()
                page.wait_for_timeout(int(wait * 1000))
                box = page.evaluate("""id => { const e = document.getElementById(id); if (!e) return null;
                    const b = e.getBoundingClientRect(); return [Math.round(b.top), Math.round(b.height), window.innerHeight]; }""", row_id)
                checked += 1
                landed = box is not None and box[1] > 0 and -TOLERANCE_PX <= box[0] < box[2]
                fault = page.evaluate(PERSON_FAULT, [row_id, person]) if landed and person else ""
                landed = landed and not fault
                missed += not landed
                where = "no such row" if box is None else fault or f"its top {box[0]} px from the window's"
                print(f"{w}px row {row_id}: {'landed' if landed else f'MISSED, {where}'}{f' ({person})' if person else ''}", flush=True)
            # A link inside an opened row ("What inferred means"): the row's panel stops its clicks from bubbling, so
            # this is a path of its own (the module seat's substitute reviewer, sleep 1.0.9: 7,429 px short).
            tabs = page.locator(".report-tab").all_inner_texts()
            for tab in tabs:
                page.goto(url)
                page.wait_for_timeout(1500)
                page.locator(".report-tab", has_text=tab).first.click()
                page.wait_for_timeout(1200)
                rows = page.locator(".tabulator-row:visible", has=page.locator(".restored-badge"))
                if rows.count() == 0:
                    continue
                rows.first.locator(".detail-toggle").first.click()
                page.wait_for_timeout(800)
                link = page.locator('.grid-detail a[href="#inferred"]:visible').first
                if link.count() == 0:
                    continue
                link.click()
                page.wait_for_timeout(int(wait * 1000))
                off, at_end = page.evaluate("""() => { const e = document.getElementById('inferred'); const top = e.getBoundingClientRect().top;
                    const room = document.documentElement.scrollHeight - window.scrollY - window.innerHeight;
                    return [Math.round(top - (parseFloat(getComputedStyle(e).scrollMarginTop) || 0)), room <= 1 && top >= 0 && top < window.innerHeight]; }""")
                checked += 1
                landed = abs(off) <= TOLERANCE_PX or at_end
                missed += not landed
                print(f"{w}px {tab}, an opened row's 'What inferred means': {'landed' if landed else f'MISSED by {off} px'}", flush=True)
            page.close()
        browser.close()
    if checked == 0:
        print("not assessed: no trait index link and no row link in the page")
        raise typer.Exit(4)
    print(f"{checked - missed} of {checked} links landed")
    raise typer.Exit(1 if missed else 0)


if __name__ == "__main__":
    sys.exit(cli())
