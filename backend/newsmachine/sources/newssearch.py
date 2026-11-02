"""News search via Bing News RSS, per country market and language.

Complements GDELT (which rate-limits aggressively): a market (`cc`) surfaces that country's outlets,
and links carry the real article URL in their `url` parameter.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import feedparser
import httpx

from newsmachine.fetch.http import HEADERS

ENDPOINT = "https://www.bing.com/news/search"

# Market → interface language. Markets not listed fall back to English.
MARKET_LANG = {
    "RU": "ru", "UA": "uk", "BY": "ru", "KZ": "ru", "CN": "zh-hans", "TW": "zh-hant", "HK": "zh-hant",
    "JP": "ja", "KR": "ko", "DE": "de", "AT": "de", "CH": "de", "FR": "fr", "BE": "fr", "ES": "es",
    "MX": "es", "AR": "es", "CO": "es", "CL": "es", "PE": "es", "BR": "pt-br", "PT": "pt-pt",
    "IT": "it", "NL": "nl", "PL": "pl", "TR": "tr", "SA": "ar", "AE": "ar", "EG": "ar", "IL": "he",
    "SE": "sv", "NO": "nb", "FI": "fi", "DK": "da", "LV": "lv", "LT": "lt", "EE": "et", "ID": "id",
    "VN": "vi", "TH": "th", "IN": "en", "PK": "en", "GB": "en", "US": "en", "CA": "en", "AU": "en",
    "NZ": "en", "SG": "en", "PH": "en", "MY": "en", "ZA": "en", "NG": "en", "KE": "en", "IE": "en",
}


@dataclass
class NewsResult:
    title: str
    url: str
    source: str
    published: datetime | None
    summary: str


class NewsSearchError(Exception):
    pass


def _real_url(link: str) -> str:
    query = parse_qs(urlsplit(link).query)
    return query.get("url", [link])[0]


async def news_search(client: httpx.AsyncClient, query: str, market: str | None = None,
                      count: int = 50) -> list[NewsResult]:
    params = {"q": query, "format": "rss", "count": str(max(1, min(100, count)))}
    if market:
        cc = market.upper()
        params["cc"] = cc
        params["setlang"] = MARKET_LANG.get(cc, "en")
    try:
        response = await client.get(ENDPOINT, params=params, headers=HEADERS, timeout=30,
                                    follow_redirects=True)
    except httpx.HTTPError as exc:
        raise NewsSearchError(f"news search failed: {exc}") from exc
    if response.status_code != 200:
        raise NewsSearchError(f"news search failed: HTTP {response.status_code}")
    results = []
    for entry in feedparser.parse(response.content).entries:
        struct = entry.get("published_parsed")
        results.append(NewsResult(
            title=entry.get("title", "").strip(), url=_real_url(entry.get("link", "")),
            source=entry.get("news_source", "") or "",
            published=datetime(*struct[:6], tzinfo=timezone.utc) if struct else None,
            summary=(entry.get("summary") or "").strip()[:400],
        ))
    return [r for r in results if r.url and r.title]
