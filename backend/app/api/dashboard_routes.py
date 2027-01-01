from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, Field

from ..database.supabase_client import now, require
from ..intelligence.performance_analysis import report
from ..schemas import Input, Outcome, Text
from ..intelligence.owner_briefing import PENDING, briefing, compare_outcomes, sources, window
from ..security.input_sanitization import redact
from ..security.access_control import BusinessStore
from .campaign_routes import Key, get_job

router = APIRouter(prefix="/businesses/{business_id}", tags=["marketing"])


@router.post("/outcomes", status_code=201)
async def record_outcome(body: Outcome, db: BusinessStore):
    db.owner()
    require(body.observed_at <= now() and (not body.window_start or body.window_start <= body.observed_at),
            "Check the observation window.", 422)
    if body.metric == "satisfaction":
        require(1 <= body.value <= 5, "Use a score between 1 and 5.", 422)
    elif body.metric != "revenue":
        require(body.value.is_integer(), "Use a whole count.", 422)
    require(not body.currency or body.metric == "revenue", "Currency is only valid for revenue.", 422)
    if body.follow_up:
        await db.profile()
    row = body.model_dump(mode="json")
    existing = await db.rows("marketing_outcomes", source_id=f"eq.{body.source_id}")
    if existing:
        saved = existing[0]
        for key, value in row.items():
            prior = saved.get(key)
            same = prior == value
            if key in ("observed_at", "window_start") and prior and value:
                same = datetime.fromisoformat(prior) == datetime.fromisoformat(value)
            require(same, "Source ID already used for different evidence.")
        return saved
    if body.job_id:
        job = await db.one("marketing_jobs", body.job_id, select="kind,status,sent_at")
        require(job["kind"] in ("post", "reply") and job["status"] == "sent" and job["sent_at"]
                and datetime.fromisoformat(job["sent_at"]) <= body.observed_at,
                "Attribute outcomes only to an earlier confirmed delivery.", 422)
    if body.decision_id:
        action = await db.one("owner_decisions", body.decision_id, select="created_at")
        require(datetime.fromisoformat(action["created_at"]) <= body.observed_at, "Outcome predates decision.", 422)
    return await db.insert("marketing_outcomes", row)


@router.post("/jobs/{job_id}/metrics")
async def sync_metrics(job_id: UUID, db: BusinessStore):
    """Refresh cumulative Instagram counts without adding the same likes twice."""
    from ..integrations.instagram_analytics import synchronize

    job = await get_job(job_id, db)
    require(job["kind"] == "post" and job["status"] == "sent", "Select a published post.")
    require(job.get("delivery_id"), "Confirm the external media ID first.")
    return await synchronize(db, job)


@router.get("/dashboard")
async def dashboard(db: BusinessStore):
    db.owner()
    return await report(db)


class Question(Input):
    question: Text


class Decision(Input):
    title: Text = Field(max_length=240)
    action: Literal["investigate", "task", "experiment", "resolve", "campaign"]
    goal: Text | None = None
    learning_topic: Text | None = Field(default=None, max_length=100)
    job_id: UUID | None = None
    pattern_key: UUID | None = None
    assignee: UUID | None = None
    due_at: AwareDatetime | None = None


class Progress(Input):
    updated_at: AwareDatetime
    status: Literal["open", "active", "resolved", "cancelled"]
    resolution: Text | None = None
    assignee: UUID | None = None


async def member(db, user):
    if user:
        require(await db.rows("business_members", user_id=f"eq.{user}", select="user_id"),
                "Assign a member of this business.", 422)


@router.get("/dashboard/briefing")
async def daily(db: BusinessStore, start: AwareDatetime | None = None, end: AwareDatetime | None = None):
    db.owner()
    return await briefing(db, *window(start, end))


@router.get("/dashboard/evidence/{pattern_key}")
async def drill_down(pattern_key: UUID, db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    return await sources(db, pattern_key, offset)


@router.get("/dashboard/review")
async def review(db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    return await db.rows("marketing_jobs", **PENDING, order="updated_at.desc,id", offset=offset, limit=50,
                         select="id,kind,status,thread_id,version,risk,reason,updated_at,scheduled_at,approval_id,"
                                "correction,result->>text,input->>asset_id,input->>brief,input->>channel,"
                                "result->classification,case_assignee,failed_revisions")


class CaseUpdate(Input):
    updated_at: AwareDatetime
    assignee: UUID | None = None
    resolution: Text | None = None


@router.get("/dashboard/feedback")
async def assigned_cases(db: BusinessStore, offset: int = Query(0, ge=0)):
    scope = {} if db.role == "owner" else {"case_assignee": f"eq.{db.user_id}"}
    return await db.rows("marketing_jobs", kind="eq.review_feedback", status="eq.escalated",
                         retain_until="gt." + now().isoformat(), **scope, order="updated_at.desc,id",
                         offset=offset, limit=50, select="id,case_assignee,updated_at,occurred_at,"
                         "input->>channel,input->>brief,result->classification,reason")


@router.put("/dashboard/feedback/{job_id}")
async def update_case(job_id: UUID, body: CaseUpdate, db: BusinessStore):
    stamp = now().isoformat()
    filters = dict(kind="eq.review_feedback", status="eq.escalated", retain_until="gt." + stamp,
                   updated_at="eq." + body.updated_at.isoformat())
    changes = {"updated_at": stamp}
    if "assignee" in body.model_fields_set:
        db.owner()
        await member(db, body.assignee)
        changes["case_assignee"] = str(body.assignee) if body.assignee else None
    if body.resolution:
        if db.role != "owner":
            filters["case_assignee"] = "eq." + db.user_id
        changes.update(status="ready", case_resolution=redact(body.resolution),
                       case_resolved_at=stamp, case_resolved_by=db.user_id)
    require(len(changes) > 1, "Assign the case or record its resolution.", 422)
    row = await db.change("marketing_jobs", job_id, changes, **filters)
    return {k: row.get(k) for k in ("id", "status", "updated_at", "case_assignee", "case_resolution",
                                     "case_resolved_at", "case_resolved_by")}


@router.post("/dashboard/questions", status_code=202)
async def ask(body: Question, db: BusinessStore, key: Key = None):
    db.owner()
    await db.profile()
    return await db.enqueue("insights", {"brief": redact(body.question), "owner_question": True},
                            f"question:{key or uuid4()}")


@router.post("/decisions", status_code=201)
async def decide(body: Decision, db: BusinessStore):
    db.owner()
    await member(db, body.assignee)
    if body.job_id:
        await db.one("marketing_jobs", body.job_id, select="id")
    if body.pattern_key:
        await sources(db, body.pattern_key, 0)
    if body.learning_topic:
        from ..intelligence.evidence_checks import safe_topic
        require(safe_topic(body.learning_topic), "Choose a concise non-private learning topic.", 422)
    if body.action == "campaign":
        await db.profile()
    data = body.model_dump(mode="json")
    data.update(author=db.user_id, title=redact(body.title), goal=redact(body.goal) if body.goal else None)
    return await db.insert("owner_decisions", data)


@router.get("/assignments")
async def assigned_decisions(db: BusinessStore, offset: int = Query(0, ge=0)):
    return await db.rows("owner_decisions", assignee="eq." + db.user_id, order="updated_at.desc,id",
                         select="id,title,goal,status,due_at,updated_at,resolution", offset=offset, limit=100)


@router.get("/decisions")
async def decisions(db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    return await db.rows("owner_decisions", order="updated_at.desc,id", offset=offset, limit=100)


@router.put("/decisions/{decision_id}")
async def progress(decision_id: UUID, body: Progress, db: BusinessStore):
    scope = {}
    if db.role != "owner":
        require("assignee" not in body.model_fields_set and body.status in ("active", "resolved"),
                "Only owners can assign or cancel tasks.", 403)
        scope = {"assignee": "eq." + db.user_id, "status": "in.(open,active)"}
    await member(db, body.assignee)
    require(body.status != "resolved" or body.resolution, "Record the resolution.", 422)
    changes = {"status": body.status, "resolution": redact(body.resolution) if body.resolution else None,
               "updated_at": now().isoformat()}
    if "assignee" in body.model_fields_set:
        changes["assignee"] = str(body.assignee) if body.assignee else None
    return await db.change("owner_decisions", decision_id, changes, **scope, updated_at="eq." + body.updated_at.isoformat())


@router.get("/decisions/{decision_id}")
async def impact(decision_id: UUID, db: BusinessStore):
    db.owner()
    decision = await db.one("owner_decisions", decision_id)
    outcomes = await db.rows("marketing_outcomes", decision_id=f"eq.{decision_id}", order="observed_at.desc", limit=100)
    return {"decision": decision, "recent_outcomes": outcomes}


@router.get("/outcomes/{outcome_id}")
async def measurement(outcome_id: UUID, db: BusinessStore):
    db.owner()
    return await db.one("marketing_outcomes", outcome_id)


@router.get("/outcomes")
async def list_outcomes(db: BusinessStore, start: AwareDatetime | None = None, end: AwareDatetime | None = None,
                        job_id: UUID | None = None, decision_id: UUID | None = None, offset: int = Query(0, ge=0)):
    db.owner()
    start, end = window(start, end)
    criteria = {key: f"eq.{val}" for key, val in {"job_id": job_id, "decision_id": decision_id}.items() if val}
    result = await compare_outcomes(db, start, end, **criteria)
    result["events"] = await db.rows("marketing_outcomes", order="observed_at.desc,source_id", offset=offset,
        limit=100, **criteria, **{"and": f"(observed_at.gte.{start.isoformat()},observed_at.lt.{end.isoformat()})"})
    return result


@router.get("/calendar")
async def calendar(db: BusinessStore, start: AwareDatetime, end: AwareDatetime):
    db.owner()
    require(start < end, "End must follow start.", 422)
    return await db.rows("marketing_jobs", kind="eq.post", order="scheduled_at",
                         status="in.(ready,review,blocked,escalated,approved,sending,sent,uncertain,failed)",
                         **{"and": f"(scheduled_at.gte.{start.isoformat()},scheduled_at.lt.{end.isoformat()})"})
