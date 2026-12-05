# Free hosting (Vercel + Neon + GitHub Actions)

This puts AI Pulse online for free, with no credit card needed:

| Part | Where | Free tier notes |
|---|---|---|
| Website (Next.js) | Vercel project #1 | Hobby plan |
| API (FastAPI) | Vercel project #2 (Python function) | Hobby plan; first request after idle is slower |
| Database | Neon Postgres (with pgvector) | 0.5 GB; `RETENTION_DAYS=60` keeps it small (~50 MB per 1,700 items) |
| Fetching, analysis, briefings, trends | GitHub Actions, every 30 min | Unlimited minutes on **public** repos; private repos get a monthly allowance that a 30-minute schedule would exceed |

In this mode there is no AI model in the cloud (`LLM_PROVIDER=heuristic`). Summaries are extractive, built from each source's own sentences, and Ask AI Pulse lists the most relevant sources instead of writing an answer. Everything else works the same. Free-tier limits can change, so check each provider's current terms.

## 1. Put the code on GitHub
1. Create a **public** repository on github.com (for example `ai-pulse`). Don't add a README; the project has one.
2. From the project folder:
   ```bash
   git add -A
   git commit -m "AI Pulse"
   git branch -M main
   git remote add origin https://github.com/<you>/ai-pulse.git
   git push -u origin main
   ```
   `.env` is git-ignored and is never uploaded.

## 2. Create the database (Neon)
1. Sign up at neon.tech (GitHub login works) and create a project. Any region is fine; pick one near you.
2. Copy the **connection string**. It looks like `postgresql://user:pass@ep-xxx.region.aws.neon.tech/neondb?sslmode=require`. Use it as-is; the app converts it for its driver.

## 3. Generate two secrets
```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # SECRET_KEY
```
Also choose an admin email and a strong admin password.

## 4. Schedule the background job (GitHub Actions)
In the repo: **Settings → Secrets and variables → Actions → New repository secret**, add:

| Secret | Value |
|---|---|
| `DATABASE_URL` | the Neon connection string |
| `SECRET_KEY` | from step 3 |
| `ADMIN_EMAIL` | your admin login email |
| `ADMIN_PASSWORD` | your admin password |

Optional **variables** (same page, Variables tab): `RETENTION_DAYS` (default 60), `BRIEFING_TIMEZONE` (e.g. `Asia/Kolkata`; default UTC).

Then go to **Actions → Ingest → Run workflow**. The first run creates the tables, adds the 105 sources and the admin account, fetches everything, and analyses the backlog (about 2–4 minutes). After that it runs every 30 minutes by itself.

## 5. Deploy the API (Vercel project #2)
1. vercel.com → **Add New → Project** → import the repo.
2. **Root Directory: `backend`**. Framework preset: Other.
3. Environment variables:

| Name | Value |
|---|---|
| `DATABASE_URL` | Neon connection string |
| `SECRET_KEY` | same as above |
| `APP_ENV` | `production` |
| `DEPLOY_MODE` | `serverless` |
| `LLM_PROVIDER` | `heuristic` |
| `REDIS_URL` | *(leave empty: add the variable with an empty value)* |
| `FRONTEND_URL` | the website URL from step 6 (fill in after step 6, then redeploy) |

4. Deploy. Check `https://<api-project>.vercel.app/health/ready`, which should return `"database": "ok"`.

## 6. Deploy the website (Vercel project #1)
1. **Add New → Project** → import the same repo again.
2. **Root Directory: `frontend`** (Next.js is detected).
3. Environment variable `BACKEND_INTERNAL_URL` = `https://<api-project>.vercel.app` (no trailing slash).
4. Deploy, then set `FRONTEND_URL` on the API project to this site's URL and redeploy the API.

Open the site, sign in with the admin email and password, and share the link.

## Keeping it running
- GitHub pauses scheduled workflows in public repos after **60 days without commits**. Any commit, or re-enabling it on the Actions tab, restarts it.
- Admin → Operations shows failing sources and failed tasks. In this mode "Fetch now" on a source runs immediately; "Fetch all" is replaced by the Actions "Run workflow" button.
- Email (verification, password reset, alert emails) needs `SMTP_*` variables on the API project; without them, accounts still work but no email is sent.
- To get AI-written summaries later, run the Docker setup on any machine with Ollama (see [deployment.md](deployment.md)) and point it at the same database.
