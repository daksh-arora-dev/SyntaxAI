from datetime import datetime, timezone

import httpx
from fastapi import HTTPException

from ..config import settings


def now():
    return datetime.now(timezone.utc)


def require(condition, message, status=409):
    if not condition:
        raise HTTPException(status, message)


async def service_request(method, path, **kwargs):
    key = settings.supabase_secret_key.get_secret_value()
    require(key and settings.supabase_url, "Configure the Supabase server key and URL.", 503)
    headers = {"apikey": key, **kwargs.pop("headers", {})}
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    try:
        async with httpx.AsyncClient(base_url=settings.supabase_url, timeout=45) as client:
            response = await client.request(method, path, headers=headers, **kwargs)
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Supabase unavailable.") from exc
    if response.status_code == 409:
        raise HTTPException(409, "Conflicting change. Refresh before retrying.")
    require(response.is_success, f"Supabase {method} failed ({response.status_code}).", 502)
    return response


async def rpc(function, **data):
    response = await service_request("POST", f"/rest/v1/rpc/{function}", json=data)
    return response.json() if response.content else None
