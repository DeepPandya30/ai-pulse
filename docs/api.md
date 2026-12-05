# API

Base path `/api/v1`. Interactive OpenAPI docs are at `http://localhost:8000/docs`. Authentication is a session cookie (`httpOnly`) set by `/auth/login`, or `Authorization: Bearer <token>`. Mutating cookie-authenticated requests need the `X-CSRF-Token` header (value of the `nm_csrf` cookie).

## Content (public)

| Method & path | Notes |
|---|---|
| `GET /articles` | `sort=latest\|trending\|important\|discussed`, `category`, `source_id` (repeat), `entity`, `content_type` (repeat), `exclude_type` (repeat), `primary_only`, `date_from`, `date_to`, `limit`, `offset` |
| `GET /articles/{id}` · `/related` · `/coverage` | Detail includes AI metadata, claim type, media links, story |
| `GET /categories` · `GET /categories/{slug}/articles` | 16 AI topics |
| `GET /stories` · `GET /stories/{id}` | Story with timeline and coverage comparison |
| `GET /search?q=&mode=hybrid\|keyword\|semantic` · `POST /search/semantic` | |
| `GET /papers` · `GET /papers/{id}` | Papers with upvotes and (when available) a local-LLM explanation |
| `GET /models?developer=&open_weight=` · `GET /models/{slug}` | Registry specs + spec provenance |
| `GET /repositories?platform=github\|huggingface&sort=stars\|recent` | Includes a note that popularity is not quality |
| `GET /trends?window=day\|week\|month` | Entities (mentions, sources, growth, daily series), topics, volume by type |
| `GET /briefings/latest?edition=` · `GET /ai/daily-briefing?edition=` | Stored briefing; the second generates one if none exists from the last 13 h |
| `POST /ai/ask` `{question, category?, date_from?}` | RAG answer with numbered citations; says so when sources are insufficient |
| `GET /ai/stories/{id}/comparison` | What sources agree on, single-source claims, conflicts |

## Account (auth)

`/auth/register`, `/auth/login`, `/auth/logout`, `/auth/session`, password reset and verification · `GET/PATCH /users/preferences` (`notification_settings`: `{alerts_enabled, threshold, kinds[], email}`) · `GET /feed` · bookmarks, collections, history · `POST /entities/follow` `{entity_type: organization|person|model|tool|product|chip|dataset|benchmark|country|policy|topic|other, entity_name}`, `GET /entities/followed`, `GET /entities/feed` · `GET /notifications`, `GET /notifications/unread-count`, `POST /notifications/{id}/read`, `POST /notifications/read-all`.

## Admin (role admin)

Sources CRUD. `POST /admin/sources` accepts `source_type: youtube|bluesky` with a `handle`, resolved to the free RSS feed, plus `kind`, `authority`, `fetch_interval_minutes` and `ai_filter`. Also:
- `POST /admin/sources/{id}/fetch`, `POST /admin/ingest-all`;
- logs (ingestion, processing, audit), articles and reprocessing, duplicates, categories, users;
- `GET /admin/health`, `/admin/analytics`, `/admin/ai-usage`;
- `GET /admin/quotas`, `GET /admin/failed-tasks`, `POST /admin/failed-tasks/retry`, `GET /admin/briefings`, `POST /admin/briefings/generate?edition=`.
