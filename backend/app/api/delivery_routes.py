"""Owner confirmation for unresolved platform requests. These hooks never send."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime, Field

from ..database.supabase_client import now, require
from ..schemas import Input, Text
from ..security.access_control import BusinessStore
from ..security.input_sanitization import redact
from ..workers.scheduled_delivery import reconcile
from .campaign_routes import get_job

router = APIRouter(prefix="/businesses/{business_id}/jobs/{job_id}", tags=["delivery recovery"])


class Confirmation(Input):
    approval_id: UUID
    outcome: Literal["sent", "failed"]
    evidence: Text = Field(max_length=400)
    external_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.:-]+$", max_length=500)
    sent_at: AwareDatetime | None = None


@router.get("/history")
async def history(job_id: UUID, db: BusinessStore):
    job = await get_job(job_id, db)
    root = job["input"].get("root") or str(job_id)
    family = await db.rows("marketing_jobs", select="id,parent_id,status,version,risk,correction,reason",
                           order="version", **{"or": f"(id.eq.{root},input->>root.eq.{root})"})
    ids = ",".join(row["id"] for row in family)
    events = await db.rows("delivery_history", job_id=f"in.({ids})", order="created_at,id")
    return {"versions": family, "events": events}


@router.post("/reconcile")
async def lookup(job_id: UUID, db: BusinessStore):
    job = await get_job(job_id, db)
    if job["status"] == "sent":
        return job
    require(job["status"] == "uncertain" and job.get("container_id"), "Owner confirmation required.")
    require(not job["recovery_at"] or datetime.fromisoformat(job["recovery_at"]) <= now(),
            "Wait before the next status lookup.")
    return await reconcile(db, job)


@router.post("/confirm-delivery")
async def confirm(job_id: UUID, body: Confirmation, db: BusinessStore):
    job = await get_job(job_id, db)
    require(job["approval_id"] == str(body.approval_id), "Approval changed.")
    if job["status"] == "sent" and job["delivery_id"] == body.external_id and body.outcome == "sent":
        return job
    require(job["status"] == "uncertain" or
            (job["status"] == "sent" and not job["delivery_id"] and body.outcome == "sent"),
            "Only unresolved delivery records can be confirmed.")
    require((body.outcome == "sent") == bool(body.external_id), "Only sent actions require a receipt.", 422)
    values = {"reconciliation": {"actor": db.user_id, "evidence": redact(body.evidence),
                                 "confirmed_at": now().isoformat()}, "reason": None}
    if body.outcome == "sent":
        stamp = body.sent_at or datetime.fromisoformat(job["sent_at"] or job["dispatched_at"] or job["approved_at"])
        require(datetime.fromisoformat(job["approved_at"]) <= stamp <= now(), "Check delivery time.", 422)
        others = await db.rows("marketing_jobs", account_id="eq." + job["account_id"],
                               delivery_id="eq." + body.external_id, select="id")
        require(not others, "Receipt already linked.")
        values.update(delivery_id=body.external_id, sent_at=stamp.isoformat())
    return await db.transition(job, body.outcome, **values)
