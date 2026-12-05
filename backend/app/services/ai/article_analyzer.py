"""Runs the item analysis (summaries, topics, entities, keywords, sentiment, claim type, significance) and stores it.

One structured LLM call produces all fields; the post-processing below plays the roles of the
summarizer / categorizer / entity_extractor / sentiment_analyzer / importance_scorer modules:
it validates and normalizes each part before it reaches the database.
"""

import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Article, ArticleAIMetadata, ArticleCategory, Category, ProcessingLog
from app.services.ai.entity_store import link_entities
from app.services.ai.llm import ArticleInput, LLMResult, get_provider, with_fallback
from app.services.ai.schemas import ArticleAnalysis, CategoryAssignment


def _clean_list(items: list[str], limit: int, *, lower: bool = False) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for i in items:
        v = re.sub(r"\s+", " ", i or "").strip()
        if lower:
            v = v.lower()
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out[:limit]


def normalize_analysis(a: ArticleAnalysis) -> ArticleAnalysis:
    a.importance_score = max(0, min(100, int(a.importance_score)))
    a.keywords = _clean_list(a.keywords, 10, lower=True)
    a.key_takeaways = _clean_list(a.key_takeaways, 5)
    seen: set[tuple[str, str]] = set()
    ents = []
    for e in a.entities:
        key = (e.name.strip().lower(), e.type)
        if e.name.strip() and key not in seen:
            seen.add(key)
            e.name = e.name.strip()
            ents.append(e)
    a.entities = ents[:25]
    cats = {}
    for c in a.categories:
        c.confidence = max(0.0, min(1.0, float(c.confidence)))
        if c.slug not in cats or cats[c.slug].confidence < c.confidence:
            cats[c.slug] = c
    a.categories = sorted(cats.values(), key=lambda c: -c.confidence)[:3]
    return a


# Topics implied by the content type itself.
_TYPE_TOPIC = {"paper": "research", "tool_update": "developer-tools", "repository": "open-source",
               "model_release": "model-releases"}


def reconcile_categories(a: ArticleAnalysis, content_type: str | None) -> list[CategoryAssignment]:
    """Deterministic guard rails on topics: small local models over-assign some labels."""
    cats = list(a.categories)
    names_model = any(e.type == "model" for e in a.entities)
    if content_type != "model_release" and not names_model:
        cats = [c for c in cats if c.slug != "model-releases"]
    implied = _TYPE_TOPIC.get(content_type or "")
    if implied and all(c.slug != implied for c in cats):
        cats.insert(0, CategoryAssignment(slug=implied, confidence=0.9))
    if not cats:
        from app.services.ai.heuristic import categorize

        cats = categorize(" ".join(a.keywords), a.short_summary, None, content_type)
    return cats[:3]


def article_text(article: Article) -> str:
    desc = article.description or ""
    content = article.extracted_content or ""
    # Feeds often repeat the description at the start of the content; avoid duplicating it.
    if content and desc and content.startswith(desc[:80]):
        return content[:8000]
    return f"{desc}\n{content}".strip()[:8000] or article.title


async def analyze_and_store(session: AsyncSession, article: Article) -> LLMResult[ArticleAnalysis]:
    source = article.source
    inp = ArticleInput(
        article_id=article.id,
        title=article.title,
        # A paper's publisher is its authors; aggregators (HF Papers, arXiv listings) only surface it.
        publisher=(f"{article.author} (paper authors)" if article.content_type == "paper" and article.author
                   else source.name if source else "Unknown publisher"),
        published_at=article.published_at,
        text=article_text(article),
        section_hint=(source.config or {}).get("section") if source else None,
        publisher_kind=source.kind if source else None,
        content_type=article.content_type,
    )
    provider = get_provider()
    if article.published_at < datetime.now(UTC) - timedelta(days=settings.LLM_MAX_AGE_DAYS):
        from app.services.ai.heuristic import HeuristicProvider

        provider = HeuristicProvider()
    result = await with_fallback("analyze", provider, lambda p, a: p.analyze_article(a), inp)
    analysis = normalize_analysis(result.output)
    # Provenance is known from the source, so it overrides the model's guess where it is unambiguous.
    if article.content_type == "paper":
        analysis.claim_type = "research_finding"
    elif article.is_primary_source and analysis.claim_type != "rumor":
        analysis.claim_type = "official_announcement"
    analysis.categories = reconcile_categories(analysis, article.content_type)

    await session.execute(delete(ArticleAIMetadata).where(ArticleAIMetadata.article_id == article.id))
    await session.execute(delete(ArticleCategory).where(ArticleCategory.article_id == article.id))
    session.add(
        ArticleAIMetadata(
            article_id=article.id,
            short_summary=analysis.short_summary,
            medium_summary=analysis.medium_summary,
            detailed_summary=analysis.detailed_summary,
            key_takeaways=analysis.key_takeaways,
            sentiment=analysis.sentiment,
            # Provisional; the ranking stage combines this with authority, engagement and corroboration.
            importance_score=analysis.importance_score,
            importance_reason=analysis.importance_reason,
            importance_components={"significance": analysis.importance_score, "significance_reason": analysis.importance_reason},
            claim_type=analysis.claim_type,
            keywords=analysis.keywords,
            entities=[e.model_dump() for e in analysis.entities],
            ai_model=result.model,
            prompt_version=result.prompt_version,
            is_fallback=result.is_fallback,
        )
    )
    slugs = [c.slug for c in analysis.categories]
    if slugs:
        cats = {c.slug: c.id for c in (await session.execute(select(Category).where(Category.slug.in_(slugs)))).scalars()}
        for c in analysis.categories:
            if c.slug in cats:
                session.add(ArticleCategory(article_id=article.id, category_id=cats[c.slug], confidence_score=c.confidence))
    session.add(
        ProcessingLog(
            article_id=article.id,
            task="analyze",
            status="fallback" if result.is_fallback else "success",
            ai_model=result.model,
            prompt_version=result.prompt_version,
            processing_ms=result.processing_ms,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=result.cost_usd,
        )
    )
    await link_entities(session, article.id, [e.model_dump() for e in analysis.entities])
    await session.flush()
    return result
