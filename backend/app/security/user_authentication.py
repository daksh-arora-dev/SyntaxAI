from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..config import settings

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
