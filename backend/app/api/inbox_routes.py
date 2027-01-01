"""Owner inbox hooks. All responses use the existing revision and approval pipeline."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, Field

from ..database.supabase_client import now, require
from ..schemas import Input, Revision, Text
from ..security.access_control import BusinessStore
from ..workflows.customer_engagement import original_post
from .approval_routes import revise

router = APIRouter(prefix="/businesses/{business_id}/inbox", tags=["customer engagement"])
State = Literal["open", "human", "resolved"]
Lead = Literal["none", "new", "qualified", "won", "lost"]


class Handoff(Input):
    updated_at: AwareDatetime
    state: State | None = None
    lead: Lead | None = None


class Response(Input):
    text: Text | None = Field(default=None, max_length=1000)
    option: int | None = Field(default=None, ge=0, le=2)


@router.get("")
async def inbox(db: BusinessStore, state: State | None = None, lead: Lead | None = None,
                urgent: bool | None = None, offset: int = Query(0, ge=0)):
    db.owner()
    filters = {k: "eq." + str(v).lower() for k, v in
               dict(state=state, lead=lead, urgent=urgent).items() if v is not None}
    return await db.rows("customer_threads", order="updated_at.desc,id", limit=50, offset=offset, **filters)


@router.get("/{thread_id}")
async def conversation(thread_id: UUID, db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    thread = await db.one("customer_threads", thread_id)
    messages = await db.rows("marketing_jobs", thread_id=f"eq.{thread_id}", kind="eq.reply",
                             order="created_at.desc,id", limit=50, offset=offset)
    media = next((m["input"] for m in messages if m["input"].get("media_id")), None)
    return {**thread, "messages": messages, "original_post": await original_post(db, media) if media else None}


@router.put("/{thread_id}")
async def handoff(thread_id: UUID, body: Handoff, db: BusinessStore):
    db.owner()
    updates = body.model_dump(exclude_none=True, exclude={"updated_at"})
    require(updates, "Choose a handoff state or lead stage.", 422)
    if body.state == "resolved":
        updates["urgent"] = False
    return await db.change("customer_threads", thread_id, {**updates, "updated_at": now().isoformat()},
                           updated_at="eq." + body.updated_at.isoformat())


@router.post("/{thread_id}/messages/{job_id}/respond", status_code=202)
async def respond(thread_id: UUID, job_id: UUID, body: Response, db: BusinessStore):
    db.owner()
    require((body.text is None) != (body.option is None), "Provide one response or option index.", 422)
    thread = await db.one("customer_threads", thread_id)
    job = await db.one("marketing_jobs", job_id)
    require(job["kind"] == "reply" and job["thread_id"] == str(thread_id), "Wrong conversation.", 404)
    require(thread["state"] != "resolved", "Reopen the conversation first.")
    if body.option is not None:
        options = (job["result"] or {}).get("options", [])
        require(thread["state"] == "open" and job["status"] == "review" and body.option < len(options),
                "Reply option unavailable.")
        payload = {**job["input"], "feedback": "Selected reply option",
                   "selected_text": options[body.option], "manual_text": None,
                   "root": job["input"].get("root", str(job_id))}
        return await db.enqueue("reply", payload, previous=str(job_id))
    return await revise(job_id, Revision(feedback="Owner response", manual_text=body.text), db)
