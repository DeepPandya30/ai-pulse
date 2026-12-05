"""Signed-in user endpoints: profile, preferences, feed, bookmarks, collections, history, followed entities."""

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import user_out
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models import Article, Bookmark, Category, Collection, CollectionItem, FollowedEntity, ReadingHistory, User, UserPreferences
from app.repositories.articles import bookmarked_ids, to_card
from app.schemas import (
    ArticleCard,
    BookmarkIn,
    CollectionIn,
    CollectionOut,
    FollowIn,
    FollowOut,
    HistoryIn,
    Message,
    Page,
    PreferencesOut,
    PreferencesUpdate,
    ProfileUpdate,
    UserOut,
)
from app.services.recommendations.service import personalized_feed

router = APIRouter(tags=["user"])


async def _article_exists(db: AsyncSession, article_id: int) -> None:
    if not (await db.execute(select(Article.id).where(Article.id == article_id))).first():
        raise HTTPException(404, "Article not found")


# ------------------------------------------------------------------ profile & preferences


@router.get("/users/profile", response_model=UserOut)
async def get_profile(user: User = Depends(get_current_user)):
    return user_out(user)


@router.patch("/users/profile", response_model=UserOut)
async def update_profile(body: ProfileUpdate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    user = await db.merge(user)
    if body.name is not None:
        user.name = body.name.strip()
    if body.profile_image is not None:
        user.profile_image = str(body.profile_image)
    await db.commit()
    await db.refresh(user)
    return user_out(user)


async def _prefs(db: AsyncSession, user_id: int) -> UserPreferences:
    prefs = (await db.execute(select(UserPreferences).where(UserPreferences.user_id == user_id))).scalar_one_or_none()
    if prefs is None:
        prefs = UserPreferences(user_id=user_id, preferred_categories=[], preferred_languages=[], preferred_regions=[],
                                notification_settings={}, personalization_enabled=True)
        db.add(prefs)
        await db.flush()
    return prefs


@router.get("/users/preferences", response_model=PreferencesOut)
async def get_preferences(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    prefs = await _prefs(db, user.id)
    await db.commit()
    return prefs


@router.patch("/users/preferences", response_model=PreferencesOut)
async def update_preferences(body: PreferencesUpdate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    prefs = await _prefs(db, user.id)
    if body.reset:
        prefs.preferred_categories, prefs.preferred_languages, prefs.preferred_regions = [], [], []
        prefs.personalization_enabled = True
        await db.execute(delete(FollowedEntity).where(FollowedEntity.user_id == user.id))
    if body.preferred_categories is not None:
        valid = set((await db.execute(select(Category.slug))).scalars())
        unknown = set(body.preferred_categories) - valid
        if unknown:
            raise HTTPException(422, f"Unknown categories: {', '.join(sorted(unknown))}")
        prefs.preferred_categories = sorted(set(body.preferred_categories))
    if body.preferred_languages is not None:
        prefs.preferred_languages = sorted({x.lower()[:8] for x in body.preferred_languages})
    if body.preferred_regions is not None:
        prefs.preferred_regions = sorted({x.upper()[:8] for x in body.preferred_regions})
    if body.notification_settings is not None:
        prefs.notification_settings = body.notification_settings
    if body.personalization_enabled is not None:
        prefs.personalization_enabled = body.personalization_enabled
    await db.commit()
    await db.refresh(prefs)
    return prefs


@router.get("/feed", response_model=Page[ArticleCard])
async def feed(limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0, le=500),
               user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = await personalized_feed(db, user.id, limit=limit + 1, offset=offset)
    marks = await bookmarked_ids(db, user.id, [a.id for a, *_ in rows])
    items = [to_card(a, marks, reasons) for a, _, reasons in rows[:limit]]
    return Page(items=items, limit=limit, offset=offset, has_more=len(rows) > limit)


# ------------------------------------------------------------------ bookmarks & collections


@router.post("/bookmarks", response_model=Message, status_code=201)
async def add_bookmark(body: BookmarkIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await _article_exists(db, body.article_id)
    await db.execute(insert(Bookmark).values(user_id=user.id, article_id=body.article_id).on_conflict_do_nothing())
    if body.collection_id is not None:
        coll = await db.get(Collection, body.collection_id)
        if coll is None or coll.user_id != user.id:
            raise HTTPException(404, "Collection not found")
        await db.execute(insert(CollectionItem).values(collection_id=coll.id, article_id=body.article_id).on_conflict_do_nothing())
    await db.commit()
    return Message(message="Bookmarked")


@router.get("/bookmarks", response_model=Page[ArticleCard])
async def list_bookmarks(collection_id: int | None = None, limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0),
                         user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if collection_id is not None:
        coll = await db.get(Collection, collection_id)
        if coll is None or coll.user_id != user.id:
            raise HTTPException(404, "Collection not found")
        stmt = (select(Article).join(CollectionItem, CollectionItem.article_id == Article.id)
                .where(CollectionItem.collection_id == collection_id).order_by(CollectionItem.created_at.desc()))
    else:
        stmt = (select(Article).join(Bookmark, Bookmark.article_id == Article.id)
                .where(Bookmark.user_id == user.id).order_by(Bookmark.created_at.desc()))
    rows = list((await db.execute(stmt.limit(limit + 1).offset(offset))).scalars().unique())
    marks = await bookmarked_ids(db, user.id, [a.id for a in rows])
    return Page(items=[to_card(a, marks) for a in rows[:limit]], limit=limit, offset=offset, has_more=len(rows) > limit)


@router.delete("/bookmarks/{article_id}", status_code=204)
async def remove_bookmark(article_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(Bookmark).where(Bookmark.user_id == user.id, Bookmark.article_id == article_id))
    user_collections = select(Collection.id).where(Collection.user_id == user.id)
    await db.execute(delete(CollectionItem).where(CollectionItem.article_id == article_id, CollectionItem.collection_id.in_(user_collections)))
    await db.commit()
    return Response(status_code=204)


@router.get("/collections", response_model=list[CollectionOut])
async def list_collections(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.execute(
        select(Collection, func.count(CollectionItem.article_id))
        .outerjoin(CollectionItem, CollectionItem.collection_id == Collection.id)
        .where(Collection.user_id == user.id).group_by(Collection.id).order_by(Collection.name)
    )
    return [CollectionOut(id=c.id, name=c.name, created_at=c.created_at, article_count=n) for c, n in rows]


@router.post("/collections", response_model=CollectionOut, status_code=201)
async def create_collection(body: CollectionIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    exists = (await db.execute(select(Collection).where(Collection.user_id == user.id, Collection.name == body.name.strip()))).scalar_one_or_none()
    if exists:
        raise HTTPException(409, "You already have a collection with that name")
    coll = Collection(user_id=user.id, name=body.name.strip())
    db.add(coll)
    await db.commit()
    await db.refresh(coll)
    return CollectionOut(id=coll.id, name=coll.name, created_at=coll.created_at, article_count=0)


@router.delete("/collections/{collection_id}", status_code=204)
async def delete_collection(collection_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(Collection).where(Collection.id == collection_id, Collection.user_id == user.id))
    await db.commit()
    return Response(status_code=204)


@router.delete("/collections/{collection_id}/articles/{article_id}", status_code=204)
async def remove_from_collection(collection_id: int, article_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    coll = await db.get(Collection, collection_id)
    if coll is None or coll.user_id != user.id:
        raise HTTPException(404, "Collection not found")
    await db.execute(delete(CollectionItem).where(CollectionItem.collection_id == collection_id, CollectionItem.article_id == article_id))
    await db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ reading history


@router.post("/history", response_model=Message, status_code=201)
async def mark_read(body: HistoryIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Record a read (also used for 'mark as read'). Re-reading updates the timestamp and accumulates duration."""
    await _article_exists(db, body.article_id)
    stmt = insert(ReadingHistory).values(user_id=user.id, article_id=body.article_id, reading_duration=body.reading_duration)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_history_user_article",
        set_={"read_at": func.now(), "reading_duration": ReadingHistory.reading_duration + body.reading_duration},
    )
    await db.execute(stmt)
    await db.commit()
    return Message(message="Marked as read")


@router.get("/history", response_model=Page[ArticleCard])
async def history(limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0),
                  user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    stmt = (select(Article).join(ReadingHistory, ReadingHistory.article_id == Article.id)
            .where(ReadingHistory.user_id == user.id).order_by(ReadingHistory.read_at.desc()))
    rows = list((await db.execute(stmt.limit(limit + 1).offset(offset))).scalars().unique())
    marks = await bookmarked_ids(db, user.id, [a.id for a in rows])
    return Page(items=[to_card(a, marks) for a in rows[:limit]], limit=limit, offset=offset, has_more=len(rows) > limit)


@router.delete("/history/{article_id}", status_code=204)
async def mark_unread(article_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(ReadingHistory).where(ReadingHistory.user_id == user.id, ReadingHistory.article_id == article_id))
    await db.commit()
    return Response(status_code=204)


@router.delete("/history", status_code=204)
async def clear_history(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(ReadingHistory).where(ReadingHistory.user_id == user.id))
    await db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ followed entities


@router.post("/entities/follow", response_model=FollowOut, status_code=201, tags=["entities"])
async def follow(body: FollowIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    name = " ".join(body.entity_name.split())
    existing = (
        await db.execute(select(FollowedEntity).where(
            FollowedEntity.user_id == user.id, FollowedEntity.entity_type == body.entity_type,
            func.lower(FollowedEntity.entity_name) == name.lower()))
    ).scalar_one_or_none()
    if existing:
        return existing
    if (await db.execute(select(func.count()).where(FollowedEntity.user_id == user.id))).scalar_one() >= 200:
        raise HTTPException(422, "You can follow up to 200 entities")
    fe = FollowedEntity(user_id=user.id, entity_type=body.entity_type, entity_name=name)
    db.add(fe)
    await db.commit()
    await db.refresh(fe)
    return fe


@router.get("/entities/followed", response_model=list[FollowOut], tags=["entities"])
async def followed(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return list((await db.execute(select(FollowedEntity).where(FollowedEntity.user_id == user.id).order_by(FollowedEntity.created_at.desc()))).scalars())


@router.delete("/entities/follow/{entity_id}", status_code=204, tags=["entities"])
async def unfollow(entity_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(FollowedEntity).where(FollowedEntity.id == entity_id, FollowedEntity.user_id == user.id))
    await db.commit()
    return Response(status_code=204)


@router.get("/entities/feed", response_model=Page[ArticleCard], tags=["entities"])
async def following_feed(limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0),
                         user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Latest articles mentioning anything the user follows (entity name, keyword or headline match)."""
    from sqlalchemy import or_

    from app.models import ArticleAIMetadata

    names = list((await db.execute(select(FollowedEntity.entity_name).where(FollowedEntity.user_id == user.id))).scalars())
    if not names:
        return Page(items=[], limit=limit, offset=offset, has_more=False)
    conds = []
    for n in names:
        conds.append(ArticleAIMetadata.entities.contains([{"name": n}]))
        conds.append(ArticleAIMetadata.keywords.contains([n.lower()]))
        conds.append(Article.title.ilike(f"%{n.replace('%', '').replace('_', '')}%"))
    stmt = (select(Article).join(ArticleAIMetadata, ArticleAIMetadata.article_id == Article.id)
            .where(or_(*conds)).order_by(Article.published_at.desc()))
    rows = list((await db.execute(stmt.limit(limit + 1).offset(offset))).scalars().unique())
    marks = await bookmarked_ids(db, user.id, [a.id for a in rows])
    return Page(items=[to_card(a, marks) for a in rows[:limit]], limit=limit, offset=offset, has_more=len(rows) > limit)
