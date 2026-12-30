"""Photograph a single report for Figures 3 and 4: its opening (a-top.png) and the opened rs2802292 row of
Longevity genetics, cut 1,330 CSS px below the row's top (b-row.png, with the table head as b-head.png).
usage: report_capture.py REPORT.html OUT_DIR. Nothing is added; the Back to top button is hidden."""
import sys
from playwright.sync_api import sync_playwright
src=sys.argv[1]; out=sys.argv[2]
with sync_playwright() as p:
    b=p.chromium.launch(args=["--no-sandbox"]); pg=b.new_page(viewport={"width":1300,"height":1400}, device_scale_factor=2)
    pg.goto("file://"+src, wait_until="load", timeout=180000); pg.wait_for_timeout(2500)
    pg.add_style_tag(content='#toTop { display: none !important; }')
    end=pg.evaluate("""()=>{const t=document.querySelector('[data-tab="overview"] table, main table'); const b=t.getBoundingClientRect(); return b.bottom+window.scrollY;}""")
    print("overview table ends at", end)
    pg.screenshot(path=out+"/a-top.png", clip={"x":0,"y":0,"width":1300,"height":end+14}, full_page=True)
    tabs=pg.locator(".report-tab")
    for i,n in enumerate(tabs.all_inner_texts()):
        if n.strip().startswith("Longevity genetics"): tabs.nth(i).click()
    pg.wait_for_timeout(800)
    rid="row-just_dna_seq__longevitymap-rs2802292"
    print(pg.evaluate("typeof revealRow"))
    pg.evaluate("(id)=>{ revealRow({preventDefault(){}}, id); }", rid); pg.wait_for_timeout(900)
    row=pg.locator("#"+rid)
    print(pg.evaluate("(id)=>{const r=document.getElementById(id); return [getComputedStyle(r).display, r.nextElementSibling.hidden]}", rid))
    pg.evaluate("(id)=>{const r=document.getElementById(id); if (r.nextElementSibling.hidden) r.querySelector('.detail-toggle').click(); }", rid); pg.wait_for_timeout(900)
    print(pg.evaluate("(id)=>{const r=document.getElementById(id); return [getComputedStyle(r).display, r.nextElementSibling.hidden, document.activeElement.id]}", rid))
    pg.evaluate("document.activeElement.blur()")
    box=pg.evaluate("""(id)=>{const r=document.getElementById(id), d=r.nextElementSibling, th=r.closest('table').querySelector('thead');
      const a=th.getBoundingClientRect(), b=r.getBoundingClientRect(), c=d.getBoundingClientRect(), sy=window.scrollY;
      return {head:[a.left,a.top+sy,a.width,a.height], row:[b.left,b.top+sy,b.width,b.height], det:[c.left,c.top+sy,c.width,c.height], disp:getComputedStyle(d).display}}""", rid)
    print(box)
    r,d=box["row"],box["det"]; h=box["head"]
    pg.screenshot(path=out+"/b-row.png", clip={"x":0,"y":h[1]-4,"width":1300,"height":h[3]+4} if False else {"x":0,"y":r[1]-6,"width":1300,"height":1330}, full_page=True)
    h=box["head"]; pg.screenshot(path=out+"/b-head.png", clip={"x":0,"y":h[1],"width":1300,"height":h[3]}, full_page=True)
    b.close()
