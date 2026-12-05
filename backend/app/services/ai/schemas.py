"""Structured output contracts for every AI task. All model output is validated against these."""

from typing import Literal

from pydantic import BaseModel, Field

# AI-ecosystem taxonomy. Content type (paper, video, release...) is a separate dimension on the article.
CATEGORY_SLUGS = (
    "llms", "model-releases", "research", "reasoning", "agents", "developer-tools", "open-source", "multimodal",
    "robotics", "reinforcement-learning", "infrastructure", "business", "products", "policy", "safety", "security",
)
CategorySlug = Literal[
    "llms", "model-releases", "research", "reasoning", "agents", "developer-tools", "open-source", "multimodal",
    "robotics", "reinforcement-learning", "infrastructure", "business", "products", "policy", "safety", "security",
]
EntityType = Literal[
    "organization", "person", "model", "tool", "product", "chip", "dataset", "benchmark", "country", "policy", "other",
]
Sentiment = Literal["positive", "negative", "neutral", "mixed"]
ClaimType = Literal[
    "official_announcement", "third_party_report", "research_finding", "marketing_claim", "opinion", "rumor",
]


class CategoryAssignment(BaseModel):
    slug: CategorySlug
    confidence: float = Field(description="0.0-1.0")


class Entity(BaseModel):
    name: str
    type: EntityType


class ArticleAnalysis(BaseModel):
    short_summary: str = Field(description="30-50 words")
    medium_summary: str = Field(description="80-120 words, or shorter if the source text is short")
    detailed_summary: str = Field(description="150-200 words, or shorter if the source text is short")
    key_takeaways: list[str] = Field(description="2-5 takeaways, each stated in the source text")
    categories: list[CategoryAssignment] = Field(description="1-3 topics")
    entities: list[Entity]
    keywords: list[str] = Field(description="5-10 keywords")
    sentiment: Sentiment
    claim_type: ClaimType
    importance_score: int = Field(description="0-100 technical and industry significance")
    importance_reason: str = Field(description="One sentence")


class PaperAnalysis(BaseModel):
    research_problem: str
    methodology: str
    main_findings: str
    limitations: str = Field(description="Limitations stated in the abstract, or 'Not stated in the abstract.'")
    practical_applications: str
    beginner_explanation: str = Field(description="2-4 sentences for a non-expert")


class SharedFact(BaseModel):
    statement: str
    article_ids: list[int] = Field(description="IDs of every article that reports this fact")


class SingleSourceClaim(BaseModel):
    statement: str
    article_id: int
    attribution: str = Field(description="Who makes the claim, e.g. 'according to the company'")


class Emphasis(BaseModel):
    article_id: int
    focus: str = Field(description="What this article's coverage emphasizes")


class ClaimPosition(BaseModel):
    article_id: int
    claim: str


class ConflictingClaim(BaseModel):
    topic: str
    positions: list[ClaimPosition]


class Opinion(BaseModel):
    statement: str
    article_id: int


class StoryComparison(BaseModel):
    story_title: str = Field(description="Neutral, non-clickbait headline for the event")
    event_summary: str = Field(description="60-120 word neutral summary of what all coverage agrees on")
    shared_facts: list[SharedFact]
    single_source_claims: list[SingleSourceClaim]
    emphasis: list[Emphasis]
    conflicting_claims: list[ConflictingClaim]
    opinions: list[Opinion]
    uncertainties: list[str]
    missing_information: list[str]


class AnswerPoint(BaseModel):
    text: str
    sources: list[int] = Field(description="Source numbers [n] that support this point")


class AssistantAnswer(BaseModel):
    insufficient_information: bool
    summary: str = Field(description="2-4 sentence overview with [n] citations")
    points: list[AnswerPoint]
    follow_up_questions: list[str]


class CitedNote(BaseModel):
    text: str
    sources: list[int] = Field(description="Item numbers [n] that support this note")


class BriefingNarrative(BaseModel):
    what_matters: list[CitedNote] = Field(description="2-4 notes on why today's top items matter")
    watch_next: list[CitedNote] = Field(description="1-3 things to watch, grounded in the items")
