"""Hybrid search: Postgres full-text (keyword) + pgvector (semantic), merged with reciprocal-rank fusion."""

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import Select, and_, exists, func, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, ArticleAIMetadata, ArticleCategory, ArticleEmbedding, Category
from app.services.ai.embedding_service import get_embedding_provider


@dataclass
class SearchFilters:
    category: str | None = None
    source_ids: list[int] = field(default_factory=list)
    date_from: datetime | None = None
    date_to: datetime | None = None
    entity: str | None = None
    sentiment: str | None = None


def apply_filters(stmt: Select, f: SearchFilters) -> Select:
    if f.category:
        stmt = stmt.where(
            Article.id.in_(
                select(ArticleCategory.article_id).join(Category).where(Category.slug == f.category)
            )
        )
    if f.source_ids:
        stmt = stmt.where(Article.source_id.in_(f.source_ids))
    if f.date_from:
        stmt = stmt.where(Article.published_at >= f.date_from)
    if f.date_to:
        stmt = stmt.where(Article.published_at <= f.date_to)
    if f.entity or f.sentiment:
        sub = select(ArticleAIMetadata.article_id)
        if f.entity:
            elem = func.jsonb_array_elements(ArticleAIMetadata.entities).table_valued("value").alias("ent")
            sub = sub.where(
                exists(
                    select(literal_column("1"))
                    .select_from(elem)
                    .where(func.lower(elem.c.value.op("->>")("name")) == f.entity.strip().lower())
                )
            )
        if f.sentiment:
            sub = sub.where(ArticleAIMetadata.sentiment == f.sentiment)
        stmt = stmt.where(Article.id.in_(sub))
    return stmt


async def keyword_search(session: AsyncSession, q: str, f: SearchFilters, limit: int) -> list[tuple[int, float]]:
    tsq = func.websearch_to_tsquery("english", q)
    rank = func.ts_rank_cd(Article.search_vector, tsq)
    stmt = select(Article.id, rank.label("rank")).where(
        or_(Article.search_vector.op("@@")(tsq), Article.id.in_(_keyword_entity_match(q)))
    )
    stmt = apply_filters(stmt, f).order_by(rank.desc(), Article.published_at.desc()).limit(limit)
    return [(r.id, float(r.rank)) for r in (await session.execute(stmt)).all()]


def _keyword_entity_match(q: str):
    """Also match articles whose AI keywords contain the query term (covers summary-only vocabulary)."""
    return select(ArticleAIMetadata.article_id).where(ArticleAIMetadata.keywords.op("?")(q.lower().strip()))


async def semantic_search(session: AsyncSession, q: str, f: SearchFilters, limit: int, min_similarity: float = 0.05) -> list[tuple[int, float]]:
    [vec] = await get_embedding_provider().embed([q], query=True)
    distance = ArticleEmbedding.embedding.cosine_distance(vec)
    stmt = (
        select(Article.id, (1 - distance).label("sim"))
        .join(ArticleEmbedding, ArticleEmbedding.article_id == Article.id)
        .order_by(distance)
        .limit(limit)
    )
    stmt = apply_filters(stmt, f)
    return [(r.id, float(r.sim)) for r in (await session.execute(stmt)).all() if r.sim >= min_similarity]


def rrf(*ranked_lists: list[tuple[int, float]], k: int = 60) -> list[tuple[int, float]]:
    scores: dict[int, float] = {}
    for lst in ranked_lists:
        for rank, (aid, _) in enumerate(lst):
            scores[aid] = scores.get(aid, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.items(), key=lambda x: -x[1])


async def hybrid_search(
    session: AsyncSession, q: str, f: SearchFilters, *, mode: str = "hybrid", limit: int = 20, offset: int = 0
) -> tuple[list[int], dict[int, float]]:
    pool = max(50, offset + limit)
    kw = await keyword_search(session, q, f, pool) if mode in ("hybrid", "keyword") else []
    sem = await semantic_search(session, q, f, pool) if mode in ("hybrid", "semantic") else []
    merged = rrf(kw, sem) if mode == "hybrid" else (kw or sem)
    scores = dict(merged)
    ids = [aid for aid, _ in merged][offset : offset + limit]
    return ids, scores


async def load_articles(session: AsyncSession, ids: list[int]) -> list[Article]:
    if not ids:
        return []
    rows = (await session.execute(select(Article).where(Article.id.in_(ids)))).scalars().unique().all()
    by_id = {a.id: a for a in rows}
    return [by_id[i] for i in ids if i in by_id]


__all__ = ["SearchFilters", "apply_filters", "hybrid_search", "load_articles", "rrf", "and_"]
