from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime

from ..database.supabase_client import now, require
from ..intelligence.performance_analysis import report
from ..schemas import Outcome
from ..security.access_control import BusinessStore
from .campaign_routes import get_job

router = APIRouter(prefix="/businesses/{business_id}", tags=["marketing"])


@router.post("/outcomes", status_code=201)
async def record_outcome(body: Outcome, db: BusinessStore):
    db.owner()
    if body.job_id:
        await db.one("marketing_jobs", body.job_id, select="id")
    return await db.insert("marketing_outcomes", body.model_dump(mode="json"))


@router.post("/jobs/{job_id}/metrics")
async def sync_metrics(job_id: UUID, db: BusinessStore):
    """Refresh cumulative Instagram counts without adding the same likes twice."""
    from ..integrations.instagram_analytics import media_counts

    job = await get_job(job_id, db)
    require(job["kind"] == "post" and job["status"] == "sent", "Select a published post.")
    counts = await media_counts(db.id, job)
    for metric, value in counts.items():
        await db.insert("marketing_outcomes", {
            "source_id": f"instagram:{job_id}:{metric}", "metric": metric, "value": value,
            "observed_at": now().isoformat(), "job_id": str(job_id),
        }, upsert=True)
    return counts


@router.get("/dashboard")
async def dashboard(db: BusinessStore):
    db.owner()
    return await report(db)


@router.get("/calendar")
async def calendar(db: BusinessStore, start: AwareDatetime, end: AwareDatetime):
    db.owner()
    require(start < end, "End must follow start.", 422)
    return await db.rows("marketing_jobs", kind="eq.post", order="scheduled_at",
                         status="in.(ready,review,blocked,escalated,approved,sending,sent,uncertain,failed)",
                         **{"and": f"(scheduled_at.gte.{start.isoformat()},scheduled_at.lt.{end.isoformat()})"})
