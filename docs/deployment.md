# Deployment

## Components

| Service | Notes |
|---|---|
| postgres | `pgvector/pgvector:pg16`; back up the `pgdata` volume |
| redis | Celery broker, rate limits, quotas, locks |
| backend | FastAPI; runs migrations and seed on start (`entrypoint.sh`) |
| worker | I/O queues `ingestion, ai-fast, digest, celery` (concurrency 4) |
| ai-worker | Queue `ai`; concurrency 1 per Ollama instance (`AI_WORKER_CONCURRENCY`) |
| scheduler | Celery beat; run exactly one |
| frontend | Next.js standalone server |
| Ollama | On the host (GPU / Apple silicon) or a GPU server; set `OLLAMA_URL` (`OLLAMA_DOCKER_URL` in compose) |

## Sizing the local model

`llama3` (8B) takes about 5–8 s per article on Apple silicon outside Docker, and about 15–25 s when containers share the machine. That handles roughly 150–400 fresh items an hour; the default sources produce fewer than 100. For more throughput:
- run Ollama on a GPU box and raise `OLLAMA_NUM_PARALLEL` there and `AI_WORKER_CONCURRENCY` here; or
- switch to a smaller model (`OLLAMA_MODEL=qwen2.5:3b`), at some cost in quality.

## Checklist

- Set a random `SECRET_KEY` (≥32 chars), a strong `ADMIN_PASSWORD`, `APP_ENV=production`, `FRONTEND_URL`/`BACKEND_URL`. Production mode marks cookies `Secure`, so serve over HTTPS.
- Put a TLS reverse proxy in front of the frontend (:3000). Only the frontend needs to be public; it proxies `/api/v1`.
- Configure `SMTP_*` for verification, reset and alert emails.
- Keep secrets in the environment or a secret manager, never in git (`.env` is ignored).
- Monitor Admin → Operations: failing sources, dead-lettered tasks, quotas and briefing generation.
