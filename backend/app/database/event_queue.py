from uuid import uuid4

from .supabase_client import rpc


class EventQueue:
    async def enqueue(self, kind, payload, key=None, previous=None, quarantine=False):
        if self.user_id:
            return await rpc("enqueue_owner", tenant=self.id, actor=self.user_id, task=kind,
                             payload=payload, dedupe_key=key or str(uuid4()), previous=previous)
        return await rpc("enqueue_marketing", tenant=self.id, task=kind, payload=payload,
                         dedupe_key=key or str(uuid4()), previous=previous, quarantine=quarantine)
