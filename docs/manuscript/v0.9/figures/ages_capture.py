import sys
from playwright.sync_api import sync_playwright
src, out, width = sys.argv[1], sys.argv[2], int(sys.argv[3])
HIDE = """(keep) => { const sec = document.querySelector('#ages-and-risks'); let cur = null;
 for (const el of sec.querySelectorAll('.ages-scroll .ages-rows > *')) { if (el.matches('h3.ages-group')) cur = el.dataset.source; if (!keep.includes(cur)) el.style.display = 'none'; }
 const tt = document.querySelector('#toTop'); if (tt) tt.style.display='none';
 if (!keep.includes('england')) sec.querySelectorAll('p.section-kicker, h2, p.section-intro').forEach((e,i,a) => { if (i < a.length-1) e.style.display='none'; }); 
 else { const a = sec.querySelectorAll('p.section-intro'); a[a.length-1].style.display='none'; } }"""
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    for name, keep in (("a", ["england"]), ("b", ["finland", "none"])):
        pg = b.new_page(viewport={"width": width, "height": 950}, device_scale_factor=2)
        pg.goto("file://" + src, wait_until="load", timeout=180000)
        pg.wait_for_timeout(2500)
        tabs = pg.locator(".report-tab")
        for i, n in enumerate(tabs.all_inner_texts()):
            if n.strip().startswith("Ages and risks"): tabs.nth(i).click()
        pg.wait_for_timeout(1000)
        pg.evaluate(HIDE, keep)
        pg.add_style_tag(content='#toTop { display: none !important; }')
        pg.wait_for_timeout(800)
        sec = pg.locator("#ages-and-risks")
        print(name, sec.bounding_box(), pg.evaluate("getComputedStyle(document.querySelector('#ages-and-risks .ages-name')).fontSize"))
        sec.screenshot(path=f"{out}-{name}.png")
        pg.close()
    b.close()
