import asyncio
import logging

from ..database.supabase_client import rpc
from .failure_recovery import failure

log = logging.getLogger("marketing")


async def expire_data():
    while True:
        try:
            await rpc("expire_marketing_data")
        except Exception as exc:
            log.error("retention error=%s", failure(exc))
        await asyncio.sleep(3600)


async def send_alerts():
    """Single operator endpoint. A stable event ID allows receiver deduplication."""
    from datetime import timedelta
    import httpx
    from ..config import settings
    from ..database.database_operations import Store
    from ..database.supabase_client import now, service_request
    url = settings.workflow_alert_url.get_secret_value()
    token = settings.workflow_alert_token.get_secret_value()
    if not url.startswith("https://") or not token:
        log.error("Alerts require HTTPS and a bearer token.")
        return
    while True:
        try:
            rows = (await service_request("GET", "/rest/v1/operational_alerts", params={
                "delivered_at": "is.null", "next_try": "lte." + now().isoformat(),
                "attempts": "lt.5", "order": "next_try", "limit": 30})).json()
            async with httpx.AsyncClient(timeout=8) as client:
                for row in rows:
                    db = Store(row["business_id"])
                    attempt = row["attempts"] + 1
                    try:
                        await db.change("operational_alerts", row["id"],
                            dict(attempts=attempt, next_try=(now()+timedelta(minutes=2**attempt)).isoformat()),
                            attempts="eq." + str(attempt-1), delivered_at="is.null")
                        payload = {key: row[key] for key in ("business_id","id","resource_id","event","created_at")}
                        response = await client.post(url, json=payload, headers={"Authorization": "Bearer " + token})
                        if response.is_success:
                            await db.change("operational_alerts", row["id"], dict(delivered_at=now().isoformat()))
                    except Exception as error:
                        log.warning("Alert delivery %s: %s", row["id"], type(error).__name__)
        except Exception as error:
            log.error("Alert scan: %s", type(error).__name__)
        await asyncio.sleep(60)
