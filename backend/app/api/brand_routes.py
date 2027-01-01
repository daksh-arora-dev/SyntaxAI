from uuid import UUID, uuid4

from fastapi import APIRouter, Request

from ..config import settings
from ..database.supabase_client import now, require
from ..schemas import Brand, Text
from ..security.access_control import BusinessStore

router = APIRouter(prefix="/businesses/{business_id}", tags=["marketing"])


@router.get("/brand")
async def get_brand(db: BusinessStore):
    rows = await db.rows("brand_profiles")
    if not rows:
        return None
    return {k: v for k, v in rows[0].items() if k not in ("remembered_styles", "creative_rules", "policy", "policy_version", "policy_author")}


@router.put("/brand")
async def save_brand(body: Brand, db: BusinessStore):
    """Replace the brand and product facts. A change invalidates pending approvals."""
    db.owner()
    if body.logo_id:
        asset = await db.one("marketing_assets", body.logo_id, select="mime")
        require(asset["mime"].startswith("image/"), "Choose a logo image.", 422)
    return await db.insert("brand_profiles", {
        "data": body.model_dump(mode="json"), "revision": str(uuid4()), "updated_at": now().isoformat(),
    }, upsert=True)


@router.post("/assets", status_code=201)
async def upload_asset(request: Request, label: Text, db: BusinessStore):
    """Upload a raw PNG or JPEG request body."""
    from ..media.graphic_composition import clean_image

    db.owner()
    content = bytearray()
    async for chunk in request.stream():
        require(len(content) + len(chunk) <= 10_000_000, "Image exceeds 10 MB.", 413)
        content.extend(chunk)
    asset = await db.save_asset(clean_image(content), "image/jpeg", label)
    if settings.enable_retrieval:
        await db.enqueue("index", {"asset_id": asset["id"]})
    return asset


@router.get("/assets")
async def assets(db: BusinessStore):
    return await db.rows("marketing_assets", select="id,label,mime,created_at", order="created_at.desc")


@router.get("/assets/{asset_id}")
async def preview(asset_id: UUID, db: BusinessStore):
    return {"url": await db.asset_url(asset_id), "expires_in": 3600}
