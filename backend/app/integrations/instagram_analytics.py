import httpx
from fastapi import HTTPException

from ..config import settings
from ..database.supabase_client import require
from .instagram_publishing import account


async def media_counts(tenant, job):
    identifier, token = account(tenant)
    require(identifier == job["account_id"], "Account changed.")
    url = f"{settings.instagram_api_url}/{job['delivery_id']}"
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(url, params={"fields": "like_count,comments_count"},
                                        headers={"Authorization": "Bearer " + token})
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Instagram metrics unavailable.") from exc
    return {name: data[field] for name, field in
            (("likes", "like_count"), ("comments", "comments_count")) if field in data}
