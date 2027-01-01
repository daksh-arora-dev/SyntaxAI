from datetime import datetime
from uuid import UUID

from fastapi import APIRouter

from ..database.supabase_client import now, require, rpc
from ..ai.groq_inference import Writer
from ..schemas import Approval, Rejection, Revision
from ..security.input_sanitization import redact, suspicious
from ..security.access_control import BusinessStore
from ..workflows.content_validation import outbound_copy, release_checks, validate
from ..workflows.monitoring import monitor
from .campaign_routes import get_job

router = APIRouter(prefix="/businesses/{business_id}", tags=["marketing"])


@router.post("/jobs/{job_id}/reject")
async def reject(job_id: UUID, body: Rejection, db: BusinessStore):
    job = await get_job(job_id, db)
    require(job["kind"] in ("reply", "post") and job["status"] in ("review", "ready", "approved", "blocked"),
            "Select an editable version.")
    correction = body.model_dump()
    correction.update(actor=db.user_id, feedback=redact(body.feedback), preserve=redact(body.preserve))
    return await db.transition(job, "blocked", correction=correction, reason=correction["feedback"],
                               risk="blocked", approved_at=None, approved_by=None, account_id=None)


@router.post("/jobs/{job_id}/recheck")
async def recheck(job_id: UUID, db: BusinessStore):
    job = await get_job(job_id, db)
    require(job["kind"] in ("post", "reply") and job["status"] in ("review", "blocked"),
            "Select a completed review draft.")
    require(not job.get("correction"), "Submit a revision for the owner's rejection.")
    when = max(now(), datetime.fromisoformat(job["scheduled_at"])) if job.get("scheduled_at") else now()
    profile = await release_checks(db, job, when, revalidate=True)
    async with monitor(db, "validation", {"id": job["id"]}) as trace:
        problem = await validate(Writer(), outbound_copy(job), profile["data"])
        trace.update(status="blocked" if problem else "review", profile_revision=profile["revision"])
    risk = "human" if job["kind"] == "reply" and job["input"].get("manual_text") else "standard"
    return await db.transition(job, "blocked" if problem else "review", reason=problem,
                               risk="blocked" if problem else risk, profile_revision=profile["revision"],
                               approved_by=None, approved_at=None, account_id=None)


@router.post("/jobs/{job_id}/revise", status_code=202)
async def revise(job_id: UUID, body: Revision, db: BusinessStore):
    job = await get_job(job_id, db)
    require(job["kind"] in ("post", "reply"), "Only outbound drafts have revisions.")
    prior = job.get("correction") or {}
    attempts = job["input"].get("revision_attempt", job["version"] - 1)
    require(not job["input"].get("expired"), "Conversation expired.")
    require(body.manual_text or (attempts < 3 and job["status"] != "escalated"),
            "Owner-written text required after escalation or three revisions.")
    require(bool(body.fact_name) == bool(body.fact_value), "Send both fact name and value.", 422)
    issue = body.issue if body.issue != "other" else prior.get("issue", "other")
    if issue == "fact" and not body.manual_text:
        require(body.fact_name, "Verify the missing fact or supply a manual correction.", 422)
    data = {**job["input"], "feedback": redact(body.feedback), "manual_text": body.manual_text,
            "issue": issue, "preserve": redact(body.preserve or prior.get("preserve", "")),
            "revision_attempt": attempts + int(not body.manual_text), "reviewer": db.user_id}
    data.pop("fact_key", None)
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
    if body.fact_name:
        require(body.profile_revision, "Include the current brand revision.", 422)
        for value in (body.fact_name, body.fact_value):
            require(redact(value) == value and not suspicious(value), "Use a safe, non-private fact.", 422)
        data["fact_key"] = body.fact_name
        return await rpc("correct_and_revise", tenant=db.id, actor=db.user_id, job=str(job_id),
                         expected=str(body.profile_revision), fact_name=body.fact_name,
                         fact_value=body.fact_value, payload=data)
    return await db.enqueue(job["kind"], data, previous=str(job_id))


@router.post("/jobs/{job_id}/approve")
async def approve(job_id: UUID, body: Approval, db: BusinessStore):
    from ..integrations.instagram_publishing import account

    job = await get_job(job_id, db)
    require(job["status"] == "review" and job["kind"] in ("post", "reply"),
            "Only validated drafts can be approved.")
    require(not body.updated_at or job["updated_at"] == body.updated_at, "Draft changed. Reload first.")
    when = body.scheduled_at or now()
    if job["input"].get("slot_id"):
        slot = await db.one("campaign_slots", job["input"]["slot_id"])
        planned = datetime.fromisoformat(slot["scheduled_at"])
        require(planned > now() and (not body.scheduled_at or when == planned),
                "Move the campaign slot before approving.")
        when = planned
    await release_checks(db, job, max(when, now()), instagram=body.delivery == "instagram")
    account_id = None
    if body.delivery == "instagram":
        account_id, _ = account(db.id)
        if job["kind"] == "reply":
            require(account_id == job["input"]["account_id"], "Instagram account changed.")
        else:
            require(job["input"].get("asset_id"), "Attach an image or reel in a revision.")
    return await db.transition(job, "approved", approval_mode="owner", approved_by=db.user_id, account_id=account_id,
                               scheduled_at=when.isoformat(), approved_at=now().isoformat())


@router.get("/jobs/{job_id}/export")
async def export_draft(job_id: UUID, db: BusinessStore):
    job = await get_job(job_id, db)
    require(job["status"] in ("approved", "failed") and job["approved_by"],
            "Approve a draft first.")
    require(not job["account_id"] or job["status"] == "failed",
            "Scheduled for automatic delivery.")
    await release_checks(db, job, now())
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
        return await db.transition(job, "review", approved_at=None, approved_by=None, account_id=None,
                                   scheduled_at=None, reason=None, retry_after=None)
    return await rpc("retry_marketing", tenant=db.id, job=str(job_id))
