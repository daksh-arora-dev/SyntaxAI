"""Owner-controlled creative direction, version snapshots and integration events."""
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, Field

from ..database.supabase_client import now, require
from ..intelligence.creative_context import direction
from ..schemas import Input, Text
from ..security.access_control import BusinessStore
from ..security.input_sanitization import redact

router = APIRouter(prefix="/businesses/{business_id}", tags=["creative sessions"])


class Session(Input):
    title: Text = Field(max_length=160)
    campaign_id: UUID | None = None
    thread_id: UUID | None = None


class Feedback(Input):
    revision: int = Field(ge=0)
    action: Literal["instruct", "edit", "choose", "reject", "regenerate", "approve",
                    "remember", "lock", "unlock", "forget", "references"]
    instruction: str = Field(default="", max_length=4000)
    style: str = Field(default="", max_length=100)
    refs: list[UUID] | None = Field(default=None, max_length=8)
    job_id: UUID | None = None
    project: dict | None = None
    expires_at: AwareDatetime | None = None


@router.post("/sessions", status_code=201)
async def start_session(body: Session, db: BusinessStore):
    db.owner()
    require(not (body.campaign_id and body.thread_id), "Choose a single scope.", 422)
    if body.campaign_id:
        campaign = await db.one("marketing_jobs", body.campaign_id, select="kind")
        require(campaign["kind"] == "campaign", "Choose a campaign.", 422)
    if body.thread_id:
        await db.one("customer_threads", body.thread_id, select="id")
    return await db.insert("creative_sessions", body.model_dump(mode="json"))


@router.get("/sessions")
async def sessions(db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    return await db.rows("creative_sessions", order="updated_at.desc,id", offset=offset, limit=100)


@router.get("/sessions/{session_id}")
async def read_session(session_id: UUID, db: BusinessStore, before: int | None = Query(None, ge=1)):
    db.owner()
    session = await db.one("creative_sessions", session_id)
    rows = await db.rows("creative_feedback", session_id=f"eq.{session_id}",
                         revision=f"lt.{before or session['revision'] + 1}", order="revision.desc", limit=25)
    scope = {"session_id": str(session_id), "campaign_id": session["campaign_id"]}
    profile = await db.profile()
    current = await direction(db, scope, session["thread_id"], profile["remembered_styles"])
    return {**session, "history": rows, "direction": current, "locked_rules": profile["creative_rules"]}


@router.post("/sessions/{session_id}/feedback", status_code=201)
async def feedback(session_id: UUID, body: Feedback, db: BusinessStore):
    """Append a revision. A creative vote is never publishing authorization."""
    db.owner()
    session = await db.one("creative_sessions", session_id)
    require(session["revision"] == body.revision, "Reload the session before editing.")
    if body.expires_at:
        require(body.expires_at > now() and body.action not in ("lock", "unlock", "forget"),
                "Use a future expiry on a temporary preference.", 422)
    if body.action in ("remember", "lock", "unlock", "forget"):
        require(body.style and not session["thread_id"], "Use a named rule outside private threads.", 422)
        await db.profile()
    if body.action in ("remember", "lock", "instruct"):
        require(body.instruction, "Include the instruction.", 422)
    elif body.action == "references":
        require(body.refs is not None, "Provide asset IDs or an empty list to clear them.", 422)
    elif body.action not in ("unlock", "forget"):
        require(body.instruction or body.style or body.project or body.job_id, "Describe the choice.", 422)
    evidence_key = None
    if body.job_id:
        job = await db.one("marketing_jobs", body.job_id, select="id,kind,thread_id,input")
        require(job["thread_id"] == session["thread_id"] and not job["input"].get("expired"),
                "Job outside this conversation.", 422)
        if not session["thread_id"]:
            evidence_key = job["input"].get("root") or job["id"]
        if session["campaign_id"]:
            require(session["campaign_id"] in (job["id"], job["input"].get("campaign_id")),
                    "Job outside this campaign.", 422)
    if body.project is not None:
        require(not session["thread_id"] and len(json.dumps(body.project).encode()) <= 256000,
                "Store up to 256 KB of design JSON outside customer threads.", 422)
    for asset_id in set(body.refs or []):
        await db.one("marketing_assets", asset_id, select="id")
    row = body.model_dump(mode="json")
    row.update(evidence_key=evidence_key, session_id=str(session_id), revision=body.revision + 1, author=db.user_id,
               instruction=redact(body.instruction), style=redact(body.style.casefold()))
    return await db.insert("creative_feedback", row)


@router.get("/events")
async def events(db: BusinessStore, after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)):
    """Poll in order. Persist next_cursor only after handling the entire batch."""
    db.owner()
    rows = await db.rows("workflow_events", id=f"gt.{after}", order="id", limit=limit)
    return {"events": rows, "next_cursor": rows[-1]["id"] if rows else after}
