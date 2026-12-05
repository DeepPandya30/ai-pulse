"""Celery tasks. Each task runs async service code in its own event loop with a pool-less engine."""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import Article, ProcessingLog, Source, Story
from app.services.ai.llm import LLMTransientError
from app.services.ai.pipeline import process_article
from app.services.ai.publisher_comparator import get_comparison
from app.services.ingestion.service import ingest_source
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def _run(coro_factory):
    from app.core.database import worker_sessionmaker

    async def runner():
        maker = worker_sessionmaker()
        async with maker() as session:
            try:
                return await coro_factory(session)
            finally:
                await session.bind.dispose()

    return asyncio.run(runner())


def due_sources(rows, now: datetime) -> list[int]:
    """Sources whose own fetch interval has elapsed (never-fetched sources are always due)."""
    return [
        sid for sid, interval, last in rows
        if last is None or now - last >= timedelta(minutes=max(interval or 15, 5)) - timedelta(seconds=30)
    ]


def enqueue_article(article_id: int, published_at: datetime | None = None) -> bool:
    """Queue AI processing once. Items older than LLM_MAX_AGE_DAYS skip the local LLM (fast heuristic path), so
    they go to the `ai-fast` queue instead of waiting behind slow LLM calls."""
    from app.core.config import settings
    from app.core.rate_limit import get_redis

    r = get_redis()
    if r is not None and not r.set(f"queued:article:{article_id}", 1, nx=True, ex=3600):
        return False
    old = published_at is not None and published_at < datetime.now(UTC) - timedelta(days=settings.LLM_MAX_AGE_DAYS)
    process_article_task.apply_async((article_id,), queue="ai-fast" if old else "ai")
    return True


def _release(article_id: int) -> None:
    from app.core.rate_limit import get_redis

    r = get_redis()
    if r is not None:
        r.delete(f"queued:article:{article_id}")


@celery_app.task(name="app.tasks.jobs.dispatch_due_sources")
def dispatch_due_sources() -> int:
    """Runs every minute; enqueues only sources that are due. A short Redis lock per source stops a slow fetch
    from being enqueued twice."""
    from app.core.rate_limit import get_redis

    async def go(session):
        return (
            await session.execute(
                select(Source.id, Source.fetch_interval_minutes, Source.last_fetched_at).where(Source.is_active.is_(True))
            )
        ).all()

    ids = due_sources(_run(go), datetime.now(UTC))
    r = get_redis()
    sent = 0
    for sid in ids:
        if r is not None and not r.set(f"lock:ingest:{sid}", 1, nx=True, ex=600):
            continue
        ingest_source_task.delay(sid)
        sent += 1
    return sent


@celery_app.task(name="app.tasks.jobs.ingest_all_sources")
def ingest_all_sources() -> int:
    async def go(session):
        return list((await session.execute(select(Source.id).where(Source.is_active.is_(True)))).scalars())

    ids = _run(go)
    for sid in ids:
        ingest_source_task.delay(sid)
    return len(ids)


@celery_app.task(
    name="app.tasks.jobs.ingest_source_task",
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    retry_backoff_max=600,
    max_retries=3,
)
def ingest_source_task(source_id: int) -> dict:
    async def go(session):
        source = await session.get(Source, source_id)
        if source is None or not source.is_active:
            return {"status": "skipped", "new": []}
        result = await ingest_source(session, source)
        return {"status": result.status, "new": result.new_article_ids}

    try:
        out = _run(go)
    finally:
        from app.core.rate_limit import get_redis

        r = get_redis()
        if r is not None:
            r.delete(f"lock:ingest:{source_id}")
    for aid in out["new"]:
        enqueue_article(aid)  # just fetched; age is checked again inside the task
    return {"status": out["status"], "new": len(out["new"])}


@celery_app.task(
    bind=True,
    name="app.tasks.jobs.process_article_task",
    max_retries=5,
    rate_limit="60/m",
    # Hard stop so one hung local-model call can't block the single AI worker forever.
    time_limit=900,
)
def process_article_task(self, article_id: int) -> str:
    try:
        status = _run(lambda s: process_article(s, article_id))
    except LLMTransientError as exc:
        # Exponential backoff: 30s, 60s, 120s, 240s, 480s.
        raise self.retry(exc=exc, countdown=30 * 2**self.request.retries) from exc
    finally:
        if not self.request.called_directly:
            _release(article_id)
    if status == "processed":
        refresh_story_for_article.delay(article_id)
    return status


@celery_app.task(name="app.tasks.jobs.refresh_story_for_article", max_retries=3, default_retry_delay=120)
def refresh_story_for_article(article_id: int) -> str:
    """Regenerate the multi-publisher comparison once a story gains coverage from 2+ publishers."""

    async def go(session):
        from app.models import StoryArticle

        link = (await session.execute(select(StoryArticle).where(StoryArticle.article_id == article_id))).scalar_one_or_none()
        if not link:
            return "no-story"
        story = await session.get(Story, link.story_id)
        if story is None or story.source_count < 2:
            return "single-source"
        await get_comparison(session, story)
        return "refreshed"

    try:
        return _run(go)
    except LLMTransientError:
        return "deferred"


@celery_app.task(name="app.tasks.jobs.process_pending_articles")
def process_pending_articles(limit: int = 300) -> int:
    """Sweeper: queue articles still pending (backlog, worker crash, AI outage). Already-queued articles are skipped,
    and the LLM lane is only topped up while its queue is short, so the sweeper never floods it."""
    from app.core.config import settings
    from app.core.rate_limit import get_redis

    async def go(session):
        stale = datetime.now(UTC) - timedelta(minutes=10)
        return (
            await session.execute(
                select(Article.id, Article.published_at)
                .where(
                    Article.processing_status.in_(["pending", "processing"]),
                    Article.fetched_at < stale,
                    Article.processing_attempts < 6,
                )
                .order_by(Article.published_at.desc())
                .limit(limit)
            )
        ).all()

    r = get_redis()
    llm_room = 50 - (r.llen("ai") if r is not None else 0)
    cutoff = datetime.now(UTC) - timedelta(days=settings.LLM_MAX_AGE_DAYS)
    sent = 0
    for aid, published in _run(go):
        fresh = published >= cutoff
        if fresh and llm_room <= 0:
            continue
        if enqueue_article(aid, published):
            sent += 1
            llm_room -= fresh
    return sent


@celery_app.task(bind=True, name="app.tasks.jobs.analyze_papers_task", max_retries=3)
def analyze_papers_task(self, limit: int = 10) -> int:
    """Explain the most-upvoted recent papers with the local LLM (no-op without one)."""
    from app.services.research.service import analyze_paper, pending_paper_ids

    async def go(session):
        done = 0
        for pid in await pending_paper_ids(session, limit):
            p = await analyze_paper(session, pid)
            done += bool(p and p.analysis)
        return done

    try:
        return _run(go)
    except LLMTransientError as exc:
        raise self.retry(exc=exc, countdown=300) from exc


@celery_app.task(name="app.tasks.jobs.generate_briefing_task", max_retries=2, default_retry_delay=300)
def generate_briefing_task(edition: str = "morning") -> int:
    from app.services.briefing.service import generate_briefing

    async def go(session):
        b = await generate_briefing(session, edition)
        return b.id

    return _run(go)


@celery_app.task(name="app.tasks.jobs.snapshot_trends_task")
def snapshot_trends_task(days_back: int = 1) -> int:
    from app.services.trends.service import snapshot_day

    async def go(session):
        today = datetime.now(UTC)
        n = 0
        for d in range(days_back, -1, -1):
            n += await snapshot_day(session, today - timedelta(days=d))
        return n

    return _run(go)


def record_dead_letter(task_name: str, task_id: str | None, error: str, args, kwargs) -> None:
    async def go(session):
        article_id = args[0] if args and task_name.endswith("process_article_task") else None
        session.add(
            ProcessingLog(
                article_id=article_id,
                task=f"dead_letter:{task_name.rsplit('.', 1)[-1]}"[:40],
                status="dead_letter",
                error=json.dumps({"task_id": task_id, "error": error[:1500], "args": args, "kwargs": kwargs}, default=str),
            )
        )
        await session.commit()

    try:
        _run(go)
    except Exception:  # noqa: BLE001
        logger.exception("could not record dead letter for %s", task_name)
