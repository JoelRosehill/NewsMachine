from newsmachine.fetch.extract import extract_article, parse_feed, scan_links
from newsmachine.fetch.http import decode
from newsmachine.sources.countries import CAPITALS, COUNTRIES
from newsmachine.sources.gdelt import build_query
from newsmachine.sources.registry import get_registry

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>X</title>
<item><title>N. Korea fires missile</title><link>https://en.yna.co.kr/view/1</link>
<pubDate>Sun, 01 Nov 2026 23:08:00 +0900</pubDate><description>&lt;p&gt;SEOUL -- North Korea fired&lt;/p&gt;</description></item>
<item><title>Weather</title><link>https://en.yna.co.kr/view/2</link></item>
</channel></rss>"""

LISTING = """<html><body>
<a href="/en/article/123">Respected Comrade Kim Jong Un Inspects Munitions Factory</a>
<a href="/en/article/124">Short</a>
<a href="https://other.site/x">An external link that is long enough to count</a>
<a href="javascript:void(0)">A javascript link that is long enough to count</a>
</body></html>"""


def test_registry_is_consistent():
    registry = get_registry()
    assert len(registry.outlets) >= 140
    assert {"kcna", "rodong", "tass", "xinhua", "yonhap", "bbc"} <= set(registry.by_id)
    assert all(o.country in COUNTRIES for o in registry.outlets)
    assert set(COUNTRIES) <= set(CAPITALS)


def test_registry_matches_subdomains_and_aliases():
    registry = get_registry()
    assert registry.for_url("https://www.bbc.co.uk/news/world-123").id == "bbc"
    assert registry.for_url("https://en.yna.co.kr/view/AEN1").id == "yonhap"
    assert registry.for_url("http://www.xinhuanet.com/english/x").id == "xinhua"
    assert registry.for_url("https://unknown-paper.example/x") is None
    assert {o.id for o in registry.filter(countries=["kp"])} == {"kcna", "rodong", "vok"}


def test_parse_feed():
    items = parse_feed(RSS)
    assert [i.title for i in items] == ["N. Korea fires missile", "Weather"]
    assert items[0].summary == "SEOUL -- North Korea fired"
    assert items[0].published.hour == 14  # 23:08 KST in UTC


def test_scan_links_keeps_same_site_article_links():
    items = scan_links(LISTING, "http://www.kcna.kp/en")
    assert [i.url for i in items] == ["http://www.kcna.kp/en/article/123"]


def test_decode_uses_meta_charset():
    html = '<html><head><meta charset="windows-1252"></head><body>Kim’s</body></html>'.encode("cp1252")
    assert "Kim’s" in decode(html)
    assert decode("Привет".encode("utf-8")) == "Привет"


def test_extract_article_fallback_for_simple_pages():
    body = "<p>" + ("Pyongyang, November 2 (KCNA) -- A long statement. " * 20) + "</p>"
    article = extract_article(f"<html><head><title>KCNA</title></head><body>{body}</body></html>", "http://kcna.kp/x")
    assert article is not None and "Pyongyang" in article.text


def test_gdelt_query_builder():
    assert build_query('"North Korea"', "KR", "ko") == '"North Korea" sourcecountry:southkorea sourcelang:korean'


def test_gdelt_breaker_opens_after_repeated_throttling(monkeypatch):
    import asyncio

    import httpx
    import pytest

    from newsmachine.sources import gdelt

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(gdelt, "MIN_INTERVAL", 0)
    monkeypatch.setattr(gdelt.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(gdelt, "_breaker", gdelt._Breaker(threshold=3))
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429, text="Please limit requests to one every 5 seconds")

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            for _ in range(3):
                with pytest.raises(gdelt.GdeltError, match="rate limited the request repeatedly"):
                    await gdelt.search(client, "korea")
            with pytest.raises(gdelt.GdeltError, match="rate-limiting this server"):
                await gdelt.search(client, "korea")

    asyncio.run(scenario())
    assert len(calls) == 6  # 3 searches x 2 attempts, then the breaker stops further requests


def test_country_from_domain():
    from newsmachine.sources.countries import country_from_domain

    assert country_from_domain("m-en.yna.co.kr").code == "KR"
    assert country_from_domain("vesti.ru").code == "RU"
    assert country_from_domain("news.bbc.co.uk").code == "GB"
    assert country_from_domain("militarnyi.com") is None
    assert country_from_domain("techcrunch.io") is None
