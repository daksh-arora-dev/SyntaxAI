import asyncio
from datetime import timedelta

import httpx
from fastapi import HTTPException

from ..database.database_operations import Store
from ..database.supabase_client import now, service_request
from ..integrations.instagram_publishing import container_status, publish
from .failure_recovery import failure
from .system_monitoring import log


async def deliver(job):
    db = Store(job["business_id"])
    # claim_delivery takes a row lock and switches the status before returning.
    current = await db.one("marketing_jobs", job["id"])
    if (current["status"] != "sending" or current.get("dispatched_at") or current.get("delivery_id")
            or current.get("approval_id") != job.get("approval_id")
            or current["delivery_attempts"] != job["delivery_attempts"]):
        return
    try:
        external_id = await asyncio.wait_for(publish(db, current), timeout=600)
    except HTTPException as exc:
        await db.transition(current, "blocked", reason=failure(exc))
    except httpx.HTTPStatusError as exc:
        if ((exc.response.status_code == 429 or (not current.get("dispatched_at") and
                exc.response.status_code >= 500)) and current["delivery_attempts"] < 3):
            delay = timedelta(minutes=2 ** current["delivery_attempts"])
            await db.transition(current, "approved", retry_after=(now() + delay).isoformat(),
                                reason="Instagram preparation or rate limit")
            return
        state = "failed" if exc.response.status_code in (400, 401, 403, 404, 422, 429) else "uncertain"
        await db.transition(current, state, reason=failure(exc))
    except Exception as exc:
        if (not current.get("dispatched_at") and isinstance(exc, (httpx.TransportError, TimeoutError))
                and current["delivery_attempts"] < 3):
            await db.transition(current, "approved", retry_after=(now()+timedelta(minutes=5)).isoformat(),
                                reason="Preparation interrupted before dispatch")
            return
        status = "uncertain" if current.get("dispatched_at") else "failed"
        await db.transition(current, status, reason=failure(exc))
    else:
        await db.transition(current, "sent", delivery_id=external_id, sent_at=now().isoformat(),
                            reason=None, retry_after=None)
        log.info("sent business=%s job=%s", db.id, job["id"])


async def reconcile(db, job):
    """A read-only status lookup cannot initiate another publish."""
    if job["status"] != "uncertain" or not job.get("container_id"):
        return job
    try:
        state = await container_status(db, job)
    except (HTTPException, httpx.HTTPError, ValueError, KeyError):
        state = "UNAVAILABLE"
    checks = job["recovery_checks"] + 1
    values = dict(recovery_checks=checks, reconciliation={"platform_status": state, "checked_at": now().isoformat()})
    if state == "PUBLISHED":
        return await db.transition(job, "sent", sent_at=job["dispatched_at"] or now().isoformat(),
                                   reason="Publication confirmed. Add media ID to sync metrics.", **values)
    if state in ("ERROR", "EXPIRED"):
        return await db.transition(job, "failed", reason=f"Instagram container {state.lower()}.", **values)
    return await db.transition(job, "uncertain", reason="Confirm delivery before retrying.",
                               recovery_at=(now() + timedelta(minutes=1)).isoformat(), **values)


async def recover_deliveries():
    while True:
        try:
            cutoff = (now() - timedelta(minutes=1)).isoformat()
            params = {"status": "eq.uncertain", "container_id": "not.is.null", "recovery_checks": "lt.5",
                      "updated_at": "lte." + cutoff, "order": "updated_at", "limit": 20}
            jobs = (await service_request("GET", "/rest/v1/marketing_jobs", params=params)).json()
            for job in jobs:
                await reconcile(Store(job["business_id"]), job)
        except Exception as exc:
            log.warning("delivery reconciliation: %s", failure(exc))
        await asyncio.sleep(60)
