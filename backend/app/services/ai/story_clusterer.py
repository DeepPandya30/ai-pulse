"""Groups articles that cover the same underlying event into stories.

An article joins a story only when:
  1. its embedding is close to an existing article's (cosine similarity >= threshold),
  2. the two were published within STORY_TIME_WINDOW_HOURS of each other, and
  3. there is corroborating lexical evidence: a shared named entity or overlapping headline terms
     (or very high similarity). This stops unrelated articles that merely share a topic from merging.
"""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Article, ArticleAIMetadata, ArticleEmbedding, Story, StoryArticle
from app.services.ingestion.normalize import jaccard, title_tokens


def _entity_names(entities: list[dict] | None) -> set[str]:
    return {e["name"].lower() for e in entities or [] if e.get("type") not in ("other",) and len(e.get("name", "")) > 2}


def corroborated(a_title: str, a_ents: list[dict] | None, b_title: str, b_ents: list[dict] | None, sim: float, threshold: float) -> bool:
    if sim >= min(0.95, threshold + 0.25):
        return True
    shared_entities = _entity_names(a_ents) & _entity_names(b_ents)
    title_overlap = jaccard(title_tokens(a_title), title_tokens(b_title))
    return title_overlap >= 0.25 or (bool(shared_entities) and title_overlap >= 0.1) or len(shared_entities) >= 2


async def refresh_story_stats(session: AsyncSession, story: Story) -> None:
    rows = (
        await session.execute(
            select(Article.published_at, Article.source_id, Article.title, ArticleAIMetadata.importance_score)
            .join(StoryArticle, StoryArticle.article_id == Article.id)
            .outerjoin(ArticleAIMetadata, ArticleAIMetadata.article_id == Article.id)
            .where(StoryArticle.story_id == story.id)
        )
    ).all()
    if not rows:
        story.status = "archived"
        story.article_count = story.source_count = 0
        return
    story.article_count = len(rows)
    story.source_count = len({r.source_id for r in rows})
    story.first_published_at = min(r.published_at for r in rows)
    story.last_updated_at = max(r.published_at for r in rows)
    top = max(rows, key=lambda r: r.importance_score or 0)
    story.importance_score = min(100, (top.importance_score or 0) + min(15, 3 * (story.source_count - 1)))
    if not story.comparison:
        story.title = top.title


async def assign_story(session: AsyncSession, article: Article, embedding: list[float], threshold: float) -> Story | None:
    """Attach `article` to the best-matching story (creating one if needed). Returns the story or None."""
    existing = (await session.execute(select(StoryArticle).where(StoryArticle.article_id == article.id))).scalar_one_or_none()
    if existing:
        return await session.get(Story, existing.story_id)

    window = timedelta(hours=settings.STORY_TIME_WINDOW_HOURS)
    distance = ArticleEmbedding.embedding.cosine_distance(embedding)
    candidates = (
        await session.execute(
            select(Article.id, Article.title, ArticleAIMetadata.entities, StoryArticle.story_id, (1 - distance).label("sim"))
            .join(ArticleEmbedding, ArticleEmbedding.article_id == Article.id)
            .outerjoin(ArticleAIMetadata, ArticleAIMetadata.article_id == Article.id)
            .outerjoin(StoryArticle, StoryArticle.article_id == Article.id)
            .where(
                Article.id != article.id,
                Article.published_at.between(article.published_at - window, article.published_at + window),
            )
            .order_by(distance)
            .limit(10)
        )
    ).all()

    my_entities = article.ai.entities if article.ai else []
    best = None
    for c in candidates:
        if c.sim < threshold:
            break
        if corroborated(article.title, my_entities, c.title, c.entities, c.sim, threshold):
            best = c
            break
    if best is None:
        return None

    if best.story_id:
        story = await session.get(Story, best.story_id)
    else:
        story = Story(title=best.title, first_published_at=article.published_at, last_updated_at=article.published_at)
        session.add(story)
        await session.flush()
        session.add(StoryArticle(story_id=story.id, article_id=best.id, relationship_confidence=round(float(best.sim), 4)))
    session.add(StoryArticle(story_id=story.id, article_id=article.id, relationship_confidence=round(float(best.sim), 4)))
    await session.flush()
    await refresh_story_stats(session, story)
    return story


async def story_size(session: AsyncSession, story_id: int) -> int:
    return (await session.execute(select(func.count()).where(StoryArticle.story_id == story_id))).scalar_one()
