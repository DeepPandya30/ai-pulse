"""Research tracker: structured, abstract-grounded explanations of papers by the local LLM."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ProcessingLog, ResearchPaper
from app.services.ai.llm import LLMError, LLMTransientError, PaperInput, get_provider

logger = logging.getLogger(__name__)


async def analyze_paper(session: AsyncSession, paper_id: int, *, force: bool = False) -> ResearchPaper | None:
    """Fill paper.analysis. Without a local LLM nothing is generated: explaining a method or its limitations
    from an abstract needs real understanding, and an extractive guess would misrepresent the paper."""
    paper = await session.get(ResearchPaper, paper_id)
    if paper is None or (paper.analysis and not force):
        return paper
    provider = get_provider()
    if provider.name == "heuristic":
        return paper
    if not paper.abstract or len(paper.abstract.split()) < 30:
        return paper
    try:
        result = await provider.analyze_paper(PaperInput(title=paper.title, authors=paper.authors or [], abstract=paper.abstract))
    except LLMTransientError:
        raise
    except LLMError as exc:
        session.add(ProcessingLog(article_id=paper.article_id, task="paper_analysis", status="failed", error=str(exc)[:2000]))
        await session.commit()
        return paper
    paper.analysis = result.output.model_dump()
    paper.analysis_model = result.model
    paper.analyzed_at = datetime.now(UTC)
    session.add(
        ProcessingLog(
            article_id=paper.article_id, task="paper_analysis", status="success", ai_model=result.model,
            prompt_version=result.prompt_version, processing_ms=result.processing_ms,
            input_tokens=result.input_tokens, output_tokens=result.output_tokens,
        )
    )
    await session.commit()
    return paper


async def pending_paper_ids(session: AsyncSession, limit: int = 10, days: int = 7) -> list[int]:
    """Most-upvoted recent papers first: they're the ones readers open."""
    since = datetime.now(UTC) - timedelta(days=days)
    return list(
        (
            await session.execute(
                select(ResearchPaper.id)
                .where(ResearchPaper.analysis.is_(None), ResearchPaper.published_at >= since)
                .order_by(ResearchPaper.upvotes.desc(), ResearchPaper.published_at.desc())
                .limit(limit)
            )
        ).scalars()
    )
