"""The public demo's link previews, robots.txt, sitemap, llms.txt and visit counter, and that nobody else gets them."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from just_dna_lite.api import site
from just_dna_pipelines.annotation.analytics import DEFAULT_UMAMI_WEBSITE_ID, VISIT_COUNT_MARKER, VISIT_COUNT_NOTE

SHELL = "<!doctype html><html><head><title>{0}</title></head><body>{0} ünïcode</body></html>"


@pytest.fixture
def pages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    for name in ("DEPLOY_URL", "PUBLIC_APP_URL", "UMAMI_SCRIPT_URL", "UMAMI_WEBSITE_ID"):
        monkeypatch.delenv(name, raising=False)
    for page in site.PAGES:
        folder = tmp_path / page.path.strip("/")
        folder.mkdir(exist_ok=True)
        (folder / "index.html").write_text(SHELL.format(page.title), encoding="utf-8")
    (tmp_path / "_astro").mkdir()
    (tmp_path / "_astro" / "app.1a2b.js").write_text("1", encoding="utf-8")
    app = FastAPI()
    app.include_router(site.router)
    app.mount("/", site.SitePages(directory=tmp_path, html=True))
    return TestClient(app)


def test_without_a_public_address_the_pages_are_served_as_built_and_nothing_is_counted(pages: TestClient, tmp_path: Path) -> None:
    for page in site.PAGES:
        assert pages.get(page.path).content == (tmp_path / page.path.strip("/") / "index.html").read_bytes()
    assert [pages.get(f"/{name}").status_code for name in ("robots.txt", "sitemap.xml", "llms.txt")] == [404] * 3
    report = f"<head></head>{VISIT_COUNT_MARKER}"
    assert site.as_public_page(report, "report.html") == report


@pytest.mark.parametrize("variable", ["DEPLOY_URL", "PUBLIC_APP_URL"])
def test_on_the_public_site_each_page_names_itself_and_is_counted(pages: TestClient, monkeypatch: pytest.MonkeyPatch, variable: str) -> None:
    monkeypatch.setenv(variable, " https://demo.example/ ")
    for page in site.PAGES:
        text = pages.get(page.path).text
        assert f'<meta property="og:url" content="https://demo.example{page.path}" />' in text
        assert text.count('property="og:title"') == 1 and text.count(DEFAULT_UMAMI_WEBSITE_ID) == 1
        assert 'content="https://demo.example/images/og-preview.jpg?v=1"' in text and "ünïcode" in text
    listed = [loc.text for loc in ElementTree.fromstring(pages.get("/sitemap.xml").content).findall(".//{*}loc")]
    assert listed == [f"https://demo.example{page.path}" for page in site.PAGES]
    assert "Sitemap: https://demo.example/sitemap.xml" in pages.get("/robots.txt").text
    assert all(url in pages.get("/llms.txt").text for url in listed)
    report = site.as_public_page(f"<head></head>{VISIT_COUNT_MARKER}", "report.html")
    assert VISIT_COUNT_NOTE in report and "og:title" not in report          # a report says it counts, and is no page of the site


def test_the_counter_can_be_turned_off(pages: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEPLOY_URL", "https://demo.example")
    monkeypatch.setenv("UMAMI_WEBSITE_ID", "")
    assert "data-website-id" not in pages.get("/").text and "og:title" in pages.get("/").text


@pytest.mark.parametrize("address", ["", "https://demo.example"])
def test_a_page_is_asked_for_anew_and_a_hashed_file_is_kept(pages: TestClient, monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    monkeypatch.setenv("DEPLOY_URL", address)
    assert [pages.get(page.path).headers["cache-control"] for page in site.PAGES] == ["no-cache"] * len(site.PAGES)
    assert "immutable" in pages.get("/_astro/app.1a2b.js").headers["cache-control"]
    missing = pages.get("/_astro/gone.js")
    assert missing.status_code == 404 and "cache-control" not in missing.headers


def test_the_preview_picture_is_in_the_build_and_of_the_size_stated() -> None:
    picture = Path(__file__).parents[1] / "ui" / "public" / site.PREVIEW_IMAGE.split("?")[0].lstrip("/")
    data = picture.read_bytes()
    at = 2
    while data[at + 1] not in (0xC0, 0xC2):                                  # the frame header holds height, then width
        at += 2 + int.from_bytes(data[at + 2:at + 4])
    assert (int.from_bytes(data[at + 7:at + 9]), int.from_bytes(data[at + 5:at + 7])) == site.PREVIEW_SIZE
