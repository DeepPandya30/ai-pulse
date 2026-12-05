"""AI Pulse endpoints: papers, models, open-source, trends, briefings, notifications."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models import AIModel, ModelRelease, Notification, Repository, ResearchPaper, User
from app.services.briefing.service import latest_briefing
from app.services.trends.service import WINDOWS, compute_trends

router = APIRouter(tags=["ai-pulse"])


def _paper(p: ResearchPaper) -> dict:
    return {"id": p.id, "article_id": p.article_id, "arxiv_id": p.arxiv_id, "title": p.title, "authors": p.authors,
            "abstract": p.abstract, "paper_url": p.paper_url, "pdf_url": p.pdf_url, "code_url": p.code_url,
            "published_at": p.published_at, "upvotes": p.upvotes, "analysis": p.analysis,
            "analysis_model": p.analysis_model, "ai_generated": p.analysis is not None}


@router.get("/papers")
async def papers(limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ResearchPaper).order_by(ResearchPaper.published_at.desc(), ResearchPaper.upvotes.desc())
                             .limit(limit + 1).offset(offset))).scalars().all()
    return {"items": [_paper(p) for p in rows[:limit]], "has_more": len(rows) > limit}


@router.get("/papers/{paper_id}")
async def paper(paper_id: int, db: AsyncSession = Depends(get_db)):
    p = await db.get(ResearchPaper, paper_id)
    if not p:
        raise HTTPException(404, "Paper not found")
    return _paper(p)


def _model(m: AIModel) -> dict:
    return {k: getattr(m, k) for k in ("id", "slug", "name", "developer", "family", "model_type", "open_weight", "license",
                                       "parameter_count", "context_window", "input_modalities", "output_modalities",
                                       "api_available", "pricing", "docs_url", "hf_id", "openrouter_id", "downloads",
                                       "likes", "released_at")}


@router.get("/models")
async def models(developer: str | None = None, open_weight: bool | None = None, limit: int = Query(30, ge=1, le=100),
                 offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    stmt = select(AIModel).order_by(AIModel.released_at.desc())
    if developer:
        stmt = stmt.where(func.lower(AIModel.developer) == developer.lower())
    if open_weight is not None:
        stmt = stmt.where(AIModel.open_weight.is_(open_weight))
    rows = (await db.execute(stmt.limit(limit + 1).offset(offset))).scalars().all()
    return {"items": [_model(m) for m in rows[:limit]], "has_more": len(rows) > limit}


@router.get("/models/{slug}")
async def model(slug: str, db: AsyncSession = Depends(get_db)):
    m = (await db.execute(select(AIModel).where(AIModel.slug == slug))).scalar_one_or_none()
    if not m:
        raise HTTPException(404, "Model not found")
    rel = (await db.execute(select(ModelRelease).where(ModelRelease.model_id == m.id).order_by(ModelRelease.released_at))).scalars()
    return {**_model(m), "releases": [{"released_at": r.released_at, "spec_source": r.spec_source, "source_name": r.source_name,
                                       "source_url": r.source_url, "benchmarks": r.benchmarks} for r in rel]}


@router.get("/repositories")
async def repositories(platform: str | None = None, sort: Literal["stars", "recent"] = "stars",
                       limit: int = Query(30, ge=1, le=100), db: AsyncSession = Depends(get_db)):
    stmt = select(Repository).order_by(Repository.stars.desc() if sort == "stars" else Repository.first_seen_at.desc()).limit(limit)
    if platform:
        stmt = stmt.where(Repository.platform == platform)
    rows = (await db.execute(stmt)).scalars().all()
    return {"items": [{k: getattr(r, k) for k in ("id", "platform", "kind", "full_name", "description", "url", "language",
                                                    "license", "topics", "stars", "forks", "downloads", "repo_created_at")} for r in rows],
            "note": "Popularity (stars, downloads) is not a measure of quality."}


@router.get("/trends")
async def trends(window: Literal["day", "week", "month"] = "week", db: AsyncSession = Depends(get_db)):
    assert window in WINDOWS
    return await compute_trends(db, window)


@router.get("/briefings/latest")
async def briefing(edition: Literal["morning", "evening"] | None = None, db: AsyncSession = Depends(get_db)):
    b = await latest_briefing(db, edition)
    if not b:
        raise HTTPException(404, "No briefing generated yet")
    return {"id": b.id, "date": b.briefing_date, "edition": b.edition, "generated_at": b.generated_at, "ai_model": b.ai_model, **b.content}


@router.get("/notifications")
async def notifications(unread: bool = False, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(50)
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows = (await db.execute(stmt)).scalars().all()
    return {"items": [{k: getattr(n, k) for k in ("id", "kind", "title", "body", "article_id", "story_id", "importance",
                                                    "read_at", "created_at")} for n in rows]}


@router.get("/notifications/unread-count")
async def unread_count(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    n = (await db.execute(select(func.count()).where(Notification.user_id == user.id, Notification.read_at.is_(None)))).scalar_one()
    return {"count": n}


@router.post("/notifications/{notification_id}/read")
async def read_one(notification_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await db.execute(update(Notification).where(Notification.id == notification_id, Notification.user_id == user.id)
                     .values(read_at=datetime.now(UTC)))
    await db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
async def read_all(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await db.execute(update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
                     .values(read_at=datetime.now(UTC)))
    await db.commit()
    return {"ok": True}
