"""Refresh changed businesses, with a periodic pass for ageing and expiry."""
import asyncio
from datetime import timedelta

from ..database.database_operations import Store
from ..database.supabase_client import now, service_request
from ..intelligence.continuous_learning import evaluate
from ..workflows.monitoring import monitor
from .failure_recovery import failure
from .system_monitoring import log


async def refresh_due():
    response = await service_request("GET", "/rest/v1/learning_state", params={
        "select": "id,business_id,token,next_run", "next_run": "lte." + now().isoformat(),
        "order": "next_run,id", "limit": 25,
    })
    for state in response.json():
        db = Store(state["business_id"])
        try:
            # Short lease. A new observation rotates the token and immediately schedules another pass.
            await db.change("learning_state", state["id"],
                            {"next_run": (now() + timedelta(minutes=5)).isoformat()},
                            token="eq." + state["token"], next_run="eq." + state["next_run"])
            async with monitor(db, "learning") as trace:
                trace["status"] = "ready" if await evaluate(db, state["token"]) else "superseded"
        except Exception as exc:
            log.warning("learning business=%s error=%s", db.id, failure(exc))


async def learn():
    while True:
        try:
            await refresh_due()
        except Exception as exc:
            log.warning("learning poll: %s", failure(exc))
        await asyncio.sleep(60)
