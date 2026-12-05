"""Builds (and caches on the story row) the multi-publisher comparison for a story."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, ProcessingLog, Story, StoryArticle
from app.services.ai.llm import SourceDoc, get_provider, with_fallback
from app.services.ai.schemas import SingleSourceClaim, StoryComparison


async def story_articles(session: AsyncSession, story_id: int) -> list[Article]:
    return list(
        (
            await session.execute(
                select(Article)
                .join(StoryArticle, StoryArticle.article_id == Article.id)
                .where(StoryArticle.story_id == story_id)
                .order_by(Article.published_at)
            )
        )
        .scalars()
        .unique()
    )


def validate_comparison(c: StoryComparison, publisher_of: dict[int, str]) -> StoryComparison:
    """Drop references to unknown articles and refuse 'consensus' that only one publisher reports."""
    valid = set(publisher_of)
    shared, demoted = [], []
    for f in c.shared_facts:
        ids = sorted({i for i in f.article_ids if i in valid})
        if len({publisher_of[i] for i in ids}) >= 2:
            f.article_ids = ids
            shared.append(f)
        elif ids:
            demoted.append(SingleSourceClaim(statement=f.statement, article_id=ids[0], attribution=f"as reported by {publisher_of[ids[0]]}"))
    c.shared_facts = shared
    c.single_source_claims = [s for s in c.single_source_claims if s.article_id in valid] + demoted
    c.emphasis = [e for e in c.emphasis if e.article_id in valid]
    c.opinions = [o for o in c.opinions if o.article_id in valid]
    for conflict in c.conflicting_claims:
        conflict.positions = [p for p in conflict.positions if p.article_id in valid]
    c.conflicting_claims = [x for x in c.conflicting_claims if len(x.positions) >= 2]
    return c


async def get_comparison(session: AsyncSession, story: Story, *, force: bool = False) -> dict:
    articles = await story_articles(session, story.id)
    ids = [a.id for a in articles]
    if not force and story.comparison and story.comparison.get("article_ids") == ids:
        return story.comparison
    docs = [
        SourceDoc(
            article_id=a.id,
            publisher=a.source.name,
            published_at=a.published_at,
            title=a.title,
            text=(a.ai.medium_summary if a.ai else None) or a.description or a.title,
            url=a.original_url,
            entities=a.ai.entities if a.ai else None,
            keywords=a.ai.keywords if a.ai else None,
        )
        for a in articles
    ]
    result = await with_fallback("compare", get_provider(interactive=True), lambda p, d: p.compare_coverage(d), docs)
    comparison = validate_comparison(result.output, {a.id: a.source.name for a in articles})
    now = datetime.now(UTC)
    story.comparison = {
        **comparison.model_dump(),
        "article_ids": ids,
        "ai_model": result.model,
        "is_fallback": result.is_fallback,
        "generated_at": now.isoformat(),
    }
    story.comparison_model = result.model
    story.comparison_updated_at = now
    story.summary = comparison.event_summary
    if comparison.story_title:
        story.title = comparison.story_title
    session.add(
        ProcessingLog(
            story_id=story.id,
            task="compare",
            status="fallback" if result.is_fallback else "success",
            ai_model=result.model,
            prompt_version=result.prompt_version,
            processing_ms=result.processing_ms,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=result.cost_usd,
        )
    )
    await session.commit()
    return story.comparison
