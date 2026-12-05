"""Vercel entry point: the whole FastAPI app runs as one Python serverless function (DEPLOY_MODE=serverless)."""

from app.main import app  # noqa: F401
