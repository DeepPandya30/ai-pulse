"""Breaking AI alerts.

An item alerts a user only when all of these hold:
- it was published in the last 24 hours (a backlog or a new source never triggers a flood),
- it is an alertable kind (model release, official announcement, paper, open-source release, funding) or it
  mentions something the user follows,
- its importance reaches the user's threshold (default ALERT_DEFAULT_THRESHOLD; followed items need 50),
- the user hasn't already been alerted about the same story and is under the daily cap.
"""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Article, FollowedEntity, Notification, User, UserPreferences

logger = logging.getLogger(__name__)

ALERT_KINDS = ("model_release", "announcement", "paper", "open_source", "funding", "followed")


def alert_kind(a: Article) -> str | None:
    cats = {c.category.slug for c in a.categories}
    if a.content_type == "model_release" or "model-releases" in cats:
        return "model_release"
    if a.content_type == "paper":
        return "paper"
    if a.content_type == "repository" or ("open-source" in cats and a.is_primary_source):
        return "open_source"
    if "business" in cats and a.ai and any(w in (a.ai.importance_reason or "").lower() for w in ("funding", "deal", "acqui")):
        return "funding"
    if a.is_primary_source and a.content_type in ("announcement", "video"):
        return "announcement"
    return None


def prefs_of(p: UserPreferences | None) -> dict:
    ns = (p.notification_settings if p else None) or {}
    return {
        "alerts_enabled": ns.get("alerts_enabled", True),
        "threshold": int(ns.get("threshold", settings.ALERT_DEFAULT_THRESHOLD)),
        "kinds": ns.get("kinds") or list(ALERT_KINDS),
        "email": bool(ns.get("email", False)),
    }


async def maybe_alert(session: AsyncSession, article_id: int) -> int:
    a = await session.get(Article, article_id)
    if a is None or a.ai is None or a.published_at < datetime.now(UTC) - timedelta(hours=24):
        return 0
    kind = alert_kind(a)
    score = a.ai.importance_score
    entity_names = {e["name"].lower() for e in a.ai.entities or []}
    story_id = a.story_link.story_id if a.story_link else None

    followers: dict[int, str] = {}
    if entity_names:
        rows = await session.execute(
            select(FollowedEntity.user_id, FollowedEntity.entity_name).where(func.lower(FollowedEntity.entity_name).in_(entity_names))
        )
        for uid, name in rows:
            followers.setdefault(uid, name)
    if kind is None and not followers:
        return 0
    if score < 50:
        return 0

    users = (
        await session.execute(
            select(User, UserPreferences).outerjoin(UserPreferences, UserPreferences.user_id == User.id).where(User.is_active.is_(True))
        )
    ).all()
    day_ago = datetime.now(UTC) - timedelta(hours=24)
    created = 0
    for user, p in users:
        prefs = prefs_of(p)
        if not prefs["alerts_enabled"]:
            continue
        followed = followers.get(user.id)
        if followed and "followed" in prefs["kinds"] and score >= 50:
            k, title = "followed", f"{followed}: {a.title}"
        elif kind and kind in prefs["kinds"] and score >= prefs["threshold"]:
            k, title = kind, a.title
        else:
            continue
        if story_id and (
            await session.execute(select(Notification.id).where(Notification.user_id == user.id, Notification.story_id == story_id).limit(1))
        ).scalar_one_or_none():
            continue
        sent_today = (
            await session.execute(select(func.count()).where(Notification.user_id == user.id, Notification.created_at >= day_ago))
        ).scalar_one()
        if sent_today >= settings.ALERT_MAX_PER_USER_PER_DAY:
            continue
        res = await session.execute(
            insert(Notification)
            .values(user_id=user.id, kind=k, title=title[:500], body=a.ai.short_summary, article_id=a.id, story_id=story_id, importance=score)
            .on_conflict_do_nothing(constraint="uq_notification_user_article")
            .returning(Notification.id)
        )
        if res.scalar_one_or_none():
            created += 1
            if prefs["email"]:
                from app.services.mailer import send_email

                await send_email(user.email, f"AI Pulse alert: {a.title[:120]}",
                                 f"{a.ai.short_summary}\n\nWhy it matters: {a.ai.importance_reason}\n\nRead: {settings.FRONTEND_URL}/article/{a.id}\nOriginal: {a.original_url}")
    return created
