import pytest

from app.services.ai.pipeline import process_article
from app.services.ingestion.service import ingest_source
from tests.conftest import ROBOTICS, NVIDIA_A, NVIDIA_B, FUNDING, make_source


@pytest.fixture
async def corpus(db):
    a = await make_source(db, "Pub A", country="GB")
    b = await make_source(db, "Pub B", country="IN")
    ids = []
    for src, items in ((a, [NVIDIA_A, ROBOTICS]), (b, [NVIDIA_B, FUNDING])):
        res = await ingest_source(db, src, items=items)
        for aid in res.new_article_ids:
            await process_article(db, aid)
        ids += res.new_article_ids
    return ids


async def test_article_listing_pagination_and_detail(client, corpus):
    r = await client.get("/api/v1/articles", params={"limit": 2})
    page = r.json()
    assert r.status_code == 200 and len(page["items"]) == 2 and page["has_more"] is True
    page2 = (await client.get("/api/v1/articles", params={"limit": 2, "offset": 2})).json()
    assert {a["id"] for a in page["items"]}.isdisjoint({a["id"] for a in page2["items"]})

    card = page["items"][0]
    for key in ("title", "source", "original_url", "published_at", "short_summary", "categories", "importance_score", "reading_time_minutes"):
        assert key in card
    detail = (await client.get(f"/api/v1/articles/{card['id']}")).json()
    assert detail["ai_generated_summary"] is True and detail["ai_model"] == "heuristic-v1"
    assert detail["original_url"].startswith("https://")
    assert (await client.get("/api/v1/articles/99999")).status_code == 404


async def test_sorts_categories_and_coverage(client, corpus):
    for sort in ("latest", "trending", "important", "discussed"):
        assert (await client.get("/api/v1/articles", params={"sort": sort})).status_code == 200
    cats = (await client.get("/api/v1/categories")).json()
    assert len(cats) == 16
    tech = (await client.get("/api/v1/categories/infrastructure/articles")).json()["items"]
    assert any("Nvidia" in a["title"] for a in tech)
    assert (await client.get("/api/v1/categories/nope/articles")).status_code == 404

    nvidia = next(a for a in tech if "Nvidia" in a["title"])
    coverage = (await client.get(f"/api/v1/articles/{nvidia['id']}/coverage")).json()
    assert len(coverage) == 1 and coverage[0]["source"]["name"] != nvidia["source"]["name"]
    story = (await client.get(f"/api/v1/stories/{nvidia['story_id']}")).json()
    assert len(story["timeline"]) == 2
    assert story["timeline"][0]["published_at"] <= story["timeline"][1]["published_at"]
    comp = (await client.get(f"/api/v1/ai/stories/{nvidia['story_id']}/comparison")).json()
    assert "shared_facts" in comp and "single_source_claims" in comp
    stories = (await client.get("/api/v1/stories")).json()["items"]
    assert stories and stories[0]["source_count"] >= 2


async def test_search_keyword_semantic_and_filters(client, corpus):
    r = (await client.get("/api/v1/search", params={"q": "Series C funding data centers"})).json()["items"]
    assert r[0]["title"] == FUNDING.title
    r = (await client.get("/api/v1/search", params={"q": "humanoid", "mode": "keyword"})).json()["items"]
    assert [a["title"] for a in r] == [ROBOTICS.title]
    r = (await client.post("/api/v1/search/semantic", json={"query": "Nvidia chips smuggled to China"})).json()["items"]
    assert "Nvidia" in r[0]["title"]
    r = (await client.get("/api/v1/search", params={"q": "chips", "category": "robotics"})).json()["items"]
    assert all("Nvidia" not in a["title"] for a in r)
    r = (await client.get("/api/v1/search", params={"q": "funding", "entity": "mistral ai"})).json()["items"]
    assert [a["title"] for a in r] == [FUNDING.title]


async def test_bookmarks_collections_history(client, corpus, auth):
    aid = corpus[0]
    assert (await client.post("/api/v1/bookmarks", json={"article_id": aid}, headers=auth)).status_code == 201
    assert (await client.post("/api/v1/bookmarks", json={"article_id": aid}, headers=auth)).status_code == 201  # idempotent
    items = (await client.get("/api/v1/bookmarks", headers=auth)).json()["items"]
    assert [a["id"] for a in items] == [aid] and items[0]["is_bookmarked"]

    coll = (await client.post("/api/v1/collections", json={"name": "AI policy"}, headers=auth)).json()
    await client.post("/api/v1/bookmarks", json={"article_id": corpus[1], "collection_id": coll["id"]}, headers=auth)
    in_coll = (await client.get("/api/v1/bookmarks", params={"collection_id": coll["id"]}, headers=auth)).json()["items"]
    assert [a["id"] for a in in_coll] == [corpus[1]]

    assert (await client.delete(f"/api/v1/bookmarks/{aid}", headers=auth)).status_code == 204
    assert aid not in [a["id"] for a in (await client.get("/api/v1/bookmarks", headers=auth)).json()["items"]]
    assert (await client.post("/api/v1/bookmarks", json={"article_id": 424242}, headers=auth)).status_code == 404

    assert (await client.post("/api/v1/history", json={"article_id": aid, "reading_duration": 30}, headers=auth)).status_code == 201
    hist = (await client.get("/api/v1/history", headers=auth)).json()["items"]
    assert [a["id"] for a in hist] == [aid]
    await client.delete(f"/api/v1/history/{aid}", headers=auth)
    assert (await client.get("/api/v1/history", headers=auth)).json()["items"] == []


async def test_protected_endpoints_require_auth(client):
    for method, path in (("get", "/api/v1/bookmarks"), ("get", "/api/v1/feed"), ("get", "/api/v1/users/preferences"),
                         ("post", "/api/v1/entities/follow"), ("get", "/api/v1/history")):
        r = await getattr(client, method)(path)
        assert r.status_code in (401, 422) if method == "post" else r.status_code == 401


async def test_preferences_and_personalized_feed(client, corpus, auth):
    r = await client.patch("/api/v1/users/preferences", json={"preferred_categories": ["robotics"]}, headers=auth)
    assert r.status_code == 200 and r.json()["preferred_categories"] == ["robotics"]
    assert (await client.patch("/api/v1/users/preferences", json={"preferred_categories": ["bogus"]}, headers=auth)).status_code == 422
    feed = (await client.get("/api/v1/feed", headers=auth)).json()["items"]
    assert feed[0]["title"] == ROBOTICS.title
    assert any("interests" in reason for reason in feed[0]["reasons"])

    await client.post("/api/v1/entities/follow", json={"entity_type": "organization", "entity_name": "Nvidia"}, headers=auth)
    followed = (await client.get("/api/v1/entities/followed", headers=auth)).json()
    assert [f["entity_name"] for f in followed] == ["Nvidia"]
    ent_feed = (await client.get("/api/v1/entities/feed", headers=auth)).json()["items"]
    assert ent_feed and all("Nvidia" in a["title"] for a in ent_feed)

    reset = await client.patch("/api/v1/users/preferences", json={"reset": True}, headers=auth)
    assert reset.json()["preferred_categories"] == []
    assert (await client.get("/api/v1/entities/followed", headers=auth)).json() == []


async def test_briefing_and_ask_endpoints(client, corpus):
    b = (await client.get("/api/v1/ai/daily-briefing", params={"edition": "evening"})).json()
    assert b["edition"] == "evening" and b["sections"][0]["key"] == "top"
    ids = [it["article_id"] for s in b["sections"] for it in s["items"]]
    # Each story appears once: the two Nvidia reports are one story, so 3 items from 4 articles.
    assert len(ids) == len(set(ids)) == 3
    for it in (it for s in b["sections"] for it in s["items"]):
        assert it["sources"] and all(src["url"].startswith("https://") for src in it["sources"])
    nvidia = next(it for s in b["sections"] for it in s["items"] if "Nvidia" in it["title"])
    assert len(nvidia["sources"]) == 2  # both publishers cited
    again = (await client.get("/api/v1/ai/daily-briefing", params={"edition": "evening"})).json()
    assert again["id"] == b["id"]  # stored, not regenerated per request
    r = await client.post("/api/v1/ai/ask", json={"question": "How much did Mistral AI raise in its Series C?"})
    data = r.json()
    assert r.status_code == 200 and data["sources"][0]["title"] == FUNDING.title
    assert all(s["url"].startswith("https://") for s in data["sources"])


async def test_health(client):
    assert (await client.get("/health")).json() == {"status": "ok"}
    r = await client.get("/health/ready")
    assert r.status_code == 200 and r.json()["database"] == "ok"
