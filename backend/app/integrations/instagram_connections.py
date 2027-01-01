"""Resolve an owner-authorized account. Tokens never enter workflow inputs or responses."""
from datetime import datetime, timedelta
import httpx
from fastapi import HTTPException

from ..config import settings
from ..database.supabase_client import now, require, rpc
from ..database.database_operations import Store


async def connected(tenant):
    from .instagram_publishing import account
    if settings.managed_instagram:
        rows = await Store(tenant).rows("instagram_connections", select="account_id")
        if rows:
            token = await rpc("instagram_token", tenant=tenant)
            require(token, "Reconnect the expired Instagram account.", 503)
            return rows[0]["account_id"], token
    return account(tenant)


async def connect(db, token, expires, expected=None):
    from .instagram_publishing import accounts
    require(settings.managed_instagram, "Enable managed Instagram connections first.", 503)
    require(now() < expires <= now() + timedelta(days=61), "Check token expiry.", 422)
    async with httpx.AsyncClient(timeout=20) as client:
        me = await client.get(settings.instagram_api_url + "/me", params={"fields": "user_id,username"},
                              headers={"Authorization": "Bearer " + token})
        require(me.is_success, "Instagram could not verify this token.", 422)
        identifier = str(me.json().get("user_id"))
    require(identifier.isdecimal(), "Missing Instagram account identifier.", 422)
    require(all(owner != db.id and key != identifier for key, (owner, _) in accounts().items()),
            "Remove the static META_ACCOUNTS mapping before connecting.")
    await rpc("save_instagram", tenant=db.id, actor=db.user_id, identifier=identifier, token=token,
              expires=expires.isoformat(), expected=expected)
    return {"account_id": identifier, "expires_at": expires}


async def renew(db, link):
    token = await rpc("instagram_token", tenant=db.id)
    require(token and datetime.fromisoformat(link["updated_at"]) < now() - timedelta(days=1),
            "Expired or too recent. Reconnect or wait.")
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(settings.meta_graph_base_url + "/refresh_access_token",
                                        params={"grant_type": "ig_refresh_token", "access_token": token})
            require(response.is_success, "Instagram renewal failed. Reconnect.", 502)
            data = response.json()
    except httpx.HTTPError:
        raise HTTPException(502, "Instagram renewal unavailable.") from None
    return await connect(db, data["access_token"], now() + timedelta(seconds=data["expires_in"]), link["updated_at"])
