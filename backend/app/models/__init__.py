"""SQLAlchemy ORM models. Importing this package registers every table on Base.metadata."""

from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.core.database import Base


def _now_col():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# --------------------------------------------------------------------------- users


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    profile_image: Mapped[str | None] = mapped_column(String(1024))
    role: Mapped[str] = mapped_column(String(20), default="user", server_default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Incremented on logout / password change so previously issued JWTs stop working.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = _now_col()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    preferences: Mapped["UserPreferences | None"] = relationship(back_populates="user", uselist=False)


class UserToken(Base):
    """Single-use tokens for email verification and password reset (stored hashed)."""

    __tablename__ = "user_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(30))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now_col()


class UserPreferences(Base):
    __tablename__ = "user_preferences"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    preferred_categories: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default="{}")
    preferred_languages: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default="{}")
    preferred_regions: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default="{}")
    notification_settings: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    personalization_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    user: Mapped[User] = relationship(back_populates="preferences")


# --------------------------------------------------------------------------- sources & articles


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    website_url: Mapped[str | None] = mapped_column(String(1024))
    feed_url: Mapped[str | None] = mapped_column(String(1024))
    # rss | sitemap | arxiv | hf_papers | hf_models | hf_trending | openrouter | github_search | x
    source_type: Mapped[str] = mapped_column(String(30), default="rss")
    # official | publication | research | researcher | newsletter | video | social | community | podcast | developer | registry
    kind: Mapped[str] = mapped_column(String(20), default="publication", server_default="publication", index=True)
    organization: Mapped[str | None] = mapped_column(String(120))
    person: Mapped[str | None] = mapped_column(String(120))
    # Editorial authority of the source (0-100), one input to the importance score.
    authority: Mapped[int] = mapped_column(Integer, default=50, server_default="50")
    fetch_interval_minutes: Mapped[int] = mapped_column(Integer, default=15, server_default="15")
    # Drop items that are not about AI (for general-purpose sources such as Hacker News or Lex Fridman).
    ai_filter: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    country: Mapped[str | None] = mapped_column(String(8))
    language: Mapped[str] = mapped_column(String(8), default="en", server_default="en")
    # Provider-specific options, e.g. {"query": "...", "category": "..."} for news APIs.
    config: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(30))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now_col()

    __table_args__ = (UniqueConstraint("source_type", "feed_url", name="uq_sources_type_feed"),)


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str | None] = mapped_column(String(1024))
    title: Mapped[str] = mapped_column(Text)
    title_normalized: Mapped[str] = mapped_column(Text, index=True)
    original_url: Mapped[str] = mapped_column(String(2048))
    canonical_url: Mapped[str] = mapped_column(String(2048), unique=True)
    author: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    # Only text the provider supplied in its feed/API payload. We do not scrape full articles.
    extracted_content: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(2048))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # True when the provider gave no publication date and we fell back to the fetch time.
    published_at_estimated: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    fetched_at: Mapped[datetime] = _now_col()
    language: Mapped[str] = mapped_column(String(8), default="en", server_default="en")
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    # announcement | news | paper | model_release | tool_update | repository | video | social_post | podcast |
    # discussion | newsletter | analysis
    content_type: Mapped[str] = mapped_column(String(20), default="news", server_default="news", index=True)
    # True when the publisher is the organization the news is about (an official announcement).
    is_primary_source: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Upvotes / points / stars reported by the platform at fetch time.
    engagement: Mapped[int | None] = mapped_column(Integer)
    # Extra provider data (authors, arXiv id, repo stats, video id...).
    extra: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # fetched | analyzed | embedded | ranked | clustered | done
    processing_stage: Mapped[str] = mapped_column(String(20), default="fetched", server_default="fetched")
    # pending | processing | processed | failed
    processing_status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending", index=True)
    processing_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    processing_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now_col()
    search_vector = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(title, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(description, '')), 'B')",
            persisted=True,
        ),
    )

    source: Mapped[Source] = relationship(lazy="joined")
    ai: Mapped["ArticleAIMetadata | None"] = relationship(back_populates="article", uselist=False, lazy="selectin")
    categories: Mapped[list["ArticleCategory"]] = relationship(lazy="selectin", cascade="all, delete-orphan")
    story_link: Mapped["StoryArticle | None"] = relationship(uselist=False, lazy="selectin")

    __table_args__ = (
        Index("ix_articles_search_vector", "search_vector", postgresql_using="gin"),
        Index("ix_articles_source_external", "source_id", "external_id"),
    )


class ArticleAIMetadata(Base):
    __tablename__ = "article_metadata"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), unique=True)
    short_summary: Mapped[str] = mapped_column(Text)
    medium_summary: Mapped[str] = mapped_column(Text)
    detailed_summary: Mapped[str] = mapped_column(Text)
    key_takeaways: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    sentiment: Mapped[str] = mapped_column(String(20))
    importance_score: Mapped[int] = mapped_column(Integer, index=True)
    importance_reason: Mapped[str] = mapped_column(Text)
    # {"significance": .., "authority": .., "originality": .., "engagement": .., "corroboration": .., "recency": ..}
    importance_components: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # official_announcement | third_party_report | research_finding | marketing_claim | opinion | rumor
    claim_type: Mapped[str] = mapped_column(String(30), default="third_party_report", server_default="third_party_report")
    keywords: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    # [{"name": "...", "type": "person|company|..."}]
    entities: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    ai_model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(30))
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    processed_at: Mapped[datetime] = _now_col()

    article: Mapped[Article] = relationship(back_populates="ai")

    __table_args__ = (Index("ix_ai_entities", "entities", postgresql_using="gin"),)


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str | None] = mapped_column(Text)


class ArticleCategory(Base):
    __tablename__ = "article_categories"

    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True, index=True)
    confidence_score: Mapped[float] = mapped_column(Float, default=1.0)

    category: Mapped[Category] = relationship(lazy="joined")


class ArticleEmbedding(Base):
    __tablename__ = "article_embeddings"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), unique=True)
    embedding = mapped_column(Vector(settings.EMBEDDING_DIM))
    model_name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = _now_col()

    __table_args__ = (
        Index(
            "ix_article_embeddings_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


# --------------------------------------------------------------------------- AI ecosystem


class EntityRecord(Base):
    """Normalized entity: an organization, researcher, model, tool, chip, dataset, benchmark, policy..."""

    __tablename__ = "entities"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(220), unique=True)
    # organization | person | model | tool | product | chip | dataset | benchmark | country | policy | other
    type: Mapped[str] = mapped_column(String(30), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(String(1024))
    mention_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = _now_col()


class ArticleEntity(Base):
    __tablename__ = "article_entities"

    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), primary_key=True, index=True)

    entity: Mapped[EntityRecord] = relationship(lazy="joined")


class ResearchPaper(Base):
    __tablename__ = "research_papers"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), unique=True)
    arxiv_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    title: Mapped[str] = mapped_column(Text)
    authors: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    abstract: Mapped[str] = mapped_column(Text)
    primary_category: Mapped[str | None] = mapped_column(String(40))
    categories: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    paper_url: Mapped[str] = mapped_column(String(1024))
    pdf_url: Mapped[str | None] = mapped_column(String(1024))
    code_url: Mapped[str | None] = mapped_column(String(1024))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    upvotes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # {"research_problem", "methodology", "main_findings", "limitations", "practical_applications",
    #  "beginner_explanation"}; null until a local LLM has analyzed the abstract.
    analysis: Mapped[dict | None] = mapped_column(JSONB)
    analysis_model: Mapped[str | None] = mapped_column(String(100))
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now_col()

    article: Mapped[Article] = relationship(lazy="joined")


class AIModel(Base):
    """A model (e.g. "Qwen4 35B A3B"). Specs come from registries (OpenRouter, Hugging Face) or official posts."""

    __tablename__ = "models"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    developer: Mapped[str] = mapped_column(String(120), index=True)
    family: Mapped[str | None] = mapped_column(String(120), index=True)
    # llm | multimodal | image | video | audio | embedding | code | other
    model_type: Mapped[str] = mapped_column(String(30), default="llm")
    description: Mapped[str | None] = mapped_column(Text)
    open_weight: Mapped[bool | None] = mapped_column(Boolean)
    license: Mapped[str | None] = mapped_column(String(100))
    parameter_count: Mapped[int | None] = mapped_column(BigInteger)
    context_window: Mapped[int | None] = mapped_column(Integer)
    input_modalities: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    output_modalities: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    api_available: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # {"prompt_per_mtok": .., "completion_per_mtok": ..} as listed by a public registry
    pricing: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    docs_url: Mapped[str | None] = mapped_column(String(1024))
    hf_id: Mapped[str | None] = mapped_column(String(200), unique=True)
    openrouter_id: Mapped[str | None] = mapped_column(String(200), unique=True)
    downloads: Mapped[int | None] = mapped_column(BigInteger)
    likes: Mapped[int | None] = mapped_column(Integer)
    released_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # Hash of the registry payload so unchanged records are not reprocessed.
    data_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _now_col()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    releases: Mapped[list["ModelRelease"]] = relationship(
        back_populates="model", lazy="selectin", order_by="ModelRelease.released_at.desc()", foreign_keys="ModelRelease.model_id"
    )


class ModelRelease(Base):
    __tablename__ = "model_releases"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), index=True)
    released_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # official (developer's own announcement) | registry (OpenRouter / Hugging Face listing) | reported (press)
    spec_source: Mapped[str] = mapped_column(String(20))
    source_name: Mapped[str] = mapped_column(String(200))
    source_url: Mapped[str] = mapped_column(String(2048))
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="SET NULL"))
    # [{"name": "MMLU", "score": "88.1", "reported_by": "official|independent", "source_url": "..."}]
    benchmarks: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    previous_model_id: Mapped[int | None] = mapped_column(ForeignKey("models.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now_col()

    model: Mapped[AIModel] = relationship(back_populates="releases", foreign_keys=[model_id])

    __table_args__ = (UniqueConstraint("model_id", "source_url", name="uq_model_release_source"),)


class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[int] = mapped_column(primary_key=True)
    # github | huggingface
    platform: Mapped[str] = mapped_column(String(20))
    # code | model | dataset
    kind: Mapped[str] = mapped_column(String(20), default="code")
    full_name: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str] = mapped_column(String(1024))
    language: Mapped[str | None] = mapped_column(String(60))
    license: Mapped[str | None] = mapped_column(String(100))
    topics: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    stars: Mapped[int] = mapped_column(Integer, default=0)
    forks: Mapped[int] = mapped_column(Integer, default=0)
    downloads: Mapped[int | None] = mapped_column(BigInteger)
    repo_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = _now_col()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("platform", "full_name", name="uq_repo_platform_name"),)


class RepositorySnapshot(Base):
    __tablename__ = "repository_snapshots"

    repository_id: Mapped[int] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    stars: Mapped[int] = mapped_column(Integer)
    forks: Mapped[int] = mapped_column(Integer)


class DailyBriefing(Base):
    __tablename__ = "daily_briefings"

    id: Mapped[int] = mapped_column(primary_key=True)
    briefing_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    edition: Mapped[str] = mapped_column(String(10))
    # generating | ready | failed
    status: Mapped[str] = mapped_column(String(20), default="generating")
    content: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    ai_model: Mapped[str | None] = mapped_column(String(100))
    error: Mapped[str | None] = mapped_column(Text)
    generated_at: Mapped[datetime] = _now_col()

    __table_args__ = (UniqueConstraint("briefing_date", "edition", name="uq_briefing_date_edition"),)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # model_release | announcement | paper | open_source | funding | followed
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    story_id: Mapped[int | None] = mapped_column(ForeignKey("stories.id", ondelete="SET NULL"))
    importance: Mapped[int] = mapped_column(Integer, default=0)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    __table_args__ = (UniqueConstraint("user_id", "article_id", name="uq_notification_user_article"),)


class TrendSnapshot(Base):
    __tablename__ = "trend_snapshots"

    day: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), primary_key=True, index=True)
    mentions: Mapped[int] = mapped_column(Integer, default=0)
    source_count: Mapped[int] = mapped_column(Integer, default=0)
    paper_count: Mapped[int] = mapped_column(Integer, default=0)
    official_count: Mapped[int] = mapped_column(Integer, default=0)


# --------------------------------------------------------------------------- stories


class Story(Base):
    """A group of articles from (ideally different) publishers covering the same underlying event."""

    __tablename__ = "stories"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    importance_score: Mapped[int] = mapped_column(Integer, default=0, index=True)
    first_published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    article_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    source_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    comparison: Mapped[dict | None] = mapped_column(JSONB)
    comparison_model: Mapped[str | None] = mapped_column(String(100))
    comparison_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now_col()


class StoryArticle(Base):
    __tablename__ = "story_articles"

    story_id: Mapped[int] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"), primary_key=True, index=True)
    # An article belongs to at most one story.
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True, unique=True)
    relationship_confidence: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = _now_col()


# --------------------------------------------------------------------------- user activity


class Bookmark(Base):
    __tablename__ = "bookmarks"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = _now_col()

    __table_args__ = (UniqueConstraint("user_id", "article_id", name="uq_bookmark_user_article"),)


class Collection(Base):
    __tablename__ = "collections"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = _now_col()

    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_collection_user_name"),)


class CollectionItem(Base):
    __tablename__ = "collection_items"

    collection_id: Mapped[int] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = _now_col()


class ReadingHistory(Base):
    __tablename__ = "reading_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    read_at: Mapped[datetime] = _now_col()
    reading_duration: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    __table_args__ = (UniqueConstraint("user_id", "article_id", name="uq_history_user_article"),)


class FollowedEntity(Base):
    __tablename__ = "followed_entities"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # person | company | organization | country | city | product | financial_instrument | event | topic
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_name: Mapped[str] = mapped_column(String(200))
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = _now_col()

    __table_args__ = (UniqueConstraint("user_id", "entity_type", "entity_name", name="uq_follow"),)


# --------------------------------------------------------------------------- operations


class IngestionLog(Base):
    __tablename__ = "ingestion_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"), index=True)
    started_at: Mapped[datetime] = _now_col()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="running")
    fetched_count: Mapped[int] = mapped_column(Integer, default=0)
    new_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    invalid_count: Mapped[int] = mapped_column(Integer, default=0)
    # Items dropped by the AI-relevance filter (general-purpose sources).
    filtered_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    not_modified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    error: Mapped[str | None] = mapped_column(Text)


class ProcessingLog(Base):
    """One row per AI operation: model, prompt version, latency, token usage, cost, status, error."""

    __tablename__ = "processing_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="SET NULL"), index=True)
    story_id: Mapped[int | None] = mapped_column(ForeignKey("stories.id", ondelete="SET NULL"))
    task: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(20))
    ai_model: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(30))
    processing_ms: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class DuplicateRecord(Base):
    """Incoming items that were rejected as duplicates of an existing article (for admin review)."""

    __tablename__ = "duplicate_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    existing_article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"))
    incoming_url: Mapped[str] = mapped_column(String(2048))
    incoming_title: Mapped[str] = mapped_column(Text)
    # canonical_url | content_hash | title
    reason: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(80))
    details: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


__all__ = [
    "TrendSnapshot",
    "ResearchPaper",
    "RepositorySnapshot",
    "Repository",
    "Notification",
    "ModelRelease",
    "EntityRecord",
    "DailyBriefing",
    "ArticleEntity",
    "AIModel",
    "Article",
    "ArticleAIMetadata",
    "ArticleCategory",
    "ArticleEmbedding",
    "AuditLog",
    "Bookmark",
    "Category",
    "Collection",
    "CollectionItem",
    "DuplicateRecord",
    "FollowedEntity",
    "IngestionLog",
    "ProcessingLog",
    "ReadingHistory",
    "Source",
    "Story",
    "StoryArticle",
    "User",
    "UserPreferences",
    "UserToken",
]
