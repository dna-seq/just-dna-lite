"""HTTP reads through fsspec honour the proxy environment (the cluster reaches the web only by proxy).

aiohttp ignores `http_proxy`/`https_proxy` unless the session has `trust_env=True`; without it the GIAB
mask failed to download on every node ("hard-region mask unavailable", Slurm 6677311, 2026-11-30) and
restoration fell back to its weaker rule. The proxy here is a local server; the target host name
resolves nowhere, so only a request sent through the proxy can succeed.
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Iterator

import fsspec
import fsspec.config
import pytest

from just_dna_pipelines.annotation.hf_modules import _get_fsspec_filesystem
from just_dna_pipelines.runtime import load_env

BODY = b"served by the proxy"
UNRESOLVABLE = "http://no-such-host.invalid/file.txt"


class _Proxy(BaseHTTPRequestHandler):
    seen: list[str] = []

    def _answer(self, body: bool) -> None:
        _Proxy.seen.append(self.path)  # a proxy is asked for the absolute URL
        self.send_response(200)
        self.send_header("Content-Length", str(len(BODY)))
        self.end_headers()
        if body:
            self.wfile.write(BODY)

    def do_GET(self) -> None:  # noqa: N802
        self._answer(True)

    def do_HEAD(self) -> None:  # noqa: N802
        self._answer(False)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def proxy(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Proxy)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    for name in ("http_proxy", "HTTP_PROXY"):
        monkeypatch.setenv(name, url)
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    _Proxy.seen.clear()
    yield url
    server.shutdown()


def test_the_module_reader_goes_through_the_proxy(proxy: str) -> None:
    fs = _get_fsspec_filesystem("http", UNRESOLVABLE)
    with fs.open(UNRESOLVABLE, "rb") as handle:
        assert handle.read() == BODY
    assert UNRESOLVABLE in _Proxy.seen


def test_a_library_that_opens_a_url_itself_goes_through_the_proxy(proxy: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """just-prs calls a bare ``fsspec.open``; ours to settle is the process's default."""
    monkeypatch.delitem(fsspec.config.conf, "http", raising=False)
    monkeypatch.delitem(fsspec.config.conf, "https", raising=False)
    load_env()
    url = "http://no-such-host.invalid/sheet.csv"
    with fsspec.open(url, "rt") as handle:
        assert handle.read() == BODY.decode()
    assert url in _Proxy.seen


def test_a_setting_already_made_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(fsspec.config.conf, "https", {"client_kwargs": {"trust_env": False}})
    load_env()
    assert fsspec.config.conf["https"]["client_kwargs"]["trust_env"] is False
