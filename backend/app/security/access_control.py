from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from ..database.database_operations import Store
from ..database.supabase_client import require
from .user_authentication import UserClient


class UserStore(Store):
    def owner(self):
        require(self.role == "owner", "Owner access required.", 403)


async def business_store(business_id: UUID, auth: UserClient, request: Request):
    client, user_id = auth
    request.state.actor = str(user_id)
    response = await client.get("/rest/v1/business_members", params={
        "business_id": f"eq.{business_id}", "user_id": f"eq.{user_id}", "select": "role",
    })
    response.raise_for_status()
    rows = response.json()
    require(rows, "Business unavailable.", 404)
    return UserStore(business_id, user_id, rows[0]["role"])


BusinessStore = Annotated[UserStore, Depends(business_store)]
