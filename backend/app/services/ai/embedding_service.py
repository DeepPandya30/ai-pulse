"""Embedding providers behind one interface.

- `local`: signed feature hashing of unigrams/bigrams (title weighted), L2-normalized. No API key, deterministic,
  good at lexical overlap, weaker on paraphrase.
- `ollama`: a local embedding model served by Ollama (default mxbai-embed-large, 1024-dim). Better at
  paraphrase; requires `ollama pull <model>`. Its output dimension must equal EMBEDDING_DIM.
"""

import hashlib
import math
import re
from abc import ABC, abstractmethod

import httpx

from app.core.config import settings
from app.services.ai.heuristic import STOPWORDS

_WORD = re.compile(r"[a-z0-9][a-z0-9'&-]*")


class EmbeddingError(Exception):
    pass


class EmbeddingProvider(ABC):
    model_name: str
    # Default cosine similarity above which two articles may describe the same event.
    default_story_threshold: float

    @abstractmethod
    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]: ...


class LocalHashEmbedding(EmbeddingProvider):
    model_name = "local-hash-v1"
    default_story_threshold = 0.45

    def __init__(self, dim: int) -> None:
        self.dim = dim

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        words = [w.strip("'-") for w in _WORD.findall(text.lower())]
        words = [w for w in words if w and w not in STOPWORDS and len(w) > 1]
        feats = words + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]
        for f in feats:
            h = hashlib.blake2b(f.encode(), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "little") % self.dim
            sign = 1.0 if h[4] & 1 else -1.0
            vec[idx] += sign * (1.0 + math.log(1 + len(f)) * 0.1)
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        return [self._vector(t) for t in texts]


class OllamaEmbedding(EmbeddingProvider):
    # mxbai-embed-large: same-event news pairs typically score above this; unrelated AI news well below.
    default_story_threshold = 0.80
    QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.model_name = f"ollama:{settings.OLLAMA_EMBED_MODEL}"
        self._transport = transport

    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        inputs = [f"{self.QUERY_PREFIX}{t}" if query else t for t in texts]
        try:
            async with httpx.AsyncClient(timeout=60, transport=self._transport) as client:
                resp = await client.post(
                    f"{settings.OLLAMA_URL.rstrip('/')}/api/embed",
                    json={"model": settings.OLLAMA_EMBED_MODEL, "input": inputs, "keep_alive": "30m"},
                )
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"Ollama embedding request failed: {exc}") from exc
        if resp.status_code != 200:
            raise EmbeddingError(f"Ollama embedding error {resp.status_code}: {resp.text[:200]}")
        vectors = resp.json().get("embeddings") or []
        if len(vectors) != len(texts) or any(len(v) != settings.EMBEDDING_DIM for v in vectors):
            raise EmbeddingError(
                f"{settings.OLLAMA_EMBED_MODEL} returned vectors of dimension "
                f"{len(vectors[0]) if vectors else 0}; EMBEDDING_DIM is {settings.EMBEDDING_DIM}"
            )
        return vectors


_provider: EmbeddingProvider | None = None


def get_embedding_provider() -> EmbeddingProvider:
    global _provider
    if _provider is None:
        if settings.EMBEDDING_PROVIDER == "ollama":
            _provider = OllamaEmbedding()
        elif settings.EMBEDDING_PROVIDER in ("local", "", "hash"):
            _provider = LocalHashEmbedding(settings.EMBEDDING_DIM)
        else:
            raise ValueError(f"Unknown EMBEDDING_PROVIDER: {settings.EMBEDDING_PROVIDER}")
    return _provider


def story_threshold() -> float:
    if settings.STORY_SIMILARITY_THRESHOLD is not None:
        return settings.STORY_SIMILARITY_THRESHOLD
    return get_embedding_provider().default_story_threshold


def article_embedding_text(title: str, description: str | None, keywords: list[str] | None, entities: list[dict] | None) -> str:
    ents = " ".join(e.get("name", "") for e in entities or [])
    return f"{title}. {title}. {description or ''} {' '.join(keywords or [])} {ents}".strip()
