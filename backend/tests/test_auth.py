from app.services.mailer import OUTBOX
from tests.conftest import _register


def _token_from_outbox(path: str) -> str:
    body = next(m["body"] for m in reversed(OUTBOX) if path in m["body"])
    return body.split("token=")[1].split()[0]


async def test_register_login_me_logout(client):
    data = await _register(client, "Alice@Example.com", name="Alice")
    assert data["user"]["email"] == "alice@example.com" and data["user"]["role"] == "user"
    assert data["user"]["email_verified"] is False
    token = data["access_token"]
    client.cookies.clear()
    h = {"Authorization": f"Bearer {token}"}
    assert (await client.get("/api/v1/auth/me", headers=h)).json()["name"] == "Alice"

    r = await client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "secret123!"})
    assert r.status_code == 200
    assert "nm_session" in r.cookies and "nm_csrf" in r.cookies

    assert (await client.post("/api/v1/auth/logout", headers=h)).status_code == 200
    # Logout revokes all previously issued tokens.
    assert (await client.get("/api/v1/auth/me", headers=h)).status_code == 401


async def test_login_rejects_bad_password_and_duplicate_email(client):
    await _register(client, "bob@example.com")
    r = await client.post("/api/v1/auth/login", json={"email": "bob@example.com", "password": "wrongpass1"})
    assert r.status_code == 401
    r = await client.post("/api/v1/auth/register", json={"name": "B", "email": "BOB@example.com", "password": "secret123!"})
    assert r.status_code == 409


async def test_weak_password_rejected(client):
    r = await client.post("/api/v1/auth/register", json={"name": "C", "email": "c@example.com", "password": "password"})
    assert r.status_code == 422


async def test_email_verification_flow(client):
    data = await _register(client, "dana@example.com")
    token = _token_from_outbox("/verify-email")
    assert (await client.post("/api/v1/auth/verify-email", json={"token": token})).status_code == 200
    # Single use
    assert (await client.post("/api/v1/auth/verify-email", json={"token": token})).status_code == 400
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.json()["email_verified"] is True


async def test_password_reset_flow(client):
    await _register(client, "erin@example.com")
    r = await client.post("/api/v1/auth/forgot-password", json={"email": "erin@example.com"})
    assert r.status_code == 200
    unknown = await client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
    assert unknown.json() == r.json()  # does not reveal which emails exist
    token = _token_from_outbox("/reset-password")
    assert (await client.post("/api/v1/auth/reset-password", json={"token": token, "password": "newpass99!"})).status_code == 200
    assert (await client.post("/api/v1/auth/login", json={"email": "erin@example.com", "password": "secret123!"})).status_code == 401
    assert (await client.post("/api/v1/auth/login", json={"email": "erin@example.com", "password": "newpass99!"})).status_code == 200


async def test_cookie_auth_requires_csrf_header_for_mutations(client):
    await _register(client, "frank@example.com")  # sets session + csrf cookies on the client
    assert (await client.get("/api/v1/auth/me")).status_code == 200
    r = await client.patch("/api/v1/users/profile", json={"name": "Frank"})
    assert r.status_code == 403
    csrf = client.cookies.get("nm_csrf")
    r = await client.patch("/api/v1/users/profile", json={"name": "Frank"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and r.json()["name"] == "Frank"


async def test_auth_rate_limit(client):
    h = {"x-test-rate-limit": "1"}
    codes = [
        (await client.post("/api/v1/auth/login", json={"email": "x@example.com", "password": "nope12345"}, headers=h)).status_code
        for _ in range(12)
    ]
    assert codes[-1] == 429 and 401 in codes
