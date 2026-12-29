from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import settings
from .schemas import Business, BusinessCreate, BusinessCreated

router = APIRouter(tags=["businesses"])
bearer = HTTPBearer(auto_error=False)


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="A valid Supabase access token is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def authenticated_client(
    response: Response,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AsyncIterator[tuple[httpx.AsyncClient, UUID]]:
    if not credentials:
        raise unauthorized()
    token = credentials.credentials
    if not token.isascii() or not token.isprintable() or " " in token:
        raise unauthorized()
    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise HTTPException(status_code=503, detail="Supabase is not configured.")

    response.headers["Cache-Control"] = "private, no-store"
    # Forward the verified user's token so RLS and auth.uid() use the same identity.
    headers = {
        "apikey": settings.supabase_publishable_key,
        "Authorization": f"Bearer {token}",
    }
    try:
        async with httpx.AsyncClient(
            base_url=settings.supabase_url, headers=headers, timeout=10
        ) as client:
            user = await client.get("/auth/v1/user")
            if user.status_code in (401, 403, 404):
                raise unauthorized()
            user.raise_for_status()
            yield client, UUID(str(user.json()["id"]))
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Supabase timed out.") from exc
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            raise unauthorized() from exc
        if exc.response.status_code == 403:
            raise HTTPException(status_code=403, detail="Business access denied.") from exc
        raise HTTPException(status_code=502, detail="Business request failed.") from exc
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=502, detail="Business request failed.") from exc


UserClient = Annotated[tuple[httpx.AsyncClient, UUID], Depends(authenticated_client)]


@router.get("/businesses")
async def list_businesses(auth: UserClient) -> list[Business]:
    """List businesses and roles for the signed-in Supabase user."""
    client, user_id = auth
    businesses = []
    # Supabase can cap each response. Keep a stable order across pages.
    while True:
        response = await client.get(
            "/rest/v1/business_members",
            headers={"Prefer": "count=exact"},
            params={
                "select": "role,business:businesses!inner(id,name,created_at)",
                "user_id": f"eq.{user_id}",
                "order": "business_id.asc",
                "offset": str(len(businesses)),
            },
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            raise ValueError("Invalid membership response")
        for row in rows:
            businesses.append(Business(role=row["role"], **row["business"]))

        total = response.headers.get("Content-Range", "").split("/")[-1]
        if not rows or not total.isdigit() or len(businesses) >= int(total):
            return sorted(businesses, key=lambda business: business.name.casefold())


@router.post("/businesses", status_code=201)
async def create_business(body: BusinessCreate, auth: UserClient) -> BusinessCreated:
    """Create a business and its owner membership in one database transaction."""
    client, _ = auth
    response = await client.post(
        "/rest/v1/rpc/create_business", json={"business_name": body.name}
    )
    response.raise_for_status()
    return BusinessCreated(id=UUID(str(response.json())))
