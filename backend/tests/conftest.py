"""Test setup: a dedicated Postgres database (newsmind_test), heuristic AI provider, no network."""

import os

os.environ["APP_ENV"] = "test"
os.environ["LLM_PROVIDER"] = "heuristic"
os.environ["EMBEDDING_PROVIDER"] = "local"
os.environ.setdefault("TEST_DATABASE_URL", "postgresql+asyncpg://newsmind:newsmind@localhost:5433/newsmind_test")
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-123456"
os.environ["ADMIN_EMAIL"] = ""  # tests create their own admin; ignore the developer .env bootstrap admin

from datetime import UTC, datetime, timedelta  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import SessionLocal, engine  # noqa: E402
from app.core.rate_limit import reset_local  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Source, User  # noqa: E402
from app.services.ingestion.fetchers import RawItem  # noqa: E402

TABLES = (
    "audit_logs, processing_logs, ingestion_logs, duplicate_records, followed_entities, reading_history, "
    "collection_items, collections, bookmarks, notifications, daily_briefings, trend_snapshots, article_entities, "
    "entities, model_releases, models, repository_snapshots, repositories, research_papers, story_articles, stories, "
    "article_embeddings, article_categories, article_metadata, articles, sources, user_preferences, user_tokens, users"
)


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "migrations"))
    cfg.attributes["database_url"] = settings.sync_database_url
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
async def clean_db():
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    from app.core.seed import seed

    await seed(with_sources=False)
    reset_local()
    yield


@pytest.fixture
async def db():
    async with SessionLocal() as session:
        yield session


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def _register(client: AsyncClient, email: str, name: str = "Test User", password: str = "secret123!") -> dict:
    r = await client.post("/api/v1/auth/register", json={"name": name, "email": email, "password": password})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
async def user_token(client) -> str:
    data = await _register(client, "reader@example.com")
    client.cookies.clear()
    return data["access_token"]


@pytest.fixture
def auth(user_token) -> dict:
    return {"Authorization": f"Bearer {user_token}"}


@pytest.fixture
async def admin_headers(client, db) -> dict:
    db.add(User(name="Admin", email="admin@example.com", password_hash=hash_password("adminpass1!"), role="admin"))
    await db.commit()
    r = await client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "adminpass1!"})
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def make_source(db, name: str, country: str | None = "US", section: str | None = None, **kw) -> Source:
    kw.setdefault("kind", "publication")
    s = Source(name=name, website_url=f"https://{name.lower().replace(' ', '')}.example", feed_url=f"https://{name.lower().replace(' ', '')}.example/rss",
               source_type="rss", country=country, language="en", **{"config": {"section": section} if section else {}, **kw})
    db.add(s)
    await db.commit()
    await db.refresh(s)
    return s


def item(title: str, url: str, description: str, hours_ago: float = 1, **kw) -> RawItem:
    return RawItem(title=title, url=url, description=description, published_at=datetime.now(UTC) - timedelta(hours=hours_ago), **kw)


# Same event reported by two publishers, plus unrelated stories. Test data only.
NVIDIA_A = item(
    "Nvidia CEO Jensen Huang questioned by US Senate over AI chip smuggling to China",
    "https://pub-a.example/news/nvidia-senate?utm_source=rss",
    "Nvidia chief executive Jensen Huang told a US Senate committee that some AI chips were smuggled into China "
    "through supply chain leaks. Senators questioned export controls on semiconductors.",
)
NVIDIA_B = item(
    "Senators grill Nvidia's Jensen Huang on AI chips smuggled into China",
    "https://pub-b.example/2026/12/nvidia-huang-senate-hearing",
    "In a Senate hearing on Thursday, Nvidia CEO Jensen Huang said AI chips had been smuggled into China. "
    "Lawmakers pressed him on export controls and the company's ties to Chinese customers.",
    hours_ago=2,
)
FUNDING = item(
    "Mistral AI raises $2 billion Series C to expand European data centers",
    "https://pub-c.example/business/mistral-funding",
    "French AI startup Mistral AI raised $2 billion in a Series C funding round led by investors including "
    "Andreessen Horowitz. The company said the money will fund new data centers and training of open-weight models.",
)
ROBOTICS = item(
    "Figure shows humanoid robot learning warehouse tasks from video demonstrations",
    "https://pub-a.example/robotics/figure-humanoid",
    "Robotics startup Figure demonstrated a humanoid robot that learns warehouse picking tasks from video "
    "demonstrations, using a vision-language-action model trained with reinforcement learning.",
)
