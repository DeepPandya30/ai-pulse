"""One scheduled pass of all background work, for hosting without Celery (e.g. GitHub Actions every 30 min).

    python -m app.jobs.cron [--budget-minutes 12]

Steps, each isolated so one failure doesn't stop the rest:
1. fetch every source whose own interval has elapsed (parallel, bounded);
2. analyse pending items, newest first, until the time budget is used;
3. generate the morning/evening briefing once its hour has passed (BRIEFING_TIMEZONE);
4. store today's and yesterday's trend snapshots;
5. explain new papers (only when a local LLM is configured);
6. delete items older than RETENTION_DAYS (bookmarked items are kept).
"""

import argparse
import asyncio
import json
import logging
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, exists, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import Article, Bookmark, DailyBriefing, Source

logger = logging.getLogger("aipulse.cron")


def _due(sources: list[tuple[int, int, datetime | None]], now: datetime) -> list[int]:
    from app.tasks.jobs import due_sources

    return due_sources(sources, now)


async def fetch_due_sources(concurrency: int = 8) -> dict:
    from app.services.ingestion.service import ingest_source

    async with SessionLocal() as s:
        rows = (await s.execute(select(Source.id, Source.fetch_interval_minutes, Source.last_fetched_at).where(Source.is_active.is_(True)))).all()
    # A scheduled run every N minutes should not skip a source that becomes due a few minutes after the run.
    ids = _due([(i, iv, last) for i, iv, last in rows], datetime.now(UTC) + timedelta(minutes=5))
    sem = asyncio.Semaphore(concurrency)
    stats = {"due": len(ids), "ok": 0, "failed": 0, "new": 0}

    async def one(sid: int):
        async with sem, SessionLocal() as s:
            src = await s.get(Source, sid)
            try:
                res = await asyncio.wait_for(ingest_source(s, src), timeout=180)
                stats["ok" if res.status != "failed" else "failed"] += 1
                stats["new"] += len(res.new_article_ids)
            except Exception:  # noqa: BLE001
                stats["failed"] += 1
                logger.exception("source %s failed", sid)

    await asyncio.gather(*(one(i) for i in ids))
    return stats


async def process_pending(deadline: float) -> dict:
    from app.services.ai.pipeline import process_article

    async with SessionLocal() as s:
        ids = list((await s.execute(
            select(Article.id).where(Article.processing_status.in_(["pending", "processing"]), Article.processing_attempts < 6)
            .order_by(Article.published_at.desc()).limit(5000)
        )).scalars())
    stats = {"pending": len(ids), "processed": 0, "failed": 0}
    for aid in ids:
        if time.monotonic() > deadline:
            break
        async with SessionLocal() as s:
            try:
                status = await process_article(s, aid)
                stats["processed" if status == "processed" else "failed"] += 1
            except Exception:  # noqa: BLE001
                stats["failed"] += 1
                logger.exception("article %s failed", aid)
    return stats


async def briefings_due(now: datetime | None = None) -> list[str]:
    from zoneinfo import ZoneInfo

    from app.services.briefing.service import briefing_date, generate_briefing

    now = now or datetime.now(UTC)
    local_hour = now.astimezone(ZoneInfo(settings.BRIEFING_TIMEZONE)).hour
    made = []
    for edition, hour in (("morning", settings.BRIEFING_MORNING_HOUR), ("evening", settings.BRIEFING_EVENING_HOUR)):
        if local_hour < hour:
            continue
        async with SessionLocal() as s:
            day = briefing_date(edition, now)
            done = (await s.execute(select(DailyBriefing.id).where(DailyBriefing.briefing_date == day, DailyBriefing.edition == edition))).first()
            if not done:
                await generate_briefing(s, edition, now=now)
                made.append(edition)
    return made


async def snapshot_trends() -> int:
    from app.services.trends.service import snapshot_day

    async with SessionLocal() as s:
        now = datetime.now(UTC)
        return await snapshot_day(s, now - timedelta(days=1)) + await snapshot_day(s, now)


async def explain_papers(deadline: float) -> int:
    if settings.LLM_PROVIDER == "heuristic":
        return 0
    from app.services.research.service import analyze_paper, pending_paper_ids

    done = 0
    async with SessionLocal() as s:
        for pid in await pending_paper_ids(s, 5):
            if time.monotonic() > deadline:
                break
            p = await analyze_paper(s, pid)
            done += bool(p and p.analysis)
    return done


async def apply_retention() -> int:
    if settings.RETENTION_DAYS <= 0:
        return 0
    cutoff = datetime.now(UTC) - timedelta(days=settings.RETENTION_DAYS)
    async with SessionLocal() as s:
        res = await s.execute(
            delete(Article).where(Article.published_at < cutoff, ~exists().where(Bookmark.article_id == Article.id))
        )
        await s.commit()
        return res.rowcount or 0


async def run(budget_minutes: float = 12) -> dict:
    start = time.monotonic()
    deadline = start + budget_minutes * 60
    report: dict = {"started_at": datetime.now(UTC).isoformat()}
    steps = [
        ("fetch", lambda: fetch_due_sources()),
        ("process", lambda: process_pending(deadline - 90)),  # leave time for the steps after it
        ("briefings", lambda: briefings_due()),
        ("trends", lambda: snapshot_trends()),
        ("papers", lambda: explain_papers(deadline)),
        ("retention", lambda: apply_retention()),
    ]
    for name, step in steps:
        t = time.monotonic()
        try:
            report[name] = await step()
        except Exception as exc:  # noqa: BLE001
            logger.exception("step %s failed", name)
            report[name] = {"error": f"{type(exc).__name__}: {exc}"[:300]}
        report[f"{name}_seconds"] = round(time.monotonic() - t, 1)
    report["total_seconds"] = round(time.monotonic() - start, 1)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--budget-minutes", type=float, default=12)
    args = parser.parse_args()
    report = asyncio.run(run(args.budget_minutes))
    print(json.dumps(report, indent=2, default=str))
    failed = [k for k, v in report.items() if isinstance(v, dict) and "error" in v]
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
