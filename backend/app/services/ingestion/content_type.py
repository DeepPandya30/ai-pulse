"""Pipeline stage "identify content type": deterministic rules from the source and the item itself."""

import re

from app.models import Source
from app.services.ai.heuristic import MODEL_RE, RELEASE_TERMS
from app.services.ingestion.fetchers import RawItem

CONTENT_TYPES = (
    "announcement", "news", "paper", "model_release", "tool_update", "repository", "video", "social_post",
    "podcast", "discussion", "newsletter", "analysis",
)

_BY_KIND = {
    "video": "video", "social": "social_post", "podcast": "podcast", "community": "discussion",
    "newsletter": "newsletter", "researcher": "analysis", "research": "analysis", "developer": "tool_update",
}
_RELEASE_URL = re.compile(r"/releases?/(?:tag/)?v?\d|/changelog", re.I)


def detect_content_type(source: Source, item: RawItem) -> str:
    override = (source.config or {}).get("content_type")
    if override in CONTENT_TYPES:
        return override
    if item.content_type in CONTENT_TYPES:
        return item.content_type
    if "youtube.com/watch" in item.url or "youtu.be/" in item.url:
        return "video"
    if source.kind == "official":
        lower = item.title.lower()
        if MODEL_RE.search(item.title) and any(t in lower for t in RELEASE_TERMS):
            return "model_release"
        return "announcement"
    if source.kind in _BY_KIND:
        return _BY_KIND[source.kind]
    if _RELEASE_URL.search(item.url):
        return "tool_update"
    return "news"


def is_primary(source: Source, content_type: str) -> bool:
    """The publisher is the organization the item is about (its own blog, release notes or channel)."""
    return source.kind in ("official", "developer") or (
        source.kind == "video" and bool(source.organization) and content_type == "video"
    )
