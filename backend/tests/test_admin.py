from sqlalchemy import select

from app.models import AuditLog


async def test_admin_endpoints_forbidden_for_users(client, auth):
    for path in ("/api/v1/admin/sources", "/api/v1/admin/ingestion-logs", "/api/v1/admin/health", "/api/v1/admin/ai-usage"):
        assert (await client.get(path, headers=auth)).status_code == 403
    assert (await client.get("/api/v1/admin/sources")).status_code == 401


async def test_admin_source_crud_is_audited(client, admin_headers, db):
    body = {"name": "Example Wire", "feed_url": "https://wire.example/rss", "website_url": "https://wire.example", "country": "US"}
    r = await client.post("/api/v1/admin/sources", json=body, headers=admin_headers)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert (await client.post("/api/v1/admin/sources", json=body, headers=admin_headers)).status_code == 409
    r = await client.patch(f"/api/v1/admin/sources/{sid}", json={"is_active": False}, headers=admin_headers)
    assert r.json()["is_active"] is False
    assert any(s["id"] == sid for s in (await client.get("/api/v1/admin/sources", headers=admin_headers)).json())
    assert (await client.delete(f"/api/v1/admin/sources/{sid}", headers=admin_headers)).status_code == 204
    actions = list((await db.execute(select(AuditLog.action).order_by(AuditLog.id))).scalars())
    assert actions == ["source.create", "source.update", "source.delete"]
    rss_without_feed = await client.post("/api/v1/admin/sources", json={"name": "x"}, headers=admin_headers)
    assert rss_without_feed.status_code == 422


async def test_admin_monitoring(client, admin_headers):
    for path in ("/api/v1/admin/ingestion-logs", "/api/v1/admin/processing-logs", "/api/v1/admin/duplicates",
                 "/api/v1/admin/articles", "/api/v1/admin/users", "/api/v1/admin/audit-logs"):
        r = await client.get(path, headers=admin_headers)
        assert r.status_code == 200 and isinstance(r.json(), list), path
    health = (await client.get("/api/v1/admin/health", headers=admin_headers)).json()
    assert health["database"] == "ok"
    usage = (await client.get("/api/v1/admin/ai-usage", headers=admin_headers)).json()
    assert "totals" in usage
    analytics = (await client.get("/api/v1/admin/analytics", headers=admin_headers)).json()
    assert analytics["users"] >= 1


async def test_admin_category_management(client, admin_headers):
    r = await client.post("/api/v1/admin/categories", json={"name": "Space", "slug": "space"}, headers=admin_headers)
    assert r.status_code == 201
    assert (await client.post("/api/v1/admin/categories", json={"name": "Bad", "slug": "Bad Slug"}, headers=admin_headers)).status_code == 422
    assert (await client.delete(f"/api/v1/admin/categories/{r.json()['id']}", headers=admin_headers)).status_code == 204
