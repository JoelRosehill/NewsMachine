import asyncio

import httpx
from sqlalchemy import select

from newsmachine.core.db import Database
from newsmachine.core.models import Article, Evidence, Run, Topic
from newsmachine.fetch.http import FetchError, FetchResult
from newsmachine.mcp_server.toolkit import ResearchToolkit, ToolContext
from newsmachine.sources.registry import get_registry

from .test_sources import RSS

ARTICLE = ("<html><head><title>N. Korea fires missile</title></head><body><article><h1>N. Korea fires missile</h1>"
           + "<p>SEOUL, Nov. 2 (Yonhap) -- North Korea fired a ballistic missile into the East Sea on Monday, "
             "the Joint Chiefs of Staff said, in its latest show of force.</p>" * 6
           + "</article></body></html>")


class FakeFetcher:
    def __init__(self, pages: dict[str, bytes]):
        self.pages = pages
        self.calls: list[tuple[str, str]] = []

    async def get(self, url: str, route: str = "auto") -> FetchResult:
        self.calls.append((url, route))
        if url not in self.pages:
            raise FetchError(url, ["direct: HTTP 404"])
        content = self.pages[url]
        ctype = "application/rss+xml" if content.startswith(b"<?xml") else "text/html; charset=utf-8"
        return FetchResult(url=url, final_url=url, status=200, content=content, content_type=ctype,
                           route="tor" if ".kp" in url else "direct", attempts=["ok"])


def make_toolkit(settings, pages):
    db = Database.from_settings(settings)
    db.migrate()
    with db.session() as session:
        topic = Topic(name="t", instructions="x", cadence="daily", send_time="08:00", timezone="UTC")
        session.add(topic)
        session.commit()
        run = Run(topic_id=topic.id, trigger="manual")
        session.add(run)
        session.commit()
        ctx = ToolContext(run.id, topic.id)
    fetcher = FakeFetcher(pages)
    return db, fetcher, ctx


def test_read_feeds_filters_and_saves(settings):
    pages = {"https://en.yna.co.kr/RSS/news.xml": RSS, "https://en.yna.co.kr/RSS/nk.xml": RSS}
    db, fetcher, ctx = make_toolkit(settings, pages)

    async def scenario():
        async with httpx.AsyncClient() as http:
            tk = ResearchToolkit(settings, db, get_registry(), fetcher, http, ctx)
            return await tk.read_feeds(["yonhap", "nope"], keywords=["korea"], since_hours=24 * 365 * 10)

    out = asyncio.run(scenario())
    assert "N. Korea fires missile" in out and "Weather" not in out
    assert "Unknown outlet ids: nope" in out
    with db.session() as session:
        arts = session.scalars(select(Article)).all()
        assert len(arts) == 1 and arts[0].outlet_id == "yonhap" and arts[0].country == "KR"


def test_fetch_article_creates_evidence_once(settings):
    url = "https://en.yna.co.kr/view/1"
    db, fetcher, ctx = make_toolkit(settings, {url: ARTICLE.encode()})

    async def scenario():
        async with httpx.AsyncClient() as http:
            tk = ResearchToolkit(settings, db, get_registry(), fetcher, http, ctx)
            first = await tk.fetch_article(url)
            second = await tk.fetch_article(url)
            missing = await tk.fetch_article("https://en.yna.co.kr/view/404")
            return first, second, missing

    first, second, missing = asyncio.run(scenario())
    assert first.startswith("E1 | Yonhap (KR, public") and "ballistic missile" in first
    assert second.startswith("(already read)")
    assert "Could not fetch" in missing
    assert len(fetcher.calls) == 2  # cached second read
    with db.session() as session:
        assert session.scalar(select(Evidence)).outlet_id == "yonhap"
