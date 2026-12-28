from __future__ import annotations

import html
import os
import re

DEFAULT_UMAMI_SCRIPT_URL = "https://lite.just-dna.life/stats/script.js"
DEFAULT_UMAMI_WEBSITE_ID = "7f9afbbf-3ab8-4570-87c4-4bdf78a2ea31"
DEFAULT_UMAMI_DOMAINS = "lite.just-dna.life"
DEFAULT_UMAMI_HOST_URL = "https://lite.just-dna.life/stats"

# The report template leaves this where its privacy paragraph would name the script; only a server that adds the script
# fills it in, so a report file a person keeps requests nothing and says nothing about it.
VISIT_COUNT_MARKER = "<!-- visit-count-note -->"
VISIT_COUNT_NOTE = (
    " On open the page does request one small visit-counting script from the project's site; it counts visits to that "
    "site only and carries nothing from this report."
)

_HEAD_CLOSE_RE = re.compile(r"</head\s*>", flags=re.IGNORECASE)


def umami_config() -> tuple[str, str, str, str]:
    """Return Umami script settings from environment, with production defaults."""

    script_url = os.environ.get("UMAMI_SCRIPT_URL", DEFAULT_UMAMI_SCRIPT_URL).strip()
    website_id = os.environ.get("UMAMI_WEBSITE_ID", DEFAULT_UMAMI_WEBSITE_ID).strip()
    domains = os.environ.get("UMAMI_DOMAINS", DEFAULT_UMAMI_DOMAINS).strip()
    host_url = os.environ.get("UMAMI_HOST_URL", DEFAULT_UMAMI_HOST_URL).strip()
    return script_url, website_id, domains, host_url


def umami_script_tag() -> str:
    """Build the static Umami script tag for non-Reflex HTML pages."""

    script_url, website_id, domains, host_url = umami_config()
    if not script_url or not website_id:
        return ""

    attrs = [
        "defer",
        f'src="{html.escape(script_url, quote=True)}"',
        f'data-website-id="{html.escape(website_id, quote=True)}"',
    ]
    if domains:
        attrs.append(f'data-domains="{html.escape(domains, quote=True)}"')
    if host_url:
        attrs.append(f'data-host-url="{html.escape(host_url, quote=True)}"')

    return f"<script {' '.join(attrs)}></script>"


def inject_umami_tracker(html_text: str) -> str:
    """Add the Umami script, and the sentence that names it, to a page a server is about to send, never to a file."""

    tag = umami_script_tag()
    if not tag or "data-website-id=" in html_text:
        return html_text

    html_text = html_text.replace(VISIT_COUNT_MARKER, VISIT_COUNT_NOTE)
    match = _HEAD_CLOSE_RE.search(html_text)
    if not match:
        return f"{tag}\n{html_text}"

    return f"{html_text[:match.start()]}    {tag}\n{html_text[match.start():]}"
