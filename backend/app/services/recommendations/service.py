"""Transparent personalization and the daily briefing.

Each recommended article gets a score from explicit, explainable signals, and the API returns the reasons:
  selected categories, followed entities/topics, categories the user reads/bookmarks most, importance, recency.
"""

import math
from collections import Counter
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Article,
    ArticleAIMetadata,
    ArticleCategory,
    Bookmark,
    Category,
    FollowedEntity,
    ReadingHistory,
    StoryArticle,
    UserPreferences,
)

WEIGHTS = {"category": 3.0, "entity": 4.0, "history": 1.5, "importance": 2.0, "recency": 2.5}


async def user_signals(session: AsyncSession, user_id: int) -> dict:
    prefs = (await session.execute(select(UserPreferences).where(UserPreferences.user_id == user_id))).scalar_one_or_none()
    follows = (await session.execute(select(FollowedEntity).where(FollowedEntity.user_id == user_id))).scalars().all()
    engaged = select(ReadingHistory.article_id).where(ReadingHistory.user_id == user_id).union_all(
        select(Bookmark.article_id).where(Bookmark.user_id == user_id)
    ).subquery()
    rows = (
        await session.execute(
            select(Category.slug, func.count())
            .join(ArticleCategory, ArticleCategory.category_id == Category.id)
            .where(ArticleCategory.article_id.in_(select(engaged.c.article_id)))
            .group_by(Category.slug)
        )
    ).all()
    seen = set((await session.execute(select(ReadingHistory.article_id).where(ReadingHistory.user_id == user_id))).scalars())
    return {
        "enabled": prefs.personalization_enabled if prefs else True,
        "categories": set(prefs.preferred_categories if prefs else []),
        "languages": set(prefs.preferred_languages if prefs else []),
        "entities": {f.entity_name.lower() for f in follows},
        "history": Counter({slug: n for slug, n in rows}),
        "seen": seen,
    }


def score_article(a: Article, s: dict, now: datetime) -> tuple[float, list[str]]:
    reasons: list[str] = []
    slugs = {c.category.slug for c in a.categories}
    score = 0.0
    matched = slugs & s["categories"]
    if matched:
        score += WEIGHTS["category"]
        reasons.append("Matches your interests: " + ", ".join(sorted(matched)))
    if a.ai and s["entities"]:
        names = {e["name"].lower() for e in a.ai.entities}
        kws = {k.lower() for k in a.ai.keywords}
        hit = {n for n in s["entities"] if n in names or n in kws or n in a.title.lower()}
        if hit:
            score += WEIGHTS["entity"]
            reasons.append("Mentions what you follow: " + ", ".join(sorted(hit)))
    if s["history"]:
        top = max(s["history"].values())
        affinity = max((s["history"].get(slug, 0) / top for slug in slugs), default=0)
        if affinity > 0:
            score += WEIGHTS["history"] * affinity
            if affinity >= 0.5:
                reasons.append("Similar to what you read")
    importance = (a.ai.importance_score if a.ai else 30) / 100
    score += WEIGHTS["importance"] * importance
    if importance >= 0.7:
        reasons.append("High importance")
    age_h = max(0.0, (now - a.published_at).total_seconds() / 3600)
    score += WEIGHTS["recency"] * math.exp(-age_h / 24)
    if a.id in s["seen"]:
        score *= 0.3
    return score, reasons or ["Recent and notable"]


async def personalized_feed(session: AsyncSession, user_id: int, *, limit: int = 20, offset: int = 0) -> list[tuple[Article, float, list[str]]]:
    s = await user_signals(session, user_id)
    now = datetime.now(UTC)
    stmt = (
        select(Article)
        .where(Article.published_at >= now - timedelta(days=7), Article.processing_status == "processed")
        .order_by(Article.published_at.desc())
        .limit(400)
    )
    if s["languages"]:
        stmt = stmt.where(Article.language.in_(s["languages"]))
    candidates = (await session.execute(stmt)).scalars().unique().all()
    if not s["enabled"]:
        return [(a, 0.0, ["Personalization is off: showing latest news"]) for a in candidates[offset : offset + limit]]
    scored = [(a, *score_article(a, s, now)) for a in candidates]
    scored.sort(key=lambda x: -x[1])
    # Keep the feed diverse: at most 2 articles from the same story.
    story_of = dict(
        (await session.execute(select(StoryArticle.article_id, StoryArticle.story_id).where(StoryArticle.article_id.in_([a.id for a, *_ in scored])))).all()
    ) if scored else {}
    per_story: Counter = Counter()
    out = []
    for item in scored:
        sid = story_of.get(item[0].id)
        if sid:
            per_story[sid] += 1
            if per_story[sid] > 2:
                continue
        out.append(item)
    return out[offset : offset + limit]
