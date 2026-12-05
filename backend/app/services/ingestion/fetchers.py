"""Source fetchers for the AI ecosystem. Each returns a FetchResult of RawItems parsed from a provider payload.

Only free, documented, machine-readable endpoints are used: RSS/Atom (blogs, Substack, YouTube channel feeds,
Bluesky profiles, Hacker News, podcasts, GitHub releases), published sitemaps plus each page's own link-preview
metadata (for labs without feeds), the arXiv API, the Hugging Face API and, optionally, the paid X API.
We keep what providers syndicate (title, link, teaser, author, image, date); full articles are never
republished and every item links back to its original.
"""

import html
import re
from datetime import timedelta
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import feedparser
import httpx

from app.core.config import settings
from app.core.rate_limit import consume_provider_quota
from app.services.ingestion.normalize import strip_html


class FetchError(Exception):
    pass


@dataclass
class RawItem:
    title: str
    url: str
    external_id: str | None = None
    author: str | None = None
    description: str | None = None
    content: str | None = None
    image_url: str | None = None
    published_at: datetime | None = None
    language: str | None = None
    content_type: str | None = None
    engagement: int | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class FetchResult:
    items: list[RawItem]
    etag: str | None = None
    last_modified: str | None = None
    not_modified: bool = False
    # Provider state to persist on the source (e.g. sitemap URLs already seen).
    state: dict = field(default_factory=dict)


_IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.I)


def _parse_date(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    try:
        if hasattr(value, "tm_year"):  # time.struct_time from feedparser
            return datetime(*value[:6], tzinfo=UTC)
        s = str(value)
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            dt = parsedate_to_datetime(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except (TypeError, ValueError, IndexError):
        return None


def _http() -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(20.0, connect=10.0),
        follow_redirects=True,
        headers={"User-Agent": settings.HTTP_USER_AGENT, "Accept": "*/*"},
    )


def parse_feed(content: bytes, language: str | None = None) -> list[RawItem]:
    parsed = feedparser.parse(content)
    if parsed.bozo and not parsed.entries:
        raise FetchError(f"Invalid feed: {parsed.bozo_exception}")
    feed_lang = (parsed.feed.get("language") or language or "en")[:2].lower()
    items: list[RawItem] = []
    for e in parsed.entries:
        title = strip_html(e.get("title"))
        link = e.get("link")
        description_html = e.get("summary") or e.get("description") or ""
        if not title and description_html:
            # Social posts (e.g. Bluesky) have no title: use the opening of the post.
            title = _title_from_text(strip_html(description_html))
        if not title or not link:
            continue
        content_html = ""
        if e.get("content"):
            content_html = " ".join(c.get("value", "") for c in e["content"])
        image = None
        for key in ("media_content", "media_thumbnail"):
            for m in e.get(key) or []:
                if m.get("url") and (m.get("medium") in (None, "image") or "image" in (m.get("type") or "image")):
                    image = m["url"]
                    break
            if image:
                break
        if not image:
            for enc in e.get("enclosures") or []:
                if (enc.get("type") or "").startswith("image") and enc.get("href"):
                    image = enc["href"]
                    break
        if not image:
            m = _IMG_RE.search(description_html) or _IMG_RE.search(content_html)
            if m:
                image = m.group(1)
        extra: dict = {}
        engagement = None
        content_type = None
        if e.get("yt_videoid"):
            content_type = "video"
            extra["video_id"] = e["yt_videoid"]
            stats = e.get("media_statistics") or {}
            if str(stats.get("views", "")).isdigit():
                engagement = int(stats["views"])
        points = _POINTS_RE.search(description_html)
        if points:
            engagement = int(points.group(1))
            comments = _COMMENTS_RE.search(description_html)
            if comments:
                extra["discussion_url"] = html.unescape(comments.group(1))
        for enc in e.get("enclosures") or []:
            if (enc.get("type") or "").startswith("audio") and enc.get("href"):
                extra["audio_url"] = enc["href"]
                content_type = content_type or "podcast"
        if "/releases/tag/" in link:
            content_type = "tool_update"
        items.append(
            RawItem(
                title=title,
                url=link,
                content_type=content_type,
                engagement=engagement,
                extra=extra,
                external_id=e.get("id") or e.get("guid") or link,
                author=strip_html(e.get("author")) or None,
                description=strip_html(description_html) or None,
                content=strip_html(content_html) or None,
                image_url=image,
                published_at=_parse_date(e.get("published_parsed") or e.get("updated_parsed") or e.get("published")),
                language=feed_lang,
            )
        )
    return items


_POINTS_RE = re.compile(r"Points:\s*(\d+)")
_COMMENTS_RE = re.compile(r"Comments URL:\s*<a href=\"([^\"]+)\"")


def _title_from_text(text: str, limit: int = 110) -> str:
    first = re.split(r"(?<=[.!?])\s|\n", text.strip(), maxsplit=1)[0]
    return first if len(first) <= limit else first[:limit].rsplit(" ", 1)[0] + "…"


def fetch_rss(feed_url: str, language: str | None = None, etag: str | None = None, last_modified: str | None = None) -> FetchResult:
    headers = {}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    try:
        with _http() as client:
            resp = client.get(feed_url, headers=headers)
            if resp.status_code == 304:
                return FetchResult(items=[], etag=etag, last_modified=last_modified, not_modified=True)
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise FetchError(f"HTTP error fetching feed: {exc}") from exc
    return FetchResult(
        items=parse_feed(resp.content, language),
        etag=resp.headers.get("etag"),
        last_modified=resp.headers.get("last-modified"),
    )


# --------------------------------------------------------------------------- sitemaps (labs without feeds)

_URL_BLOCK = re.compile(r"<url>(.*?)</url>", re.S)
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
_LASTMOD = re.compile(r"<lastmod>\s*([^<\s]+)\s*</lastmod>")
_CHILD_SITEMAP = re.compile(r"<sitemap>\s*<loc>\s*([^<\s]+)\s*</loc>")


def _meta(page: str, key: str) -> str | None:
    for pat in (
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(key)}["\'][^>]*content=["\']([^"\']*)["\']',
        rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']{re.escape(key)}["\']',
    ):
        m = re.search(pat, page, re.I)
        if m and m.group(1).strip():
            return html.unescape(m.group(1).strip())
    return None


def page_preview(client: httpx.Client, url: str) -> dict:
    """The page's own link-preview metadata (Open Graph / meta tags): what a chat app shows when a link is shared."""
    resp = client.get(url)
    resp.raise_for_status()
    page = resp.text[:400_000]
    title = _meta(page, "og:title")
    if not title:
        m = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
        title = html.unescape(m.group(1).strip()) if m else None
    return {
        "title": title,
        "description": _meta(page, "og:description") or _meta(page, "description"),
        "image": _meta(page, "og:image"),
        "published": _meta(page, "article:published_time") or _meta(page, "datePublished"),
        "author": _meta(page, "author"),
    }


def fetch_sitemap(feed_url: str, config: dict, state: dict) -> FetchResult:
    """New URLs under `config.path_prefix` in a published sitemap, enriched with each page's preview metadata.

    The first run records existing undated URLs as already seen (so old posts are never presented as new) and
    ingests only dated posts from the last `config.baseline_days` days. `state["seen"]` persists between runs.
    """
    prefix = config.get("path_prefix", "/news/")
    max_new = int(config.get("max_new", 8))
    title_suffix = config.get("strip_title_suffix")
    with _http() as client:
        try:
            resp = client.get(feed_url)
            resp.raise_for_status()
            body = resp.text
            children = _CHILD_SITEMAP.findall(body)
            for child in children[:5]:
                body += client.get(child).text
        except httpx.HTTPError as exc:
            raise FetchError(f"HTTP error fetching sitemap: {exc}") from exc
        entries = []
        for block in _URL_BLOCK.findall(body):
            loc = _LOC.search(block)
            if loc and prefix in loc.group(1) and loc.group(1).rstrip("/").split("/")[-1] != prefix.strip("/"):
                lm = _LASTMOD.search(block)
                entries.append((loc.group(1), _parse_date(lm.group(1)) if lm else None))
        seen = set(state.get("seen") or [])
        first_run = "seen" not in state
        cutoff = datetime.now(UTC) - timedelta(days=int(config.get("baseline_days", 14)))
        fresh = [(u, d) for u, d in entries if u not in seen]
        if first_run:
            fresh = [(u, d) for u, d in fresh if d and d >= cutoff]
        fresh.sort(key=lambda x: x[1] or datetime.max.replace(tzinfo=UTC), reverse=True)
        items: list[RawItem] = []
        failed: set[str] = set()
        for url, lastmod in fresh[:max_new]:
            try:
                meta = page_preview(client, url)
            except httpx.HTTPError:
                failed.add(url)
                continue
            if not meta["title"]:
                continue
            title = meta["title"]
            if title_suffix and title.endswith(title_suffix):
                title = title[: -len(title_suffix)].strip()
            items.append(
                RawItem(
                    title=title,
                    url=url,
                    external_id=url,
                    description=meta["description"],
                    image_url=meta["image"],
                    author=meta["author"],
                    published_at=_parse_date(meta["published"]) or lastmod,
                )
            )
    processed = {u for u, _ in fresh[:max_new]} - failed
    # Undated backlog on the first run, and everything processed now, counts as seen.
    new_seen = seen | processed | ({u for u, _ in entries} - {u for u, _ in fresh} if first_run else set())
    return FetchResult(items=items, state={"seen": sorted(new_seen)[-3000:]})


# --------------------------------------------------------------------------- research papers

_ARXIV_ID = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?")


def _arxiv_item(arxiv_id: str, title: str, abstract: str, authors: list[str], published, categories: list[str],
                upvotes: int | None = None, extra: dict | None = None) -> RawItem:
    return RawItem(
        title=re.sub(r"\s+", " ", title).strip(),
        url=f"https://arxiv.org/abs/{arxiv_id}",
        external_id=f"arxiv:{arxiv_id}",
        author=", ".join(authors[:6]) + (" et al." if len(authors) > 6 else ""),
        description=re.sub(r"\s+", " ", abstract).strip(),
        published_at=_parse_date(published),
        content_type="paper",
        engagement=upvotes,
        extra={"arxiv_id": arxiv_id, "authors": authors, "categories": categories,
               "pdf_url": f"https://arxiv.org/pdf/{arxiv_id}", **(extra or {})},
    )


def fetch_arxiv(config: dict) -> FetchResult:
    """Newest submissions in the configured arXiv categories via the arXiv API (export.arxiv.org)."""
    cats = config.get("categories") or ["cs.CL", "cs.LG", "cs.AI"]
    params = {
        "search_query": " OR ".join(f"cat:{c}" for c in cats),
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": min(int(config.get("max_results", 50)), 100),
    }
    try:
        with _http() as client:
            resp = client.get("https://export.arxiv.org/api/query", params=params)
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise FetchError(f"arXiv API error: {exc}") from exc
    parsed = feedparser.parse(resp.content)
    items = []
    for e in parsed.entries:
        m = _ARXIV_ID.search(e.get("id", ""))
        if not m:
            continue
        items.append(
            _arxiv_item(
                m.group(1), e.get("title", ""), e.get("summary", ""),
                [a.get("name", "") for a in e.get("authors", []) if a.get("name")],
                e.get("published"), [t.get("term") for t in e.get("tags", []) if t.get("term")],
                extra={"primary_category": (e.get("arxiv_primary_category") or {}).get("term")},
            )
        )
    return FetchResult(items=items)


def fetch_hf_papers(config: dict) -> FetchResult:
    """Hugging Face Daily Papers: community-curated papers with upvotes (public API, no key)."""
    try:
        with _http() as client:
            resp = client.get("https://huggingface.co/api/daily_papers", params={"limit": int(config.get("limit", 50))})
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise FetchError(f"Hugging Face papers API error: {exc}") from exc
    items = []
    for row in resp.json():
        p = row.get("paper") or {}
        if not p.get("id") or not p.get("title"):
            continue
        authors = [a.get("name") for a in p.get("authors", []) if a.get("name") and not a.get("hidden")]
        items.append(
            _arxiv_item(
                p["id"], p["title"], p.get("summary", ""), authors, p.get("publishedAt"), [],
                upvotes=int(p.get("upvotes") or 0),
                extra={"hf_url": f"https://huggingface.co/papers/{p['id']}", "code_url": p.get("githubRepo"),
                       "image_url": row.get("thumbnail")},
            )
        )
        if row.get("thumbnail"):
            items[-1].image_url = row["thumbnail"]
    return FetchResult(items=items)


# --------------------------------------------------------------------------- X (optional, paid API)


def fetch_x(config: dict) -> FetchResult:
    """Recent posts from configured X accounts via the official X API v2. Requires X_BEARER_TOKEN (paid tier).

    X offers no free read access, and scraping it violates its terms, so without a token this source is disabled.
    """
    if not settings.X_BEARER_TOKEN:
        raise FetchError("X_BEARER_TOKEN is not configured (the X API has no free read tier)")
    usernames = [u.lstrip("@") for u in config.get("usernames", [])][:100]
    if not usernames:
        raise FetchError("No X usernames configured")
    headers = {"Authorization": f"Bearer {settings.X_BEARER_TOKEN}"}
    items: list[RawItem] = []
    with _http() as client:
        if not consume_provider_quota("x"):
            raise FetchError("X API daily quota exhausted")
        resp = client.get("https://api.x.com/2/users/by", params={"usernames": ",".join(usernames)}, headers=headers)
        if resp.status_code != 200:
            raise FetchError(f"X API error {resp.status_code}: {resp.text[:200]}")
        users = {u["id"]: u for u in resp.json().get("data", [])}
        for uid, user in users.items():
            if not consume_provider_quota("x"):
                break
            r = client.get(
                f"https://api.x.com/2/users/{uid}/tweets",
                params={"max_results": 10, "exclude": "replies,retweets", "tweet.fields": "created_at,public_metrics"},
                headers=headers,
            )
            if r.status_code != 200:
                continue
            for t in r.json().get("data", []):
                text = t.get("text", "")
                metrics = t.get("public_metrics") or {}
                items.append(
                    RawItem(
                        title=_title_from_text(text),
                        url=f"https://x.com/{user['username']}/status/{t['id']}",
                        external_id=f"x:{t['id']}",
                        author=f"{user.get('name')} (@{user['username']})",
                        description=text,
                        published_at=_parse_date(t.get("created_at")),
                        content_type="social_post",
                        engagement=int(metrics.get("like_count") or 0),
                        extra={"platform": "x", "handle": user["username"]},
                    )
                )
    return FetchResult(items=items)


def resolve_youtube_channel(handle_or_url: str) -> tuple[str, str]:
    """Resolve a YouTube @handle or channel URL to (channel_id, feed_url). Channel feeds need no API key."""
    m = re.search(r"(UC[\w-]{22})", handle_or_url)
    if m:
        cid = m.group(1)
    else:
        handle = handle_or_url.rstrip("/").split("/")[-1]
        handle = handle if handle.startswith("@") else f"@{handle}"
        try:
            with _http() as client:
                resp = client.get(f"https://www.youtube.com/{handle}")
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise FetchError(f"Could not load YouTube channel {handle}: {exc}") from exc
        m = re.search(r'"externalId":"(UC[\w-]{22})"', resp.text) or re.search(r"channel_id=(UC[\w-]{22})", resp.text)
        if not m:
            raise FetchError(f"Could not find a channel ID for {handle}")
        cid = m.group(1)
    return cid, f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"


def fetch_newsapi(config: dict) -> list[RawItem]:
    if not settings.NEWS_API_KEY:
        raise FetchError("NEWS_API_KEY is not configured")
    if not consume_provider_quota("newsapi"):
        raise FetchError("NewsAPI daily quota exhausted")
    endpoint = config.get("endpoint", "top-headlines")
    params = {"pageSize": settings.INGEST_MAX_ITEMS_PER_SOURCE, **config.get("params", {"language": "en"})}
    with _http() as client:
        resp = client.get(f"https://newsapi.org/v2/{endpoint}", params=params, headers={"X-Api-Key": settings.NEWS_API_KEY})
    if resp.status_code != 200:
        raise FetchError(f"NewsAPI error {resp.status_code}: {resp.text[:200]}")
    out = []
    for a in resp.json().get("articles", []):
        if not a.get("title") or not a.get("url") or a.get("title") == "[Removed]":
            continue
        out.append(
            RawItem(
                title=strip_html(a["title"]),
                url=a["url"],
                author=a.get("author"),
                description=strip_html(a.get("description")) or None,
                content=strip_html(a.get("content")) or None,
                image_url=a.get("urlToImage"),
                published_at=_parse_date(a.get("publishedAt")),
                extra={"publisher": (a.get("source") or {}).get("name")},
            )
        )
    return out


def fetch_gnews(config: dict) -> list[RawItem]:
    if not settings.GNEWS_API_KEY:
        raise FetchError("GNEWS_API_KEY is not configured")
    if not consume_provider_quota("gnews"):
        raise FetchError("GNews daily quota exhausted")
    endpoint = config.get("endpoint", "top-headlines")
    params = {"max": min(settings.INGEST_MAX_ITEMS_PER_SOURCE, 100), "lang": "en", **config.get("params", {})}
    with _http() as client:
        resp = client.get(f"https://gnews.io/api/v4/{endpoint}", params=params, headers={"X-Api-Key": settings.GNEWS_API_KEY})
    if resp.status_code != 200:
        raise FetchError(f"GNews error {resp.status_code}: {resp.text[:200]}")
    return [
        RawItem(
            title=strip_html(a["title"]),
            url=a["url"],
            description=strip_html(a.get("description")) or None,
            content=strip_html(a.get("content")) or None,
            image_url=a.get("image"),
            published_at=_parse_date(a.get("publishedAt")),
            extra={"publisher": (a.get("source") or {}).get("name")},
        )
        for a in resp.json().get("articles", [])
        if a.get("title") and a.get("url")
    ]


def fetch_guardian(config: dict) -> list[RawItem]:
    if not settings.GUARDIAN_API_KEY:
        raise FetchError("GUARDIAN_API_KEY is not configured")
    if not consume_provider_quota("guardian"):
        raise FetchError("Guardian daily quota exhausted")
    params = {
        "show-fields": "trailText,thumbnail,byline",
        "page-size": settings.INGEST_MAX_ITEMS_PER_SOURCE,
        "order-by": "newest",
        **config.get("params", {}),
    }
    with _http() as client:
        resp = client.get(
            "https://content.guardianapis.com/search", params=params, headers={"api-key": settings.GUARDIAN_API_KEY}
        )
    if resp.status_code != 200:
        raise FetchError(f"Guardian error {resp.status_code}: {resp.text[:200]}")
    out = []
    for r in resp.json().get("response", {}).get("results", []):
        fields = r.get("fields") or {}
        out.append(
            RawItem(
                title=strip_html(r.get("webTitle")),
                url=r["webUrl"],
                external_id=r.get("id"),
                author=fields.get("byline"),
                description=strip_html(fields.get("trailText")) or None,
                image_url=fields.get("thumbnail"),
                published_at=_parse_date(r.get("webPublicationDate")),
            )
        )
    return out


def fetch_source(source_type: str, feed_url: str | None, config: dict, language: str | None) -> FetchResult:
    if source_type == "rss":
        if not feed_url:
            raise FetchError("RSS source has no feed_url")
        return fetch_rss(feed_url, language, config.get("etag"), config.get("last_modified"))
    if source_type == "sitemap":
        if not feed_url:
            raise FetchError("Sitemap source has no feed_url")
        return fetch_sitemap(feed_url, config, config.get("state") or {})
    if source_type == "arxiv":
        return fetch_arxiv(config)
    if source_type == "hf_papers":
        return fetch_hf_papers(config)
    if source_type == "x":
        return fetch_x(config)
    if source_type == "newsapi":
        return FetchResult(items=fetch_newsapi(config))
    if source_type == "gnews":
        return FetchResult(items=fetch_gnews(config))
    if source_type == "guardian":
        return FetchResult(items=fetch_guardian(config))
    raise FetchError(f"Unsupported source type: {source_type}")
