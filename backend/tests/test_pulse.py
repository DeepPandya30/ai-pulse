"""AI Pulse: ranking, content typing, AI filter, scheduling, trackers, alerts, trends, briefing and new endpoints."""

import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.models import AIModel, Article, IngestionLog, ModelRelease, Notification, Source, User
from app.services.ai.pipeline import process_article
from app.services.ai.ranking import RankInput, rank
from app.services.ingestion import fetchers
from app.services.ingestion.content_type import detect_content_type, is_primary
from app.services.ingestion.service import ingest_source
from app.tasks.jobs import due_sources
from tests.conftest import FUNDING, NVIDIA_A, NVIDIA_B, ROBOTICS, item, make_source


def test_ranking_separates_significance_from_popularity_and_explains():
    base = dict(significance=80, authority=95, is_primary_source=True, is_first_in_story=True, content_type="announcement", source_count=1)
    score, comps, reason = rank(RankInput(engagement=None, **base))
    assert 0 <= score <= 100 and set(comps) == {"significance", "authority", "originality", "engagement", "corroboration"}
    assert reason.startswith("Ranked for:")
    # A trivial post from a top lab cannot rank highly on authority alone.
    low, _, _ = rank(RankInput(engagement=None, **{**base, "significance": 10}))
    assert low < 50
    # Corroboration by more sources raises the score.
    more, _, _ = rank(RankInput(engagement=None, **{**base, "source_count": 5}))
    assert more > score


def test_content_type_and_primary_source():
    official = Source(name="Lab", kind="official", source_type="rss", config={})
    video = Source(name="Chan", kind="video", source_type="rss", config={})
    dev = Source(name="Rel", kind="developer", source_type="rss", config={})
    assert detect_content_type(official, item("Introducing our new model", "https://lab.example/a", "x")) == "announcement"
    assert detect_content_type(video, item("Talk", "https://www.youtube.com/watch?v=abc", "x")) == "video"
    assert detect_content_type(dev, item("v1.2.0", "https://github.com/o/r/releases/tag/v1.2.0", "x")) == "tool_update"
    assert is_primary(official, "announcement") and not is_primary(Source(name="P", kind="publication", source_type="rss", config={}), "news")


async def test_ai_filter_and_source_rules(db):
    src = await make_source(db, "HN", kind="community", ai_filter=True)
    off_topic = item("Best sourdough recipe for beginners", "https://x.example/bread", "Flour, water and patience make good bread at home.")
    res = await ingest_source(db, src, items=[off_topic, NVIDIA_A])
    log = await db.get(IngestionLog, res.log_id)
    assert len(res.new_article_ids) == 1 and log.filtered_count == 1

    rel = await make_source(db, "Tool releases", kind="developer", config={"title_prefix": "Toolkit", "skip_title_regex": r"nightly"})
    r2 = await ingest_source(db, rel, items=[
        item("v2.0.0", "https://github.com/o/toolkit/releases/tag/v2.0.0", "Adds agent mode and faster inference for LLM serving."),
        item("nightly-2026-12-04", "https://github.com/o/toolkit/releases/tag/nightly", "Nightly build of the LLM toolkit."),
    ])
    titles = list((await db.execute(select(Article.title).where(Article.id.in_(r2.new_article_ids)))).scalars())
    assert titles == ["Toolkit v2.0.0"]


def test_due_sources_respects_each_interval():
    now = datetime.now(UTC)
    rows = [(1, 5, None), (2, 15, now - timedelta(minutes=5)), (3, 60, now - timedelta(minutes=61)), (4, 120, now - timedelta(minutes=90))]
    assert due_sources(rows, now) == [1, 3]


def _mock_http(monkeypatch, handler):
    monkeypatch.setattr(fetchers, "_http", lambda: httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True))


def test_hf_papers_fetcher_uses_canonical_arxiv_urls(monkeypatch):
    payload = [{"paper": {"id": "2612.00001", "title": "Sparse Attention at Scale", "summary": "We study sparse attention.",
                          "authors": [{"name": "A. Researcher"}, {"name": "Hidden", "hidden": True}], "upvotes": 42,
                          "publishedAt": "2026-12-03T10:00:00Z", "githubRepo": "https://github.com/a/b"}}]
    _mock_http(monkeypatch, lambda r: httpx.Response(200, json=payload))
    [it] = fetchers.fetch_hf_papers({}).items
    assert it.url == "https://arxiv.org/abs/2612.00001" and it.content_type == "paper"
    assert it.engagement == 42 and it.extra["authors"] == ["A. Researcher"] and it.extra["code_url"] == "https://github.com/a/b"


def test_sitemap_first_run_baselines_old_urls(monkeypatch):
    recent = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%d")
    sitemap = f"""<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://lab.example/news/old-post</loc></url>
      <url><loc>https://lab.example/news/new-model</loc><lastmod>{recent}</lastmod></url>
      <url><loc>https://lab.example/careers</loc></url></urlset>"""
    page = '<html><head><meta property="og:title" content="Introducing Model X"><meta property="og:description" content="Our new model."></head></html>'

    def handler(request):
        return httpx.Response(200, text=sitemap if request.url.path.endswith(".xml") else page)

    _mock_http(monkeypatch, handler)
    state: dict = {}
    res = fetchers.fetch_sitemap("https://lab.example/sitemap.xml", {"path_prefix": "/news/"}, state)
    assert [i.url for i in res.items] == ["https://lab.example/news/new-model"]
    assert res.items[0].title == "Introducing Model X"
    assert "https://lab.example/news/old-post" in res.state["seen"]
    # Second run: nothing new.
    assert fetchers.fetch_sitemap("https://lab.example/sitemap.xml", {"path_prefix": "/news/"}, res.state).items == []


async def test_openrouter_tracker_upserts_models_and_skips_unchanged(db, monkeypatch):
    from app.services.trackers import models_tracker

    now = int(time.time())
    data = {"data": [
        {"id": "acme/acme-7b", "name": "Acme: Acme 7B", "created": now - 3600, "context_length": 32768,
         "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
         "pricing": {"prompt": "0.0000001", "completion": "0.0000002"}, "is_open_weight": True, "hugging_face_id": "acme/acme-7b"},
        {"id": "acme/acme-7b:free", "name": "Acme: Acme 7B (free)", "created": now - 3600},
    ]}

    async def fake_get_json(url, **kw):
        return data

    monkeypatch.setattr(models_tracker, "get_json", fake_get_json)
    src = await make_source(db, "OpenRouter", kind="registry")
    src.source_type = "openrouter"
    await db.commit()
    first = await ingest_source(db, src)
    model = (await db.execute(select(AIModel))).scalar_one()
    assert model.developer == "Acme" and model.open_weight is True and model.context_window == 32768
    assert (await db.execute(select(func.count()).select_from(ModelRelease))).scalar_one() == 1
    assert len(first.new_article_ids) == 1  # a fresh model is announced once
    second = await ingest_source(db, src)
    assert second.new_article_ids == [] and (await db.execute(select(func.count()).select_from(AIModel))).scalar_one() == 1


async def _corpus(db):
    a = await make_source(db, "Pub A")
    b = await make_source(db, "Pub B")
    for src, items in ((a, [NVIDIA_A, ROBOTICS]), (b, [NVIDIA_B, FUNDING])):
        res = await ingest_source(db, src, items=items)
        for aid in res.new_article_ids:
            await process_article(db, aid)


async def test_alerts_for_followed_entities_are_deduplicated_per_story(db):
    from app.models import FollowedEntity, UserPreferences
    from app.services.notifications.service import maybe_alert

    u = User(name="U", email="u@example.com", password_hash="x")
    db.add(u)
    await db.flush()
    db.add(FollowedEntity(user_id=u.id, entity_type="organization", entity_name="Nvidia"))
    db.add(UserPreferences(user_id=u.id, notification_settings={"kinds": ["followed"]}))
    await db.commit()
    await _corpus(db)
    # Force importance above the "followed" floor, then alert on both reports of the same story.
    ids = list((await db.execute(select(Article.id).where(Article.title.ilike("%nvidia%")))).scalars())
    for aid in ids:
        a = await db.get(Article, aid)
        a.ai.importance_score = 70
    await db.commit()
    created = sum([await maybe_alert(db, aid) for aid in ids])
    await db.commit()
    notes = (await db.execute(select(Notification).where(Notification.user_id == u.id))).scalars().all()
    assert created == 1 and len(notes) == 1 and notes[0].kind == "followed" and notes[0].title.startswith("Nvidia:")


async def test_trends_and_new_endpoints(client, db):
    await _corpus(db)
    t = (await client.get("/api/v1/trends", params={"window": "week"})).json()
    nvidia = next(e for e in t["entities"] if e["name"] == "Nvidia")
    assert nvidia["mentions"] == 2 and nvidia["sources"] == 2 and len(nvidia["series"]) == 7
    assert "not technical progress" in t["note"]
    assert (await client.get("/api/v1/trends", params={"window": "year"})).status_code == 422

    for path in ("/api/v1/papers", "/api/v1/models", "/api/v1/repositories"):
        r = await client.get(path)
        assert r.status_code == 200 and r.json()["items"] == []
    assert "not a measure of quality" in (await client.get("/api/v1/repositories")).json()["note"]
    assert (await client.get("/api/v1/models/nope")).status_code == 404
    assert (await client.get("/api/v1/briefings/latest")).status_code == 404
    assert (await client.get("/api/v1/notifications")).status_code == 401

    card = (await client.get("/api/v1/articles")).json()["items"][0]
    for key in ("content_type", "claim_type", "is_primary_source", "media"):
        assert key in card
    assert card["source"]["kind"] == "publication"


async def test_content_type_filter(client, db):
    await _corpus(db)
    src = await make_source(db, "Lab", kind="official")
    await ingest_source(db, src, items=[item("Introducing Acme-2, our new open-weight model", "https://lab.example/acme-2",
                                             "Acme Labs released Acme-2, an open-weight LLM with 70B parameters.")])
    r = (await client.get("/api/v1/articles", params={"primary_only": True})).json()["items"]
    assert [a["source"]["name"] for a in r] == ["Lab"] and r[0]["is_primary_source"]
    r = (await client.get("/api/v1/articles", params={"exclude_type": [r[0]["content_type"]]})).json()["items"]
    assert all(a["source"]["name"] != "Lab" for a in r) and len(r) == 4


async def test_admin_adds_bluesky_and_youtube_by_handle(client, admin_headers, monkeypatch):
    from app.services.ingestion import fetchers as f

    r = await client.post("/api/v1/admin/sources", headers=admin_headers,
                          json={"name": "Researcher", "source_type": "bluesky", "handle": "@someone.bsky.social", "kind": "social"})
    assert r.status_code == 201, r.text
    assert r.json()["feed_url"] == "https://bsky.app/profile/someone.bsky.social/rss" and r.json()["source_type"] == "rss"

    monkeypatch.setattr(f, "resolve_youtube_channel", lambda h: ("UC" + "a" * 22, "https://www.youtube.com/feeds/videos.xml?channel_id=UC" + "a" * 22))
    r = await client.post("/api/v1/admin/sources", headers=admin_headers,
                          json={"name": "Channel", "source_type": "youtube", "handle": "@channel", "authority": 70, "fetch_interval_minutes": 60})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["kind"] == "video" and body["fetch_interval_minutes"] == 60 and "channel_id=UC" in body["feed_url"]
    assert (await client.post("/api/v1/admin/sources", headers=admin_headers, json={"name": "x", "source_type": "youtube"})).status_code == 422


async def test_admin_operations_endpoints(client, admin_headers, db):
    await _corpus(db)
    q = (await client.get("/api/v1/admin/quotas", headers=admin_headers)).json()
    assert {p["provider"] for p in q["providers"]} >= {"github", "huggingface"} and q["llm"]["cost_usd"] == 0
    f = (await client.get("/api/v1/admin/failed-tasks", headers=admin_headers)).json()
    assert set(f) == {"tasks", "articles", "sources"}
    r = await client.post("/api/v1/admin/briefings/generate", params={"edition": "evening"}, headers=admin_headers)
    assert r.status_code == 201 and r.json()["status"] == "ready"
    listed = (await client.get("/api/v1/admin/briefings", headers=admin_headers)).json()
    assert listed[0]["edition"] == "evening" and listed[0]["items"] == 3
    assert (await client.get("/api/v1/admin/quotas")).status_code == 401


def test_enqueue_article_dedupes_and_routes_old_items(monkeypatch):
    from app.core.rate_limit import get_redis
    from app.tasks import jobs

    sent = []
    monkeypatch.setattr(jobs.process_article_task, "apply_async", lambda args, queue: sent.append((args[0], queue)))
    if get_redis() is None:
        pytest.skip("needs Redis for de-duplication")
    now = datetime.now(UTC)
    assert jobs.enqueue_article(1, now) and not jobs.enqueue_article(1, now)  # second call is a no-op
    assert jobs.enqueue_article(2, now - timedelta(days=30))
    assert sent == [(1, "ai"), (2, "ai-fast")]
    jobs._release(1)
    assert jobs.enqueue_article(1, now)


async def test_retention_skips_items_older_than_the_window(db, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "RETENTION_DAYS", 30)
    src = await make_source(db, "Pub")
    old = item("An old AI model release from last year", "https://pub.example/old", "Old news about an LLM.", hours_ago=24 * 90)
    res = await ingest_source(db, src, items=[old, NVIDIA_A])
    assert len(res.new_article_ids) == 1
    assert (await db.get(IngestionLog, res.log_id)).filtered_count == 1


def test_provider_database_urls_are_normalized(monkeypatch):
    from app.core.config import Settings

    s = Settings(DATABASE_URL="postgresql://u:p@ep-x.neon.tech/db?sslmode=require&channel_binding=require")
    assert s.async_database_url == "postgresql+asyncpg://u:p@ep-x.neon.tech/db"
    assert s.db_connect_args == {"ssl": "require"}
    assert s.sync_database_url == "postgresql+psycopg2://u:p@ep-x.neon.tech/db?sslmode=require&channel_binding=require"
    local = Settings(DATABASE_URL="postgresql+asyncpg://u:p@localhost:5433/db")
    assert local.async_database_url == "postgresql+asyncpg://u:p@localhost:5433/db" and local.db_connect_args == {}


async def test_scheduled_job_runs_every_step(db, monkeypatch):
    from app.jobs import cron
    from app.services.ingestion import service as ing

    src = await make_source(db, "Pub")
    real = ing.ingest_source

    async def fake_ingest(session, source, items=None):
        return await real(session, source, items=[NVIDIA_A, FUNDING])

    monkeypatch.setattr(ing, "ingest_source", fake_ingest)
    report = await cron.run(budget_minutes=2)
    assert report["fetch"]["new"] == 2 and report["process"]["processed"] == 2
    assert not any(isinstance(v, dict) and "error" in v for v in report.values())
    assert src.id
