"""Open-source tracker: GitHub repositories (search API) and Hugging Face trending models/datasets.

Stars and likes measure attention, not quality; the UI says so. A daily snapshot per repository gives growth.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.rate_limit import consume_provider_quota
from app.models import IngestionLog, Repository, RepositorySnapshot, Source
from app.services.ingestion.fetchers import RawItem
from app.services.trackers.http import get_json


def _dt(v: str | None) -> datetime | None:
    return datetime.fromisoformat(v.replace("Z", "+00:00")) if v else None


async def _upsert_repo(session: AsyncSession, values: dict) -> tuple[Repository, bool]:
    repo = (
        await session.execute(
            select(Repository).where(Repository.platform == values["platform"], Repository.full_name == values["full_name"])
        )
    ).scalar_one_or_none()
    created = repo is None
    if created:
        repo = Repository(**values)
        session.add(repo)
    else:
        for k, v in values.items():
            setattr(repo, k, v)
    await session.flush()
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    await session.execute(
        insert(RepositorySnapshot)
        .values(repository_id=repo.id, day=today, stars=repo.stars, forks=repo.forks)
        .on_conflict_do_update(index_elements=["repository_id", "day"], set_={"stars": repo.stars, "forks": repo.forks})
    )
    return repo, created


async def sync_github(session: AsyncSession, source: Source, log_row: IngestionLog) -> list[int]:
    from app.services.ingestion.service import store_items

    cfg = source.config or {}
    since = (datetime.now(UTC) - timedelta(days=int(cfg.get("created_within_days", 30)))).date().isoformat()
    headers = {"Accept": "application/vnd.github+json"}
    if settings.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {settings.GITHUB_TOKEN}"
    min_stars = int(cfg.get("min_stars_announce", 300))
    announce: list[RawItem] = []
    seen: set[str] = set()
    for q in cfg.get("queries", ["topic:llm"]):
        if not consume_provider_quota("github"):
            break
        data = await get_json(
            "https://api.github.com/search/repositories",
            params={"q": f"{q} created:>{since}", "sort": "stars", "order": "desc", "per_page": 30},
            headers=headers,
        )
        for r in data.get("items", []):
            if r["full_name"] in seen or r.get("fork") or r.get("archived"):
                continue
            seen.add(r["full_name"])
            repo, created = await _upsert_repo(
                session,
                {
                    "platform": "github", "kind": "code", "full_name": r["full_name"], "description": r.get("description"),
                    "url": r["html_url"], "language": r.get("language"),
                    "license": (r.get("license") or {}).get("spdx_id") if r.get("license") else None,
                    "topics": r.get("topics") or [], "stars": r.get("stargazers_count", 0), "forks": r.get("forks_count", 0),
                    "repo_created_at": _dt(r.get("created_at")), "last_pushed_at": _dt(r.get("pushed_at")),
                },
            )
            if created and repo.stars >= min_stars:
                announce.append(
                    RawItem(
                        title=f"{repo.full_name}: {(repo.description or 'new repository')[:160]}",
                        url=repo.url,
                        external_id=f"github:{repo.full_name}",
                        description=(
                            f"{repo.description or ''} Open-source repository"
                            f"{' in ' + repo.language if repo.language else ''}, {repo.stars:,} stars and {repo.forks:,} forks"
                            f"{', license ' + repo.license if repo.license and repo.license != 'NOASSERTION' else ''}."
                        ).strip(),
                        published_at=repo.repo_created_at,
                        content_type="repository",
                        engagement=repo.stars,
                        extra={"repository_id": repo.id, "language": repo.language, "topics": repo.topics},
                    )
                )
    log_row.fetched_count += len(seen)
    return await store_items(session, source, announce, log_row) if announce else []


async def sync_hf_trending(session: AsyncSession, source: Source, log_row: IngestionLog) -> list[int]:
    cfg = source.config or {}
    count = 0
    for kind, path in (("model", "models"), ("dataset", "datasets")):
        if not consume_provider_quota("huggingface"):
            break
        rows = await get_json(
            f"https://huggingface.co/api/{path}",
            params=[("sort", "trendingScore"), ("limit", str(cfg.get("limit", 30)))]
            + [("expand[]", f) for f in ("likes", "downloads", "createdAt", "lastModified", "cardData", "tags")
               + (("pipeline_tag",) if kind == "model" else ())],
        )
        for r in rows:
            card = r.get("cardData") or {}
            license_ = card.get("license") or next((t.split(":", 1)[1] for t in r.get("tags", []) if t.startswith("license:")), None)
            await _upsert_repo(
                session,
                {
                    "platform": "huggingface", "kind": kind, "full_name": r["id"],
                    "description": r.get("pipeline_tag") or (card.get("task_categories") or [None])[0],
                    "url": f"https://huggingface.co/{'datasets/' if kind == 'dataset' else ''}{r['id']}",
                    "license": str(license_)[:100] if license_ else None, "topics": [t for t in r.get("tags", []) if ":" not in t][:10],
                    "stars": r.get("likes", 0), "forks": 0, "downloads": r.get("downloads"),
                    "repo_created_at": _dt(r.get("createdAt")), "last_pushed_at": _dt(r.get("lastModified")),
                },
            )
            count += 1
    log_row.fetched_count += count
    return []
