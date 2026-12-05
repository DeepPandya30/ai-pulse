"""URL / text normalization and content fingerprints used for duplicate detection."""

import hashlib
import html
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Query parameters that only track the click and never identify content.
_TRACKING_PARAMS = {
    "fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid", "igshid", "ref", "ref_src",
    "cmpid", "ito", "ns_mchannel", "ns_source", "ns_campaign", "ns_linkname", "ns_fee",
    "at_medium", "at_campaign", "at_custom1", "at_custom2", "at_custom3", "at_custom4",
    "CMP", "ocid", "src", "smid", "guccounter", "rss", "feed", "partner", "output",
}

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_NON_WORD_RE = re.compile(r"[^\w\s]")


def canonicalize_url(url: str) -> str:
    """Lower-case scheme/host, drop www., fragments, tracking params, default ports and trailing slash."""
    url = (url or "").strip()
    parts = urlsplit(url)
    scheme = (parts.scheme or "https").lower()
    if scheme == "http":
        scheme = "https"
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("amp."):
        host = host[4:]
    port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    for suffix in ("/amp", "/amp/", ".amp"):
        if path.endswith(suffix) and len(path) > len(suffix):
            path = path[: -len(suffix)]
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k not in _TRACKING_PARAMS and k.lower() not in _TRACKING_PARAMS
    ]
    query.sort()
    return urlunsplit((scheme, host + port, path, urlencode(query), ""))


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = unicodedata.normalize("NFKC", text)
    return _WS_RE.sub(" ", text).strip()


def normalize_title(title: str) -> str:
    t = strip_html(title).lower()
    # Drop trailing " - Publisher" / " | Publisher" suffixes that aggregators append.
    t = re.sub(r"\s+[-|–—]\s+[^-|–—]{2,40}$", "", t)
    t = _NON_WORD_RE.sub(" ", t)
    return _WS_RE.sub(" ", t).strip()


def content_fingerprint(title: str, body: str | None) -> str:
    """Hash of normalized title + first 500 chars of normalized body."""
    base = normalize_title(title) + "|" + _NON_WORD_RE.sub(" ", strip_html(body).lower())[:500]
    base = _WS_RE.sub(" ", base).strip()
    return hashlib.sha256(base.encode()).hexdigest()


_STOP = set(
    "a an the and or but of to in on at for with by from as is are was were be been it its this that "
    "these those after before over under into about amid says say said will would can could new "
    "how why what who when where vs".split()
)


def title_tokens(title: str) -> set[str]:
    return {w for w in normalize_title(title).split() if w not in _STOP and len(w) > 2}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)
