"""HTTP fetching over direct, Tor, or country-pinned Tor routes, with automatic fallback."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import httpx

from newsmachine.fetch.tor import TorManager
from newsmachine.sources.registry import Registry

log = logging.getLogger("newsmachine.fetch")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/141.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/rss+xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
MAX_BYTES = 6 * 1024 * 1024
# Statuses that usually mean "blocked for this IP/region" rather than "page doesn't exist".
BLOCKED_STATUSES = {401, 403, 407, 429, 451, 502, 503, 520, 521, 522, 523, 525}


@dataclass
class FetchResult:
    url: str
    final_url: str
    status: int
    content: bytes
    content_type: str
    route: str
    attempts: list[str]

    @property
    def text(self) -> str:
        return decode(self.content, self.content_type)


_CHARSET_HEADER = re.compile(r"charset=([\w-]+)", re.I)
_CHARSET_META = re.compile(rb"""<meta[^>]+charset=["']?([\w-]+)""", re.I)


def decode(content: bytes, content_type: str = "") -> str:
    """Header charset, then <meta charset>, then UTF-8, then Windows-1252."""
    match = _CHARSET_HEADER.search(content_type or "")
    meta = _CHARSET_META.search(content[:4096])
    for candidate in (match and match.group(1), meta and meta.group(1).decode("ascii", "ignore")):
        if candidate:
            try:
                return content.decode(candidate)
            except (LookupError, UnicodeDecodeError):
                pass
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


class FetchError(Exception):
    def __init__(self, url: str, attempts: list[str]):
        super().__init__(f"could not fetch {url}: " + "; ".join(attempts))
        self.url = url
        self.attempts = attempts


class Fetcher:
    def __init__(self, registry: Registry, tor: TorManager | None, timeout: float = 30):
        self.registry = registry
        self.tor = tor
        self.timeout = timeout
        self._clients: dict[str, httpx.AsyncClient] = {}

    def routes_for(self, url: str, route: str = "auto") -> list[str]:
        if route == "auto":
            outlet = self.registry.for_url(url)
            route = outlet.route if outlet else "auto"
        if route == "auto":
            routes = ["direct", "tor"]
        elif route == "tor":
            routes = ["tor", "direct"]
        elif route.startswith("tor:"):
            routes = [route, "tor", "direct"]
        else:  # "direct"
            routes = ["direct"]
        if self.tor is None or not self.tor.available:
            routes = [r for r in routes if r == "direct"] or ["direct"]
        return routes

    async def _client(self, route: str) -> httpx.AsyncClient:
        if route not in self._clients:
            proxy = None
            if route == "tor":
                proxy = await self.tor.proxy()
            elif route.startswith("tor:"):
                proxy = await self.tor.proxy(route.split(":", 1)[1])
            # Tor circuits are slow to connect; give them more time.
            timeout = httpx.Timeout(self.timeout * (2 if proxy else 1), connect=20 if proxy else 10)
            self._clients[route] = httpx.AsyncClient(
                proxy=proxy, headers=HEADERS, timeout=timeout, follow_redirects=True,
                http2=False, limits=httpx.Limits(max_connections=20),
            )
        return self._clients[route]

    async def get(self, url: str, route: str = "auto") -> FetchResult:
        attempts: list[str] = []
        for r in self.routes_for(url, route):
            try:
                client = await self._client(r)
                async with client.stream("GET", url) as response:
                    chunks, size = [], 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > MAX_BYTES:
                            break
                        chunks.append(chunk)
                    content = b"".join(chunks)
                if response.status_code in BLOCKED_STATUSES or response.status_code >= 500:
                    attempts.append(f"{r}: HTTP {response.status_code}")
                    if r.startswith("tor") and self.tor is not None:
                        await self.tor.new_identity(r.split(":", 1)[1] if ":" in r else None)
                    continue
                if response.status_code >= 400:
                    # 404 etc. is the same on every route; don't waste time on Tor.
                    attempts.append(f"{r}: HTTP {response.status_code}")
                    break
                attempts.append(f"{r}: ok")
                return FetchResult(url=url, final_url=str(response.url), status=response.status_code,
                                   content=content, content_type=response.headers.get("content-type", ""),
                                   route=r, attempts=attempts)
            except (httpx.HTTPError, RuntimeError, OSError) as exc:
                attempts.append(f"{r}: {type(exc).__name__} {str(exc)[:120]}".strip())
        raise FetchError(url, attempts)

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()
