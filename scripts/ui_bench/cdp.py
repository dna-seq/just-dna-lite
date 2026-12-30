"""A headless Chromium driven over the DevTools protocol, for the page bench (`scripts/ui_bench/bench.py`).

Only what the bench needs: start the browser with a throwaway profile, open a URL, evaluate JavaScript,
take a screenshot, stop. `find_chromium` is the same search `annotation.report_check` makes.
"""

import asyncio
import base64
import json
import shutil
import socket
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from types import TracebackType
from typing import Any, Optional

import websockets

CHROMIUM_NAMES = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable")
DEVTOOLS_WAIT_SEC = 90.0  # a first start from a shared disk took over 30 s (2026-12-30)


class BrowserUnavailable(RuntimeError):
    """No Chromium here, or it did not open its DevTools port."""


class PageScriptError(RuntimeError):
    """JavaScript evaluated in the page threw."""


def find_chromium() -> Optional[str]:
    for name in CHROMIUM_NAMES:
        found = shutil.which(name)
        if found:
            return found
    return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Browser:
    """`async with Browser(profile_parent) as b:` one headless page; `await b.navigate(url)`, `await b.evaluate(js)`."""

    def __init__(self, profile_parent: Path, width: int = 1400, height: int = 1400) -> None:
        self.profile_parent = profile_parent
        self.width = width
        self.height = height
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._profile: Optional[Path] = None
        self._ws: Any = None
        self._next_id = 0

    async def __aenter__(self) -> "Browser":
        binary = find_chromium()
        if binary is None:
            raise BrowserUnavailable("no Chromium on this machine")
        self.profile_parent.mkdir(parents=True, exist_ok=True)
        self._profile = Path(tempfile.mkdtemp(prefix="chromium-", dir=self.profile_parent))
        port = free_port()
        self._proc = subprocess.Popen(
            [binary, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run", "--no-default-browser-check",
             f"--remote-debugging-port={port}", f"--user-data-dir={self._profile}",
             f"--window-size={self.width},{self.height}", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            target = await self._page_target(port)
            self._ws = await websockets.connect(target, max_size=None)
            await self.command("Page.enable")
            await self.command("Runtime.enable")
        except BaseException:
            await self.__aexit__(None, None, None)
            raise
        return self

    async def __aexit__(self, exc_type: Optional[type[BaseException]], exc: Optional[BaseException],
                        tb: Optional[TracebackType]) -> None:
        if self._ws is not None:
            await self._ws.close()
        if self._proc is not None:
            self._proc.kill()
            self._proc.wait(timeout=10)
        if self._profile is not None:
            shutil.rmtree(self._profile, ignore_errors=True)

    async def _page_target(self, port: int) -> str:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + DEVTOOLS_WAIT_SEC
        while loop.time() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                raise BrowserUnavailable(f"Chromium exited with {self._proc.returncode} before opening DevTools")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2) as r:
                    tabs = json.load(r)
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                await asyncio.sleep(0.2)
                continue
            pages = [t["webSocketDebuggerUrl"] for t in tabs if t.get("type") == "page"]
            if pages:
                return str(pages[0])
            await asyncio.sleep(0.2)
        raise BrowserUnavailable(f"Chromium opened no DevTools page in {DEVTOOLS_WAIT_SEC:.0f} s")

    async def command(self, method: str, **params: Any) -> dict[str, Any]:
        self._next_id += 1
        mine = self._next_id
        await self._ws.send(json.dumps({"id": mine, "method": method, "params": params}))
        while True:
            reply = json.loads(await self._ws.recv())
            if reply.get("id") == mine:
                if "error" in reply:
                    raise PageScriptError(f"{method}: {reply['error']}")
                return dict(reply.get("result", {}))

    async def evaluate(self, js: str) -> Any:
        r = await self.command("Runtime.evaluate", expression=js, returnByValue=True)
        if "exceptionDetails" in r:
            raise PageScriptError(json.dumps(r["exceptionDetails"])[:300])
        return r.get("result", {}).get("value")

    async def navigate(self, url: str) -> None:
        await self.command("Page.navigate", url=url)

    async def screenshot(self, path: Path) -> None:
        r = await self.command("Page.captureScreenshot", captureBeyondViewport=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(r["data"]))
