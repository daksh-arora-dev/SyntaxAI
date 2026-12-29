from uuid import UUID

from fastapi import APIRouter

from ..schemas import Business, BusinessCreate, BusinessCreated
from ..security.user_authentication import UserClient

router = APIRouter(tags=["businesses"])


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
