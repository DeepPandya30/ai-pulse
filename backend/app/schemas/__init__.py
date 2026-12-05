"""API request/response schemas."""

from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, field_validator

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    limit: int
    offset: int
    has_more: bool


class Message(BaseModel):
    message: str


# ------------------------------------------------------------------ auth / users


def _strong_password(v: str) -> str:
    if v.isalpha() or v.isdigit():
        raise ValueError("Password must contain both letters and numbers or symbols")
    return v


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    _check_password = field_validator("password")(classmethod(lambda cls, v: _strong_password(v)))


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class ForgotPasswordIn(BaseModel):
    email: EmailStr


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=8, max_length=128)

    _check_password = field_validator("password")(classmethod(lambda cls, v: _strong_password(v)))


class VerifyEmailIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: str
    profile_image: str | None
    email_verified: bool
    created_at: datetime


class AuthOut(BaseModel):
    user: UserOut
    access_token: str
    token_type: str = "bearer"


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    profile_image: HttpUrl | None = None


class PreferencesOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    preferred_categories: list[str]
    preferred_languages: list[str]
    preferred_regions: list[str]
    notification_settings: dict
    personalization_enabled: bool


class PreferencesUpdate(BaseModel):
    preferred_categories: list[str] | None = Field(default=None, max_length=20)
    preferred_languages: list[str] | None = Field(default=None, max_length=10)
    preferred_regions: list[str] | None = Field(default=None, max_length=20)
    notification_settings: dict | None = None
    personalization_enabled: bool | None = None
    reset: bool = False


# ------------------------------------------------------------------ articles


class SourceBrief(BaseModel):
    id: int
    name: str
    website_url: str | None
    country: str | None
    kind: str = "publication"
    organization: str | None = None
    person: str | None = None


class CategoryBrief(BaseModel):
    slug: str
    name: str
    confidence: float | None = None


class StoryBrief(BaseModel):
    id: int
    title: str
    article_count: int
    source_count: int


class ArticleCard(BaseModel):
    id: int
    title: str
    source: SourceBrief
    original_url: str
    image_url: str | None
    author: str | None
    published_at: datetime
    published_at_estimated: bool
    description: str | None
    short_summary: str | None
    ai_generated_summary: bool
    categories: list[CategoryBrief]
    importance_score: int | None
    sentiment: str | None
    reading_time_minutes: int
    story_id: int | None
    is_bookmarked: bool = False
    reasons: list[str] | None = None
    # announcement | news | paper | model_release | tool_update | repository | video | social_post | podcast | ...
    content_type: str = "news"
    # official_announcement | third_party_report | research_finding | marketing_claim | opinion | rumor
    claim_type: str | None = None
    is_primary_source: bool = False
    engagement: int | None = None
    # Platform extras: video_id, audio_url, discussion_url, hf_url, pdf_url, code_url, authors, model_slug ...
    media: dict = {}


class EntityOut(BaseModel):
    name: str
    type: str


class ArticleDetail(ArticleCard):
    medium_summary: str | None
    detailed_summary: str | None
    key_takeaways: list[str]
    entities: list[EntityOut]
    keywords: list[str]
    importance_reason: str | None
    ai_model: str | None
    ai_is_fallback: bool
    processed_at: datetime | None
    processing_status: str
    story: StoryBrief | None


class StoryOut(BaseModel):
    id: int
    title: str
    summary: str | None
    importance_score: int
    first_published_at: datetime
    last_updated_at: datetime
    article_count: int
    source_count: int
    articles: list[ArticleCard] = []


class TimelineEntry(BaseModel):
    published_at: datetime
    article_id: int
    title: str
    publisher: str
    summary: str | None
    url: str


class StoryDetail(StoryOut):
    timeline: list[TimelineEntry]
    comparison: dict | None


# ------------------------------------------------------------------ search / ai


class SemanticSearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    category: str | None = None
    source_ids: list[int] = Field(default_factory=list, max_length=50)
    date_from: datetime | None = None
    date_to: datetime | None = None
    entity: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=20, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=1000)


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    category: str | None = None
    date_from: datetime | None = None


class SummarizeIn(BaseModel):
    article_id: int
    force: bool = False


# ------------------------------------------------------------------ bookmarks / follows / history


class BookmarkIn(BaseModel):
    article_id: int
    collection_id: int | None = None


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class CollectionOut(BaseModel):
    id: int
    name: str
    created_at: datetime
    article_count: int


class HistoryIn(BaseModel):
    article_id: int
    reading_duration: int = Field(default=0, ge=0, le=86400)


EntityTypeIn = Literal[
    "organization", "person", "model", "tool", "product", "chip", "dataset", "benchmark", "country", "policy",
    "topic", "other",
]


class FollowIn(BaseModel):
    entity_type: EntityTypeIn
    entity_name: str = Field(min_length=1, max_length=200)


class FollowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    entity_type: str
    entity_name: str
    created_at: datetime


# ------------------------------------------------------------------ admin


SourceType = Literal[
    "rss", "sitemap", "arxiv", "hf_papers", "hf_models", "hf_trending", "openrouter", "github_search", "x",
    "newsapi", "gnews", "guardian",
    # Convenience types resolved to RSS on creation: a YouTube @handle/channel URL or a Bluesky handle.
    "youtube", "bluesky",
]
SourceKind = Literal[
    "official", "publication", "research", "researcher", "newsletter", "video", "social", "community", "podcast",
    "developer", "registry",
]


class SourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    website_url: HttpUrl | None = None
    feed_url: HttpUrl | None = None
    source_type: SourceType = "rss"
    # For youtube/bluesky: the @handle or channel URL to resolve.
    handle: str | None = Field(default=None, max_length=300)
    kind: SourceKind = "publication"
    organization: str | None = Field(default=None, max_length=120)
    person: str | None = Field(default=None, max_length=120)
    authority: int = Field(default=50, ge=0, le=100)
    fetch_interval_minutes: int = Field(default=15, ge=5, le=10080)
    ai_filter: bool = False
    country: str | None = Field(default=None, max_length=8)
    language: str = Field(default="en", max_length=8)
    config: dict = Field(default_factory=dict)
    is_active: bool = True


class SourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    website_url: HttpUrl | None = None
    feed_url: HttpUrl | None = None
    country: str | None = Field(default=None, max_length=8)
    language: str | None = Field(default=None, max_length=8)
    config: dict | None = None
    is_active: bool | None = None
    kind: SourceKind | None = None
    organization: str | None = Field(default=None, max_length=120)
    person: str | None = Field(default=None, max_length=120)
    authority: int | None = Field(default=None, ge=0, le=100)
    fetch_interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    ai_filter: bool | None = None


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    website_url: str | None
    feed_url: str | None
    source_type: str
    kind: str
    organization: str | None
    person: str | None
    authority: int
    fetch_interval_minutes: int
    ai_filter: bool
    country: str | None
    language: str
    config: dict
    is_active: bool
    last_fetched_at: datetime | None
    last_status: str | None
    last_error: str | None
    created_at: datetime


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9-]+$")
    description: str | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    slug: str
    description: str | None
