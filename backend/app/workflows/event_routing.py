"""Validate the route before inference and handle events that never generate outbound copy."""
from datetime import datetime

import httpx
from fastapi import HTTPException

from ..ai.ollama_inference import classify
from ..database.supabase_client import now, require

TASKS = {"brand", "directions", "campaign", "post", "reply", "image", "video", "index",
         "rebalance", "insights", "review_feedback", "catalog_change", "performance"}


async def authorize(db, job):
    require(job["kind"] in TASKS and job.get("business_id", db.id) == db.id, "Invalid workflow.", 403)
    actor = job.get("requested_by")
    if actor or job.get("event_source") == "owner-api":
        require(actor and await db.rows("business_members", user_id=f"eq.{actor}", role="eq.owner", select="role"),
                "Requester no longer has owner access.", 403)
    if job.get("event_type") == "customer":
        require(job["kind"] in ("reply", "review_feedback"), "Invalid customer workflow.", 403)
    require(not job["input"].get("expired") and
            (not job.get("retain_until") or datetime.fromisoformat(job["retain_until"]) > now()), "Input expired.")
    if job["kind"] in ("reply", "review_feedback") and job["input"].get("participant"):
        opted_out = await db.rows("customer_permissions", participant="eq." + job["input"]["participant"],
                                  contact="eq.false", select="participant")
        require(not opted_out, "Contact withdrawn.")


async def review_feedback(data):
    require(data.get("consent"), "Review consent required.")
    try:
        label = await classify(data["brief"])
    except (httpx.HTTPError, KeyError, ValueError):
        return {"status": "escalated", "risk": "human", "result": {},
                "reason": "Classification unavailable. Review the feedback."}
    status = "ready"
    if label.intent == "spam" and not label.urgent and not label.human_requested:
        status = "quarantined"
    elif label.intent in ("sensitive", "complaint") or label.urgent or label.human_requested:
        status = "escalated"
    result = {"status": status, "result": {"classification": label.model_dump()}}
    if status == "escalated":
        result.update(risk="human", reason="Urgent feedback." if label.urgent else "Owner review required.")
    return result


async def catalog_change(db, data):
    # A product edit rotates the profile revision. Never invalidate a fresh regeneration.
    profiles = await db.rows("brand_profiles", select="revision")
    affected = []
    if profiles:
        cursor = {}
        while True:
            rows = await db.rows("marketing_jobs", kind="eq.post", status="in.(approved,review,ready)",
                                 select="id,status,attempts,updated_at,input->product_ids,profile_revision",
                                 order="id", limit=100, **cursor)
            for row in rows:
                if row["profile_revision"] == profiles[0]["revision"]:
                    continue
                if row.get("product_ids") and data["product_id"] not in row["product_ids"]:
                    continue
                try:
                    await db.transition(row, "blocked", reason="Catalog changed. Check facts and regenerate.")
                except HTTPException as exc:
                    if exc.status_code != 409:
                        raise
                else:
                    affected.append(row["id"])
            if len(rows) < 100:
                break
            cursor = {"id": "gt." + rows[-1]["id"]}
    return {"status": "ready", "result": {**data, "blocked_posts": affected}}


async def performance(db, data):
    item = await db.one("marketing_outcomes", data["measurement_id"],
                        select="id,job_id,decision_id,metric,value,observed_at,source,currency,window_start")
    # The analytics sync overwrites cumulative counts. The trigger snapshots both readings.
    item.update(value=data["value"], observed_at=data["observed_at"])
    previous = data.get("previous")
    return {"status": "ready", "result": {"measurement": item, "previous": previous,
            "change": item["value"] - previous["value"] if previous else None}}
