from uuid import UUID

from fastapi import APIRouter

from ..database.supabase_client import now, require, rpc
from ..intelligence.creative_context import check_release
from ..schemas import Approval, Revision
from ..security.access_control import BusinessStore
from ..workflows.content_validation import rule_failure
from .campaign_routes import get_job

router = APIRouter(prefix="/businesses/{business_id}", tags=["marketing"])


@router.post("/jobs/{job_id}/revise", status_code=202)
async def revise(job_id: UUID, body: Revision, db: BusinessStore):
    job = await get_job(job_id, db)
    require(job["kind"] in ("post", "reply"), "Only outbound drafts have revisions.")
    require(body.manual_text or (job["version"] < 4 and job["status"] != "escalated"),
            "Owner-written text required.")
    data = {**job["input"], "feedback": body.feedback, "manual_text": body.manual_text}
    data.pop("selected_text", None)
    data.setdefault("root", str(job_id))
    if job["kind"] == "reply":
        thread = await db.one("customer_threads", job["thread_id"])
        require(thread["state"] != "resolved", "Reopen the conversation first.")
        require(thread["state"] == "open" or body.manual_text, "Owner response required.")
    if body.asset_id:
        require(job["kind"] == "post", "Reply attachments are unsupported.", 422)
        asset = await db.one("marketing_assets", body.asset_id, select="mime")
        require(asset["mime"] in ("image/jpeg", "video/mp4"), "Choose a JPEG or MP4.", 422)
        data["asset_id"] = str(body.asset_id)
    return await db.enqueue(job["kind"], data, previous=str(job_id))


@router.post("/jobs/{job_id}/approve")
async def approve(job_id: UUID, body: Approval, db: BusinessStore):
    from ..integrations.instagram_publishing import account

    job = await get_job(job_id, db)
    require(job["status"] == "review" and job["kind"] in ("post", "reply"),
            "Only validated drafts can be approved.")
    profile = await db.profile()
    brand = profile["data"]
    require(profile["revision"] == job["profile_revision"], "Revalidate after brand changes.")
    when = body.scheduled_at or now()
    if job["input"].get("slot_id"):
        from datetime import datetime
        slot = await db.one("campaign_slots", job["input"]["slot_id"])
        planned = datetime.fromisoformat(slot["scheduled_at"])
        require(planned > now() and (not body.scheduled_at or when == planned),
                "Move the campaign slot before approving.")
        when = planned
    await check_release(db, job, max(when, now()))
    require(not brand["paused"], "Publishing paused.")
    problem = rule_failure(job["result"]["text"], brand, max(when, now()))
    require(not problem, problem)
    account_id = None
    if body.delivery == "instagram":
        account_id, _ = account(db.id)
        if job["kind"] == "reply":
            require(account_id == job["input"]["account_id"], "Instagram account changed.")
        else:
            require(job["input"].get("asset_id"), "Attach an image or reel in a revision.")
    return await db.transition(job, "approved", approved_by=db.user_id, account_id=account_id,
                               scheduled_at=when.isoformat(), approved_at=now().isoformat())


@router.get("/jobs/{job_id}/export")
async def export_draft(job_id: UUID, db: BusinessStore):
    job = await get_job(job_id, db)
    require(job["status"] in ("approved", "failed") and job["approved_by"],
            "Approve a draft first.")
    require(not job["account_id"] or job["status"] == "failed",
            "Scheduled for automatic delivery.")
    profile = await db.profile()
    require(profile["revision"] == job["profile_revision"], "Business details changed.")
    await check_release(db, job, now())
    problem = rule_failure(job["result"]["text"], profile["data"])
    require(not problem, problem)
    asset_id = job["input"].get("asset_id")
    return {"text": job["result"]["text"], "media": await db.asset_url(asset_id) if asset_id else None}


@router.post("/jobs/{job_id}/cancel")
async def cancel(job_id: UUID, db: BusinessStore):
    job = await get_job(job_id, db)
    require(job["status"] in ("queued", "running", "approved", "review", "blocked", "escalated")
            or (job["status"] == "ready" and job["kind"] == "post"),
            "This job can no longer be cancelled.")
    return await db.transition(job, "cancelled")


@router.post("/jobs/{job_id}/retry")
async def retry(job_id: UUID, db: BusinessStore):
    """Retry generation, or return a confirmed delivery failure for fresh owner review."""
    job = await get_job(job_id, db)
    require(job["status"] == "failed", "Only confirmed failures can be retried.")
    if job["approved_at"]:
        require(job["delivery_attempts"] < 3, "Delivery limit reached. Export manually.")
        return await db.transition(job, "review", approved_at=None, approved_by=None,
                                   scheduled_at=None, reason=None, retry_after=None)
    return await rpc("retry_marketing", tenant=db.id, job=str(job_id))
