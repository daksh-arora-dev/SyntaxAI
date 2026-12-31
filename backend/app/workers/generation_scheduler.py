"""Populate calendar drafts for campaigns that opted into automatic generation."""
import asyncio
from datetime import datetime, timedelta

from ..database.database_operations import Store
from ..database.supabase_client import now, service_request
from .failure_recovery import failure
from .system_monitoring import log


async def queue_due(campaign):
    db = Store(campaign["business_id"])
    data, result = campaign["input"], campaign["result"]
    deadline = now() + timedelta(hours=data.get("lead_hours", 24))
    complete = True
    for index, (at, post) in enumerate(zip(result["suggested_times"], result["posts"], strict=True)):
        if datetime.fromisoformat(at) > deadline:
            complete = False
            continue
        key = f"campaign:{campaign['id']}:{index}"
        if await db.rows("marketing_jobs", request_key="eq." + key, select="id"):
            continue
        await db.enqueue("post", dict(brief=data["brief"], planned_post=post, studio_schedule=at,
                                      campaign_id=campaign["id"], asset_id=data.get("asset_id"),
                                      style=data.get("style")), key)
    if complete:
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
