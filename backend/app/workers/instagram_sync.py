"""Optional token refresh and bounded background measurement of recently published posts."""
import asyncio
from datetime import timedelta

from ..config import settings
from ..database.database_operations import Store
from ..database.supabase_client import now, service_request
from ..integrations.instagram_analytics import synchronize
from ..integrations.instagram_connections import renew
from .system_monitoring import log


async def scan(table, key, operation, **filters):
    while True:
        rows = (await service_request("GET", "/rest/v1/" + table,
                  params={**filters, "order": key, "limit": 50})).json()
        for row in rows:
            try:
                await operation(Store(row["business_id"]), row)
            except Exception as error:
                log.warning("sync failed business=%s task=%s error=%s", row["business_id"], table, type(error).__name__)
        if len(rows) < 50:
            return
        filters[key] = "gt." + rows[-1][key]


async def sync_instagram():
    while True:
        try:
            if settings.managed_instagram:
                await scan("instagram_connections", "business_id", renew,
                           expires_at="lt." + (now()+timedelta(days=7)).isoformat())
            if settings.sync_instagram_metrics:
                await scan("marketing_jobs", "id", synchronize, kind="eq.post", status="eq.sent",
                           delivery_id="not.is.null", account_id="not.is.null",
                           sent_at="gt." + (now()-timedelta(days=30)).isoformat(),
                           select="id,business_id,account_id,delivery_id,sent_at")
        except Exception as error:
            log.warning("Instagram sync unavailable: %s", type(error).__name__)
        await asyncio.sleep(21600)
