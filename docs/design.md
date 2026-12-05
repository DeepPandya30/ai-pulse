# AI Pulse — Design (PRD v2)

AI Pulse evolves the existing NewsMind codebase (FastAPI + Celery + Postgres/pgvector + Next.js) into an AI-only intelligence platform. It keeps the auth, ingestion, dedup, clustering, search, RAG, admin and test infrastructure that already works and is tested. It changes the domain model, sources and AI layer.

**Hard constraint (from the product owner): no dependency on Claude or any paid or proprietary AI API.** Every AI task runs on a local open-weights model through [Ollama](https://ollama.com). If Ollama is unavailable, a deterministic extractive engine takes over: it never invents text, and fields that genuinely need an LLM are left empty and labelled.

---

## 1. System architecture

```
                 ┌───────────────────────── frontend (Next.js, :3000) ─────────────────────────┐
 Browser ───────▶│ Today · Models · Research · Tools · GitHub · Business · Trends · Briefing · │
                 │ Ask · Search · Story · Following · Alerts · Admin   (/api/v1 → backend)     │
                 └──────────────────────────────────────┬──────────────────────────────────────┘
                                                        ▼
 ┌────────────────────────────── backend (FastAPI modular monolith, :8000) ─────────────────────────┐
 │ auth · content · research · models · repos · trends · briefings · notifications · ai(ask) · admin│
 └───────────────┬───────────────────────────────────────────────────────────────┬──────────────────┘
                 │ enqueue (Redis broker)                                        │ SQL / vector
 ┌───────────────▼─────────────────────────────────┐            ┌────────────────▼───────────────────┐
 │ worker (Celery)                                   │──────────▶│ PostgreSQL 16 + pgvector             │
 │ queues: ingestion · ai · tracking · digest        │            │ articles, papers, models, repos,    │
 │ fetch→validate→normalize→dedup→type→classify→     │            │ stories, briefings, trends, users…  │
 │ entities→summary→embed→rank→cluster→feeds/alerts  │            └─────────────────────────────────────┘
 └───────────────▲─────────────────────────────────┘
                 │ due sources / cron                 ┌──────────────────────────────┐
 ┌───────────────┴──────────┐                          │ Ollama (host or container)   │
 │ scheduler (Celery beat)   │                          │ LLM: llama3 / qwen2.5 / …    │
 │ dispatch due sources /5m  │      worker ──HTTP────▶ │ embeddings (optional)        │
 │ briefings 07:00/18:00     │                          └──────────────────────────────┘
 │ trends daily, repo snaps  │
 └──────────────────────────┘
 External (all free, no AI keys): RSS/Atom, sitemaps, arXiv API, Hugging Face API, OpenRouter
 public model list, GitHub REST + releases.atom, YouTube channel feeds, Bluesky RSS. X API optional.
```

The backend modules are Python packages under `app/services/` (`ingestion`, `processing`, `ai`, `research`, `models_tracker`, `github`, `search`, `recommendations`, `briefing`, `notifications`, `trends`). Each owns its own tables and exposes plain async functions; Celery tasks in `app/tasks/` are thin wrappers around them.

## 2. Database (ER)

```mermaid
erDiagram
  users ||--o| user_preferences : has
  users ||--o{ bookmarks : saves
  users ||--o{ reading_history : reads
  users ||--o{ followed_entities : follows
  users ||--o{ notifications : receives
  users ||--o{ daily_briefings : "personal edition (optional)"
  sources ||--o{ articles : publishes
  sources ||--o{ ingestion_logs : logs
  articles ||--o| article_metadata : "AI analysis"
  articles ||--o| article_embeddings : vector
  articles ||--o{ article_categories : tagged
  categories ||--o{ article_categories : ""
  articles ||--o{ article_entities : mentions
  entities ||--o{ article_entities : ""
  entities ||--o{ followed_entities : "followed as"
  articles ||--o| research_papers : "is paper"
  articles ||--o| story_articles : clustered
  stories ||--o{ story_articles : groups
  models ||--o{ model_releases : versions
  model_releases }o--o| articles : "cited by"
  entities ||--o| models : "model entity"
  repositories ||--o{ repository_snapshots : "daily stars"
  repositories }o--o| articles : "feed item"
  articles ||--o{ processing_logs : "stage logs"
  trend_snapshots }o--|| entities : topic
```

| Table | Key columns (new or changed in **bold**) |
|---|---|
| `sources` | **kind** (official · publication · research · researcher · newsletter · video · social · community · podcast · developer), **organization**, **person**, **authority** (0–100), **fetch_interval_minutes**, **ai_filter** (drop items not about AI), `source_type` (rss · sitemap · arxiv · hf_papers · hf_models · openrouter · github_search · x), `config` (incl. ETag/Last-Modified) |
| `articles` | **content_type** (announcement · news · paper · model_release · tool_update · repository · video · social_post · podcast · discussion · newsletter · analysis), **is_primary_source**, **engagement** (points/upvotes/stars), **processing_stage**, `published_at` (UTC), `fetched_at` (UTC) |
| `article_metadata` | (renamed from article_ai_metadata) summaries, takeaways, sentiment, importance score, **importance_components** JSONB, reason, **claim_type** (official announcement · third-party report · research finding · marketing claim · rumor) |
| `entities` / `article_entities` | normalized entity (name, **type**: organization · person · model · tool · product · chip · dataset · benchmark · country · policy, slug unique) and mentions |
| `research_papers` | arxiv_id unique, title, authors JSONB, abstract, primary_category, pdf_url, published_at, upvotes, **analysis** JSONB (problem, method, findings, limitations, applications, beginner explanation), analysis_model |
| `models` | slug unique, name, developer, family, model_type, open_weight, license, parameter_count, context_window, modalities, api_available, docs_url, hf_id, openrouter_id |
| `model_releases` | model_id, released_at, version, **spec_source** (official · registry · reported), source_url, article_id, benchmarks JSONB `[{name, score, source: official/independent, url}]`, previous_model_id |
| `repositories` / `repository_snapshots` | full_name unique, platform (github · huggingface), kind (code · model · dataset), description, language, stars, forks, license, topics, pushed_at; one snapshot per repo per day → growth |
| `stories` / `story_articles` | unchanged: same-event clusters with multi-source comparison |
| `daily_briefings` | (date, edition, user_id NULL = global) unique, content JSONB, status, model, generated_at |
| `notifications` | user_id, kind, title, body, article_id, importance, read_at; preferences hold `alert_threshold`, `alert_kinds`, email opt-in |
| `trend_snapshots` | (day, entity_id) unique, mentions, source_count, paper_count, repo_stars_delta, score |
| `followed_entities` | user ↔ entity (company, researcher, model, tool, topic) |
| `ingestion_logs`, `processing_logs`, `duplicate_records`, `audit_logs`, `bookmarks`, `collections`, `reading_history`, `users`, `user_tokens` | as today |

All timestamps are `timestamptz` stored in UTC; the frontend renders them in the user's local timezone.

## 3. API (all under `/api/v1`; existing endpoints keep their shapes)

Implemented and tested (see [api.md](api.md) for parameters):

| Area | Endpoints |
|---|---|
| Articles | `GET /articles?content_type=&exclude_type=&primary_only=&category=&source_id=&entity=&sort=` · `/articles/{id}` · `/related` · `/coverage` |
| Research | `GET /papers` · `GET /papers/{id}` (analysis filled by the scheduled `analyze_papers_task`) |
| Models | `GET /models?developer=&open_weight=` · `GET /models/{slug}` (spec plus where each spec came from) |
| Tools | `GET /articles?content_type=tool_update` |
| Open source | `GET /repositories?platform=&sort=stars\|recent` (with a "popularity is not quality" note) |
| Trends | `GET /trends?window=day\|week\|month` |
| Briefings | `GET /briefings/latest?edition=` · `GET /ai/daily-briefing?edition=` (stored; generated on demand if missing) |
| Alerts | `GET /notifications` · `GET /notifications/unread-count` · `POST /notifications/{id}/read` · `POST /notifications/read-all`; settings in `PATCH /users/preferences` → `notification_settings` |
| Ask | `POST /ai/ask` (RAG over stored items, citations with dates) |
| Admin | existing, plus `GET /admin/quotas`, `GET /admin/failed-tasks`, `POST /admin/failed-tasks/retry`, `GET /admin/briefings`, `POST /admin/briefings/generate`; sources accept `youtube`/`bluesky` handles |

Designed but **not implemented yet**: `GET /home` (the homepage makes several calls instead), `POST /papers/{id}/analyze` (on-demand analysis), `GET /models/releases`, repository star history `GET /repositories/{id}`, `GET /briefings?date=` (archive), entity pages `GET /entities/{slug}`, and per-task retry (retry-all exists).

## 4. Frontend pages

Implemented: `/` (AI Today: breaking, top stories, model releases, trends, research radar, official announcements, tools, GitHub trending, business, policy & safety, videos, briefing) · `/models`, `/models/[slug]` · `/research` · `/tools` · `/open-source` · `/videos` · `/trends` · `/briefing` · `/alerts` · `/category/[slug]` (topics) · `/assistant` · `/search` · `/story/[id]` · `/article/[id]` (content/claim labels, video embed, paper links) · `/dashboard` · `/following` · `/bookmarks` · `/profile` · `/admin` (operations tab: quotas, failed tasks, briefings) · auth pages.

Not implemented yet: separate `/paper/[id]` and `/entity/[slug]` pages (papers open as articles; entities link to search).

## 5. Source integration strategy

Only free, documented, machine-readable endpoints are used, and robots.txt is respected. Every item links to its original. Only the metadata and teaser the publisher syndicates is stored; full articles are never republished.

| Need | Integration | Interval |
|---|---|---|
| Official lab news with RSS | OpenAI, Google DeepMind, Google Research, Google AI, Microsoft Research, Hugging Face, NVIDIA (blog + developer), Apple ML, AWS ML, Meta Engineering (AI), BAIR | 10 min |
| Labs without RSS | `sitemap` fetcher: new `/news/` URLs from the published sitemap, then the page's own `<title>`/`og:description` meta (link-preview data only). Anthropic, xAI and DeepSeek verified; Mistral via sitemap index | 10 min |
| Publications | TechCrunch AI, The Verge AI, MIT Tech Review AI, Ars Technica AI, Wired AI, The Guardian AI, IEEE Spectrum AI, The Decoder, MarkTechPost, SiliconANGLE AI, ZDNet AI, Analytics India Mag, TLDR AI | 15 min |
| Researchers & newsletters | Karpathy, Simon Willison, Sebastian Raschka, Import AI (Jack Clark), Interconnects (Nathan Lambert), One Useful Thing (Ethan Mollick), Gary Marcus, Latent Space, Dwarkesh, Zvi, Eugene Yan, Hamel Husain, fast.ai, Answer.AI, Chip Huyen | 30 min |
| Video | YouTube channel Atom feeds (handle → channel ID resolved once): Karpathy, Yannic Kilcher, Two Minute Papers, AI Explained, Machine Learning Street Talk, DeepLearning.AI, Google DeepMind, OpenAI, Anthropic, Hugging Face, Dwarkesh, Lex Fridman (AI-filtered) … | 60 min |
| Social | Bluesky profile RSS (Simon Willison, Ethan Mollick, Nathan Lambert, Melanie Mitchell, Margaret Mitchell, Gary Marcus, Hamel Husain, …). **X/Twitter**: there is no free read API, so it's an optional connector that activates only with `X_BEARER_TOKEN` (paid X API). X is never scraped. | 30 min |
| Community | Hacker News front page ≥100 points (AI-filtered), Lobsters `ai`. Reddit's unauthenticated feeds return 404/429, so Reddit is optional (OAuth app credentials) | 30 min |
| Podcasts | Latent Space, No Priors, Practical AI, Lex Fridman (AI-filtered) | 6 h |
| Research | Hugging Face Daily Papers API (curated, upvotes, authors); arXiv API for cs.CL / cs.LG / cs.AI / cs.CV / cs.RO, ranked and capped; disabled by default because of volume | 1–2 h |
| Models | OpenRouter public model list (API availability, context, modalities, pricing, created date); Hugging Face model API per developer org (license, parameter count, pipeline, downloads); model mentions in official announcements | 3 h |
| Tools | GitHub `releases.atom` (claude-code, codex, langchain, llama_index, vllm, ollama, llama.cpp, MCP spec, transformers, …), Cursor changelog RSS, Copilot changelog RSS | 1 h |
| Open source | GitHub search API (AI topics, recently created/pushed, by stars; optional `GITHUB_TOKEN` raises the rate limit) plus daily star snapshots; Hugging Face trending models/datasets | 3 h |

Per-source limits come from `fetch_interval_minutes`, conditional GET (ETag / Last-Modified), Redis daily quotas per provider (GitHub, X, arXiv courtesy delay) and an AI-relevance filter for general-purpose sources.

## 6. AI pipeline

Stages are recorded in `articles.processing_stage`. Each stage is its own Celery task with independent retries and backoff, writes a `processing_logs` row, and is idempotent.

1. **Fetch → validate → normalize → dedup** (existing; adds conditional GET and the AI-relevance gate).
2. **Identify content type**: from source kind and type plus URL/title rules (arXiv → paper, `releases.atom` → tool_update, youtube → video, …).
3. **Classify + extract + summarize** (one structured call): AI topics (16), entities typed for the AI domain (orgs, people, models, tools, chips, datasets, benchmarks), keywords, three summary lengths, key takeaways, sentiment, claim type, and a technical-significance signal. Entities are upserted into `entities`/`article_entities`.
4. **Embed** (local hash or Ollama embeddings).
5. **Rank**: deterministic combination of LLM/heuristic significance with originality (primary source, first in story), source authority, engagement, corroboration (distinct sources in the story), research signals (upvotes) and recency. Components are stored and explained. Importance is never used as a measure of truth.
6. **Cluster** into stories (existing algorithm).
7. **Feeds & alerts**: update trend counters. If importance ≥ threshold and the type is release, announcement, paper or funding, create notifications for users whose preferences match (rate-limited, deduplicated per story).

Specialised processors:
- **Papers** get a second structured call (problem, method, findings, limitations, applications, beginner explanation), constrained to the abstract. Without an LLM, those fields stay empty and only the abstract is shown.
- **Models**: registry data (OpenRouter/HF) is the "registry" spec. Official announcements are linked as the "official" source. Benchmarks are recorded only when they appear in the source text, tagged official or independent.
- **Briefings**: deterministic selection (top items per section by importance with diversity), then one LLM call writes "what matters and why" and "what to watch next", citing only the selected items. Every item links to its sources.

**LLM provider**: `OllamaProvider` uses `/api/chat` with a JSON-schema `format`, temperature 0, and Pydantic validation. The default model is `llama3` (configurable). The `NewsAIProvider` interface stays, so other local runtimes can be added. `HeuristicProvider` is the fallback.

## 7. Roadmap & status

| Phase | Scope | Status |
|---|---|---|
| 1 | Foundation, auth, DB, frontend shell | Done (reused) |
| 2 | AI-only sources: RSS, sitemap, YouTube, Bluesky, HN, podcasts; AI filter; per-source schedules | Done: 105 sources seeded, live-ingested; `dispatch_due_sources` honours each source's interval |
| 3 | Local LLM (Ollama) classification/summaries, AI taxonomy, content types, entities, ranking | Done: verified live with `llama3`; heuristic fallback |
| 4 | Research tracker (HF papers, arXiv) + paper analysis | Done, except on-demand analysis endpoint and a dedicated paper page |
| 5 | Model tracker (OpenRouter, HF) + GitHub/HF open-source tracker + tool releases | Done, except release-history endpoint and star-history charts |
| 6 | Daily briefing (stored, scheduled) + breaking alerts | Done (in-app alerts tested; email alerts depend on SMTP config, untested end to end) |
| 7 | RAG assistant + semantic search over the new content | Done; interactive LLM calls take priority over background work |
| 8 | Personalization (follow companies/researchers/models/tools) + trends | Done for follows, alerts and trends; entity pages planned |
| 9 | Tests, security, Docker, docs | Backend 52 tests and 13 Playwright tests passing against the Docker stack (host Ollama); docs rewritten |
