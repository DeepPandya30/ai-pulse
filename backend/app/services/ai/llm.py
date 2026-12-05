"""Provider-independent AI layer, running entirely on local models.

The application talks to `NewsAIProvider`, a task-level interface (analyze an article, analyze a paper,
compare coverage, answer a question, write briefing notes). Chat-model providers subclass `PromptedProvider`
and implement only `_structured()`: one call that returns a validated Pydantic object.

- `OllamaProvider` runs an open-weights model (llama3, qwen2.5, mistral, ...) on a local Ollama server with
  JSON-schema-constrained decoding. No hosted AI API or key is involved.
- `HeuristicProvider` implements the same tasks with deterministic extractive NLP. It is used in tests and is
  the automatic fallback whenever the local model is unavailable or returns invalid output.
"""

import copy
import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Generic, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.core.rate_limit import llm_call_allowed
from app.services.ai import prompts
from app.services.ai.schemas import ArticleAnalysis, AssistantAnswer, BriefingNarrative, PaperAnalysis, StoryComparison

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Permanent failure for this input (bad request, refusal, invalid output). Fall back, don't retry."""


class LLMTransientError(LLMError):
    """Temporary failure (rate limit, overload, network). Worth retrying later."""


@dataclass
class LLMResult(Generic[T]):
    output: T
    model: str
    prompt_version: str
    input_tokens: int = 0
    output_tokens: int = 0
    processing_ms: int = 0
    is_fallback: bool = False

    @property
    def cost_usd(self) -> float:
        # Every provider runs locally; compute time and tokens are tracked instead of spend.
        return 0.0


@dataclass
class ArticleInput:
    article_id: int
    title: str
    publisher: str
    published_at: datetime
    text: str
    section_hint: str | None = None
    publisher_kind: str | None = None
    content_type: str | None = None


@dataclass
class PaperInput:
    title: str
    authors: list[str]
    abstract: str


@dataclass
class SourceDoc:
    """An article handed to the comparator or assistant."""

    article_id: int
    publisher: str
    published_at: datetime
    title: str
    text: str
    url: str = ""
    entities: list[dict] | None = None
    keywords: list[str] | None = None


class NewsAIProvider(ABC):
    name: str

    @abstractmethod
    async def analyze_article(self, article: ArticleInput) -> LLMResult[ArticleAnalysis]: ...

    @abstractmethod
    async def analyze_paper(self, paper: PaperInput) -> LLMResult[PaperAnalysis]: ...

    @abstractmethod
    async def write_briefing_notes(self, items: list[SourceDoc]) -> LLMResult[BriefingNarrative]: ...

    @abstractmethod
    async def compare_coverage(self, docs: list[SourceDoc]) -> LLMResult[StoryComparison]: ...

    @abstractmethod
    async def answer_question(self, question: str, docs: list[SourceDoc]) -> LLMResult[AssistantAnswer]: ...


def _xml_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class PromptedProvider(NewsAIProvider):
    """Builds prompts for each task; subclasses supply the actual structured LLM call."""

    @abstractmethod
    async def _structured(self, system: str, user: str, schema: type[T], max_tokens: int) -> tuple[T, str, int, int]:
        """Returns (validated output, model name, input tokens, output tokens)."""

    async def _run(self, system: str, user: str, schema: type[T], version: str, max_tokens: int = 8000) -> LLMResult[T]:
        if not llm_call_allowed():
            raise LLMTransientError("LLM per-minute call budget exhausted")
        start = time.perf_counter()
        output, model, tin, tout = await self._structured(system, user, schema, max_tokens)
        return LLMResult(
            output=output,
            model=model,
            prompt_version=version,
            input_tokens=tin,
            output_tokens=tout,
            processing_ms=int((time.perf_counter() - start) * 1000),
        )

    async def analyze_article(self, article: ArticleInput) -> LLMResult[ArticleAnalysis]:
        hint = f"\nFeed section: {_xml_escape(article.section_hint)}" if article.section_hint else ""
        kind = f"\nPublisher type: {article.publisher_kind}" if article.publisher_kind else ""
        ctype = f"\nContent type: {article.content_type}" if article.content_type else ""
        user = (
            f"<article>\nHeadline: {_xml_escape(article.title)}\nPublisher: {_xml_escape(article.publisher)}{kind}{ctype}\n"
            f"Published: {article.published_at.isoformat()}{hint}\nText: {_xml_escape(article.text)}\n</article>\n\n"
            "Analyze this item."
        )
        return await self._run(prompts.ANALYZE_SYSTEM, user, ArticleAnalysis, prompts.ANALYZE_VERSION)

    async def analyze_paper(self, paper: PaperInput) -> LLMResult[PaperAnalysis]:
        user = (
            f"<paper>\nTitle: {_xml_escape(paper.title)}\nAuthors: {_xml_escape(', '.join(paper.authors[:12]))}\n"
            f"Abstract: {_xml_escape(paper.abstract)}\n</paper>\n\nExplain this paper."
        )
        return await self._run(prompts.PAPER_SYSTEM, user, PaperAnalysis, prompts.PAPER_VERSION, max_tokens=1500)

    async def write_briefing_notes(self, items: list[SourceDoc]) -> LLMResult[BriefingNarrative]:
        blocks = "\n".join(
            f'<item n="{i}">\nSource: {_xml_escape(d.publisher)}\nPublished: {d.published_at.date().isoformat()}\n'
            f"Headline: {_xml_escape(d.title)}\nSummary: {_xml_escape(d.text)}\n</item>"
            for i, d in enumerate(items, start=1)
        )
        user = f"{blocks}\n\nWrite the briefing notes."
        return await self._run(prompts.BRIEFING_SYSTEM, user, BriefingNarrative, prompts.BRIEFING_VERSION, max_tokens=1500)

    async def compare_coverage(self, docs: list[SourceDoc]) -> LLMResult[StoryComparison]:
        blocks = "\n".join(
            f'<source article_id="{d.article_id}">\nPublisher: {_xml_escape(d.publisher)}\n'
            f"Published: {d.published_at.isoformat()}\nHeadline: {_xml_escape(d.title)}\n"
            f"Text: {_xml_escape(d.text)}\n</source>"
            for d in docs
        )
        user = f"{blocks}\n\nCompare how these publishers cover this event."
        return await self._run(prompts.COMPARE_SYSTEM, user, StoryComparison, prompts.COMPARE_VERSION)

    async def answer_question(self, question: str, docs: list[SourceDoc]) -> LLMResult[AssistantAnswer]:
        blocks = "\n".join(
            f'<source n="{i}">\nPublisher: {_xml_escape(d.publisher)}\nPublished: {d.published_at.isoformat()}\n'
            f"Headline: {_xml_escape(d.title)}\nSummary: {_xml_escape(d.text)}\n</source>"
            for i, d in enumerate(docs, start=1)
        )
        user = (
            f"{blocks or '(no articles were retrieved)'}\n\n<question>{_xml_escape(question)}</question>\n\n"
            "Answer the question using only the sources above."
        )
        return await self._run(prompts.ASSISTANT_SYSTEM, user, AssistantAnswer, prompts.ASSISTANT_VERSION)


def inline_schema(schema: type[BaseModel]) -> dict:
    """JSON schema with every $ref inlined, so grammar-constrained decoders get one self-contained schema."""
    raw = schema.model_json_schema()
    defs = raw.pop("$defs", {})

    def resolve(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return resolve(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
            return {k: resolve(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    return resolve(raw)


class OllamaProvider(PromptedProvider):
    """Local open-weights model served by Ollama (https://ollama.com), with schema-constrained JSON output."""

    name = "ollama"

    def __init__(self, base_url: str | None = None, model: str | None = None, transport: httpx.AsyncBaseTransport | None = None,
                 interactive: bool = False):
        self.base_url = (base_url or settings.OLLAMA_URL).rstrip("/")
        self.model = model or settings.OLLAMA_MODEL
        self._transport = transport
        # A local model serves one request at a time. Interactive calls (a user waiting on an answer) flag
        # themselves in Redis; background calls wait for the flag to clear so users never queue behind a backlog.
        self.interactive = interactive

    async def _yield_to_users(self) -> None:
        import asyncio

        from app.core.rate_limit import get_redis

        r = get_redis()
        if r is None:
            return
        for _ in range(240):  # at most ~2 minutes, then proceed anyway
            try:
                if int(r.get(INTERACTIVE_KEY) or 0) <= 0:
                    return
            except Exception:  # noqa: BLE001 - Redis hiccup: don't block the pipeline
                return
            await asyncio.sleep(0.5)

    async def _structured(self, system: str, user: str, schema: type[T], max_tokens: int) -> tuple[T, str, int, int]:
        from app.core.rate_limit import get_redis

        r = get_redis() if self.interactive else None
        if r is not None:
            try:
                r.incr(INTERACTIVE_KEY)
                r.expire(INTERACTIVE_KEY, 300)
            except Exception:  # noqa: BLE001
                r = None
        else:
            await self._yield_to_users()
        try:
            return await self._call(system, user, schema, max_tokens)
        finally:
            if r is not None:
                try:
                    r.decr(INTERACTIVE_KEY)
                except Exception:  # noqa: BLE001
                    pass

    async def _call(self, system: str, user: str, schema: type[T], max_tokens: int) -> tuple[T, str, int, int]:
        body = {
            "model": self.model,
            "stream": False,
            "format": inline_schema(schema),
            "keep_alive": "30m",
            "options": {"temperature": 0, "num_ctx": settings.OLLAMA_NUM_CTX, "num_predict": max_tokens},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        try:
            async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT_SECONDS, transport=self._transport) as client:
                resp = await client.post(f"{self.base_url}/api/chat", json=body)
        except httpx.ConnectError as exc:
            # No local model server: fall back to the heuristic engine instead of stalling the pipeline.
            raise LLMError(f"Ollama is not reachable at {self.base_url}: {exc}") from exc
        except httpx.TimeoutException as exc:
            raise LLMTransientError(f"Ollama timed out after {settings.OLLAMA_TIMEOUT_SECONDS}s") from exc
        except httpx.HTTPError as exc:
            raise LLMTransientError(f"Ollama connection error: {exc}") from exc
        if resp.status_code == 404:
            raise LLMError(f"Ollama model '{self.model}' is not installed (run: ollama pull {self.model})")
        if resp.status_code >= 500 or resp.status_code == 429:
            raise LLMTransientError(f"Ollama error {resp.status_code}: {resp.text[:200]}")
        if resp.status_code != 200:
            raise LLMError(f"Ollama error {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        if data.get("done_reason") == "length":
            raise LLMError("output truncated at the token limit")
        content = (data.get("message") or {}).get("content", "")
        try:
            output = schema.model_validate_json(content)
        except ValidationError as exc:
            raise LLMError(f"output failed validation: {exc.errors()[:3]}") from exc
        return output, f"ollama:{self.model}", int(data.get("prompt_eval_count") or 0), int(data.get("eval_count") or 0)


INTERACTIVE_KEY = "llm:interactive"


def get_provider(*, interactive: bool = False) -> NewsAIProvider:
    """interactive=True for requests a user is waiting on (Ask AI Pulse, coverage comparison)."""
    from app.services.ai.heuristic import HeuristicProvider

    if settings.LLM_PROVIDER == "ollama":
        return OllamaProvider(interactive=interactive)
    if settings.LLM_PROVIDER in ("heuristic", "", "mock"):
        return HeuristicProvider()
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.LLM_PROVIDER}")


def get_fallback_provider() -> NewsAIProvider:
    from app.services.ai.heuristic import HeuristicProvider

    return HeuristicProvider()


async def with_fallback(call_name: str, primary: NewsAIProvider, fn, *args) -> LLMResult:
    """Run `fn(provider, *args)` on the primary provider; on a permanent failure use the heuristic provider.

    Transient errors are re-raised so background jobs can retry with backoff.
    """
    try:
        return await fn(primary, *args)
    except LLMTransientError:
        raise
    except LLMError as exc:
        logger.warning(json.dumps({"msg": "llm permanent failure, using fallback", "task": call_name, "error": str(exc)}))
        result = await fn(get_fallback_provider(), *args)
        result.is_fallback = True
        return result
