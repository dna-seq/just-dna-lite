"""The built page as a public site: link previews, robots.txt, sitemap.xml, llms.txt and visit counting.

All of it only where a public address is configured (``DEPLOY_URL``, else ``PUBLIC_APP_URL``), as on the live demo. An
installation on someone's own computer serves its files as built: it has no address to advertise, and counts nobody.
"""

from __future__ import annotations

import html
import os
from collections.abc import MutableMapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from just_dna_pipelines.annotation.analytics import inject_umami_tracker

SITE_TITLE = "Just DNA Lite"
SITE_DESCRIPTION = "Explore and annotate your own genome on your own computer, in reports written in plain words."
SOURCE_URL = "https://github.com/dna-seq/just-dna-lite"
#: Raise the number when the picture changes: link previews are kept by its address.
PREVIEW_IMAGE = "/images/og-preview.jpg?v=1"
PREVIEW_SIZE = (1200, 630)
#: Astro names these files by their content, so one is never changed under its name.
HASHED_FILES = "_astro/"

router = APIRouter(tags=["site"], include_in_schema=False)


@dataclass(frozen=True)
class PublicPage:
    path: str
    title: str
    description: str


PAGES: tuple[PublicPage, ...] = (
    PublicPage("/", SITE_TITLE, SITE_DESCRIPTION),
    PublicPage("/catalog/", f"Module Catalog | {SITE_TITLE}", "Browse and install annotation modules from the shared, free module catalog."),
    PublicPage("/faq/", f"FAQ | {SITE_TITLE}", "Answers about privacy, supported genome files, the public demo and responsible use."),
)


def public_address() -> str:
    """This site's address as visitors type it, without a trailing slash; "" when none is configured."""
    return next((value for name in ("DEPLOY_URL", "PUBLIC_APP_URL") if (value := os.getenv(name, "").strip().rstrip("/"))), "")


def _page_tags(page: PublicPage, address: str) -> str:
    named = {"robots": "index, follow", "description": page.description, "twitter:card": "summary_large_image",
             "twitter:title": page.title, "twitter:description": page.description, "twitter:image": address + PREVIEW_IMAGE}
    properties = {"og:type": "website", "og:site_name": SITE_TITLE, "og:title": page.title, "og:description": page.description,
                  "og:url": address + page.path, "og:image": address + PREVIEW_IMAGE, "og:image:type": "image/jpeg",
                  "og:image:width": str(PREVIEW_SIZE[0]), "og:image:height": str(PREVIEW_SIZE[1])}
    return "".join(f'<meta {kind}="{name}" content="{html.escape(value)}" />'
                   for kind, tags in (("name", named), ("property", properties)) for name, value in tags.items())


def as_public_page(text: str, path: str) -> str:
    """*text* with the tags a link preview and a search engine read, and the visit counter; unchanged with no address."""
    address = public_address()
    if not address:
        return text
    page = next((p for p in PAGES if p.path.strip("/") == path.strip("/")), None)
    if page is not None:
        text = text.replace("</head>", _page_tags(page, address) + "</head>", 1)
    return inject_umami_tracker(text)


class SitePages(StaticFiles):
    """The built UI. A page is asked for anew each time, since it names that build's files; those never change."""

    async def get_response(self, path: str, scope: MutableMapping[str, Any]) -> Response:
        response = await super().get_response(path, scope)
        if path.startswith(HASHED_FILES) and response.status_code == status.HTTP_200_OK:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        if not response.headers.get("content-type", "").startswith("text/html"):
            return response
        response.headers["Cache-Control"] = "no-cache"
        if not public_address() or not isinstance(response, FileResponse):
            return response
        text = Path(response.path).read_text(encoding="utf-8")
        return HTMLResponse(as_public_page(text, Path(path).as_posix().removesuffix("index.html").strip("./")), response.status_code,
                            headers={"Cache-Control": "no-cache"})


def _address_or_404() -> str:
    if not (address := public_address()):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No public address is configured for this installation.")
    return address


@router.get("/robots.txt")
def robots() -> PlainTextResponse:
    address = _address_or_404()
    return PlainTextResponse(f"User-agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: {address}/sitemap.xml\n")


@router.get("/sitemap.xml")
def sitemap() -> Response:
    address = _address_or_404()
    entries = "".join(f"<url><loc>{html.escape(address + page.path)}</loc></url>" for page in PAGES)
    return Response('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    f"{entries}</urlset>\n", media_type="application/xml")


@router.get("/llms.txt")
def llms() -> PlainTextResponse:
    address = _address_or_404()
    pages = "\n".join(f"- {address}{page.path}: {page.description}" for page in PAGES)
    return PlainTextResponse(
        f"# {SITE_TITLE}\n\n> {SITE_DESCRIPTION}\n\n"
        "A research tool that joins a person's genome file (VCF) with annotation modules, Ensembl annotations and "
        "polygenic scores. It is not a medical device and gives no medical advice.\n\n"
        f"## Pages\n\n{pages}\n\n## Links\n\n- Source: {SOURCE_URL}\n- HTTP API: {address}/docs\n")
