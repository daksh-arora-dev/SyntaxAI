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
