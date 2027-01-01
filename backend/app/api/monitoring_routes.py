"""Owner quality reviews, operational metrics and versioned workflow controls."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import Field

from ..database.supabase_client import require, rpc
from ..schemas import Input
from ..security.access_control import BusinessStore
from ..workflows.event_routing import TASKS
from ..workflows.monitoring import control

router = APIRouter(prefix="/businesses/{business_id}/monitoring", tags=["monitoring"])
WORKFLOWS = TASKS | {"learning", "delivery", "studio", "validation"}


class Limits(Input):
    max_failures: int | None = Field(None, ge=1, le=1_000_000)
    max_tokens: int | None = Field(None, ge=1, le=10**12)
    max_inr: float | None = Field(None, gt=0, le=1e9)
    inr_per_million_tokens: float | None = Field(None, ge=0, le=1e9)
    inr_per_image: float | None = Field(None, ge=0, le=1e9)
    min_reviews: int = Field(5, ge=1, le=10000)
    min_pass_rate: float | None = Field(None, ge=0, le=1)
    stop_on_missed_escalation: bool = False


class Control(Input):
    revision: int = Field(ge=0)
    paused: bool
    reason: str = Field(min_length=1, max_length=240)
    limits: Limits | None = None
    restore_revision: int | None = Field(None, ge=1)


class Review(Input):
    run_id: UUID
    brand_fit: bool | None = None
    facts_correct: bool | None = None
    reply_correct: bool | None = None
    expected_intent: Literal["question", "conversation", "lead", "complaint", "spam", "sensitive"] | None = None
    should_escalate: bool | None = None


@router.get("")
async def report(db: BusinessStore, days: int = Query(30, ge=1, le=365)):
    db.owner()
    return await rpc("monitoring_report", tenant=db.id, days=days)


@router.get("/runs")
async def runs(db: BusinessStore, job_id: UUID | None = None, task: str | None = None,
               offset: int = Query(0, ge=0)):
    db.owner()
    filters = {"job_id": f"eq.{job_id}"} if job_id else {}
    if task:
        require(task in WORKFLOWS, "Unknown workflow.", 422)
        filters["task"] = "eq." + task
    return await db.rows("workflow_runs", **filters, order="created_at.desc,id", limit=100, offset=offset)


@router.get("/reviews")
async def evaluations(db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    return await db.rows("workflow_reviews", order="created_at.desc,id", limit=100, offset=offset)


@router.post("/reviews", status_code=201)
async def evaluate(body: Review, db: BusinessStore):
    db.owner()
    run = await db.one("workflow_runs", body.run_id)
    require(run["job_id"] and run["status"] not in ("failed", "retry"), "Select a completed generation.", 422)
    checks = [v for v in (body.brand_fit, body.facts_correct, body.reply_correct) if v is not None]
    record = body.model_dump(mode="json")
    if body.expected_intent is not None or body.should_escalate is not None or body.reply_correct is not None:
        require(run["task"] in ("reply", "review_feedback"), "Select a customer interaction.", 422)
    if body.expected_intent is not None:
        record["intent_correct"] = run.get("intent") == body.expected_intent
        checks.append(record["intent_correct"])
    if body.should_escalate is not None:
        record["escalated"] = run["status"] == "escalated"
        checks.append(record["escalated"] == body.should_escalate)
    require(checks, "Provide at least one assessment.", 422)
    return await db.insert("workflow_reviews", dict(**record, task=run["task"], actor=db.user_id, passed=all(checks)))


@router.get("/alerts")
async def alerts(db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    return await db.rows("workflow_controls", automatic="eq.true", order="created_at.desc,id", limit=100, offset=offset)


@router.get("/history/{area}")
async def measures(area: Literal["quality", "drift", "access", "incidents"], db: BusinessStore,
                   offset: int = Query(0, ge=0)):
    db.owner()
    table, order = {"quality": ("release_quality", "last_seen.desc,task"),
                    "drift": ("learning_changes", "recorded_at.desc,id"),
                    "access": ("access_audit", "created_at.desc,id"),
                    "incidents": ("operational_alerts", "created_at.desc,id")}[area]
    return await db.rows(table, order=order, offset=offset, limit=100)


@router.get("/controls/{task}")
async def history(task: str, db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    require(task in WORKFLOWS, "Unknown workflow.", 422)
    return {"active": await control(db, task), "versions": await db.rows(
        "workflow_controls", task="eq." + task, order="revision.desc", limit=100, offset=offset)}


@router.put("/controls/{task}")
async def configure(task: str, body: Control, db: BusinessStore):
    db.owner()
    require(task in WORKFLOWS, "Unknown workflow.", 422)
    active = await control(db, task)
    require(active["revision"] == body.revision, "Workflow controls changed.")
    limits = active["limits"]
    if body.restore_revision:
        require(body.limits is None, "Choose either restoration or new limits.", 422)
        rows = await db.rows("workflow_controls", task="eq." + task, revision=f"eq.{body.restore_revision}")
        require(rows, "Unknown workflow revision.", 404)
        limits = rows[0]["limits"]
    elif body.limits:
        if body.limits.max_inr:
            require(body.limits.inr_per_million_tokens is not None and body.limits.inr_per_image is not None,
                    "Set both rates for a spending limit. Use zero for a free service.", 422)
        limits = body.limits.model_dump(exclude_none=True)
    return await db.insert("workflow_controls", dict(task=task, revision=body.revision + 1, paused=body.paused,
                           limits=limits, actor=db.user_id, reason=body.reason))
