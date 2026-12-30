"""Photograph the Ages and risks tab of a comparison report in three parts.

usage: ages_capture.py REPORT.html OUT_PREFIX WIDTH_CSS_PX
Writes OUT_PREFIX-a.png (England's group, its first 13 rows), -b.png (England's group, the other rows)
and -c.png (Finland's group and the group with no age). Nothing is added to the page; rows not kept, the
tab's heading and opening text (a and b) or all but its closing line (c), and the floating button are hidden.
"""
import sys
from playwright.sync_api import sync_playwright
src, out, width = sys.argv[1], sys.argv[2], int(sys.argv[3])
SPLIT = 13
HIDE = """([keep, lo, hi, closing]) => { const sec = document.querySelector('#ages-and-risks'); let cur = null, n = 0; const shown = [];
 for (const el of sec.querySelectorAll('.ages-scroll .ages-rows > *')) {
   if (el.matches('h3.ages-group')) { cur = el.dataset.source; n = 0; if (!keep.includes(cur)) el.style.display = 'none'; continue; }
   const i = n++; if (!keep.includes(cur) || i < lo || i >= hi) el.style.display = 'none'; else shown.push((el.querySelector('.ages-name') || el).innerText.split('\\n')[0]); }
 const intro = [...sec.querySelectorAll('p.section-kicker, h2, p.section-intro')];
 intro.forEach((e, i) => { if (!(closing && i === intro.length - 1)) e.style.display = 'none'; });
 return shown; }"""
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    for name, keep, lo, hi, closing in (("a", ["england"], 0, SPLIT, False), ("b", ["england"], SPLIT, 999, False),
                                        ("c", ["finland", "none"], 0, 999, True)):
        pg = b.new_page(viewport={"width": width, "height": 950}, device_scale_factor=2)
        pg.goto("file://" + src, wait_until="load", timeout=180000)
        pg.wait_for_timeout(2500)
        tabs = pg.locator(".report-tab")
        for i, n in enumerate(tabs.all_inner_texts()):
            if n.strip().startswith("Ages and risks"): tabs.nth(i).click()
        pg.wait_for_timeout(1000)
        shown = pg.evaluate(HIDE, [keep, lo, hi, closing])
        pg.add_style_tag(content='#toTop { display: none !important; }')
        pg.wait_for_timeout(800)
        sec = pg.locator("#ages-and-risks")
        print(name, sec.bounding_box(), len(shown), shown[0], "...", shown[-1])
        sec.screenshot(path=f"{out}-{name}.png")
        pg.close()
    b.close()
