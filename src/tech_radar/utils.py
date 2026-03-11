from __future__ import annotations

import hashlib
import html
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Iterable
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "for",
    "from",
    "how",
    "in",
    "into",
    "is",
    "it",
    "its",
    "of",
    "on",
    "or",
    "our",
    "that",
    "the",
    "their",
    "this",
    "to",
    "with",
}

HTML_TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"\s+")
TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-\+\.]{1,}")


def now_utc() -> datetime:
    return datetime.now(tz=UTC)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def parse_datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    value = raw.strip()
    if not value:
        return None

    try:
        return ensure_utc(parsedate_to_datetime(value))
    except (TypeError, ValueError, IndexError):
        pass

    iso_candidate = value.replace("Z", "+00:00")
    try:
        return ensure_utc(datetime.fromisoformat(iso_candidate))
    except ValueError:
        return None


def strip_html(raw: str | None, limit: int | None = None) -> str:
    if not raw:
        return ""
    text = html.unescape(HTML_TAG_RE.sub(" ", raw))
    text = SPACE_RE.sub(" ", text).strip()
    if limit is not None and len(text) > limit:
        return text[: limit - 1].rstrip() + "..."
    return text


def canonicalize_url(raw: str) -> str:
    parsed = urlparse(raw.strip())
    query_pairs = []
    for key, value in parse_qsl(parsed.query, keep_blank_values=False):
        if key.lower().startswith("utm_") or key.lower() in {"ref", "source", "trk"}:
            continue
        query_pairs.append((key, value))

    cleaned = parsed._replace(
        scheme=(parsed.scheme or "https").lower(),
        netloc=parsed.netloc.lower(),
        fragment="",
        query=urlencode(query_pairs, doseq=True),
        path=parsed.path.rstrip("/") or parsed.path or "/",
    )
    return urlunparse(cleaned)


def stable_hash(parts: Iterable[str]) -> str:
    joined = "||".join(part.strip() for part in parts if part and part.strip())
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()


def normalize_text(raw: str) -> str:
    lowered = strip_html(raw).lower()
    lowered = re.sub(r"[^a-z0-9\s\-\+\.]", " ", lowered)
    return SPACE_RE.sub(" ", lowered).strip()


def title_tokens(raw: str) -> list[str]:
    normalized = normalize_text(raw)
    tokens = [token for token in TOKEN_RE.findall(normalized) if token not in STOPWORDS]
    deduped: list[str] = []
    seen = set()
    for token in tokens:
        if token in seen:
            continue
        seen.add(token)
        deduped.append(token)
    return deduped


def event_key_from_title(raw: str) -> str:
    tokens = title_tokens(raw)
    if not tokens:
        return stable_hash([normalize_text(raw)])
    return stable_hash(tokens[:8])


def to_iso(value: datetime | None) -> str:
    if value is None:
        return ""
    return ensure_utc(value).isoformat()

