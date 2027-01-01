"""Populate calendar drafts for campaigns that opted into automatic generation."""
import asyncio
from datetime import datetime, timedelta

from ..database.database_operations import Store
from ..database.supabase_client import now, service_request
from ..workflows.campaign_planning import campaign_draft
from ..workflows.monitoring import control
from .failure_recovery import failure
from .system_monitoring import log


async def queue_due(campaign):
    db = Store(campaign["business_id"])
    if (await control(db, "campaign"))["paused"] or (await control(db, "post"))["paused"]:
        return
    data, result = campaign["input"], campaign["result"]
    deadline = now() + timedelta(hours=data.get("lead_hours", 24))
    slots = await db.rows("campaign_slots", campaign_id="eq." + campaign["id"])
    calendar = {s["position"]: s for s in slots}
    complete = True
    for index, at in enumerate(result["suggested_times"]):
        slot = calendar.get(index)
        if slot:
            at = slot["scheduled_at"]
        if datetime.fromisoformat(at) <= now():
            continue
        if (slot and slot["paused"]) or datetime.fromisoformat(at) > deadline:
            complete = False
            continue
        await campaign_draft(db, campaign, index, slot=slot, automatic=True)
    if complete:
        if data.get("replenish") and not campaign.get("renewal_stopped") and any(slot["paused"] for slot in slots):
            return
        if data.get("replenish") and not campaign.get("renewal_stopped"):
            interval = timedelta(days=data["interval_days"])
            last = max(datetime.fromisoformat(s["scheduled_at"]) for s in slots) if slots else max(
                datetime.fromisoformat(at) for at in result["suggested_times"])
            first = last + interval
            while first <= now():
                first += interval
            dates = [first + i * interval for i in range(data["count"])]
            if not result.get("expires_at") or dates[-1] < datetime.fromisoformat(result["expires_at"]):
                follow = {**data, "slots": [{"at": d.isoformat(), "score": 1} for d in dates],
                          "previous_campaign": campaign["id"]}
                db.user_id = campaign.get("requested_by")
                if db.user_id:
                    await db.enqueue("campaign", follow, "renew:" + campaign["id"])
        await db.transition(campaign, "ready", result={**result, "drafts_queued": True})


async def schedule_drafts():
    while True:
        try:
            cursor = None
            while True:
                params = {"kind": "eq.campaign", "status": "eq.ready", "input->>auto_generate": "eq.true",
                          "result->>drafts_queued": "is.null", "order": "id", "limit": 50}
                if cursor:
                    params["id"] = "gt." + cursor
                rows = (await service_request("GET", "/rest/v1/marketing_jobs", params=params)).json()
                for campaign in rows:
                    try:
                        await queue_due(campaign)
                    except Exception as exc:
                        log.warning("campaign=%s error=%s", campaign["id"], failure(exc))
                if len(rows) < 50:
                    break
                cursor = rows[-1]["id"]
        except Exception as exc:
            log.warning("generation scheduler: %s", failure(exc))
        await asyncio.sleep(60)
