import httpx

from app.core.config import settings
from app.services.ingestion.fetchers import FetchError


async def get_json(url: str, *, params: dict | list | None = None, headers: dict | None = None):
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            follow_redirects=True,
            headers={"User-Agent": settings.HTTP_USER_AGENT, "Accept": "application/json", **(headers or {})},
        ) as client:
            resp = await client.get(url, params=params)
    except httpx.HTTPError as exc:
        raise FetchError(f"HTTP error for {url}: {exc}") from exc
    if resp.status_code != 200:
        raise FetchError(f"{url} returned {resp.status_code}: {resp.text[:200]}")
    return resp.json()
