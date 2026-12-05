from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models import Article, DuplicateRecord, IngestionLog
from app.services.ingestion import service as ingestion_service
from app.services.ingestion.fetchers import FetchError, parse_feed
from app.services.ingestion.normalize import canonicalize_url, content_fingerprint, normalize_title
from app.services.ingestion.service import ingest_source
from tests.conftest import NVIDIA_A, FUNDING, item, make_source

FEED = (Path(__file__).parent / "fixtures" / "sample_feed.xml").read_bytes()


def test_canonicalize_url_strips_tracking_and_normalizes():
    a = canonicalize_url("http://www.Example.com/news/story/?utm_source=x&b=2&a=1&fbclid=zz#section")
    b = canonicalize_url("https://example.com/news/story?a=1&b=2")
    assert a == b == "https://example.com/news/story?a=1&b=2"
    assert canonicalize_url("https://example.com/news/story/amp") == "https://example.com/news/story"


def test_normalize_title_and_fingerprint():
    assert normalize_title("Markets <b>rally</b> as Fed holds rates - Reuters") == "markets rally as fed holds rates"
    f1 = content_fingerprint("Markets rally!", "<p>Stocks rose.</p>")
    f2 = content_fingerprint("markets   rally", "Stocks rose")
    assert f1 == f2


def test_parse_feed_extracts_fields():
    items = parse_feed(FEED)
    assert len(items) == 3
    rates = items[0]
    assert rates.title == "Central bank raises interest rates to tackle inflation"
    assert rates.image_url == "https://img.example.com/rates.jpg"
    assert rates.description == "The central bank raised interest rates by 0.25 points on Tuesday."
    assert rates.published_at.year == 2026 and rates.language == "en"
    assert items[1].image_url == "https://img.example.com/galaxy.jpg"
    assert items[1].published_at is None


async def test_ingest_stores_validates_and_logs(db):
    source = await make_source(db, "Example Publisher")
    result = await ingest_source(db, source, items=parse_feed(FEED))
    assert result.status == "success"
    assert len(result.new_article_ids) == 2
    log = await db.get(IngestionLog, result.log_id)
    assert (log.fetched_count, log.new_count, log.invalid_count) == (3, 2, 1)
    galaxy = (await db.execute(select(Article).where(Article.title.like("New telescope%")))).scalar_one()
    # No publication date in the feed: we fall back to fetch time and flag it rather than invent one.
    assert galaxy.published_at_estimated is True
    rates = (await db.execute(select(Article).where(Article.title.like("Central bank%")))).scalar_one()
    assert rates.canonical_url == "https://example.com/news/rates"
    assert rates.original_url.startswith("https://www.example.com/news/rates")
    assert rates.processing_status == "pending"


async def test_reingesting_same_feed_creates_no_duplicates(db):
    source = await make_source(db, "Example Publisher")
    await ingest_source(db, source, items=parse_feed(FEED))
    again = await ingest_source(db, source, items=parse_feed(FEED))
    assert again.new_article_ids == []
    assert (await db.execute(select(func.count()).select_from(Article))).scalar_one() == 2
    # Re-seeing our own items is not a cross-publisher duplicate worth reviewing.
    assert (await db.execute(select(func.count()).select_from(DuplicateRecord))).scalar_one() == 0


async def test_cross_source_duplicates_are_detected_and_recorded(db):
    a = await make_source(db, "Pub A")
    b = await make_source(db, "Pub B")
    await ingest_source(db, a, items=[FUNDING])
    same_url = item(FUNDING.title, FUNDING.url + "?utm_campaign=syndication", "different teaser text entirely here")
    same_content = item(FUNDING.title, "https://mirror.example/rbi", FUNDING.description)
    syndicated_title = item(FUNDING.title, "https://other.example/rbi-wire", "Wire copy with another teaser body text")
    result = await ingest_source(db, b, items=[same_url, same_content, syndicated_title])
    assert result.new_article_ids == []
    reasons = sorted((await db.execute(select(DuplicateRecord.reason))).scalars())
    assert reasons == ["canonical_url", "content_hash", "title"]


async def test_fetch_failure_is_logged_and_does_not_raise(db, monkeypatch):
    source = await make_source(db, "Broken")

    def boom(*args, **kwargs):
        raise FetchError("HTTP error fetching feed: 503")

    monkeypatch.setattr(ingestion_service, "fetch_source", boom)
    result = await ingest_source(db, source)
    assert result.status == "failed"
    await db.refresh(source)
    assert source.last_status == "failed" and "503" in source.last_error
    log = await db.get(IngestionLog, result.log_id)
    assert log.status == "failed" and log.finished_at is not None


@pytest.mark.parametrize("bad", [item("Hi", "https://x.example/a", "x"), item("A valid headline here", "ftp://x/a", "x")])
async def test_invalid_items_rejected(db, bad):
    source = await make_source(db, "Pub")
    result = await ingest_source(db, source, items=[bad, NVIDIA_A])
    assert len(result.new_article_ids) == 1
