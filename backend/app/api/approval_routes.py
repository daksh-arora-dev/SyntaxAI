from datetime import datetime
import re
from uuid import UUID

from fastapi import APIRouter

from ..database.supabase_client import now, require, rpc
from ..ai.groq_inference import Writer
from ..schemas import Approval, Rejection, Revision
from ..security.input_sanitization import redact, suspicious
from ..security.access_control import BusinessStore
from ..workflows.content_validation import outbound_copy, release_checks, validate
from ..workflows.monitoring import monitor
from ..workflows.media_review import MediaPreview, confirm_media, preview, verify_files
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
    require(not (job.get("result") or {}).get("revision_incomplete"), "Submit a new revision first.")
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
    attempts = job.get("failed_revisions", 0)
    require(job["status"] in ("ready", "review", "blocked", "approved", "escalated"),
            "This version cannot be revised.")
    require(not job["input"].get("expired"), "Conversation expired.")
    require(body.manual_text or (attempts < 3 and job["status"] != "escalated"),
            "Owner-written text required after escalation or three failed revisions.")
    require(not (body.slide_index is not None and body.scene_index is not None), "Choose one target.", 422)
    result = job.get("result") or {}
    studio = result.get("studio")
    concept = result.get("concept") or job["input"].get("planned_post") or {}
    design = studio["versions"][studio["current"]]["design"] if studio else concept
    for index, field in ((body.slide_index, "slides"), (body.scene_index, "scenes")):
        if index is not None:
            require(job["kind"] == "post" and index < len(design.get(field, [])), "Unknown slide or scene.", 422)
    if body.scene_index is not None and body.manual_text:
        require(len(body.manual_text) <= 160, "Shorten the scene title.", 422)
    require(bool(body.fact_name) == bool(body.fact_value), "Send both fact name and value.", 422)
    product = body.product_correction
    require(not (product and body.fact_name), "Correct one source at a time.", 422)
    if body.fact_name:
        require(not re.search(r"\b(price|pricing|cost|stock|inventory|availability|currency|expiry)\b",
                              body.fact_name.replace("_", " "), re.I), "Use product_correction for catalog facts.", 422)
    if product:
        require(product.stock is not None or product.price is not None or product.valid_until,
                "Supply a corrected stock, price or expiry.", 422)
        require(bool(product.currency) == (product.price is not None), "Price and currency must be paired.", 422)
        require(not product.valid_until or product.valid_until > now(), "Offer already expired.", 422)
        require(not job["input"].get("product_ids") or str(product.product_id) in job["input"]["product_ids"],
                "The product is outside this draft.", 422)
    issue = body.issue if body.issue != "other" else prior.get("issue", "other")
    if (issue == "fact" or (result.get("correction") or {}).get("needs_fact")) and not body.manual_text:
        require(body.fact_name or product, "Verify the missing fact or supply a manual correction.", 422)
    data = {**job["input"], "feedback": redact(body.feedback), "manual_text": body.manual_text,
            "issue": issue, "preserve": redact(body.preserve or prior.get("preserve", "")),
            "reviewer": db.user_id, "parent_updated_at": job.get("updated_at")}
    for key in ("revision_attempt", "fact_key", "selected_text", "product_correction", "slide_index",
                "scene_index", "revision_asset"):
        data.pop(key, None)
    for key in ("scene_index", "slide_index"):
        if getattr(body, key) is not None:
            data[key] = getattr(body, key)
    if result.get("media_review"):
        data["asset_id"] = data.pop("source_background", None)
    if studio:
        data.pop("asset_id", None)  # A prior approved render cannot follow a changed design.
    data.setdefault("root", str(job_id))
    if job["kind"] == "reply":
        thread = await db.one("customer_threads", job["thread_id"])
        require(thread["state"] != "resolved", "Reopen the conversation first.")
        require(thread["state"] == "open" or body.manual_text, "Owner response required.")
    if body.asset_id:
        require(job["kind"] == "post", "Reply attachments are unsupported.", 422)
        asset = await db.one("marketing_assets", body.asset_id, select="mime")
        require(asset["mime"] in ("image/jpeg", "video/mp4"), "Choose a JPEG or MP4.", 422)
        if concept.get("format") == "carousel":
            require(asset["mime"] == "image/jpeg", "Choose a JPEG for the carousel.", 422)
        data["asset_id"] = str(body.asset_id)
        data["revision_asset"] = str(body.asset_id)
    if product:
        require(body.profile_revision, "Include the current brand revision.", 422)
        data["product_correction"] = product.model_dump(mode="json", exclude_none=True)
        if not data.get("product_ids"):
            data["product_ids"] = [str(product.product_id)]
        return await rpc("correct_and_revise", tenant=db.id, actor=db.user_id, job=str(job_id),
                         expected=str(body.profile_revision), fact_name=None, fact_value=None, payload=data)
    if body.fact_name:
        require(body.profile_revision, "Include the current brand revision.", 422)
        for value in (body.fact_name, body.fact_value):
            require(redact(value) == value and not suspicious(value), "Use a safe, non-private fact.", 422)
        data["fact_key"] = body.fact_name
        return await rpc("correct_and_revise", tenant=db.id, actor=db.user_id, job=str(job_id),
                         expected=str(body.profile_revision), fact_name=body.fact_name,
                         fact_value=body.fact_value, payload=data)
    return await db.enqueue(job["kind"], data, previous=str(job_id))


@router.post("/jobs/{job_id}/media-review")
async def review_media(job_id: UUID, body: MediaPreview, db: BusinessStore):
    job = await get_job(job_id, db)
    async with monitor(db, "validation", {"id": job["id"]}) as trace:
        reviewed = await preview(db, job, body)
        trace.update(status="review", profile_revision=job.get("profile_revision"))
        return reviewed


@router.post("/jobs/{job_id}/approve")
async def approve(job_id: UUID, body: Approval, db: BusinessStore):
    from ..integrations.instagram_connections import connected

    job = await get_job(job_id, db)
    require(job["status"] == "review" and job["kind"] in ("post", "reply"),
            "Only validated drafts can be approved.")
    require(not body.updated_at or job["updated_at"] == body.updated_at, "Draft changed. Reload first.")
    require(not job["result"].get("studio"), "Use Studio approval for a Studio design.")
    when = body.scheduled_at
    if job["input"].get("slot_id"):
        slot = await db.one("campaign_slots", job["input"]["slot_id"])
        planned = datetime.fromisoformat(slot["scheduled_at"])
        require(planned > now() and (not body.scheduled_at or when == planned),
                "Move the campaign slot before approving.")
        when = planned
    account_id = None
    if body.delivery == "instagram":
        account_id, _ = await connected(db.id)
        if job["kind"] == "reply":
            require(account_id == job["input"]["account_id"], "Instagram account changed.")
    updates = {}
    concept = job["result"].get("concept") or job["input"].get("planned_post") or {}
    if job["kind"] == "post" and (body.review_id or job["input"].get("asset_id")
                                 or account_id or concept.get("format") in ("carousel", "reel", "video", "image")):
        profile = await db.profile()
        proof = await confirm_media(db, job, body, profile, account_id, when)
        background = job["input"].get("source_background", job["input"].get("asset_id"))
        updates = dict(input={**job["input"], "asset_id": proof["files"][0]["id"], "source_background": background},
                       result={**job["result"], "media_review": proof})
    await release_checks(db, {**job, **updates}, max(when or now(), now()), instagram=body.delivery == "instagram")
    return await db.transition(job, "approved", approval_mode="owner", approved_by=db.user_id, account_id=account_id,
                               scheduled_at=(when or now()).isoformat(), approved_at=now().isoformat(), **updates)


@router.get("/jobs/{job_id}/export")
async def export_draft(job_id: UUID, db: BusinessStore):
    job = await get_job(job_id, db)
    require(job["status"] in ("approved", "failed") and job["approved_by"],
            "Approve a draft first.")
    require(not job["account_id"] or job["status"] == "failed",
            "Scheduled for automatic delivery.")
    await release_checks(db, job, now())
    asset_id = job["input"].get("asset_id")
    files = await verify_files(db, job) if asset_id else []
    links = [await db.asset_url(item["id"]) for item in files]
    return {"text": job["result"]["text"], "media": links[0] if links else None, "files": links}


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
