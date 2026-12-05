# Database

PostgreSQL 16 with the `vector` extension. The schema is created by Alembic (`backend/migrations/versions/20261204_0001_initial_schema.py`). All timestamps are `timestamptz` in UTC.

## Content

| Table | Purpose / key columns |
|---|---|
| `sources` | `source_type` (rss, sitemap, arxiv, hf_papers, hf_models, hf_trending, openrouter, github_search, x, newsapi, gnews, guardian), `kind` (official, publication, research, researcher, newsletter, video, social, community, podcast, developer, registry), `organization`, `person`, `authority` 0–100, `fetch_interval_minutes`, `ai_filter`, `config` JSONB (ETag/Last-Modified, sitemap `state.seen`, rules), last status/error |
| `articles` | Every item. `canonical_url` unique; `content_type`, `is_primary_source`, `engagement` (points/upvotes/views), `extra` JSONB (video_id, authors, pdf/code URLs, discussion URL …), `processing_status`, `processing_stage`, `processing_attempts` |
| `article_metadata` | AI output: summaries, takeaways, `entities` JSON, keywords, `importance_score` + `importance_components` + `importance_reason`, `claim_type`, `sentiment`, `ai_model`, `is_fallback`, `prompt_version` |
| `categories`, `article_categories` | 16 AI topics, with a confidence per assignment |
| `entities`, `article_entities` | Normalized organizations, people, models, tools, chips, datasets, benchmarks, policies (`slug` unique, `mention_count`) |
| `article_embeddings` | `vector(1024)` |
| `stories`, `story_articles` | Clusters of items about the same development; `source_count`, importance, stored coverage comparison |
| `duplicate_records` | Why an incoming item was treated as a duplicate |

## Trackers

| Table | Purpose |
|---|---|
| `research_papers` | One row per paper article: `arxiv_id` unique, authors, abstract, pdf/code URLs, `upvotes`, `analysis` JSONB (problem, method, findings, limitations, applications, beginner explanation), `analysis_model` |
| `models` | Registry view of each model: developer, family, type, `open_weight`, license, `parameter_count`, `context_window`, modalities, `pricing`, `hf_id`/`openrouter_id` (unique), downloads/likes, `released_at`, `data_hash` (skip unchanged) |
| `model_releases` | Where a model's specs came from (`spec_source` official / registry / reported, source name and URL, benchmarks with provenance, previous model) |
| `repositories`, `repository_snapshots` | GitHub repos and HF models/datasets; daily stars/forks history |
| `trend_snapshots` | Per-entity daily mentions, distinct sources, papers, official posts |
| `daily_briefings` | (`briefing_date`, `edition`) unique; `content` JSONB with sections, items, sources, notes |

## Users

`users`, `user_tokens` (verification/reset), `user_preferences` (topics, `notification_settings`: alerts_enabled, threshold, kinds, email), `followed_entities`, `bookmarks`, `collections`, `collection_items`, `reading_history`, `notifications` (unique per user and article).

## Operations

`ingestion_logs` (per fetch: fetched/new/duplicate/invalid/filtered counts, not-modified), `processing_logs` (per AI task: model, tokens, ms, status including `dead_letter`), `audit_logs` (admin actions).
