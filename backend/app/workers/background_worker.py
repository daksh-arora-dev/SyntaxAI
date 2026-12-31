"""Run with python -m app.workers.background_worker from backend/."""
import asyncio
import logging

import httpx

from ..config import settings
from ..database.database_operations import Store
from ..database.supabase_client import rpc
from ..workflows.orchestrator import run_job
from .failure_recovery import failure
from .generation_scheduler import schedule_drafts
from .scheduled_delivery import deliver
from .system_monitoring import expire_data, log


async def process(message):
    job = message["job"]
    db = Store(job["business_id"])
    log.info("start business=%s job=%s task=%s", db.id, job["id"], job["kind"])
    try:
        result = await asyncio.wait_for(run_job(db, job), timeout=780)
    except Exception as exc:
        transient = isinstance(exc, (httpx.TransportError, TimeoutError))
        if isinstance(exc, httpx.HTTPStatusError):
            transient = exc.response.status_code in (429, 500, 502, 503, 504)
        if transient and job["attempts"] < 3:
            log.warning("retry after queue lease job=%s error=%s", job["id"], failure(exc))
            return
        result = {"status": "failed", "reason": failure(exc)}
    await db.transition(job, **result)
    await rpc("ack_marketing", message_id=message["message_id"])
    log.info("finish job=%s status=%s", job["id"], result["status"])


async def poll(function, handler):
    while True:
        try:
            item = await rpc(function)
            if item:
                await handler(item)
                continue
        except Exception as exc:
            log.error("worker=%s error=%s", function, failure(exc))
        await asyncio.sleep(settings.poll_seconds)


async def main():
    if not settings.supabase_url or not settings.supabase_secret_key.get_secret_value():
        raise SystemExit("Set SUPABASE_URL and SUPABASE_SECRET_KEY in backend/.env")
    loops = [poll("claim_marketing", process), schedule_drafts(), expire_data()]
    if settings.enable_delivery:
        loops.append(poll("claim_delivery", deliver))
    await asyncio.gather(*loops)


def start():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())


if __name__ == "__main__":
    start()
