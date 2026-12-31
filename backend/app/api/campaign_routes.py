from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, Query

from ..database.supabase_client import now, require
from ..schemas import Task
from ..security.access_control import BusinessStore

router = APIRouter(prefix="/businesses/{business_id}", tags=["marketing"])
Key = Annotated[UUID | None, Header(alias="Idempotency-Key")]


@router.post("/jobs", status_code=202)
async def submit_job(body: Task, db: BusinessStore, key: Key = None):
    db.owner()
    if body.kind != "brand":
        await db.profile()
    if body.kind == "video":
        require(len(body.brief) <= 180, "Use a headline of at most 180 characters.", 422)
    if body.kind == "image" and body.image_mode == "poster":
        require(body.asset_id, "A poster requires a background image.", 422)
    if body.asset_id:
        asset = await db.one("marketing_assets", body.asset_id, select="id,mime")
        require(asset["mime"] in ("image/jpeg", "video/mp4"), "Choose a JPEG or MP4.", 422)
        if body.kind in ("brand", "video", "image"):
            require(asset["mime"] == "image/jpeg", "Choose a reference image.", 422)
    if body.slots:
        require(body.kind == "campaign" and len({s.at.date() for s in body.slots}) >= body.count
                and all(s.at > now() for s in body.slots), "Supply enough future dates.", 422)
    require(not body.auto_generate or (body.kind == "campaign" and body.slots),
            "Choose campaign times for automatic generation.", 422)
    data = body.model_dump(mode="json", exclude={"kind"})
    return await db.enqueue(body.kind, data, f"owner:{key or uuid4()}")


@router.post("/jobs/{job_id}/posts/{index}", status_code=202)
async def draft_campaign_post(job_id: UUID, index: int, db: BusinessStore,
                              asset_id: UUID | None = None):
    """Validate one zero-based plan entry as an independently reviewable post."""
    db.owner()
    campaign = await db.one("marketing_jobs", job_id)
    require(campaign["kind"] == "campaign" and campaign["status"] == "ready", "Plan unavailable.")
    posts = campaign["result"]["posts"]
    require(0 <= index < len(posts), "Unknown plan entry.", 404)
    key = f"campaign:{job_id}:{index}"
    existing = await db.rows("marketing_jobs", request_key="eq." + key)
    if existing:
        return existing[0]
    if asset_id:
        asset = await db.one("marketing_assets", asset_id, select="mime")
        require(asset["mime"] in ("image/jpeg", "video/mp4"), "Choose a JPEG or MP4.", 422)
    data = {"brief": campaign["input"]["brief"], "planned_post": posts[index],
            "campaign_id": str(job_id), "style": campaign["input"].get("style"),
            "asset_id": str(asset_id) if asset_id else None}
    return await db.enqueue("post", data, key)


@router.get("/jobs")
async def list_jobs(db: BusinessStore, kind: str | None = None, status: str | None = None,
                    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    db.owner()
    filters = {k: "eq." + v for k, v in {"kind": kind, "status": status}.items() if v}
    return await db.rows("marketing_jobs", order="created_at.desc,id", offset=offset, limit=limit,
                         **filters)


@router.get("/jobs/{job_id}")
async def get_job(job_id: UUID, db: BusinessStore):
    db.owner()
    return await db.one("marketing_jobs", job_id)
