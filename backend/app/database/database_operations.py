from uuid import UUID

from .event_queue import EventQueue
from .file_storage import FileStorage
from .supabase_client import now, require, service_request


class Store(FileStorage, EventQueue):
    def __init__(self, business_id, user_id=None, role=None):
        self.id = str(UUID(str(business_id)))
        self.user_id = str(user_id) if user_id else None
        self.role = role

    async def rows(self, table, **filters):
        filters["business_id"] = "eq." + self.id
        response = await service_request("GET", f"/rest/v1/{table}", params=filters)
        return response.json()

    async def one(self, table, item_id, **filters):
        rows = await self.rows(table, id=f"eq.{UUID(str(item_id))}", **filters)
        require(rows, "Record unavailable.", 404)
        return rows[0]

    async def insert(self, table, data, upsert=False):
        prefer = "return=representation"
        if upsert:
            prefer += ",resolution=merge-duplicates"
        response = await service_request(
            "POST", f"/rest/v1/{table}", headers={"Prefer": prefer},
            json={**data, "business_id": self.id},
        )
        return response.json()[0]

    async def change(self, table, item_id, data=None, **conditions):
        params = {"business_id": "eq." + self.id, "id": f"eq.{UUID(str(item_id))}", **conditions}
        response = await service_request(
            "DELETE" if data is None else "PATCH", f"/rest/v1/{table}", params=params,
            headers={"Prefer": "return=representation"}, json=data,
        )
        rows = response.json()
        require(rows, "Record changed or missing. Refresh and retry.")
        return rows[0]

    async def transition(self, job, status, **updates):
        return await self.change(
            "marketing_jobs", job["id"],
            dict(status=status, updated_at=now().isoformat(), **updates),
            status="eq." + job["status"], attempts=f"eq.{job['attempts']}",
            updated_at="eq." + job["updated_at"],
        )

    async def profile(self):
        rows = await self.rows("brand_profiles")
        require(rows, "Save a brand profile first.")
        return rows[0]
