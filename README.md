# AI Pulse

An AI-only intelligence aggregator. It follows AI labs, researchers, papers, model registries, developer tools, open-source projects, videos, podcasts and community discussion, then summarizes, classifies, ranks and clusters everything with a **local** model.

- **No paid AI API.** Analysis runs on an open-weights model through [Ollama](https://ollama.com). Without Ollama, a deterministic extractive engine takes over; it never invents text.
- **No required API keys.** Every default source is a free, public feed or API.
- **Every item links to its original source.** AI-written text is labelled as such. Official announcements, reports, research, marketing claims and rumors are labelled separately. Importance measures significance, not truth; popularity is never shown as quality.

## What it covers

| Area | Sources (all free) |
|---|---|
| Official labs | OpenAI, Google DeepMind / Research / AI, Microsoft Research, Meta, NVIDIA, Hugging Face, Apple ML, AWS ML (RSS); Anthropic, xAI, DeepSeek (sitemaps) |
| Publications | TechCrunch AI, The Verge AI, MIT Tech Review, Ars Technica, Wired, The Guardian, IEEE Spectrum, The Decoder, … |
| Researchers & newsletters | Karpathy, Simon Willison, Sebastian Raschka, Import AI, Interconnects, One Useful Thing, Latent Space, Dwarkesh, Zvi, … |
| Video & podcasts | 20 YouTube channels (labs, researchers, educators); Latent Space, No Priors, Practical AI |
| Social & community | Bluesky profiles; Hacker News (≥100 points, AI-filtered); Lobsters |
| Research | Hugging Face Daily Papers (with upvotes); arXiv (off by default because of volume) |
| Models | OpenRouter model list (context, modalities, pricing); Hugging Face models from 22 developer orgs |
| Tools | GitHub releases of 17 AI SDKs, engines and agents; Cursor and Copilot changelogs |
| Open source | GitHub search (new AI repos, star snapshots); Hugging Face trending models and datasets |

X/Twitter has no free read API. It is an optional connector that activates only with a paid `X_BEARER_TOKEN`, and X is never scraped. Reddit blocks unauthenticated feeds, so it isn't included.

## Quick start (Docker)

```bash
# 1. Local model (once). Runs on the host so it can use the GPU / Apple silicon.
brew install ollama            # or see ollama.com
ollama serve &                 # if not already running as an app
ollama pull llama3

# 2. Config
cp .env.example .env           # set SECRET_KEY and ADMIN_PASSWORD; everything else has defaults

# 3. Run
docker compose up -d --build
open http://localhost:3000
```

Containers reach the host's Ollama at `host.docker.internal:11434`. Set `LLM_PROVIDER=heuristic` to run with no model at all.

The first run ingests a backlog. Items from the last `LLM_MAX_AGE_DAYS` (3) go through the local model, about 5–20 s each. Older items get the fast extractive analysis.

## Local development

```bash
docker compose up -d postgres redis
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/alembic upgrade head && .venv/bin/python -m app.core.seed
.venv/bin/uvicorn app.main:app --reload            # API on :8000, docs at /docs
.venv/bin/celery -A app.workers.celery_app worker -Q ingestion,ai,ai-fast,digest,celery
.venv/bin/celery -A app.workers.celery_app beat
cd ../frontend && npm install && npm run dev       # UI on :3000
```

Tests: `cd backend && .venv/bin/python -m pytest` (needs the Postgres container; uses database `newsmind_test` and Redis DB 15). End to end: `cd frontend && npx playwright test`, run against a running stack.

## Optional keys

| Variable | Effect |
|---|---|
| `GITHUB_TOKEN` | Raises GitHub API limits for the open-source tracker (free, no scopes) |
| `X_BEARER_TOKEN` | Enables the X source (paid X API) |
| `NEWS_API_KEY`, `GNEWS_API_KEY`, `GUARDIAN_API_KEY` | Adds AI-query sources from those news APIs (free tiers) |
| `SMTP_*` | Email for verification, password reset and alert emails |
| `EMBEDDING_PROVIDER=ollama` | Neural embeddings (`ollama pull mxbai-embed-large`) instead of local hashing |

Never commit `.env`. It is git-ignored.

## Docs

- [docs/design.md](docs/design.md): PRD design, roadmap and status
- [docs/architecture.md](docs/architecture.md): components, pipeline, scheduling and the local-AI design
- [docs/database.md](docs/database.md): schema
- [docs/api.md](docs/api.md): REST API
- [docs/hosting.md](docs/hosting.md): **free public hosting** (Vercel + Neon + GitHub Actions)
- [docs/deployment.md](docs/deployment.md): running in production with Docker
