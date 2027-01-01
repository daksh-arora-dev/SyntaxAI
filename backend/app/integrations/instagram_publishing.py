import asyncio
import json
import re
from datetime import datetime, timedelta
from uuid import UUID

import httpx
from fastapi import HTTPException

from ..config import settings
from ..database.supabase_client import now, require
from ..intelligence.creative_context import check_release
from ..workflows.content_validation import rule_failure


def accounts():
    try:
        config = json.loads(settings.meta_accounts.get_secret_value() or "{}")
        mapping = {}
        for tenant, item in config.items():
            identifier = str(item["account_id"])
            if not identifier.isdecimal() or not item["token"] or identifier in mapping:
                raise ValueError
            mapping[identifier] = (str(UUID(tenant)), item["token"])
        return mapping
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(503, "Check META_ACCOUNTS.") from exc


def account(tenant):
    for identifier, (owner, token) in accounts().items():
        if owner == tenant:
            return identifier, token
    raise HTTPException(503, "Connect this business in META_ACCOUNTS.")


async def publish(db, job):
    identifier, token = account(db.id)
    require(identifier == job["account_id"], "Account changed.")
    require(re.fullmatch(r"v\d+\.\d+", settings.meta_graph_version), "Check META_GRAPH_VERSION.")
    base = settings.instagram_api_url + "/"
    data, text = job["input"], job["result"]["text"]
    async with httpx.AsyncClient(base_url=base, timeout=30,
                                 headers={"Authorization": "Bearer " + token}) as client:
        if job["kind"] == "post":
            asset = await db.one("marketing_assets", data["asset_id"], select="mime")
            link = await db.asset_url(data["asset_id"])
            params = {"caption": text}
            if asset["mime"] == "video/mp4":
                params.update(media_type="REELS", video_url=link)
            else:
                params["image_url"] = link
            container = await client.post(f"{identifier}/media", data=params)
            container.raise_for_status()
            creation_id = container.json()["id"]
            for _ in range(24):
                status = await client.get(creation_id, params={"fields": "status_code"})
                status.raise_for_status()
                state = status.json()["status_code"]
                if state == "FINISHED":
                    break
                require(state == "IN_PROGRESS", "Instagram could not prepare the media.")
                await asyncio.sleep(5)
            else:
                raise HTTPException(504, "Media preparation timed out.")
            path = f"{identifier}/media_publish"
            body = {"creation_id": creation_id}
        elif data["channel"] == "dm":
            require(datetime.fromisoformat(data["received_at"]) + timedelta(hours=24) > now(),
                    "Message window expired.")
            path = f"{identifier}/messages"
            body = {"recipient": {"id": data["target"]}, "message": {"text": text}}
        else:
            path = f"{data['target']}/replies"
            body = {"message": text}

        # Recheck after slow media processing, immediately before the irreversible call.
        profile = await db.profile()
        require(profile["revision"] == job["profile_revision"] and not profile["data"]["paused"],
                "Business settings changed.")
        problem = rule_failure(text, profile["data"])
        require(not problem, problem)
        owners = await db.rows("business_members", user_id="eq." + job["approved_by"],
                               role="eq.owner", select="user_id")
        require(owners, "Approval permission changed.")
        await check_release(db, job, now())
        result = await client.post(path, json=body)
        result.raise_for_status()
        return result.json()["message_id" if path.endswith("/messages") else "id"]
