"""Normalized entity storage: one row per named organization/person/model/tool/..., linked to articles."""

import re
import unicodedata

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ArticleEntity, EntityRecord


def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:200] or "entity"


async def link_entities(session: AsyncSession, article_id: int, entities: list[dict]) -> list[int]:
    """Upsert entities (skipping untyped 'other' phrases) and link them to the article. Returns entity IDs."""
    wanted: dict[str, dict] = {}
    for e in entities:
        if e.get("type") == "other" or len(e.get("name", "")) < 2:
            continue
        wanted.setdefault(slugify(e["name"]), e)
    if not wanted:
        return []
    await session.execute(
        insert(EntityRecord)
        .values([{"name": e["name"], "slug": slug, "type": e["type"]} for slug, e in wanted.items()])
        .on_conflict_do_nothing(index_elements=["slug"])
    )
    ids = list((await session.execute(select(EntityRecord.id).where(EntityRecord.slug.in_(wanted)))).scalars())
    linked = (
        await session.execute(
            insert(ArticleEntity)
            .values([{"article_id": article_id, "entity_id": i} for i in ids])
            .on_conflict_do_nothing()
            .returning(ArticleEntity.entity_id)
        )
    ).scalars().all()
    if linked:
        await session.execute(
            update(EntityRecord).where(EntityRecord.id.in_(linked)).values(mention_count=EntityRecord.mention_count + 1)
        )
    return ids
