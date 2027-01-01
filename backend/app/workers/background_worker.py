"""Run with python -m app.workers.background_worker from backend/."""
import asyncio
import logging

import httpx
from fastapi import HTTPException

from ..config import settings
from ..database.database_operations import Store
from ..database.supabase_client import rpc
from ..workflows.orchestrator import run_job
from ..workflows.monitoring import monitor
from .failure_recovery import failure
from .generation_scheduler import schedule_drafts
from .learning_worker import learn
from .scheduled_delivery import deliver, recover_deliveries
from .system_monitoring import expire_data, log


async def process(message):
    job = message["job"]
    db = Store(job["business_id"])
    log.info("start business=%s job=%s task=%s", db.id, job["id"], job["kind"])
    try:
        async with monitor(db, job["kind"], job) as trace:
            try:
                result = await asyncio.wait_for(run_job(db, job), timeout=780)
            except Exception as exc:
                transient = isinstance(exc, (httpx.TransportError, TimeoutError))
                if isinstance(exc, httpx.HTTPStatusError):
                    transient = exc.response.status_code in (429, 500, 502, 503, 504)
                if transient and job["attempts"] < 3:
                    trace["status"] = "retry"
                    log.warning("retry after queue lease job=%s error=%s", job["id"], failure(exc))
                    return
                result = {"status": "failed", "reason": failure(exc)}
            try:
                await db.transition(job, **result)
            except HTTPException as exc:
                if result.get("approval_mode") != "faq" or exc.status_code != 409:
                    raise
                result = dict(status="review", risk="low", result=result["result"],
                              profile_revision=result["profile_revision"], reason="Owner review required.")
                await db.transition(job, **result)
            classification = (result.get("result") or {}).get("classification") or {}
            trace.update(status=result["status"], profile_revision=result.get("profile_revision"),
                         intent=classification.get("intent"))
    except HTTPException as exc:
        if exc.status_code != 423:
            raise
        result = {"status": "failed", "reason": failure(exc)}
        await db.transition(job, **result)
    if message.get("message_id") is not None:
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
    from .instagram_sync import sync_instagram
    loops = [poll("claim_marketing", process), poll("claim_priority_reply", process), sync_instagram(), schedule_drafts(), expire_data(), learn()]
    if settings.enable_delivery:
        loops.extend([poll("claim_delivery", deliver), recover_deliveries()])
    if settings.workflow_alert_url.get_secret_value():
        from .system_monitoring import send_alerts
        loops.append(send_alerts())
    await asyncio.gather(*loops)


def start():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())


if __name__ == "__main__":
    start()
