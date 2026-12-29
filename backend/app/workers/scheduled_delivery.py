import asyncio
from datetime import timedelta

import httpx
from fastapi import HTTPException

from ..database.database_operations import Store
from ..database.supabase_client import now
from ..integrations.instagram_publishing import publish
from .failure_recovery import failure
from .system_monitoring import log


async def deliver(job):
    db = Store(job["business_id"])
    # claim_delivery takes a row lock and switches the status before returning.
    current = await db.one("marketing_jobs", job["id"])
    if current["status"] != "sending":
        return
    try:
        external_id = await asyncio.wait_for(publish(db, current), timeout=600)
    except HTTPException as exc:
        await db.transition(current, "blocked", reason=failure(exc))
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429 and current["delivery_attempts"] < 3:
            delay = timedelta(minutes=2 ** current["delivery_attempts"])
            await db.transition(current, "approved", retry_after=(now() + delay).isoformat(),
                                reason="Instagram rate limit")
            return
        state = "failed" if exc.response.status_code in (400, 401, 403, 404, 422, 429) else "uncertain"
        await db.transition(current, state, reason=failure(exc))
    except Exception as exc:
        await db.transition(current, "uncertain", reason=failure(exc))
    else:
        await db.transition(current, "sent", delivery_id=external_id, sent_at=now().isoformat(),
                            reason=None, retry_after=None)
        log.info("sent business=%s job=%s", db.id, job["id"])
