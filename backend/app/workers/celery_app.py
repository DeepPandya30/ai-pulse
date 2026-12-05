from celery import Celery
from celery.schedules import crontab
from celery.signals import task_failure

from app.core.config import settings
from app.core.logging import configure_logging

configure_logging()

celery_app = Celery("aipulse", broker=settings.REDIS_URL, backend=settings.REDIS_URL, include=["app.tasks.jobs"])
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone=settings.BRIEFING_TIMEZONE,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    result_expires=3600,
    task_routes={
        "app.tasks.jobs.ingest_*": {"queue": "ingestion"},
        "app.tasks.jobs.dispatch_*": {"queue": "ingestion"},
        "app.tasks.jobs.analyze_*": {"queue": "ai"},
        "app.tasks.jobs.generate_briefing_task": {"queue": "digest"},
        "app.tasks.jobs.snapshot_*": {"queue": "digest"},
        "app.tasks.jobs.process_*": {"queue": "ai"},
        "app.tasks.jobs.refresh_*": {"queue": "ai"},
    },
    beat_schedule={
        # Each source has its own interval (official 5-10m, news 15m, research 1-2h, registries 1-3h).
        "dispatch-due-sources": {"task": "app.tasks.jobs.dispatch_due_sources", "schedule": 60},
        "process-pending-articles": {"task": "app.tasks.jobs.process_pending_articles", "schedule": 5 * 60},
        "analyze-papers": {"task": "app.tasks.jobs.analyze_papers_task", "schedule": 30 * 60},
        "briefing-morning": {
            "task": "app.tasks.jobs.generate_briefing_task",
            "schedule": crontab(minute=0, hour=settings.BRIEFING_MORNING_HOUR),
            "args": ("morning",),
        },
        "briefing-evening": {
            "task": "app.tasks.jobs.generate_briefing_task",
            "schedule": crontab(minute=0, hour=settings.BRIEFING_EVENING_HOUR),
            "args": ("evening",),
        },
        "trend-snapshots": {"task": "app.tasks.jobs.snapshot_trends_task", "schedule": crontab(minute=15, hour="*/6")},
    },
)


@task_failure.connect
def _dead_letter(sender=None, task_id=None, exception=None, args=None, kwargs=None, **_):
    """Persist tasks that exhausted their retries (dead-letter store)."""
    from app.tasks.jobs import record_dead_letter

    record_dead_letter(getattr(sender, "name", "unknown"), task_id, repr(exception), args, kwargs)
