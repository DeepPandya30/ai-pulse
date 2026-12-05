"""Public content endpoints: articles, categories, stories, search."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_optional_user
from app.models import Article, ArticleCategory, Category, Source, Story, StoryArticle, User
from app.repositories.articles import (
    bookmarked_ids,
    important_stmt,
    latest_stmt,
    paginate,
    to_card,
    to_detail,
    trending_stmt,
)
from app.schemas import ArticleCard, ArticleDetail, CategoryOut, Page, SemanticSearchIn, SourceBrief, StoryDetail, StoryOut, TimelineEntry
from app.services.ai.publisher_comparator import story_articles
from app.services.search.service import SearchFilters, apply_filters, hybrid_search, load_articles

router = APIRouter(tags=["articles"])
Limit = Query(20, ge=1, le=50)
Offset = Query(0, ge=0, le=5000)


async def _page(db: AsyncSession, user: User | None, articles: list[Article], limit: int, offset: int, has_more: bool) -> Page[ArticleCard]:
    marks = await bookmarked_ids(db, user.id if user else None, [a.id for a in articles])
    return Page(items=[to_card(a, marks) for a in articles], limit=limit, offset=offset, has_more=has_more)


def _filters(category: str | None, source_id: list[int] | None, date_from: datetime | None, date_to: datetime | None,
             entity: str | None = None, sentiment: str | None = None) -> SearchFilters:
    return SearchFilters(category=category, source_ids=source_id or [], date_from=date_from, date_to=date_to,
                         entity=entity, sentiment=sentiment)


@router.get("/articles", response_model=Page[ArticleCard])
async def list_articles(
    sort: Literal["latest", "trending", "important", "discussed"] = "latest",
    category: str | None = None,
    source_id: list[int] | None = Query(None),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    entity: str | None = Query(None, max_length=200),
    content_type: list[str] | None = Query(None, description="announcement, news, paper, model_release, tool_update, video, ..."),
    exclude_type: list[str] | None = Query(None),
    primary_only: bool = False,
    limit: int = Limit,
    offset: int = Offset,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    if sort == "trending" or sort == "discussed":
        stmt = trending_stmt(hours=72 if sort == "discussed" else 48)
    elif sort == "important":
        stmt = important_stmt(hours=72)
    else:
        stmt = latest_stmt()
    stmt = apply_filters(stmt, _filters(category, source_id, date_from, date_to, entity))
    if content_type:
        stmt = stmt.where(Article.content_type.in_(content_type))
    if exclude_type:
        stmt = stmt.where(Article.content_type.not_in(exclude_type))
    if primary_only:
        stmt = stmt.where(Article.is_primary_source.is_(True))
    articles, more = await paginate(db, stmt, limit, offset)
    return await _page(db, user, articles, limit, offset, more)


@router.get("/articles/latest", response_model=Page[ArticleCard])
async def latest(limit: int = Limit, offset: int = Offset, db: AsyncSession = Depends(get_db), user: User | None = Depends(get_optional_user)):
    articles, more = await paginate(db, latest_stmt(), limit, offset)
    return await _page(db, user, articles, limit, offset, more)


@router.get("/articles/trending", response_model=Page[ArticleCard])
async def trending(limit: int = Limit, offset: int = Offset, db: AsyncSession = Depends(get_db), user: User | None = Depends(get_optional_user)):
    articles, more = await paginate(db, trending_stmt(), limit, offset)
    return await _page(db, user, articles, limit, offset, more)


@router.get("/articles/important", response_model=Page[ArticleCard])
async def important(limit: int = Limit, offset: int = Offset, db: AsyncSession = Depends(get_db), user: User | None = Depends(get_optional_user)):
    articles, more = await paginate(db, important_stmt(), limit, offset)
    return await _page(db, user, articles, limit, offset, more)


async def _get_article(db: AsyncSession, article_id: int) -> Article:
    article = (await db.execute(select(Article).where(Article.id == article_id))).scalar_one_or_none()
    if article is None:
        raise HTTPException(404, "Article not found")
    return article


@router.get("/articles/{article_id}", response_model=ArticleDetail)
async def get_article(article_id: int, db: AsyncSession = Depends(get_db), user: User | None = Depends(get_optional_user)):
    article = await _get_article(db, article_id)
    story = await db.get(Story, article.story_link.story_id) if article.story_link else None
    marks = await bookmarked_ids(db, user.id if user else None, [article.id])
    return to_detail(article, story, marks)


@router.get("/articles/{article_id}/related", response_model=list[ArticleCard])
async def related(article_id: int, limit: int = Query(8, ge=1, le=20), db: AsyncSession = Depends(get_db),
                  user: User | None = Depends(get_optional_user)):
    """Semantically similar articles that are NOT part of the same story (related topic, different event)."""
    from app.models import ArticleEmbedding

    article = await _get_article(db, article_id)
    emb = (await db.execute(select(ArticleEmbedding.embedding).where(ArticleEmbedding.article_id == article_id))).scalar_one_or_none()
    if emb is None:
        return []
    exclude = {article_id}
    if article.story_link:
        exclude |= set((await db.execute(select(StoryArticle.article_id).where(StoryArticle.story_id == article.story_link.story_id))).scalars())
    distance = ArticleEmbedding.embedding.cosine_distance(emb)
    ids = list(
        (
            await db.execute(
                select(ArticleEmbedding.article_id).where(ArticleEmbedding.article_id.notin_(exclude)).order_by(distance).limit(limit)
            )
        ).scalars()
    )
    articles = await load_articles(db, ids)
    marks = await bookmarked_ids(db, user.id if user else None, ids)
    return [to_card(a, marks) for a in articles]


@router.get("/articles/{article_id}/coverage", response_model=list[ArticleCard])
async def coverage(article_id: int, db: AsyncSession = Depends(get_db), user: User | None = Depends(get_optional_user)):
    """Other publishers' articles about the same event (same story)."""
    article = await _get_article(db, article_id)
    if not article.story_link:
        return []
    others = [a for a in await story_articles(db, article.story_link.story_id) if a.id != article_id]
    marks = await bookmarked_ids(db, user.id if user else None, [a.id for a in others])
    return [to_card(a, marks) for a in others]


# ------------------------------------------------------------------ categories & sources


@router.get("/categories", response_model=list[CategoryOut], tags=["categories"])
async def categories(db: AsyncSession = Depends(get_db)):
    return list((await db.execute(select(Category).order_by(Category.name))).scalars())


@router.get("/categories/{slug}/articles", response_model=Page[ArticleCard], tags=["categories"])
async def category_articles(
    slug: str,
    sort: Literal["latest", "trending", "important", "discussed"] = "latest",
    source_id: list[int] | None = Query(None),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Limit,
    offset: int = Offset,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    if not (await db.execute(select(Category.id).where(Category.slug == slug))).first():
        raise HTTPException(404, "Category not found")
    return await list_articles(sort=sort, category=slug, source_id=source_id, date_from=date_from, date_to=date_to, entity=None,
                               content_type=None, exclude_type=None, primary_only=False, limit=limit, offset=offset, db=db, user=user)


@router.get("/sources", response_model=list[SourceBrief], tags=["categories"])
async def public_sources(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Source).where(Source.is_active.is_(True)).order_by(Source.name))).scalars()
    return [SourceBrief(id=s.id, name=s.name, website_url=s.website_url, country=s.country) for s in rows]


# ------------------------------------------------------------------ stories


def _story_out(s: Story) -> StoryOut:
    return StoryOut(
        id=s.id, title=s.title, summary=s.summary, importance_score=s.importance_score,
        first_published_at=s.first_published_at, last_updated_at=s.last_updated_at,
        article_count=s.article_count, source_count=s.source_count,
    )


@router.get("/stories", response_model=Page[StoryOut], tags=["stories"])
async def list_stories(
    sort: Literal["trending", "latest", "important"] = "trending",
    min_sources: int = Query(2, ge=1, le=10),
    limit: int = Limit,
    offset: int = Offset,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    order = {
        "trending": (Story.source_count.desc(), Story.last_updated_at.desc()),
        "latest": (Story.last_updated_at.desc(),),
        "important": (Story.importance_score.desc(), Story.last_updated_at.desc()),
    }[sort]
    stmt = select(Story).where(Story.status == "active", Story.source_count >= min_sources).order_by(*order)
    rows = list((await db.execute(stmt.limit(limit + 1).offset(offset))).scalars())
    items = []
    for s in rows[:limit]:
        out = _story_out(s)
        arts = (await story_articles(db, s.id))[-4:][::-1]
        out.articles = [to_card(a) for a in arts]
        items.append(out)
    return Page(items=items, limit=limit, offset=offset, has_more=len(rows) > limit)


@router.get("/stories/{story_id}", response_model=StoryDetail, tags=["stories"])
async def get_story(story_id: int, db: AsyncSession = Depends(get_db), user: User | None = Depends(get_optional_user)):
    story = await db.get(Story, story_id)
    if story is None:
        raise HTTPException(404, "Story not found")
    arts = await story_articles(db, story_id)
    marks = await bookmarked_ids(db, user.id if user else None, [a.id for a in arts])
    base = _story_out(story)
    base.articles = [to_card(a, marks) for a in arts]
    timeline = [
        TimelineEntry(
            published_at=a.published_at, article_id=a.id, title=a.title, publisher=a.source.name,
            summary=a.ai.short_summary if a.ai else a.description, url=a.original_url,
        )
        for a in arts
    ]
    return StoryDetail(**base.model_dump(), timeline=timeline, comparison=story.comparison)


# ------------------------------------------------------------------ search


@router.get("/search", response_model=Page[ArticleCard], tags=["search"])
async def search(
    q: str = Query(..., min_length=2, max_length=500),
    mode: Literal["hybrid", "keyword", "semantic"] = "hybrid",
    category: str | None = None,
    source_id: list[int] | None = Query(None),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    entity: str | None = Query(None, max_length=200),
    sentiment: Literal["positive", "negative", "neutral", "mixed"] | None = None,
    limit: int = Limit,
    offset: int = Offset,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    f = _filters(category, source_id, date_from, date_to, entity, sentiment)
    ids, _ = await hybrid_search(db, q, f, mode=mode, limit=limit + 1, offset=offset)
    articles = await load_articles(db, ids[:limit])
    return await _page(db, user, articles, limit, offset, len(ids) > limit)


@router.post("/search/semantic", response_model=Page[ArticleCard], tags=["search"])
async def semantic(body: SemanticSearchIn, db: AsyncSession = Depends(get_db), user: User | None = Depends(get_optional_user)):
    f = SearchFilters(category=body.category, source_ids=body.source_ids, date_from=body.date_from, date_to=body.date_to, entity=body.entity)
    ids, _ = await hybrid_search(db, body.query, f, mode="semantic", limit=body.limit + 1, offset=body.offset)
    articles = await load_articles(db, ids[: body.limit])
    return await _page(db, user, articles, body.limit, body.offset, len(ids) > body.limit)


@router.get("/entities/popular", tags=["entities"])
async def popular_entities(limit: int = Query(20, ge=1, le=100), db: AsyncSession = Depends(get_db)):
    """Most-mentioned entities in the last 7 days (for discovery and following)."""
    from sqlalchemy import text

    rows = await db.execute(
        text(
            """
            SELECT e->>'name' AS name, e->>'type' AS type, count(*) AS mentions
            FROM article_ai_metadata m
            JOIN articles a ON a.id = m.article_id
            CROSS JOIN LATERAL jsonb_array_elements(m.entities) e
            WHERE a.published_at >= now() - interval '7 days' AND e->>'type' <> 'other'
            GROUP BY 1, 2 ORDER BY mentions DESC LIMIT :limit
            """
        ),
        {"limit": limit},
    )
    return [{"name": r.name, "type": r.type, "mentions": r.mentions} for r in rows]


@router.get("/stats", tags=["articles"])
async def public_stats(db: AsyncSession = Depends(get_db)):
    articles = (await db.execute(select(func.count()).select_from(Article))).scalar_one()
    sources = (await db.execute(select(func.count()).select_from(Source).where(Source.is_active.is_(True)))).scalar_one()
    stories = (await db.execute(select(func.count()).select_from(Story).where(Story.source_count >= 2))).scalar_one()
    return {"articles": articles, "sources": sources, "multi_source_stories": stories}


__all__ = ["router", "ArticleCategory"]
