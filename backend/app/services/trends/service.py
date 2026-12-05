"""AI trend analysis from coverage signals.

For a window (day/week/month) each entity and topic gets: mentions, distinct sources, papers, official posts,
and growth against the previous window of equal length. Growth measures attention, not technical progress;
the API and UI say so.
"""

import math
from datetime import UTC, datetime, timedelta

from sqlalchemy import Integer, case, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, ArticleCategory, ArticleEntity, Category, EntityRecord, TrendSnapshot

WINDOWS = {"day": 1, "week": 7, "month": 30}
TRENDABLE = ("organization", "model", "tool", "product", "chip", "benchmark", "dataset", "policy", "person")


def _score(cur: int, prev: int, sources: int) -> float:
    # Rewards volume, breadth of sources and growth; dampened so one noisy day can't dominate.
    growth = (cur + 1) / (prev + 1)
    return round(math.log1p(cur) * math.log1p(sources) * min(growth, 5.0), 3)


async def compute_trends(session: AsyncSession, window: str = "week", limit: int = 20, now: datetime | None = None) -> dict:
    days = WINDOWS[window]
    now = now or datetime.now(UTC)
    start, prev_start = now - timedelta(days=days), now - timedelta(days=2 * days)

    def entity_counts(lo, hi):
        return (
            select(
                ArticleEntity.entity_id,
                func.count(Article.id).label("mentions"),
                func.count(func.distinct(Article.source_id)).label("sources"),
                func.sum(cast(Article.content_type == "paper", Integer)).label("papers"),
                func.sum(cast(Article.is_primary_source, Integer)).label("official"),
            )
            .join(Article, Article.id == ArticleEntity.article_id)
            .where(Article.published_at.between(lo, hi))
            .group_by(ArticleEntity.entity_id)
        )

    cur = {r.entity_id: r for r in (await session.execute(entity_counts(start, now))).all()}
    prev = {r.entity_id: r.mentions for r in (await session.execute(entity_counts(prev_start, start))).all()}
    ents = {
        e.id: e for e in (await session.execute(select(EntityRecord).where(EntityRecord.id.in_(cur), EntityRecord.type.in_(TRENDABLE)))).scalars()
    }
    rows = []
    for eid, r in cur.items():
        if eid not in ents or r.mentions < 2:
            continue
        p = prev.get(eid, 0)
        rows.append({
            "entity_id": eid, "name": ents[eid].name, "slug": ents[eid].slug, "type": ents[eid].type,
            "mentions": r.mentions, "previous_mentions": p, "sources": r.sources, "papers": int(r.papers or 0),
            "official_posts": int(r.official or 0), "growth": round((r.mentions + 1) / (p + 1), 2),
            "score": _score(r.mentions, p, r.sources),
        })
    rows.sort(key=lambda x: -x["score"])
    top = rows[:limit]

    # Daily series for sparklines.
    bucket = func.date_trunc("day", Article.published_at)
    series_rows = (
        await session.execute(
            select(ArticleEntity.entity_id, bucket.label("d"), func.count())
            .join(Article, Article.id == ArticleEntity.article_id)
            .where(ArticleEntity.entity_id.in_([t["entity_id"] for t in top]), Article.published_at >= now - timedelta(days=max(days, 7)))
            .group_by(ArticleEntity.entity_id, bucket)
        )
    ).all()
    series: dict[int, dict[str, int]] = {}
    for eid, d, n in series_rows:
        series.setdefault(eid, {})[d.date().isoformat()] = n
    span = [(now - timedelta(days=i)).date().isoformat() for i in range(max(days, 7) - 1, -1, -1)]
    for t in top:
        t["series"] = [series.get(t["entity_id"], {}).get(d, 0) for d in span]

    def topic_counts(lo, hi):
        return (
            select(Category.slug, Category.name, func.count(ArticleCategory.article_id))
            .join(ArticleCategory, ArticleCategory.category_id == Category.id)
            .join(Article, Article.id == ArticleCategory.article_id)
            .where(Article.published_at.between(lo, hi))
            .group_by(Category.slug, Category.name)
        )

    tcur = {(s, n): c for s, n, c in (await session.execute(topic_counts(start, now))).all()}
    tprev = {s: c for s, _, c in (await session.execute(topic_counts(prev_start, start))).all()}
    topics = sorted(
        ({"slug": s, "name": n, "count": c, "previous": tprev.get(s, 0), "growth": round((c + 1) / (tprev.get(s, 0) + 1), 2)}
         for (s, n), c in tcur.items()),
        key=lambda x: -x["count"],
    )
    totals = (
        await session.execute(
            select(Article.content_type, func.count()).where(Article.published_at.between(start, now)).group_by(Article.content_type)
        )
    ).all()
    return {
        "window": window, "start": start.isoformat(), "end": now.isoformat(), "days": span,
        "entities": top, "topics": topics, "volume_by_type": {k: v for k, v in totals},
        "note": "Trends measure coverage and activity, not technical progress. A spike in mentions can reflect hype, controversy or a single viral post.",
    }


async def snapshot_day(session: AsyncSession, day: datetime) -> int:
    """Persist per-entity daily counts (history for long-range trend charts)."""
    lo = day.replace(hour=0, minute=0, second=0, microsecond=0)
    hi = lo + timedelta(days=1)
    rows = (
        await session.execute(
            select(
                ArticleEntity.entity_id, func.count(Article.id), func.count(func.distinct(Article.source_id)),
                func.sum(case((Article.content_type == "paper", 1), else_=0)), func.sum(case((Article.is_primary_source, 1), else_=0)),
            )
            .join(Article, Article.id == ArticleEntity.article_id)
            .where(Article.published_at >= lo, Article.published_at < hi)
            .group_by(ArticleEntity.entity_id)
        )
    ).all()
    for eid, mentions, sources, papers, official in rows:
        await session.execute(
            insert(TrendSnapshot)
            .values(day=lo, entity_id=eid, mentions=mentions, source_count=sources, paper_count=papers or 0, official_count=official or 0)
            .on_conflict_do_update(
                index_elements=["day", "entity_id"],
                set_={"mentions": mentions, "source_count": sources, "paper_count": papers or 0, "official_count": official or 0},
            )
        )
    await session.commit()
    return len(rows)
