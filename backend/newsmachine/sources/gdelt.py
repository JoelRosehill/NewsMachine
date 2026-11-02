"""GDELT DOC 2.0 client: world news search filterable by source country and language.

GDELT asks for at most one request every 5 seconds; a process-wide limiter enforces that.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from newsmachine.sources.countries import GDELT_LANGUAGES, LANGUAGE_BY_GDELT, country, country_by_name

API = "https://api.gdeltproject.org/api/v2/doc/doc"
MIN_INTERVAL = 6.0


@dataclass
class GdeltArticle:
    url: str
    title: str
    domain: str
    country: str | None  # ISO code
    language: str | None  # ISO code
    seen_at: datetime | None


class GdeltError(Exception):
    pass


class _Limiter:
    def __init__(self) -> None:
        self._lock: asyncio.Lock | None = None
        self._last = 0.0

    async def wait(self) -> None:
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            delay = self._last + MIN_INTERVAL - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._last = time.monotonic()


_limiter = _Limiter()


class _Breaker:
    """Stop hammering GDELT once it is clearly throttling us; retry after a cool-down."""

    def __init__(self, threshold: int = 3, cooldown: float = 15 * 60):
        self.threshold = threshold
        self.cooldown = cooldown
        self.failures = 0
        self.open_until = 0.0

    def check(self) -> None:
        if time.monotonic() < self.open_until:
            raise GdeltError("GDELT is rate-limiting this server right now; use news_search or web_search instead")

    def record(self, ok: bool) -> None:
        self.failures = 0 if ok else self.failures + 1
        if self.failures >= self.threshold:
            self.open_until = time.monotonic() + self.cooldown
            self.failures = 0


_breaker = _Breaker()


def build_query(terms: str, country_code: str | None = None, language: str | None = None) -> str:
    query = terms.strip()
    if country_code:
        c = country(country_code)
        if c is None:
            raise GdeltError(f"unknown country code {country_code}")
        query += f" sourcecountry:{c.gdelt_query}"
    if language:
        name = GDELT_LANGUAGES.get(language.lower(), language.lower())
        query += f" sourcelang:{name}"
    return query


async def search(client: httpx.AsyncClient, terms: str, *, country_code: str | None = None,
                 language: str | None = None, timespan: str = "1d", max_records: int = 75,
                 sort: str = "hybridrel") -> list[GdeltArticle]:
    params = {
        "query": build_query(terms, country_code, language),
        "mode": "artlist",
        "format": "json",
        "maxrecords": str(max(1, min(250, max_records))),
        "timespan": timespan,
        "sort": sort,
    }
    _breaker.check()
    for attempt in range(2):
        await _limiter.wait()
        try:
            response = await client.get(API, params=params, timeout=45)
        except httpx.HTTPError as exc:
            if attempt == 1:
                _breaker.record(False)
                raise GdeltError(f"GDELT unreachable: {exc}") from exc
            continue
        if response.status_code == 429:
            if attempt == 0:
                await asyncio.sleep(20)
            continue
        body = response.text.strip()
        if not body.startswith("{"):
            # GDELT reports query problems as plain text ("phrase too short", etc.).
            if not body:
                return []
            raise GdeltError(body[:300])
        articles = [_article(a) for a in response.json().get("articles", [])]
        if articles:
            # An empty "{}" is also what a soft-throttled GDELT returns, so only results prove health.
            _breaker.record(True)
        return articles
    _breaker.record(False)
    raise GdeltError("GDELT rate limited the request repeatedly")


def _article(raw: dict) -> GdeltArticle:
    seen = None
    if raw.get("seendate"):
        try:
            seen = datetime.strptime(raw["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    c = country_by_name(raw.get("sourcecountry"))
    lang = LANGUAGE_BY_GDELT.get((raw.get("language") or "").lower())
    return GdeltArticle(url=raw.get("url", ""), title=(raw.get("title") or "").strip(),
                        domain=raw.get("domain", ""), country=c.code if c else None,
                        language=lang, seen_at=seen)
