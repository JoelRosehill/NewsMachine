"""Turns fetched pages into article text, feed items, or link lists."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

import feedparser
import lxml.html
import trafilatura


@dataclass
class Article:
    title: str
    text: str
    published: str | None
    author: str | None
    language: str | None
    site_name: str | None


@dataclass
class Item:
    title: str
    url: str
    published: datetime | None
    summary: str


def extract_article(html: str, url: str) -> Article | None:
    raw = trafilatura.extract(html, url=url, output_format="json", with_metadata=True,
                              include_comments=False, include_tables=True, favor_recall=True)
    if raw:
        data = json.loads(raw)
        text = (data.get("text") or "").strip()
        if len(text) >= 200:
            return Article(title=(data.get("title") or "").strip(), text=text,
                           published=data.get("date"), author=data.get("author"),
                           language=data.get("language"), site_name=data.get("sitename"))
    # Fallback for sites trafilatura can't parse (e.g. very old table layouts on .kp sites).
    try:
        doc = lxml.html.fromstring(html)
    except (ValueError, lxml.etree.ParserError):
        return None
    for bad in doc.xpath("//script|//style|//nav|//header|//footer|//noscript"):
        bad.drop_tree()
    text = re.sub(r"\n\s*\n+", "\n\n", doc.text_content()).strip()
    if len(text) < 200:
        return None
    title = (doc.findtext(".//title") or "").strip()
    return Article(title=title, text=text, published=None, author=None, language=None, site_name=None)


def _strip_html(value: str) -> str:
    if "<" not in value:
        return value.strip()
    try:
        return lxml.html.fromstring(value).text_content().strip()
    except (ValueError, lxml.etree.ParserError):
        return re.sub(r"<[^>]+>", " ", value).strip()


def parse_feed(content: bytes) -> list[Item]:
    parsed = feedparser.parse(content)
    items = []
    for entry in parsed.entries:
        link = entry.get("link")
        title = _strip_html(entry.get("title", ""))
        if not link or not title:
            continue
        struct = entry.get("published_parsed") or entry.get("updated_parsed")
        published = datetime(*struct[:6], tzinfo=timezone.utc) if struct else None
        summary = _strip_html(entry.get("summary", ""))[:400]
        items.append(Item(title=title, url=link, published=published, summary=summary))
    return items


def is_feed(content: bytes, content_type: str) -> bool:
    head = content[:600].lstrip().lower()
    return ("xml" in content_type or "rss" in content_type or "atom" in content_type
            or head.startswith(b"<?xml") or b"<rss" in head or b"<feed" in head)


def scan_links(html: str, base_url: str, min_title: int = 25) -> list[Item]:
    """Article-looking links on a listing page: same site, descriptive anchor text."""
    try:
        doc = lxml.html.fromstring(html)
    except (ValueError, lxml.etree.ParserError):
        return []
    base_host = (urlsplit(base_url).hostname or "").removeprefix("www.")
    seen: set[str] = set()
    items = []
    for a in doc.iter("a"):
        href = a.get("href")
        title = " ".join(a.text_content().split())
        if not href or len(title) < min_title or href.startswith(("javascript:", "mailto:", "#")):
            continue
        url = urljoin(base_url, href)
        host = (urlsplit(url).hostname or "").removeprefix("www.")
        if host != base_host and not host.endswith("." + base_host):
            continue
        if url in seen or url.rstrip("/") == base_url.rstrip("/"):
            continue
        seen.add(url)
        items.append(Item(title=title[:300], url=url, published=None, summary=""))
    return items
