"""Registry trackers: model registries (OpenRouter, Hugging Face orgs) and open-source activity (GitHub, HF trending).

Each tracker upserts its own tables, skips records whose payload hasn't changed, and returns IDs of any
articles it created for new, notable records (so they flow through the normal AI pipeline and feeds).
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import IngestionLog, Source


async def run_tracker(session: AsyncSession, source: Source, log_row: IngestionLog) -> list[int]:
    from app.services.trackers import models_tracker, opensource

    handlers = {
        "openrouter": models_tracker.sync_openrouter,
        "hf_models": models_tracker.sync_hf_models,
        "github_search": opensource.sync_github,
        "hf_trending": opensource.sync_hf_trending,
    }
    return await handlers[source.source_type](session, source, log_row)
