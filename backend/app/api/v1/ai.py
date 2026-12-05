from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user, get_optional_user
from app.core.rate_limit import rate_limiter
from app.models import Article, Story, User
from app.repositories.articles import bookmarked_ids, to_card, to_detail
from app.schemas import ArticleDetail, AskIn, SummarizeIn
from app.services.ai.llm import LLMTransientError
from app.services.ai.news_assistant import ask
from app.services.ai.pipeline import process_article
from app.services.ai.publisher_comparator import get_comparison
from app.services.search.service import SearchFilters

router = APIRouter(prefix="/ai", tags=["ai"])
ai_limit = Depends(rate_limiter("ai", settings.RATE_LIMIT_AI_PER_MINUTE))


@router.post("/ask", dependencies=[ai_limit])
async def ask_newsmind(body: AskIn, db: AsyncSession = Depends(get_db), user: User | None = Depends(get_optional_user)):
    try:
        return await ask(db, body.question, SearchFilters(category=body.category, date_from=body.date_from), user.id if user else None)
    except LLMTransientError as exc:
        raise HTTPException(503, "The AI service is busy. Please try again in a minute.") from exc


@router.post("/summarize", response_model=ArticleDetail, dependencies=[ai_limit])
async def summarize(body: SummarizeIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Return an article's AI analysis, generating it now if it hasn't been processed yet."""
    article = (await db.execute(select(Article).where(Article.id == body.article_id))).scalar_one_or_none()
    if article is None:
        raise HTTPException(404, "Article not found")
    if body.force and user.role != "admin":
        raise HTTPException(403, "Only administrators can force re-processing")
    if article.processing_status != "processed" or body.force:
        if body.force:
            article.processing_status = "pending"
            await db.commit()
        try:
            await process_article(db, article.id)
        except LLMTransientError as exc:
            raise HTTPException(503, "The AI service is busy. Please try again shortly.") from exc
        db.expire_all()
        article = (await db.execute(select(Article).where(Article.id == body.article_id))).scalar_one()
    story = await db.get(Story, article.story_link.story_id) if article.story_link else None
    return to_detail(article, story, await bookmarked_ids(db, user.id, [article.id]))


@router.get("/daily-briefing")
async def briefing(edition: Literal["morning", "evening"] = "morning", db: AsyncSession = Depends(get_db)):
    """The stored briefing for this edition; generated on demand if none exists from the last 13 hours."""
    from datetime import UTC, datetime, timedelta

    from app.services.briefing.service import generate_briefing, latest_briefing

    b = await latest_briefing(db, edition)
    if b is None or b.generated_at < datetime.now(UTC) - timedelta(hours=13):
        b = await generate_briefing(db, edition)
    return {"id": b.id, "date": b.briefing_date, "generated_at": b.generated_at, "ai_model": b.ai_model, **b.content}


@router.get("/stories/{story_id}/comparison", dependencies=[ai_limit])
async def comparison(story_id: int, refresh: bool = Query(False), db: AsyncSession = Depends(get_db),
                     user: User | None = Depends(get_optional_user)):
    story = await db.get(Story, story_id)
    if story is None:
        raise HTTPException(404, "Story not found")
    if story.article_count < 2:
        raise HTTPException(422, "A comparison needs at least two articles in the story")
    try:
        return await get_comparison(db, story, force=refresh and user is not None and user.role == "admin")
    except LLMTransientError as exc:
        if story.comparison:
            return story.comparison
        raise HTTPException(503, "The AI service is busy. Please try again shortly.") from exc
