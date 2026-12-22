"""Write a large report's hidden rows once, compressed, and let the page fill them in when they are opened.

A comparison of seven people came out as a 367 MB page that took over 30 s to open (2026-12-22): every row's details
(each person's conclusion, the studies, the assistant prompt) sat in the page as HTML, hidden, and so did every row past
a table's preview. ``defer_rows`` moves both into one gzip block per table, base64 in a ``<script>`` the browser never
parses as HTML: a table's rows past the preview (its *tail*; every row of a comparison's table, which the page draws
as a grid) and each detail row's contents. The page keeps the preview
rows, an empty detail row after each summary row (the sibling rule of the report's script holds), and an index naming
the table of every id that left the page, so a link to a deferred row still finds it. The report's script decodes a
table's block the first time a row of it is opened, *Open all* or a search is used, or a link points into it.

``restore_rows`` is the inverse, byte for byte: check-report and tests read the page as it was rendered.
"""

import base64
import gzip
import json
import re

DEFERRED_SUFFIX = "Deferred"
INDEX_ID = "deferredIndex"

_DETAIL_OPEN = re.compile(r'<tr class="variant-detail" id="([^"]+)" hidden>')
_TR = re.compile(r"<(/?)tr\b")
_TBODY_OPEN = re.compile(r'<tbody id="([^"]+)">')
_ROW_START = re.compile(r'<tr\b[^>]*>')
_ID_ATTR = re.compile(r'\bid="([^"]+)"')
_BLOCK = re.compile(r'<script type="application/octet-stream" id="([^"]+)' + DEFERRED_SUFFIX + r'">([^<]*)</script>')
_INDEX = re.compile(r'<script type="application/json" id="' + INDEX_ID + r'">[^<]*</script>')
_STUB = ' data-deferred></tr>'


def _row_end(html: str, start: int) -> tuple[int, int]:
    """For a ``<tr`` opened just before ``start``, the offsets of its matching ``</tr`` and of the end of that tag."""
    depth, i = 1, start
    while depth:
        tag = _TR.search(html, i)
        if tag is None:
            raise ValueError(f"unclosed <tr> opened before offset {start}")
        depth += -1 if tag.group(1) else 1
        i = tag.end()
    return tag.start(), html.index(">", i) + 1


def _pack(part: dict) -> str:
    return base64.b64encode(gzip.compress(json.dumps(part, ensure_ascii=False).encode("utf-8"), 6, mtime=0)).decode()


def _unpack(blob: str) -> dict:
    return json.loads(gzip.decompress(base64.b64decode(blob)).decode("utf-8"))


def defer_rows(html: str) -> str:
    """The page with each detail row's contents and each table's rows past its preview moved into compressed blocks.

    A page with nothing to defer comes back unchanged. Raises ``ValueError`` on a row it cannot close, never writing
    a half-moved page.
    """
    if _BLOCK.search(html) or _INDEX.search(html):
        raise ValueError("this page already has deferred rows")
    # Details first: they hold nested tables (the studies) whose rows would otherwise confuse the table pass.
    details: dict[str, str] = {}
    pieces: list[str] = []
    pos = 0
    for m in _DETAIL_OPEN.finditer(html):
        if m.start() < pos:
            continue
        close, end = _row_end(html, m.end())
        details[m.group(1)] = html[m.end():close]
        pieces.append(html[pos:m.end() - 1])  # the opening tag without its ">": the stub closes it
        pieces.append(_STUB)
        pos = end
    pieces.append(html[pos:])
    page = "".join(pieces)

    parts: dict[str, dict] = {}
    index: dict[str, str] = {}
    pieces, pos = [], 0
    for m in _TBODY_OPEN.finditer(page):
        if m.start() < pos:
            continue
        body_end = page.index("</tbody>", m.end())
        body = page[m.end():body_end]
        tbody_id = m.group(1)
        stubs = [d for d in _ID_ATTR.findall(body) if d in details]
        tail_at = next((r.start() for r in _ROW_START.finditer(body)
                        if "variant-summary" in r.group(0) and "preview-overflow" in r.group(0)), None)
        # A comparison's table is drawn as a grid from its block (`showCompareGrid`), so every row of it goes there.
        table_at = page.rfind("<table", 0, m.start())
        if table_at != -1 and "compare-table" in page[table_at:page.index(">", table_at)] and "variant-summary" in body:
            tail_at = 0
        tail = body[tail_at:] if tail_at is not None else ""
        if not stubs and not tail:
            continue
        parts[tbody_id] = {"tail": tail, "details": {d: details.pop(d) for d in stubs}}
        for rid in _ID_ATTR.findall(tail):
            index[rid] = tbody_id
        pieces.append(page[pos:m.end() + (tail_at if tail_at is not None else len(body))])
        pos = body_end
    pieces.append(page[pos:])
    if details:  # a detail row outside any table this pass reads: put it back rather than lose it
        raise ValueError(f"{len(details)} detail rows sit outside a table with an id, e.g. {next(iter(details))}")
    if not parts:
        return html
    page = "".join(pieces)
    blocks = "".join(f'<script type="application/octet-stream" id="{t}{DEFERRED_SUFFIX}">{_pack(p)}</script>'
                     for t, p in parts.items())
    blocks += f'<script type="application/json" id="{INDEX_ID}">{json.dumps(index)}</script>'
    cut = page.rindex("</body>")
    return page[:cut] + blocks + page[cut:]


def restore_rows(html: str) -> str:
    """The page ``defer_rows`` was given, from the page it wrote (a page without blocks comes back unchanged)."""
    parts = {m.group(1): _unpack(m.group(2)) for m in _BLOCK.finditer(html)}
    if not parts:
        return html
    page = _INDEX.sub("", _BLOCK.sub("", html))
    tails = {t: p["tail"] for t, p in parts.items()}
    details = {d: inner for p in parts.values() for d, inner in p["details"].items()}
    # Tails first: the detail rows past a preview come back inside them, so one pass then fills every stub.
    page = _put_tails(page, tails)
    return _STUB_RE.sub(lambda m: f'<tr class="variant-detail" id="{m.group(1)}" hidden>{details[m.group(1)]}</tr>', page)


_STUB_RE = re.compile(r'<tr class="variant-detail" id="([^"]+)" hidden' + re.escape(_STUB))


def _put_tails(page: str, tails: dict[str, str]) -> str:
    pieces, pos = [], 0
    for m in _TBODY_OPEN.finditer(page):
        if m.group(1) not in tails or m.start() < pos:
            continue
        body_end = page.index("</tbody>", m.end())
        pieces += [page[pos:body_end], tails[m.group(1)]]
        pos = body_end
    pieces.append(page[pos:])
    return "".join(pieces)
