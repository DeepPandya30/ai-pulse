"""Article queries and serialization shared by the API routes."""

import math
from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, ArticleAIMetadata, Bookmark, Story, StoryArticle
from app.schemas import ArticleCard, ArticleDetail, CategoryBrief, EntityOut, SourceBrief, StoryBrief


def reading_minutes(a: Article) -> int:
    words = len(f"{a.description or ''} {a.extracted_content or ''}".split())
    # Feeds carry only a teaser; assume the full piece is longer than what we hold.
    return max(1, math.ceil(max(words, 400) / 220))


_MEDIA_KEYS = {"video_id", "audio_url", "discussion_url", "hf_url", "pdf_url", "code_url", "authors", "model_slug",
               "repository_id", "language", "arxiv_id", "platform", "handle"}


def to_card(a: Article, bookmarked: set[int] | None = None, reasons: list[str] | None = None) -> ArticleCard:
    ai = a.ai
    return ArticleCard(
        id=a.id,
        title=a.title,
        source=SourceBrief(
            id=a.source.id, name=a.source.name, website_url=a.source.website_url, country=a.source.country,
            kind=a.source.kind, organization=a.source.organization, person=a.source.person,
        ),
        original_url=a.original_url,
        image_url=a.image_url,
        author=a.author,
        published_at=a.published_at,
        published_at_estimated=a.published_at_estimated,
        description=a.description,
        short_summary=ai.short_summary if ai else None,
        ai_generated_summary=ai is not None,
        categories=[
            CategoryBrief(slug=c.category.slug, name=c.category.name, confidence=c.confidence_score)
            for c in sorted(a.categories, key=lambda c: -c.confidence_score)
        ],
        importance_score=ai.importance_score if ai else None,
        sentiment=ai.sentiment if ai else None,
        reading_time_minutes=reading_minutes(a),
        story_id=a.story_link.story_id if a.story_link else None,
        is_bookmarked=bool(bookmarked and a.id in bookmarked),
        reasons=reasons,
        content_type=a.content_type,
        claim_type=ai.claim_type if ai else None,
        is_primary_source=a.is_primary_source,
        engagement=a.engagement,
        media={k: v for k, v in (a.extra or {}).items() if k in _MEDIA_KEYS and v},
    )


def to_detail(a: Article, story: Story | None, bookmarked: set[int] | None = None) -> ArticleDetail:
    card = to_card(a, bookmarked)
    ai = a.ai
    return ArticleDetail(
        **card.model_dump(),
        medium_summary=ai.medium_summary if ai else None,
        detailed_summary=ai.detailed_summary if ai else None,
        key_takeaways=ai.key_takeaways if ai else [],
        entities=[EntityOut(**e) for e in (ai.entities if ai else [])],
        keywords=ai.keywords if ai else [],
        importance_reason=ai.importance_reason if ai else None,
        ai_model=ai.ai_model if ai else None,
        ai_is_fallback=ai.is_fallback if ai else False,
        processed_at=ai.processed_at if ai else None,
        processing_status=a.processing_status,
        story=StoryBrief(id=story.id, title=story.title, article_count=story.article_count, source_count=story.source_count)
        if story
        else None,
    )


async def bookmarked_ids(db: AsyncSession, user_id: int | None, article_ids: list[int]) -> set[int]:
    if not user_id or not article_ids:
        return set()
    rows = await db.execute(select(Bookmark.article_id).where(Bookmark.user_id == user_id, Bookmark.article_id.in_(article_ids)))
    return set(rows.scalars())


async def paginate(db: AsyncSession, stmt: Select, limit: int, offset: int) -> tuple[list[Article], bool]:
    rows = list((await db.execute(stmt.limit(limit + 1).offset(offset))).scalars().unique())
    return rows[:limit], len(rows) > limit


def latest_stmt() -> Select:
    return select(Article).order_by(Article.published_at.desc(), Article.id.desc())


def important_stmt(hours: int = 48) -> Select:
    since = datetime.now(UTC) - timedelta(hours=hours)
    return (
        select(Article)
        .join(ArticleAIMetadata, ArticleAIMetadata.article_id == Article.id)
        .where(Article.published_at >= since)
        .order_by(ArticleAIMetadata.importance_score.desc(), Article.published_at.desc())
    )


def trending_stmt(hours: int = 48) -> Select:
    """Articles whose story has the most coverage recently, then by recency and importance."""
    since = datetime.now(UTC) - timedelta(hours=hours)
    coverage = (
        select(StoryArticle.story_id, func.count().label("n"))
        .join(Article, Article.id == StoryArticle.article_id)
        .where(Article.published_at >= since)
        .group_by(StoryArticle.story_id)
        .subquery()
    )
    return (
        select(Article)
        .outerjoin(StoryArticle, StoryArticle.article_id == Article.id)
        .outerjoin(coverage, coverage.c.story_id == StoryArticle.story_id)
        .outerjoin(ArticleAIMetadata, ArticleAIMetadata.article_id == Article.id)
        .where(Article.published_at >= since)
        .order_by(
            func.coalesce(coverage.c.n, 1).desc(),
            func.coalesce(ArticleAIMetadata.importance_score, 0).desc(),
            Article.published_at.desc(),
        )
    )
