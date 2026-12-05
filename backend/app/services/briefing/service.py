"""Daily AI briefing: deterministic selection of the day's items into sections, plus cited "why it matters"
and "what to watch" notes from the local LLM. Every item carries links to its supporting sources."""

import logging
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Article, ArticleAIMetadata, ArticleCategory, Category, DailyBriefing, StoryArticle
from app.services.ai.llm import LLMError, LLMTransientError, SourceDoc, get_provider

logger = logging.getLogger(__name__)

_NOT_FEED = ("social_post", "discussion")


def _has_category(*slugs: str):
    return exists(
        select(ArticleCategory.article_id)
        .join(Category, Category.id == ArticleCategory.category_id)
        .where(ArticleCategory.article_id == Article.id, Category.slug.in_(slugs))
    )


SECTIONS = [
    ("top", "Top AI developments", None, 8),
    ("models", "New AI models", or_(Article.content_type == "model_release", _has_category("model-releases")), 6),
    ("research", "Important research papers", Article.content_type == "paper", 6),
    ("tools", "Developer tools & releases", or_(Article.content_type == "tool_update", _has_category("developer-tools")), 6),
    ("announcements", "AI company announcements", and_(Article.is_primary_source.is_(True), Article.content_type == "announcement"), 6),
    ("business", "Startups & funding", _has_category("business"), 5),
    ("open_source", "Open-source updates", or_(Article.content_type == "repository", _has_category("open-source")), 5),
    ("policy", "Policy & safety", _has_category("policy", "safety", "security"), 5),
]


async def _pick(session: AsyncSession, since: datetime, until: datetime, cond, limit: int, used: set[int], used_stories: set[int]) -> list[Article]:
    stmt = (
        select(Article)
        .join(ArticleAIMetadata, ArticleAIMetadata.article_id == Article.id)
        .where(Article.published_at.between(since, until), Article.content_type.not_in(_NOT_FEED), Article.processing_status == "processed")
        .order_by(ArticleAIMetadata.importance_score.desc(), Article.engagement.desc().nulls_last(), Article.published_at.desc())
        .limit(limit * 6)
    )
    if cond is not None:
        stmt = stmt.where(cond)
    out = []
    for a in (await session.execute(stmt)).scalars().unique():
        story = a.story_link.story_id if a.story_link else None
        if a.id in used or (story and story in used_stories):
            continue
        out.append(a)
        used.add(a.id)
        if story:
            used_stories.add(story)
        if len(out) >= limit:
            break
    return out


async def _sources_for(session: AsyncSession, a: Article) -> list[dict]:
    """The item's own link plus other sources covering the same story."""
    out = [{"name": a.source.name, "url": a.original_url}]
    if a.story_link:
        rows = (
            await session.execute(
                select(Article).join(StoryArticle, StoryArticle.article_id == Article.id)
                .where(StoryArticle.story_id == a.story_link.story_id, Article.id != a.id)
                .order_by(Article.published_at).limit(5)
            )
        ).scalars().all()
        seen = {a.source.name}
        for r in rows:
            if r.source.name not in seen:
                seen.add(r.source.name)
                out.append({"name": r.source.name, "url": r.original_url})
    return out


async def _item(session: AsyncSession, a: Article) -> dict:
    ai = a.ai
    return {
        "article_id": a.id,
        "title": a.title,
        "summary": ai.short_summary if ai else (a.description or "")[:300],
        "why": ai.importance_reason if ai else None,
        "importance": ai.importance_score if ai else None,
        "content_type": a.content_type,
        "claim_type": ai.claim_type if ai else None,
        "published_at": a.published_at.isoformat(),
        "story_id": a.story_link.story_id if a.story_link else None,
        "source": a.source.name,
        "url": a.original_url,
        "sources": await _sources_for(session, a),
    }


def briefing_date(edition: str, now: datetime | None = None) -> datetime:
    """The briefing's calendar date in BRIEFING_TIMEZONE, stored as that local midnight in UTC."""
    tz = ZoneInfo(settings.BRIEFING_TIMEZONE)
    local = (now or datetime.now(UTC)).astimezone(tz)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


async def generate_briefing(session: AsyncSession, edition: str = "morning", *, now: datetime | None = None) -> DailyBriefing:
    now = now or datetime.now(UTC)
    hours = 24 if edition == "morning" else 12
    since = now - timedelta(hours=hours)
    used: set[int] = set()
    used_stories: set[int] = set()
    sections = []
    for key, title, cond, limit in SECTIONS:
        picked = await _pick(session, since, now, cond, limit, used, used_stories)
        if key == "top" and len(picked) < 5:
            # Quiet period: widen the window rather than publish a thin briefing.
            since = now - timedelta(hours=hours * 2)
            picked += await _pick(session, since, now, cond, limit - len(picked), used, used_stories)
        sections.append({"key": key, "title": title, "items": [await _item(session, a) for a in picked]})

    notes, model, error = await _notes(sections)
    content = {
        "edition": edition,
        "window_start": since.isoformat(),
        "window_end": now.isoformat(),
        "sections": sections,
        "what_matters": notes["what_matters"],
        "watch_next": notes["watch_next"],
        "notes_generated_by": model,
    }
    day = briefing_date(edition, now)
    await session.execute(
        insert(DailyBriefing)
        .values(briefing_date=day, edition=edition, status="ready", content=content, ai_model=model, error=error, generated_at=now)
        .on_conflict_do_update(
            constraint="uq_briefing_date_edition",
            set_={"status": "ready", "content": content, "ai_model": model, "error": error, "generated_at": now},
        )
    )
    await session.commit()
    return (
        await session.execute(select(DailyBriefing).where(DailyBriefing.briefing_date == day, DailyBriefing.edition == edition))
    ).scalar_one()


async def _notes(sections: list[dict]) -> tuple[dict, str | None, str | None]:
    """Cited notes from the local LLM over the briefing's items. Citations are validated; without an LLM the
    notes fall back to each top item's ranking explanation (derived, not invented)."""
    items = sections[0]["items"][:6] + [s["items"][0] for s in sections[1:] if s["items"]]
    by_n = {i: it for i, it in enumerate(items, start=1)}
    empty = {"what_matters": [], "watch_next": []}
    if not items:
        return empty, None, None
    provider = get_provider()
    if provider.name != "heuristic":
        docs = [
            SourceDoc(article_id=it["article_id"], publisher=it["source"], published_at=datetime.fromisoformat(it["published_at"]),
                      title=it["title"], text=it["summary"] or "")
            for it in items
        ]
        try:
            result = await provider.write_briefing_notes(docs)

            def cite(notes):
                out = []
                for n in notes:
                    refs = [r for r in n.sources if r in by_n]
                    text = re.sub(r"\[(\d+)\]", lambda m: m.group(0) if int(m.group(1)) in by_n else "", n.text).strip()
                    if refs and text:
                        out.append({"text": text, "article_ids": [by_n[r]["article_id"] for r in refs],
                                    "refs": [{"n": r, "title": by_n[r]["title"], "url": by_n[r]["url"]} for r in refs]})
                return out

            return {"what_matters": cite(result.output.what_matters), "watch_next": cite(result.output.watch_next)}, result.model, None
        except (LLMError, LLMTransientError) as exc:
            logger.warning("briefing notes failed: %s", exc)
            error = str(exc)[:500]
    else:
        error = None
    fallback = [
        {"text": f"{it['title']}: {it['why']}", "article_ids": [it["article_id"]], "refs": [{"n": n, "title": it["title"], "url": it["url"]}]}
        for n, it in list(by_n.items())[:3] if it.get("why")
    ]
    return {"what_matters": fallback, "watch_next": []}, "heuristic-v1", error


async def latest_briefing(session: AsyncSession, edition: str | None = None) -> DailyBriefing | None:
    stmt = select(DailyBriefing).where(DailyBriefing.status == "ready").order_by(DailyBriefing.generated_at.desc()).limit(1)
    if edition:
        stmt = stmt.where(DailyBriefing.edition == edition)
    return (await session.execute(stmt)).scalar_one_or_none()
