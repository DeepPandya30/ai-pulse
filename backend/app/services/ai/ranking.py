"""Importance ranking (0-100): how much an item matters to someone following AI. Never a measure of truth.

Combines the analyzer's significance estimate with signals that don't need a language model:

| component      | weight | source                                                                    |
|----------------|--------|---------------------------------------------------------------------------|
| significance   | 0.45   | technical/industry significance from the analyzer (LLM or heuristic)      |
| authority      | 0.15   | editorial authority of the source (configured per source)                 |
| originality    | 0.10   | primary source (the organization itself) or first report of the story    |
| engagement     | 0.15   | platform signals: HN points, paper upvotes, GitHub stars (log-scaled)     |
| corroboration  | 0.15   | number of independent sources covering the same story                     |

Absent signals (no platform engagement, a single source so far) count as neutral-low rather than being
dropped, so a routine update from a high-authority source can't rank highly on authority alone.
Recency is applied at query time (time windows and decay in feeds), so stored scores don't go stale.
"""

import math
from dataclasses import dataclass

WEIGHTS = {"significance": 0.45, "authority": 0.15, "originality": 0.10, "engagement": 0.15, "corroboration": 0.15}

# Engagement level at which each platform's signal is "strong" (maps to ~80/100).
_ENGAGEMENT_SCALE = {"paper": 40, "discussion": 300, "repository": 2000, "video": 50_000, "social_post": 200}


@dataclass
class RankInput:
    significance: int
    authority: int
    is_primary_source: bool
    is_first_in_story: bool
    engagement: int | None
    content_type: str
    source_count: int


def engagement_score(content_type: str, engagement: int | None) -> float:
    if not engagement or engagement <= 0:
        return 0.0
    scale = _ENGAGEMENT_SCALE.get(content_type, 300)
    return min(100.0, 80.0 * math.log1p(engagement) / math.log1p(scale))


NEUTRAL_ENGAGEMENT = 30.0


def corroboration_score(source_count: int) -> float:
    return {0: 20.0, 1: 20.0, 2: 55.0, 3: 75.0, 4: 88.0}.get(source_count, 100.0)


def rank(inp: RankInput) -> tuple[int, dict, str]:
    comps = {
        "significance": float(max(0, min(100, inp.significance))),
        "authority": float(max(0, min(100, inp.authority))),
        "originality": 100.0 if inp.is_primary_source else (60.0 if inp.is_first_in_story else 30.0),
        "engagement": round(engagement_score(inp.content_type, inp.engagement), 1) if inp.engagement else NEUTRAL_ENGAGEMENT,
        "corroboration": corroboration_score(inp.source_count),
    }
    score = round(sum(comps[k] * w for k, w in WEIGHTS.items()))
    return max(0, min(100, score)), comps, _explain(inp, comps)


def _explain(inp: RankInput, comps: dict) -> str:
    parts = []
    if comps["significance"] >= 60:
        parts.append("high technical/industry significance")
    if inp.is_primary_source:
        parts.append("official source")
    if inp.source_count >= 2:
        parts.append(f"reported by {inp.source_count} independent sources")
    if inp.engagement and comps["engagement"] >= 50:
        label = {"paper": "upvotes", "discussion": "points", "repository": "stars", "video": "views"}.get(inp.content_type, "engagement")
        parts.append(f"strong community signal ({inp.engagement:,} {label})")
    if comps["authority"] >= 80 and not inp.is_primary_source:
        parts.append("high-authority publication")
    return ("Ranked for: " + ", ".join(parts) + ".") if parts else "Routine update with limited corroboration so far."
