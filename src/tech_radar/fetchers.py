from __future__ import annotations

from datetime import datetime
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from .models import Article, SourceConfig
from .utils import now_utc, parse_datetime, strip_html

USER_AGENT = "tech-radar/0.1 (+https://openai.com/codex)"


class FetchError(RuntimeError):
    pass


def fetch_source(source: SourceConfig, since: datetime | None = None, timeout: int = 20) -> list[Article]:
    if source.kind != "feed":
        raise FetchError(f"Unsupported source kind: {source.kind}")

    payload = _download(source.url, timeout=timeout)
    parsed = _parse_feed(payload, source)
    articles: list[Article] = []
    for article in parsed:
        if since and article.published_at < since:
            continue
        article.finalize_identity()
        articles.append(article)
        if len(articles) >= source.max_items:
            break
    return articles


def _download(url: str, timeout: int = 20) -> bytes:
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.2",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.read()
    except HTTPError as exc:
        raise FetchError(f"HTTP {exc.code} for {url}") from exc
    except URLError as exc:
        raise FetchError(f"Network error for {url}: {exc.reason}") from exc


def _local_name(tag: str) -> str:
    return tag.split("}", 1)[-1]


def _first_text(element: ET.Element, names: Iterable[str]) -> str:
    wanted = set(names)
    for child in element:
        if _local_name(child.tag) in wanted and child.text:
            return child.text.strip()
    return ""


def _all_text(element: ET.Element, names: Iterable[str], attr: str | None = None) -> list[str]:
    wanted = set(names)
    collected: list[str] = []
    for child in element:
        if _local_name(child.tag) not in wanted:
            continue
        if attr:
            value = child.attrib.get(attr, "").strip()
        else:
            value = (child.text or "").strip()
        if value:
            collected.append(value)
    return collected


def _parse_feed(payload: bytes, source: SourceConfig) -> list[Article]:
    root = ET.fromstring(payload)
    tag = _local_name(root.tag)
    now = now_utc()
    if tag == "rss":
        channel = next((child for child in root if _local_name(child.tag) == "channel"), root)
        items = [child for child in channel if _local_name(child.tag) == "item"]
        return [_article_from_rss_item(item, source, now) for item in items]
    if tag == "feed":
        entries = [child for child in root if _local_name(child.tag) == "entry"]
        return [_article_from_atom_entry(entry, source, now) for entry in entries]
    raise FetchError(f"Unsupported feed format for {source.name}")


def _article_from_rss_item(item: ET.Element, source: SourceConfig, discovered_at: datetime) -> Article:
    title = _first_text(item, {"title"})
    url = _first_text(item, {"link"})
    summary = _first_text(item, {"description", "encoded", "content"})
    published_raw = _first_text(item, {"pubDate", "date", "updated"})
    published_at = parse_datetime(published_raw) or discovered_at
    author = _first_text(item, {"creator", "author"})
    tags = _all_text(item, {"category"})
    return Article(
        source_id=source.id,
        source_name=source.name,
        source_tier=source.tier,
        source_weight=source.weight,
        category=source.category,
        title=strip_html(title, limit=240),
        summary=strip_html(summary, limit=800),
        url=url,
        published_at=published_at,
        discovered_at=discovered_at,
        author=strip_html(author, limit=120),
        tags=source.tags + tags,
        raw={"feed_kind": "rss", "published_raw": published_raw},
    )


def _article_from_atom_entry(entry: ET.Element, source: SourceConfig, discovered_at: datetime) -> Article:
    title = _first_text(entry, {"title"})
    summary = _first_text(entry, {"summary", "content"})
    published_raw = _first_text(entry, {"published", "updated"})
    published_at = parse_datetime(published_raw) or discovered_at
    author = ""
    for child in entry:
        if _local_name(child.tag) == "author":
            author = _first_text(child, {"name"})
            break
    url = ""
    tags: list[str] = []
    for child in entry:
        local_name = _local_name(child.tag)
        if local_name == "link" and not url:
            rel = child.attrib.get("rel", "alternate")
            href = child.attrib.get("href", "").strip()
            if rel == "alternate" and href:
                url = href
        elif local_name == "category":
            term = child.attrib.get("term", "").strip()
            if term:
                tags.append(term)
    return Article(
        source_id=source.id,
        source_name=source.name,
        source_tier=source.tier,
        source_weight=source.weight,
        category=source.category,
        title=strip_html(title, limit=240),
        summary=strip_html(summary, limit=800),
        url=url,
        published_at=published_at,
        discovered_at=discovered_at,
        author=strip_html(author, limit=120),
        tags=source.tags + tags,
        raw={"feed_kind": "atom", "published_raw": published_raw},
    )

