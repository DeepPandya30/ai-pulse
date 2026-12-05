"""Per-item AI pipeline with resumable stages.

    fetched -> analyzed (topics, entities, summaries, claim type, significance)
            -> embedded -> clustered + ranked -> done (alerts, paper analysis queued)

`articles.processing_stage` records the last completed stage, so a retry resumes where the failure happened
(e.g. an embedding failure never re-runs the language model). Every stage writes a processing log.
"""

import logging
import time

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import log
from app.models import Article, ArticleAIMetadata, ArticleEmbedding, ProcessingLog, Story, StoryArticle
from app.services.ai.article_analyzer import analyze_and_store
from app.services.ai.embedding_service import article_embedding_text, get_embedding_provider, story_threshold
from app.services.ai.llm import LLMTransientError
from app.services.ai.ranking import RankInput, rank
from app.services.ai.story_clusterer import assign_story, refresh_story_stats

logger = logging.getLogger(__name__)


async def embed_article(session: AsyncSession, article: Article) -> list[float]:
    provider = get_embedding_provider()
    start = time.perf_counter()
    text = article_embedding_text(
        article.title, article.description, article.ai.keywords if article.ai else None, article.ai.entities if article.ai else None
    )
    [vector] = await provider.embed([text])
    await session.execute(delete(ArticleEmbedding).where(ArticleEmbedding.article_id == article.id))
    session.add(ArticleEmbedding(article_id=article.id, embedding=vector, model_name=provider.model_name))
    session.add(
        ProcessingLog(
            article_id=article.id,
            task="embed",
            status="success",
            ai_model=provider.model_name,
            processing_ms=int((time.perf_counter() - start) * 1000),
        )
    )
    return vector


async def rank_article(session: AsyncSession, article: Article, story: Story | None) -> None:
    meta = article.ai
    if meta is None:
        return
    significance = int((meta.importance_components or {}).get("significance", meta.importance_score))
    score, comps, reason = rank(
        RankInput(
            significance=significance,
            authority=article.source.authority if article.source else 50,
            is_primary_source=article.is_primary_source,
            is_first_in_story=story is None or article.published_at <= story.first_published_at,
            engagement=article.engagement,
            content_type=article.content_type,
            source_count=story.source_count if story else 1,
        )
    )
    sig_reason = (meta.importance_components or {}).get("significance_reason", "")
    meta.importance_score = score
    meta.importance_components = {**comps, "significance_reason": sig_reason}
    meta.importance_reason = f"{reason} {sig_reason}".strip()


async def rerank_story(session: AsyncSession, story: Story) -> None:
    """Corroboration changed: refresh every member's score, then the story's."""
    members = (
        await session.execute(
            select(Article).join(StoryArticle, StoryArticle.article_id == Article.id).where(StoryArticle.story_id == story.id)
        )
    ).scalars().all()
    for m in members:
        await rank_article(session, m, story)
    await session.flush()
    await refresh_story_stats(session, story)


async def process_article(session: AsyncSession, article_id: int) -> str:
    """Returns the final processing status. Raises LLMTransientError so the caller can retry later."""
    article = (await session.execute(select(Article).where(Article.id == article_id))).scalar_one_or_none()
    if article is None:
        return "missing"
    if article.processing_status == "processed":
        return "processed"
    article.processing_status = "processing"
    article.processing_attempts += 1
    await session.commit()
    try:
        if article.processing_stage == "fetched":
            await analyze_and_store(session, article)
            article.processing_stage = "analyzed"
            await session.commit()
        await session.refresh(article, ["ai"])
        if article.processing_stage == "analyzed":
            await embed_article(session, article)
            article.processing_stage = "embedded"
            await session.commit()
        if article.processing_stage == "embedded":
            vector = (
                await session.execute(select(ArticleEmbedding.embedding).where(ArticleEmbedding.article_id == article.id))
            ).scalar_one()
            story = await assign_story(session, article, list(vector), story_threshold())
            if story:
                await rerank_story(session, story)
            else:
                await rank_article(session, article, None)
            article.processing_stage = "done"
            article.processing_status = "processed"
            article.processing_error = None
            await session.commit()
            log(logger, logging.INFO, "article processed", article_id=article_id, story_id=story.id if story else None)
            await _after_processed(session, article)
        return "processed"
    except LLMTransientError as exc:
        await session.rollback()
        await _mark(session, article_id, "pending", str(exc), "transient_error")
        raise
    except Exception as exc:  # noqa: BLE001
        await session.rollback()
        logger.exception("article processing failed: %s", article_id)
        await _mark(session, article_id, "failed", f"{type(exc).__name__}: {exc}", "failed")
        return "failed"


async def _after_processed(session: AsyncSession, article: Article) -> None:
    """Side effects that must never fail the article: breaking alerts."""
    from app.services.notifications.service import maybe_alert

    try:
        await maybe_alert(session, article.id)
        await session.commit()
    except Exception:  # noqa: BLE001
        await session.rollback()
        logger.exception("alerting failed for article %s", article.id)


async def _mark(session: AsyncSession, article_id: int, status: str, error: str, log_status: str) -> None:
    article = await session.get(Article, article_id)
    if article:
        article.processing_status = status
        article.processing_error = error[:2000]
    session.add(ProcessingLog(article_id=article_id, task="pipeline", status=log_status, error=error[:2000]))
    await session.commit()


__all__ = ["ArticleAIMetadata", "embed_article", "process_article", "rank_article", "rerank_story"]
