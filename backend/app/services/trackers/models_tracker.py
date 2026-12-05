"""Model release tracker.

Specs come from public registries and are labelled as such (`spec_source="registry"`):
- OpenRouter's public model list: API availability, context window, modalities, list pricing, open-weight flag.
- Hugging Face model API for tracked developer orgs: license, parameter count, task, downloads, likes.
Benchmarks are never taken from registries; they are attached only from official announcements or reports,
and tagged with who reported them.
"""

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import consume_provider_quota
from app.models import AIModel, IngestionLog, ModelRelease, Source
from app.services.ai.entity_store import slugify
from app.services.ingestion.fetchers import RawItem
from app.services.trackers.http import get_json

# Quantized / converted variants are stored but never announced as releases.
_VARIANT_RE = re.compile(r"(gguf|awq|gptq|fp8|fp4|int4|int8|mlx|bnb|exl2|-4bit|-8bit|onnx|quantized)", re.I)
_PIPELINE_TYPE = {
    "text-generation": "llm", "image-text-to-text": "multimodal", "any-to-any": "multimodal",
    "text-to-image": "image", "image-to-image": "image", "text-to-video": "video", "image-to-video": "video",
    "automatic-speech-recognition": "audio", "text-to-speech": "audio", "text-to-audio": "audio",
    "feature-extraction": "embedding", "sentence-similarity": "embedding",
}
ANNOUNCE_WINDOW = timedelta(days=14)


def _hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def family_of(name: str) -> str:
    """Model family used to find the previous version, e.g. 'Qwen4 35B A3B' -> 'qwen', 'Claude Opus 5.5' -> 'claude opus'."""
    words = re.sub(r"[-_/]", " ", name).split()
    fam = []
    for w in words:
        alpha = re.match(r"[A-Za-z]+", w)
        if not alpha:
            break
        fam.append(alpha.group(0).lower())
        if alpha.group(0) != w or len(fam) == 2:
            break
    return " ".join(fam) or name.lower()


async def _previous_model(session: AsyncSession, model: AIModel) -> AIModel | None:
    return (
        await session.execute(
            select(AIModel)
            .where(AIModel.developer == model.developer, AIModel.family == model.family, AIModel.id != model.id,
                   AIModel.released_at < model.released_at)
            .order_by(AIModel.released_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _upsert(session: AsyncSession, *, match: list, values: dict) -> tuple[AIModel, bool, bool]:
    """Returns (model, created, changed). Safe when two trackers discover the same model concurrently."""
    digest = _hash(values)
    existing = (await session.execute(select(AIModel).where(or_(*match)).limit(1))).scalar_one_or_none()
    if existing is None:
        try:
            async with session.begin_nested():
                model = AIModel(**values, data_hash=digest)
                session.add(model)
            return model, True, True
        except IntegrityError:
            # Another tracker inserted it first (same hf_id / openrouter_id / slug): merge into that row.
            alt = [AIModel.slug == values["slug"]] + [
                getattr(AIModel, k) == values[k] for k in ("hf_id", "openrouter_id") if values.get(k)
            ]
            existing = (await session.execute(select(AIModel).where(or_(*alt)).limit(1))).scalar_one()
    if existing.data_hash == digest:
        return existing, False, False
    for k, v in values.items():
        # Merge registries: never blank out a field another registry filled in.
        if v not in (None, [], {}, "") and k not in ("slug", "released_at"):
            setattr(existing, k, v)
    existing.data_hash = digest
    return existing, False, True


async def _record_release(session: AsyncSession, model: AIModel, source_name: str, url: str) -> None:
    exists = (
        await session.execute(select(ModelRelease.id).where(ModelRelease.model_id == model.id, ModelRelease.source_url == url))
    ).scalar_one_or_none()
    if exists:
        return
    prev = await _previous_model(session, model)
    session.add(
        ModelRelease(
            model_id=model.id, released_at=model.released_at, spec_source="registry", source_name=source_name,
            source_url=url, previous_model_id=prev.id if prev else None,
        )
    )


def _spec_line(m: AIModel) -> str:
    bits = []
    if m.parameter_count:
        bits.append(f"{m.parameter_count / 1e9:.1f}B parameters")
    if m.context_window:
        bits.append(f"{m.context_window:,}-token context window")
    if m.input_modalities:
        bits.append("inputs: " + ", ".join(m.input_modalities))
    if m.license:
        bits.append(f"license: {m.license}")
    if m.open_weight is not None:
        bits.append("open weights" if m.open_weight else "API-only (closed weights)")
    return "; ".join(bits)


async def _announce(session: AsyncSession, source: Source, log_row: IngestionLog, items: list[RawItem]) -> list[int]:
    from app.services.ingestion.service import store_items

    log_row.fetched_count += len(items)
    return await store_items(session, source, items, log_row) if items else []


async def sync_openrouter(session: AsyncSession, source: Source, log_row: IngestionLog) -> list[int]:
    data = (await get_json("https://openrouter.ai/api/v1/models"))["data"]
    now = datetime.now(UTC)
    announce: list[RawItem] = []
    for m in data:
        if ":" in m["id"]:  # ":free", ":beta" variants of an existing model
            continue
        dev_label, _, short = (m.get("name") or m["id"]).partition(": ")
        name = short or dev_label
        developer = dev_label if short else m["id"].split("/")[0]
        released = datetime.fromtimestamp(int(m.get("created") or 0), UTC)
        arch = m.get("architecture") or {}
        pricing = m.get("pricing") or {}

        def per_mtok(v):
            try:
                return round(float(v) * 1_000_000, 4)
            except (TypeError, ValueError):
                return None

        inputs = arch.get("input_modalities") or []
        values = {
            "slug": slugify(m.get("hugging_face_id") or m["id"]),
            "name": name,
            "developer": developer,
            "family": family_of(name),
            "model_type": "multimodal" if len(inputs) > 1 else "llm",
            "description": (m.get("description") or "")[:2000] or None,
            "open_weight": m.get("is_open_weight"),
            "context_window": m.get("context_length"),
            "input_modalities": inputs,
            "output_modalities": arch.get("output_modalities") or [],
            "api_available": True,
            "pricing": {"prompt_per_mtok": per_mtok(pricing.get("prompt")), "completion_per_mtok": per_mtok(pricing.get("completion"))},
            "openrouter_id": m["id"],
            "hf_id": m.get("hugging_face_id") or None,
            "released_at": released,
        }
        match = [AIModel.openrouter_id == m["id"]] + ([AIModel.hf_id == values["hf_id"]] if values["hf_id"] else [])
        model, created, _ = await _upsert(session, match=match, values=values)
        url = f"https://openrouter.ai/{m['id']}"
        await _record_release(session, model, "OpenRouter", url)
        if created and now - released <= ANNOUNCE_WINDOW:
            announce.append(
                RawItem(
                    title=f"{developer}: {name} released",
                    url=url,
                    external_id=f"openrouter:{m['id']}",
                    description=f"{(m.get('description') or '').strip()} Registry details: {_spec_line(model)}.".strip(),
                    published_at=released,
                    content_type="model_release",
                    extra={"model_slug": model.slug, "registry": "openrouter"},
                )
            )
    await session.flush()
    return await _announce(session, source, log_row, announce)


async def sync_hf_models(session: AsyncSession, source: Source, log_row: IngestionLog) -> list[int]:
    cfg = source.config or {}
    now = datetime.now(UTC)
    announce: list[RawItem] = []
    params = [("sort", "createdAt"), ("direction", "-1"), ("limit", str(cfg.get("per_org", 10)))] + [
        ("expand[]", f) for f in ("safetensors", "cardData", "pipeline_tag", "createdAt", "likes", "downloads", "tags")
    ]
    for org in cfg.get("authors", []):
        if not consume_provider_quota("huggingface"):
            break
        rows = await get_json("https://huggingface.co/api/models", params=params + [("author", org)])
        for r in rows:
            hf_id = r["id"]
            card = r.get("cardData") or {}
            license_ = card.get("license") or next((t.split(":", 1)[1] for t in r.get("tags", []) if t.startswith("license:")), None)
            released = datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00")) if r.get("createdAt") else now
            name = hf_id.split("/", 1)[1]
            values = {
                "slug": slugify(hf_id),
                "name": name,
                "developer": cfg.get("developer_names", {}).get(org, org),
                "family": family_of(name),
                "model_type": _PIPELINE_TYPE.get(r.get("pipeline_tag") or "", "other"),
                "open_weight": True,
                "license": str(license_)[:100] if license_ else None,
                "parameter_count": (r.get("safetensors") or {}).get("total"),
                "hf_id": hf_id,
                "downloads": r.get("downloads"),
                "likes": r.get("likes"),
                "docs_url": f"https://huggingface.co/{hf_id}",
                "released_at": released,
            }
            model, created, _ = await _upsert(session, match=[AIModel.hf_id == hf_id], values=values)
            url = f"https://huggingface.co/{hf_id}"
            await _record_release(session, model, "Hugging Face", url)
            if created and now - released <= ANNOUNCE_WINDOW and not _VARIANT_RE.search(hf_id):
                announce.append(
                    RawItem(
                        title=f"{values['developer']} releases {name} on Hugging Face",
                        url=url,
                        external_id=f"hf:{hf_id}",
                        description=f"{values['developer']} published the open-weight model {name}. Registry details: {_spec_line(model)}.",
                        published_at=released,
                        content_type="model_release",
                        engagement=r.get("likes"),
                        extra={"model_slug": model.slug, "registry": "huggingface"},
                    )
                )
    await session.flush()
    return await _announce(session, source, log_row, announce)
