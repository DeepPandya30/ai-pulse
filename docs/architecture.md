# Architecture

```
Browser ─▶ Next.js (:3000) ── /api/v1 proxy ─▶ FastAPI (:8000) ─▶ PostgreSQL + pgvector
                                                   │                 ▲
                                                   ▼ Redis broker    │
                   Celery beat ─▶ queues ─▶ io worker (ingestion, ai-fast, digest)
                                         └▶ ai worker (ai; concurrency 1) ──HTTP──▶ Ollama (host)
```

- **frontend/**: Next.js 16 App Router with React 19, Tailwind v4, shadcn/Base UI and SWR. The browser only calls same-origin `/api/v1/*`, which Next proxies to FastAPI, so the session cookie stays first-party. The proxy timeout is raised to 200 s because local-model answers can be slow.
- **backend/**: a FastAPI modular monolith. `app/services/*` holds the domain logic as plain async functions. `app/api/v1/*` holds thin routes. `app/tasks/jobs.py` holds thin Celery wrappers.

## Services

| Package | Responsibility |
|---|---|
| `ingestion` | Fetchers: RSS/Atom with conditional GET, sitemaps, arXiv, HF Daily Papers, X, NewsAPI/GNews/Guardian. Also validation, normalization, de-duplication (canonical URL, fingerprint, normalized title), content-type detection, the AI-relevance filter and per-source rules (`skip_title_regex`, `title_prefix`). |
| `trackers` | Registries rather than feeds: `openrouter`, `hf_models` (upsert models, skip unchanged records by hash, record where specs came from, announce genuinely new models once), `github_search` (repos plus daily star snapshots), `hf_trending`. |
| `ai` | Provider interface (`OllamaProvider`, `HeuristicProvider`), prompts, schemas, article analyzer, entity store, embeddings, ranking, clustering, coverage comparison, the RAG assistant. |
| `research` | Paper explanations from the abstract (local LLM only; nothing generated without one). |
| `briefing` | Stored morning/evening briefings: deterministic selection into 8 sections (one item per story), each item with its supporting sources, plus cited "what matters / what to watch" notes. |
| `notifications` | Breaking alerts: alertable kinds or followed entities, user threshold, max 8 per user per day, once per story, optional email. |
| `trends` | Mentions, source breadth, papers, official posts and growth vs. the previous window; daily snapshots. |
| `search`, `recommendations` | Hybrid keyword + vector search; personalized feed. |

## Processing pipeline

Each article moves through `processing_stage`: `fetched → analyzed → embedded → done`. A failure resumes at the failed stage, so a finished LLM analysis is never repeated.

1. Fetch, validate, normalize and de-duplicate. Detect the content type (announcement, news, paper, model_release, tool_update, repository, video, social_post, podcast, discussion, newsletter, analysis).
2. Analyze (one schema-constrained call): AI topics (16), typed entities, three summary lengths, takeaways, claim type and significance. Guard rails then apply:
   - provenance overrides the claim type (primary source → official, paper → research);
   - the "model releases" topic needs a named model;
   - the content type implies its topic.
3. Embed (local feature hashing by default).
4. Rank, 0–100, with stored components and a written explanation:
   - significance 0.45, authority 0.15, originality 0.10, engagement 0.15, corroboration 0.15;
   - absent signals count as neutral-low, so authority alone can't make a trivial post rank high.
5. Cluster into stories, re-rank the story, check alerts.

## Local AI design

- `OllamaProvider` calls `/api/chat` with a JSON schema (`$ref`s inlined) at temperature 0, then validates with Pydantic.
  - An unreachable server or a missing model is a permanent error: the item falls back to the heuristic engine.
  - Timeouts, 5xx and 429 are transient: the task retries with backoff.
- **One model, one request at a time.** The `ai` queue has its own worker with concurrency 1. Items older than `LLM_MAX_AGE_DAYS` skip the LLM and go to the `ai-fast` queue on the I/O worker, so a backlog drains quickly.
- **Users first.** Interactive calls (Ask, coverage comparison) set a Redis flag. Background calls wait for it to clear before calling the model, so a user's question doesn't queue behind the backlog.
- **De-duplicated queueing.** Articles are queued once (a Redis key per article). The sweeper only tops up the LLM queue while it holds fewer than 50 tasks.
- Content from feeds is wrapped in tags marked as untrusted data in every prompt, and escaped.

## Scheduling (Celery beat)

| Task | When |
|---|---|
| `dispatch_due_sources` | Every minute; enqueues sources whose own `fetch_interval_minutes` elapsed (official 10, news 15, research 60–120, registries 180) with a Redis lock per source |
| `process_pending_articles` | Every 5 min (sweeper) |
| `analyze_papers_task` | Every 30 min (top-upvoted recent papers) |
| `generate_briefing_task` | `BRIEFING_MORNING_HOUR` and `BRIEFING_EVENING_HOUR` in `BRIEFING_TIMEZONE` |
| `snapshot_trends_task` | Every 6 hours |

Tasks that exhaust their retries are stored as `dead_letter` rows in `processing_logs`. They appear under Admin → Operations, where they can be retried.
