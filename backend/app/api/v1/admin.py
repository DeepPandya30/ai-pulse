"""Administrator endpoints. Every route requires role=admin; every mutation is audit-logged."""

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import require_admin
from app.core.rate_limit import get_redis
from app.models import (
    Article,
    ArticleAIMetadata,
    AuditLog,
    Bookmark,
    Category,
    DuplicateRecord,
    IngestionLog,
    ProcessingLog,
    ReadingHistory,
    Source,
    Story,
    User,
)
from app.repositories.articles import to_card
from app.schemas import CategoryIn, CategoryOut, SourceIn, SourceOut, SourceUpdate
from app.services.audit import audit

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def _dump(model) -> dict:
    data = model.model_dump(exclude_unset=True)
    return {k: (str(v) if v is not None and k in ("website_url", "feed_url") else v) for k, v in data.items()}


# ------------------------------------------------------------------ sources


@router.get("/sources", response_model=list[SourceOut])
async def list_sources(db: AsyncSession = Depends(get_db)):
    return list((await db.execute(select(Source).order_by(Source.name))).scalars())


@router.post("/sources", response_model=SourceOut, status_code=201)
async def create_source(body: SourceIn, request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    if body.source_type in ("rss", "sitemap") and not body.feed_url:
        raise HTTPException(422, "RSS and sitemap sources need a feed_url")
    data = _dump(body)
    handle = data.pop("handle", None)
    if body.source_type in ("youtube", "bluesky"):
        if not handle:
            raise HTTPException(422, f"A {body.source_type} source needs a handle")
        data.update(await _resolve_handle(body.source_type, handle))
    data.setdefault("source_type", body.source_type)
    data.setdefault("language", body.language)
    data.setdefault("is_active", body.is_active)
    data.setdefault("config", body.config)
    if (await db.execute(select(Source.id).where(Source.source_type == data["source_type"], Source.feed_url == data.get("feed_url")))).first():
        raise HTTPException(409, "This source already exists")
    source = Source(**data)
    db.add(source)
    await db.flush()
    audit(db, request, admin, "source.create", "source", source.id, name=source.name)
    await db.commit()
    await db.refresh(source)
    return source


async def _resolve_handle(kind: str, handle: str) -> dict:
    """YouTube @handles and Bluesky handles both resolve to free public RSS feeds."""
    from fastapi.concurrency import run_in_threadpool

    from app.services.ingestion.fetchers import FetchError, resolve_youtube_channel

    if kind == "youtube":
        try:
            cid, feed = await run_in_threadpool(resolve_youtube_channel, handle)
        except FetchError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"source_type": "rss", "feed_url": feed, "website_url": f"https://www.youtube.com/channel/{cid}", "kind": "video"}
    h = handle.strip().lstrip("@").removeprefix("https://bsky.app/profile/").strip("/")
    if not h or "/" in h or " " in h:
        raise HTTPException(422, "Bluesky handle should look like name.bsky.social")
    return {"source_type": "rss", "feed_url": f"https://bsky.app/profile/{h}/rss", "website_url": f"https://bsky.app/profile/{h}", "kind": "social"}


@router.patch("/sources/{source_id}", response_model=SourceOut)
async def update_source(source_id: int, body: SourceUpdate, request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    source = await db.get(Source, source_id)
    if source is None:
        raise HTTPException(404, "Source not found")
    changes = _dump(body)
    for k, v in changes.items():
        setattr(source, k, v)
    audit(db, request, admin, "source.update", "source", source_id, changes=changes)
    await db.commit()
    await db.refresh(source)
    return source


@router.delete("/sources/{source_id}", status_code=204)
async def delete_source(source_id: int, request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    source = await db.get(Source, source_id)
    if source is None:
        raise HTTPException(404, "Source not found")
    audit(db, request, admin, "source.delete", "source", source_id, name=source.name)
    await db.delete(source)
    await db.commit()
    return Response(status_code=204)


@router.post("/sources/{source_id}/fetch", status_code=202)
async def fetch_source_now(source_id: int, request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    source = await db.get(Source, source_id)
    if source is None:
        raise HTTPException(404, "Source not found")
    if settings.serverless:
        # No task queue: fetch now, within the request. New items are analysed by the next scheduled run.
        from app.services.ingestion.service import ingest_source

        audit(db, request, admin, "source.fetch", "source", source_id)
        await db.commit()
        result = await ingest_source(db, source)
        return {"message": f"Fetched: {len(result.new_article_ids)} new items ({result.status})"}
    from app.tasks.jobs import ingest_source_task

    try:
        ingest_source_task.delay(source_id)
    except Exception as exc:  # noqa: BLE001 - broker unavailable
        raise HTTPException(503, "Task queue unavailable") from exc
    audit(db, request, admin, "source.fetch", "source", source_id)
    await db.commit()
    return {"message": "Fetch queued"}


@router.post("/ingest-all", status_code=202)
async def ingest_all(request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    if settings.serverless:
        raise HTTPException(409, "In serverless mode all sources are fetched by the scheduled job "
                                 "(GitHub Actions → 'Ingest' → Run workflow). Use per-source Fetch for one source now.")
    from app.tasks.jobs import ingest_all_sources

    try:
        ingest_all_sources.delay()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(503, "Task queue unavailable") from exc
    audit(db, request, admin, "ingest.all")
    await db.commit()
    return {"message": "Ingestion queued for all active sources"}


# ------------------------------------------------------------------ logs


@router.get("/ingestion-logs")
async def ingestion_logs(source_id: int | None = None, status: str | None = None, limit: int = Query(50, ge=1, le=200),
                         offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    stmt = select(IngestionLog, Source.name).outerjoin(Source, Source.id == IngestionLog.source_id).order_by(IngestionLog.started_at.desc())
    if source_id:
        stmt = stmt.where(IngestionLog.source_id == source_id)
    if status:
        stmt = stmt.where(IngestionLog.status == status)
    rows = (await db.execute(stmt.limit(limit).offset(offset))).all()
    return [
        {
            "id": log.id, "source_id": log.source_id, "source_name": name, "status": log.status,
            "started_at": log.started_at, "finished_at": log.finished_at, "fetched_count": log.fetched_count,
            "new_count": log.new_count, "duplicate_count": log.duplicate_count, "invalid_count": log.invalid_count,
            "error": log.error,
        }
        for log, name in rows
    ]


@router.get("/processing-logs")
async def processing_logs(task: str | None = None, status: str | None = None, limit: int = Query(50, ge=1, le=200),
                          offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    stmt = select(ProcessingLog).order_by(ProcessingLog.created_at.desc())
    if task:
        stmt = stmt.where(ProcessingLog.task == task)
    if status:
        stmt = stmt.where(ProcessingLog.status == status)
    rows = (await db.execute(stmt.limit(limit).offset(offset))).scalars()
    return [
        {
            "id": r.id, "article_id": r.article_id, "story_id": r.story_id, "task": r.task, "status": r.status,
            "ai_model": r.ai_model, "prompt_version": r.prompt_version, "processing_ms": r.processing_ms,
            "input_tokens": r.input_tokens, "output_tokens": r.output_tokens, "cost_usd": round(r.cost_usd, 6),
            "error": r.error, "created_at": r.created_at,
        }
        for r in rows
    ]


@router.get("/audit-logs")
async def audit_logs(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.actor_user_id)
        .order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
    )).all()
    return [
        {"id": a.id, "actor": email, "action": a.action, "target_type": a.target_type, "target_id": a.target_id,
         "details": a.details, "ip": a.ip, "created_at": a.created_at}
        for a, email in rows
    ]


# ------------------------------------------------------------------ articles & duplicates


@router.get("/articles")
async def admin_articles(status: str | None = None, source_id: int | None = None, q: str | None = Query(None, max_length=200),
                         limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    stmt = select(Article).order_by(Article.fetched_at.desc())
    if status:
        stmt = stmt.where(Article.processing_status == status)
    if source_id:
        stmt = stmt.where(Article.source_id == source_id)
    if q:
        stmt = stmt.where(Article.title.ilike(f"%{q.replace('%', '').replace('_', '')}%"))
    rows = list((await db.execute(stmt.limit(limit).offset(offset))).scalars().unique())
    return [
        {
            **to_card(a).model_dump(mode="json"),
            "canonical_url": a.canonical_url, "content_hash": a.content_hash, "fetched_at": a.fetched_at,
            "processing_status": a.processing_status, "processing_attempts": a.processing_attempts,
            "processing_error": a.processing_error, "ai_model": a.ai.ai_model if a.ai else None,
        }
        for a in rows
    ]


@router.post("/articles/{article_id}/reprocess", status_code=202)
async def reprocess(article_id: int, request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    article = await db.get(Article, article_id)
    if article is None:
        raise HTTPException(404, "Article not found")
    article.processing_status, article.processing_attempts = "pending", 0
    audit(db, request, admin, "article.reprocess", "article", article_id)
    await db.commit()
    if settings.serverless:
        from app.services.ai.pipeline import process_article

        return {"message": f"Re-processed: {await process_article(db, article_id)}"}
    from app.tasks.jobs import process_article_task

    try:
        process_article_task.delay(article_id)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(503, "Task queue unavailable") from exc
    return {"message": "Re-processing queued"}


@router.get("/duplicates")
async def duplicates(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(DuplicateRecord, Article.title, Article.original_url, Source.name)
        .join(Article, Article.id == DuplicateRecord.existing_article_id)
        .outerjoin(Source, Source.id == DuplicateRecord.source_id)
        .order_by(DuplicateRecord.created_at.desc()).limit(limit).offset(offset)
    )).all()
    return [
        {
            "id": d.id, "reason": d.reason, "created_at": d.created_at, "incoming_source": src,
            "incoming_title": d.incoming_title, "incoming_url": d.incoming_url,
            "existing_article_id": d.existing_article_id, "existing_title": title, "existing_url": url,
        }
        for d, title, url, src in rows
    ]


# ------------------------------------------------------------------ categories


@router.get("/categories", response_model=list[CategoryOut])
async def admin_categories(db: AsyncSession = Depends(get_db)):
    return list((await db.execute(select(Category).order_by(Category.name))).scalars())


@router.post("/categories", response_model=CategoryOut, status_code=201)
async def create_category(body: CategoryIn, request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    if (await db.execute(select(Category.id).where((Category.slug == body.slug) | (Category.name == body.name)))).first():
        raise HTTPException(409, "A category with that name or slug exists")
    cat = Category(**body.model_dump())
    db.add(cat)
    await db.flush()
    audit(db, request, admin, "category.create", "category", cat.id, slug=cat.slug)
    await db.commit()
    return cat


@router.patch("/categories/{category_id}", response_model=CategoryOut)
async def update_category(category_id: int, body: CategoryIn, request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    cat = await db.get(Category, category_id)
    if cat is None:
        raise HTTPException(404, "Category not found")
    for k, v in body.model_dump().items():
        setattr(cat, k, v)
    audit(db, request, admin, "category.update", "category", category_id, **body.model_dump())
    await db.commit()
    return cat


@router.delete("/categories/{category_id}", status_code=204)
async def delete_category(category_id: int, request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    cat = await db.get(Category, category_id)
    if cat is None:
        raise HTTPException(404, "Category not found")
    audit(db, request, admin, "category.delete", "category", category_id, slug=cat.slug)
    await db.delete(cat)
    await db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ users


@router.get("/users")
async def list_users(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(User).order_by(User.created_at.desc()).limit(limit).offset(offset))).scalars()
    return [{"id": u.id, "name": u.name, "email": u.email, "role": u.role, "is_active": u.is_active,
             "email_verified": u.email_verified_at is not None, "created_at": u.created_at} for u in rows]


class UserAdminUpdate(BaseModel):
    role: Literal["user", "admin"] | None = None
    is_active: bool | None = None


@router.patch("/users/{user_id}")
async def update_user(user_id: int, body: UserAdminUpdate, request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    if user.id == admin.id:
        raise HTTPException(422, "You cannot change your own role or status")
    changes = {}
    if body.role is not None:
        user.role = changes["role"] = body.role
    if body.is_active is not None:
        user.is_active = changes["is_active"] = body.is_active
    if changes:
        user.token_version += 1
    audit(db, request, admin, "user.update", "user", user_id, **changes)
    await db.commit()
    return {"id": user.id, "role": user.role, "is_active": user.is_active}


# ------------------------------------------------------------------ monitoring


@router.get("/ai-usage")
async def ai_usage(days: int = Query(7, ge=1, le=90), db: AsyncSession = Depends(get_db)):
    since = datetime.now(UTC) - timedelta(days=days)
    rows = (await db.execute(
        select(
            func.date_trunc("day", ProcessingLog.created_at).label("day"),
            ProcessingLog.task, ProcessingLog.ai_model, func.count().label("calls"),
            func.sum(ProcessingLog.input_tokens).label("input_tokens"),
            func.sum(ProcessingLog.output_tokens).label("output_tokens"),
            func.sum(ProcessingLog.cost_usd).label("cost_usd"),
            func.avg(ProcessingLog.processing_ms).label("avg_ms"),
            func.count().filter(ProcessingLog.status.in_(["failed", "dead_letter", "transient_error"])).label("errors"),
            func.count().filter(ProcessingLog.status == "fallback").label("fallbacks"),
        )
        .where(ProcessingLog.created_at >= since)
        .group_by("day", ProcessingLog.task, ProcessingLog.ai_model)
        .order_by(text("day DESC"))
    )).all()
    items = [
        {"day": r.day.date().isoformat(), "task": r.task, "ai_model": r.ai_model, "calls": r.calls,
         "input_tokens": int(r.input_tokens or 0), "output_tokens": int(r.output_tokens or 0),
         "cost_usd": round(float(r.cost_usd or 0), 4), "avg_ms": int(r.avg_ms or 0), "errors": r.errors, "fallbacks": r.fallbacks}
        for r in rows
    ]
    return {
        "days": days,
        "totals": {
            "calls": sum(i["calls"] for i in items),
            "input_tokens": sum(i["input_tokens"] for i in items),
            "output_tokens": sum(i["output_tokens"] for i in items),
            "cost_usd": round(sum(i["cost_usd"] for i in items), 4),
            "errors": sum(i["errors"] for i in items),
            "fallbacks": sum(i["fallbacks"] for i in items),
        },
        "rows": items,
    }


@router.get("/health")
async def system_health(db: AsyncSession = Depends(get_db)):
    db_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
    r = get_redis()
    queue_depth = None
    if r is not None:
        try:
            queue_depth = {q: r.llen(q) for q in ("ingestion", "ai", "celery")}
        except Exception:  # noqa: BLE001
            queue_depth = None
    status_counts = dict((await db.execute(select(Article.processing_status, func.count()).group_by(Article.processing_status))).all())
    failing = (await db.execute(select(func.count()).select_from(Source).where(Source.is_active.is_(True), Source.last_status == "failed"))).scalar_one()
    from app.core.config import settings

    return {
        "database": "ok" if db_ok else "error",
        "redis": "ok" if r is not None else "unavailable",
        "queue_depth": queue_depth,
        "articles_by_status": status_counts,
        "failing_sources": failing,
        "llm_provider": settings.LLM_PROVIDER,
        "llm_model": f"ollama:{settings.OLLAMA_MODEL}" if settings.LLM_PROVIDER == "ollama" else "heuristic-v1",
        "embedding_provider": settings.EMBEDDING_PROVIDER,
    }


@router.get("/analytics")
async def analytics(days: int = Query(14, ge=1, le=90), db: AsyncSession = Depends(get_db)):
    since = datetime.now(UTC) - timedelta(days=days)

    async def count(model, *where):
        return (await db.execute(select(func.count()).select_from(model).where(*where))).scalar_one()

    per_day = (await db.execute(
        select(func.date_trunc("day", Article.fetched_at).label("day"), func.count())
        .where(Article.fetched_at >= since).group_by("day").order_by("day")
    )).all()
    reads = (await db.execute(
        select(func.date_trunc("day", ReadingHistory.read_at).label("day"), func.count())
        .where(ReadingHistory.read_at >= since).group_by("day").order_by("day")
    )).all()
    top_sources = (await db.execute(
        select(Source.name, func.count(Article.id)).join(Article, Article.source_id == Source.id)
        .where(Article.fetched_at >= since).group_by(Source.name).order_by(func.count(Article.id).desc()).limit(10)
    )).all()
    return {
        "users": await count(User),
        "new_users": await count(User, User.created_at >= since),
        "articles": await count(Article),
        "processed_articles": await count(ArticleAIMetadata),
        "stories": await count(Story, Story.source_count >= 2),
        "bookmarks": await count(Bookmark),
        "reads": await count(ReadingHistory, ReadingHistory.read_at >= since),
        "articles_per_day": [{"day": d.date().isoformat(), "count": n} for d, n in per_day],
        "reads_per_day": [{"day": d.date().isoformat(), "count": n} for d, n in reads],
        "top_sources": [{"name": n, "count": c} for n, c in top_sources],
    }


# ------------------------------------------------------------------ AI Pulse operations


@router.get("/quotas")
async def quotas():
    """Today's usage of each external API's daily quota (all free tiers)."""
    from app.core.rate_limit import PROVIDER_DAILY_QUOTA

    r = get_redis()
    day = datetime.now(UTC).strftime("%Y%m%d")
    out = []
    for provider, limit in PROVIDER_DAILY_QUOTA.items():
        used = int(r.get(f"quota:{provider}:{day}") or 0) if r is not None else None
        out.append({"provider": provider, "used": used, "limit": limit})
    from app.core.config import settings

    return {"date": day, "providers": out, "llm": {"provider": settings.LLM_PROVIDER, "model": settings.OLLAMA_MODEL,
                                                    "max_calls_per_minute": settings.LLM_MAX_CALLS_PER_MINUTE, "cost_usd": 0}}


@router.get("/failed-tasks")
async def failed_tasks(limit: int = Query(50, ge=1, le=200), db: AsyncSession = Depends(get_db)):
    """Dead-lettered tasks plus articles whose processing failed, and sources whose last fetch failed."""
    dead = (await db.execute(
        select(ProcessingLog).where(ProcessingLog.status.in_(["dead_letter", "failed"])).order_by(ProcessingLog.created_at.desc()).limit(limit)
    )).scalars().all()
    failed_articles = (await db.execute(
        select(Article.id, Article.title, Article.processing_attempts).where(Article.processing_status == "failed")
        .order_by(Article.fetched_at.desc()).limit(limit)
    )).all()
    failed_sources = (await db.execute(
        select(Source.id, Source.name, Source.last_error, Source.last_fetched_at).where(Source.is_active.is_(True), Source.last_status == "failed")
    )).all()
    return {
        "tasks": [{"id": d.id, "task": d.task, "article_id": d.article_id, "error": (d.error or "")[:500], "created_at": d.created_at} for d in dead],
        "articles": [{"id": a.id, "title": a.title, "attempts": a.processing_attempts} for a in failed_articles],
        "sources": [{"id": s.id, "name": s.name, "error": (s.last_error or "")[:300], "last_fetched_at": s.last_fetched_at} for s in failed_sources],
    }


@router.post("/failed-tasks/retry", status_code=202)
async def retry_failed(request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    """Reset failed articles to pending and re-queue them; failed sources are re-fetched."""
    from sqlalchemy import update

    from app.tasks.jobs import enqueue_article, ingest_source_task

    ids = list((await db.execute(select(Article.id).where(Article.processing_status == "failed"))).scalars())
    await db.execute(update(Article).where(Article.id.in_(ids)).values(processing_status="pending", processing_attempts=0))
    src_ids = list((await db.execute(select(Source.id).where(Source.is_active.is_(True), Source.last_status == "failed"))).scalars())
    audit(db, request, admin, "tasks.retry", articles=len(ids), sources=len(src_ids))
    await db.commit()
    if settings.serverless:
        return {"articles": len(ids), "sources": len(src_ids), "message": "Reset; the next scheduled run will retry them"}
    try:
        for i in ids:
            enqueue_article(i)
        for sid in src_ids:
            ingest_source_task.delay(sid)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(503, "Task queue unavailable; items were reset and the sweeper will pick them up") from exc
    return {"articles": len(ids), "sources": len(src_ids)}


@router.get("/briefings")
async def briefings(limit: int = Query(14, ge=1, le=60), db: AsyncSession = Depends(get_db)):
    from app.models import DailyBriefing

    rows = (await db.execute(select(DailyBriefing).order_by(DailyBriefing.generated_at.desc()).limit(limit))).scalars().all()
    return [
        {"id": b.id, "date": b.briefing_date, "edition": b.edition, "status": b.status, "ai_model": b.ai_model, "error": b.error,
         "generated_at": b.generated_at, "items": sum(len(s["items"]) for s in (b.content or {}).get("sections", []))}
        for b in rows
    ]


@router.post("/briefings/generate", status_code=201)
async def generate_briefing_now(request: Request, edition: Literal["morning", "evening"] = "morning",
                                db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    from app.services.briefing.service import generate_briefing

    b = await generate_briefing(db, edition)
    audit(db, request, admin, "briefing.generate", "briefing", b.id, edition=edition)
    await db.commit()
    return {"id": b.id, "edition": b.edition, "status": b.status}
