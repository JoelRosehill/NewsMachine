"""DeepSeek's web Search API (POST /v1/tools/search)."""

from __future__ import annotations

from dataclasses import dataclass

import httpx


@dataclass
class SearchResult:
    title: str
    url: str
    summary: str
    site_name: str | None
    date: str | None
    authority: int
    score: float


class WebSearchError(Exception):
    pass


async def web_search(client: httpx.AsyncClient, base_url: str, api_key: str, query: str,
                     count: int = 10) -> list[SearchResult]:
    if not api_key:
        raise WebSearchError("DEEPSEEK_API_KEY is not set")
    try:
        response = await client.post(
            f"{base_url.rstrip('/')}/v1/tools/search",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"query": query[:128], "count": max(1, min(50, count))},
            timeout=60,
        )
    except httpx.HTTPError as exc:
        raise WebSearchError(f"search request failed: {exc}") from exc
    if response.status_code != 200:
        raise WebSearchError(f"search failed: HTTP {response.status_code} {response.text[:200]}")
    return [
        SearchResult(title=r.get("title", ""), url=r.get("url", ""),
                     summary=r.get("summary") or r.get("snippet") or "", site_name=r.get("site_name"),
                     date=r.get("date"), authority=r.get("authority", -1), score=r.get("rerank_score", 0.0))
        for r in response.json().get("results", [])
    ]
