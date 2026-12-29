from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import Settings
from .schemas import Business

router = APIRouter(tags=["businesses"])
settings = Settings()
bearer = HTTPBearer(auto_error=False)


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="A valid Supabase access token is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def fetch(client: httpx.AsyncClient, path: str, **params: str) -> httpx.Response:
    response = await client.get(path, params=params)
    if response.status_code == 401 or (
        path == "/auth/v1/user" and response.status_code in (403, 404)
    ):
        raise unauthorized()
    if response.status_code == 403:
        raise HTTPException(status_code=403, detail="Business access denied.")
    response.raise_for_status()
    return response


async def memberships(client: httpx.AsyncClient, user_id: UUID) -> list[Business]:
    businesses = []
    # Supabase can cap each response. Keep a stable order across pages.
    while True:
        response = await fetch(
            client,
            "/rest/v1/business_members",
            select="role,business:businesses!inner(id,name,created_at)",
            user_id=f"eq.{user_id}",
            order="business_id.asc",
            offset=str(len(businesses)),
        )
        rows = response.json()
        if not isinstance(rows, list):
            raise ValueError("Invalid membership response")
        for row in rows:
            businesses.append(Business(role=row["role"], **row["business"]))

        total = response.headers.get("Content-Range", "").split("/")[-1]
        if not rows or not total.isdigit() or len(businesses) >= int(total):
            return sorted(businesses, key=lambda business: business.name.casefold())


@router.get("/businesses")
async def list_businesses(
    response: Response,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> list[Business]:
    """List businesses and roles for the signed-in Supabase user."""
    if not credentials:
        raise unauthorized()
    token = credentials.credentials
    if not token.isascii() or not token.isprintable() or " " in token:
        raise unauthorized()
    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise HTTPException(status_code=503, detail="Supabase is not configured.")

    response.headers["Cache-Control"] = "private, no-store"
    # Use the caller's token for both requests so database policies apply.
    headers = {
        "apikey": settings.supabase_publishable_key,
        "Authorization": f"Bearer {token}",
    }
    try:
        async with httpx.AsyncClient(
            base_url=settings.supabase_url, headers=headers, timeout=10
        ) as client:
            user = await fetch(client, "/auth/v1/user")
            user_id = UUID(str(user.json()["id"]))
            client.headers["Prefer"] = "count=exact"
            return await memberships(client, user_id)
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Supabase timed out.") from exc
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=502, detail="Could not load businesses.") from exc
