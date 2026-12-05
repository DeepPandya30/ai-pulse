"""Ask NewsMind AI: retrieval-augmented answers grounded in stored articles, with enforced citations."""

import math
import re
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ProcessingLog
from app.services.ai.llm import SourceDoc, get_provider, with_fallback
from app.services.ai.schemas import AssistantAnswer
from app.services.search.service import SearchFilters, hybrid_search, load_articles

MAX_SOURCES = 8
_CITE = re.compile(r"\[(\d+)\]")


def enforce_citations(ans: AssistantAnswer, n_sources: int) -> AssistantAnswer:
    """Remove citations to sources that do not exist, and drop points left without any valid source."""
    valid = set(range(1, n_sources + 1))
    ans.summary = _CITE.sub(lambda m: m.group(0) if int(m.group(1)) in valid else "", ans.summary).strip()
    points = []
    for p in ans.points:
        p.sources = sorted({s for s in p.sources if s in valid})
        p.text = _CITE.sub(lambda m: m.group(0) if int(m.group(1)) in valid else "", p.text).strip()
        if p.sources:
            points.append(p)
    ans.points = points[:6]
    ans.follow_up_questions = ans.follow_up_questions[:3]
    if n_sources == 0:
        ans.insufficient_information = True
    return ans


async def retrieve(session: AsyncSession, question: str, filters: SearchFilters) -> list:
    ids, scores = await hybrid_search(session, question, filters, limit=MAX_SOURCES * 2)
    articles = await load_articles(session, ids)
    now = datetime.now(UTC)

    def score(a):
        age_days = max(0.0, (now - a.published_at).total_seconds() / 86400)
        return scores.get(a.id, 0) * (1.0 / (1.0 + math.log1p(age_days) * 0.3))

    return sorted(articles, key=score, reverse=True)[:MAX_SOURCES]


async def ask(session: AsyncSession, question: str, filters: SearchFilters | None = None, user_id: int | None = None) -> dict:
    articles = await retrieve(session, question, filters or SearchFilters())
    docs = [
        SourceDoc(
            article_id=a.id,
            publisher=a.source.name,
            published_at=a.published_at,
            title=a.title,
            text=(a.ai.medium_summary if a.ai else None) or a.description or a.title,
            url=a.original_url,
        )
        for a in articles
    ]
    result = await with_fallback("ask", get_provider(interactive=True), lambda p, q, d: p.answer_question(q, d), question, docs)
    answer = enforce_citations(result.output, len(docs))
    session.add(
        ProcessingLog(
            task="ask",
            status="fallback" if result.is_fallback else "success",
            ai_model=result.model,
            prompt_version=result.prompt_version,
            processing_ms=result.processing_ms,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=result.cost_usd,
        )
    )
    await session.commit()
    return {
        "question": question,
        "answer": answer.model_dump(),
        "sources": [
            {
                "n": i,
                "article_id": a.id,
                "title": a.title,
                "publisher": a.source.name,
                "url": a.original_url,
                "published_at": a.published_at.isoformat(),
            }
            for i, a in enumerate(articles, start=1)
        ],
        "ai_model": result.model,
        "is_fallback": result.is_fallback,
        "ai_generated": True,
    }
