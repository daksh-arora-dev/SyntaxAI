import httpx
from fastapi import HTTPException

from ..config import settings
from ..database.supabase_client import require
from .instagram_connections import connected


async def media_counts(tenant, job):
    identifier, token = await connected(tenant)
    require(identifier == job["account_id"], "Account changed.")
    url = f"{settings.instagram_api_url}/{job['delivery_id']}"
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(url, params={"fields": "like_count,comments_count"},
                                        headers={"Authorization": "Bearer " + token})
            response.raise_for_status()
            data = response.json()
            for metric in ("reach", "views", "saved", "shares"):
                insights = await client.get(url + "/insights", params={"metric": metric},
                                            headers={"Authorization": "Bearer " + token})
                if insights.status_code in (400, 403):
                    continue
                insights.raise_for_status()
                for row in insights.json().get("data", []):
                    values = row.get("values") or [row.get("total_value", {})]
                    if row.get("name") == metric and isinstance(values[-1].get("value"), int):
                        data[metric] = values[-1]["value"]
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Instagram metrics unavailable.") from exc
    return {name: data[field] for name, field in
            (("likes", "like_count"), ("comments", "comments_count"), ("reach", "reach"),
             ("saves", "saved"), ("shares", "shares"), ("views", "views")) if field in data}


async def synchronize(db, job):
    from ..database.supabase_client import now
    stamp = now().isoformat()
    counts = await media_counts(db.id, job)
    for metric, value in counts.items():
        await db.insert("marketing_outcomes", {
            "source_id": f"instagram:{job['id']}:{metric}", "metric": metric, "value": value,
            "observed_at": stamp, "job_id": job["id"], "source": "instagram",
            "window_start": job["sent_at"],
        }, upsert=True)
    return counts
