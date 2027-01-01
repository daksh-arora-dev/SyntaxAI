"""Integration hooks for reviews, experiments and attributed outcomes."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import AwareDatetime

from ..database.supabase_client import now, require
from ..intelligence.continuous_learning import evaluate
from ..workflows.monitoring import monitor
from ..intelligence.evidence_checks import WINDOW, normalize, safe_topic
from ..schemas import Input, Scope, Topic
from ..security.access_control import BusinessStore
from .memory_routes import campaign_access

router = APIRouter(prefix="/businesses/{business_id}/learning", tags=["learning"])


class Evidence(Input):
    source_id: UUID
    subject_id: UUID
    stream: Literal["owner", "customer", "community", "content", "business"]
    topic: Topic
    positive: bool
    scope: Scope = "all"
    campaign_id: UUID | None = None
    attributed: bool = False
    observed_at: AwareDatetime


@router.post("/evidence", status_code=201)
async def observe(body: Evidence, db: BusinessStore):
    db.owner()
    await db.profile()
    await campaign_access(db, body.campaign_id)
    require(now() - WINDOW < body.observed_at <= now(), "Use an observation from the last 90 days.", 422)
    row = body.model_dump(mode="json")
    row.update(topic=normalize(body.topic), author=db.user_id)
    require(safe_topic(row["topic"]), "Use a short topic without customer details.", 422)
    existing = await db.rows("learning_evidence", source_id=f"eq.{body.source_id}")
    if existing:
        require(all(existing[0][k] == v for k, v in row.items() if k != "observed_at")
                and body.observed_at == datetime.fromisoformat(existing[0]["observed_at"]), "Observation ID already used.")
        return existing[0]
    return await db.insert("learning_evidence", row)


@router.get("/evidence")
async def evidence(db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    return await db.rows("learning_evidence", order="observed_at.desc,id", offset=offset, limit=100)


@router.delete("/evidence/{evidence_id}")
async def retract(evidence_id: UUID, db: BusinessStore):
    db.owner()
    await db.change("learning_evidence", evidence_id)
    return {"retracted": evidence_id}


@router.get("")
async def results(db: BusinessStore):
    db.owner()
    rows = await db.rows("learning_state", select="evaluated_at,next_run,report")
    return rows[0] if rows else {"evaluated_at": None, "report": {}}


@router.post("/refresh")
async def refresh(db: BusinessStore):
    db.owner()
    await db.profile()
    rows = await db.rows("learning_state", select="token")
    require(rows, "Apply the learning migration first.")
    async with monitor(db, "learning") as trace:
        trace["status"] = "ready" if await evaluate(db, rows[0]["token"]) else "superseded"
    require(trace["status"] == "ready", "Evidence changed. Refresh again.")
    return await results(db)
