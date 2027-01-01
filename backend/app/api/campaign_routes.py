from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, Query

from pydantic import AwareDatetime, Field

from ..database.supabase_client import now, require
from ..schemas import Input, Slot, Task, Text
from ..intelligence.creative_context import session_scope
from ..workflows.campaign_planning import campaign_draft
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
    if body.kind != "campaign":
        require(not (body.events or body.variants > 1 or body.min_gap_hours),
                "Events, variants and posting intervals apply to campaigns.", 422)
    if body.product_ids or body.expires_at:
        require(body.kind in ("post", "campaign"), "Use product facts with a post or campaign.", 422)
    if body.session_id:
        require(body.kind in ("campaign", "post"), "Sessions apply to posts and campaigns.", 422)
        await session_scope(db, {"session_id": str(body.session_id)})
    if body.expires_at:
        require(body.expires_at > now(), "Offer has expired.", 422)
    for product in set(body.product_ids):
        await db.one("products", product, select="id")
    if body.replenish:
        require(body.auto_generate and body.recurrence and body.recurrence.occurrences == body.count,
                "Replenishment needs an automatic recurrence with one slot per post.", 422)
    if body.recurrence:
        require(not body.slots, "Supply either explicit or recurring times.", 422)
        repeat = body.recurrence
        body.slots = [Slot(at=repeat.start + timedelta(days=i * repeat.every_days))
                      for i in range(repeat.occurrences)]
    if body.slots:
        require(body.kind == "campaign" and len({s.at.date() for s in body.slots}) >= body.count
                and all(s.at > now() for s in body.slots), "Supply enough future dates.", 422)
    require(not body.auto_generate or (body.kind == "campaign" and body.slots),
            "Choose campaign times for automatic generation.", 422)
    data = body.model_dump(mode="json", exclude={"kind", "recurrence"})
    if body.replenish:
        data["interval_days"] = body.recurrence.every_days
    return await db.enqueue(body.kind, data, f"owner:{key or uuid4()}")


@router.post("/jobs/{job_id}/posts/{index}", status_code=202)
async def draft_campaign_post(job_id: UUID, index: int, db: BusinessStore,
                              asset_id: UUID | None = None, choice: int | None = Query(None, ge=0)):
    """Validate one zero-based plan entry as an independently reviewable post."""
    db.owner()
    campaign = await db.one("marketing_jobs", job_id)
    require(campaign["kind"] == "campaign" and campaign["status"] == "ready", "Plan unavailable.")
    posts = campaign["result"]["posts"]
    require(0 <= index < len(posts), "Unknown plan entry.", 404)
    if asset_id:
        asset = await db.one("marketing_assets", asset_id, select="mime")
        require(asset["mime"] in ("image/jpeg", "video/mp4"), "Choose a JPEG or MP4.", 422)
    slots = await db.rows("campaign_slots", campaign_id=f"eq.{job_id}", position=f"eq.{index}")
    if choice is not None:
        options = campaign["result"].get("candidates")
        require(options and choice < len(options[index]), "Unknown candidate.", 422)
        require(not slots or choice == slots[0]["choice"], "Change the calendar slot choice first.")
    return await campaign_draft(db, campaign, index, str(asset_id) if asset_id else None,
                                slots[0] if slots else None, choice=choice or 0)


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


@router.post("/jobs/{job_id}/render", status_code=202)
async def render_concept(job_id: UUID, db: BusinessStore, key: Key = None, asset_id: UUID | None = None,
                         orientation: str | None = None):
    """Render a validated campaign concept to private assets without authorizing delivery."""
    job = await get_job(job_id, db)
    require(job["kind"] == "post" and job["status"] in ("review", "ready"), "Select a draft.")
    profile = await db.profile()
    result = job["result"]
    # A manually saved Studio draft may never have run generation. Bind its first
    # render to the live profile and recheck both revisions in the worker.
    require(profile["revision"] == job.get("profile_revision") or
            (result.get("studio") and not job.get("profile_revision")), "Revalidate after brand changes.")
    concept = result.get("concept", job["input"].get("planned_post", {}))
    design = {}
    if studio := result.get("studio"):
        design = studio["versions"][studio["current"]]["design"]
    kind = design.get("kind") or concept.get("format")
    require(kind in ("image", "carousel", "video", "reel"), "Choose a visual concept.")
    background = str(asset_id) if asset_id else (design.get("photo") if studio else job["input"].get("asset_id"))
    if background:
        asset = await db.one("marketing_assets", background, select="mime")
        require(asset["mime"] == "image/jpeg" or (studio and kind == "image" and asset["mime"] == "image/png")
                or (kind in ("reel", "video") and asset["mime"] == "video/mp4"),
                "Use a JPEG or a video background.", 422)
    require(orientation in (None, "portrait", "landscape", "square"), "Unknown orientation.", 422)
    if studio:
        require(orientation != "square", "Studio approval requires portrait or landscape.", 422)
        orientation = orientation or ("landscape" if kind == "video" else "portrait")
    title = design.get("headline") or concept.get("headline") or result["text"][:160]
    payload = dict(brief=title, asset_id=background, source_id=job["id"], source_updated_at=job.get("updated_at"),
                   orientation=orientation or {"video": "landscape", "reel": "portrait"}.get(kind, "square"),
                   profile_revision=profile["revision"],
                   expires_at=result.get("expires_at"))
    if kind in ("reel", "video"):
        payload.update(scenes=design.get("scenes") or concept.get("scenes", []),
                       narration=concept.get("narration", ""))
        for scene in payload["scenes"]:
            if scene.get("asset_id"):
                await db.one("marketing_assets", scene["asset_id"], select="mime")
        return await db.enqueue("video", payload, f"render:{key or uuid4()}")
    if studio:
        payload["image_mode"] = "studio"
        return await db.enqueue("image", payload, f"render:{key or uuid4()}")
    require(background, "Choose a JPEG background for the poster or carousel.", 422)
    slides = concept.get("slides", []) if kind == "carousel" else [title]
    require(slides, "Add slide copy to the concept.")
    payload.update(image_mode="poster", slides=slides)
    return await db.enqueue("image", payload, f"render:{key or uuid4()}")


class Product(Input):
    name: Text = Field(max_length=150)
    details: Text
    price: float | None = Field(default=None, ge=0, lt=1e12, allow_inf_nan=False)
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")
    stock: int | None = Field(default=None, ge=0, le=2147483647)
    valid_until: AwareDatetime | None = None
    asset_id: UUID | None = None


async def product_data(db, body):
    require(body.price is None or body.currency, "Set the currency for this price.", 422)
    if body.asset_id:
        await db.one("marketing_assets", body.asset_id, select="id")
    return dict(body.model_dump(mode="json"), updated_at=now().isoformat())


@router.get("/products")
async def products(db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    return await db.rows("products", order="name,id", limit=100, offset=offset)


@router.post("/products", status_code=201)
async def create_product(body: Product, db: BusinessStore):
    db.owner()
    return await db.insert("products", await product_data(db, body))


@router.put("/products/{product_id}")
async def replace_product(product_id: UUID, body: Product, db: BusinessStore, updated_at: AwareDatetime):
    db.owner()
    return await db.change("products", product_id, await product_data(db, body),
                           updated_at="eq." + updated_at.isoformat())


@router.delete("/products/{product_id}")
async def delete_product(product_id: UUID, db: BusinessStore, updated_at: AwareDatetime):
    db.owner()
    return await db.change("products", product_id, updated_at="eq." + updated_at.isoformat())


@router.post("/campaigns/{campaign_id}/rebalance", status_code=202)
async def rebalance(campaign_id: UUID, db: BusinessStore, key: Key = None):
    """Rescore future, undrafted slots against fresh engagement and calendar evidence."""
    campaign = await get_job(campaign_id, db)
    require(campaign["kind"] == "campaign" and campaign["status"] == "ready"
            and campaign["input"].get("slots"), "Choose a scheduled campaign.")
    return await db.enqueue("rebalance", {"campaign_id": str(campaign_id)}, f"rebalance:{key or uuid4()}")


class SlotEdit(Input):
    updated_at: AwareDatetime
    scheduled_at: AwareDatetime | None = None
    paused: bool | None = None
    locked: bool | None = None
    choice: int | None = Field(default=None, ge=0)


@router.post("/campaigns/{campaign_id}/stop")
async def stop_renewal(campaign_id: UUID, db: BusinessStore):
    job = await get_job(campaign_id, db)
    require(job["kind"] == "campaign" and job["input"].get("replenish"), "Select a recurring campaign.")
    while True:
        if not job.get("renewal_stopped"):
            await db.change("marketing_jobs", job["id"], {"renewal_stopped": True}, kind="eq.campaign")
        child = await db.rows("marketing_jobs", request_key="eq.renew:" + job["id"])
        if not child:
            return {"last_campaign": job["id"], "replenish": False}
        job = child[0]


@router.get("/campaigns/{campaign_id}/slots")
async def calendar_slots(campaign_id: UUID, db: BusinessStore):
    db.owner()
    return await db.rows("campaign_slots", campaign_id=f"eq.{campaign_id}", order="position")


@router.put("/slots/{slot_id}")
async def change_slot(slot_id: UUID, body: SlotEdit, db: BusinessStore):
    db.owner()
    slot = await db.one("campaign_slots", slot_id)
    campaign = await db.one("marketing_jobs", slot["campaign_id"])
    updates = body.model_dump(mode="json", exclude={"updated_at"}, exclude_none=True)
    require(updates, "Provide a slot change.", 422)
    if body.choice is not None:
        options = campaign["result"].get("candidates")
        require(options and body.choice < len(options[slot["position"]]), "Unknown candidate.", 422)
    if body.scheduled_at:
        at = body.scheduled_at
        require(at > now() and (not slot["expires_at"] or at < datetime.fromisoformat(slot["expires_at"])),
                "Choose a future time before the offer expires.", 422)
        gap = campaign["input"].get("min_gap_hours", 0)
        for other in await calendar_slots(slot["campaign_id"], db):
            if other["id"] != str(slot_id):
                dt = datetime.fromisoformat(other["scheduled_at"])
                require(dt.astimezone(at.tzinfo).date() != at.date() and abs((dt-at).total_seconds()) >= 3600*gap,
                        "Time conflicts with another campaign slot.")
    return await db.change("campaign_slots", slot_id, updates, updated_at="eq." + body.updated_at.isoformat())
