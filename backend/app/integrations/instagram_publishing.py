import asyncio
import json
import re
from datetime import datetime, timedelta
from uuid import UUID

import httpx
from fastapi import HTTPException

from ..config import settings
from .instagram_connections import connected
from ..database.supabase_client import now, require, rpc
from ..workflows.content_validation import release_checks
from ..workflows.policy import faq_answer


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


async def prepare(client, identifier, params):
    response = await client.post(f"{identifier}/media", data=params)
    response.raise_for_status()
    key = str(response.json()["id"])
    require(key.isdecimal(), "Invalid Instagram container.")
    for _ in range(24):
        status = await client.get(key, params={"fields": "status_code"})
        status.raise_for_status()
        state = status.json()["status_code"]
        if state == "FINISHED":
            return key
        require(state == "IN_PROGRESS", "Instagram could not prepare the media.")
        await asyncio.sleep(5)
    raise HTTPException(504, "Media preparation timed out.")


async def prepare_post(client, db, identifier, text, files):
    params = {"caption": text}
    if len(files) > 1:
        require(2 <= len(files) <= 10 and all(f["mime"] == "image/jpeg" for f in files),
                "A carousel requires two to ten images.")
        children = []
        for file in files:
            children.append(await prepare(client, identifier, {
                "image_url": await db.asset_url(file["id"]), "is_carousel_item": "true"}))
        params.update(media_type="CAROUSEL", children=",".join(children))
    else:
        file = files[0]
        link = await db.asset_url(file["id"])
        if file["mime"] == "video/mp4":
            params.update(media_type="REELS", video_url=link)
        else:
            params["image_url"] = link
    return await prepare(client, identifier, params)


async def publish(db, job):
    identifier, token = await connected(db.id)
    require(identifier == job["account_id"], "Account changed.")
    require(re.fullmatch(r"v\d+\.\d+", settings.meta_graph_version), "Check META_GRAPH_VERSION.")
    base = settings.instagram_api_url + "/"
    data, text = job["input"], job["result"]["text"]
    creation_id = None
    require(job.get("approval_id") and not job.get("delivery_id"), "Missing or completed authorization.")
    await release_checks(db, job, now(), instagram=True)
    async with httpx.AsyncClient(base_url=base, timeout=30,
                                 headers={"Authorization": "Bearer " + token}) as client:
        if job["kind"] == "post":
            from ..workflows.media_review import verify_files
            files = await verify_files(db, job)
            creation_id = await prepare_post(client, db, identifier, text, files)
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
        profile = await release_checks(db, job, now(), instagram=True)
        if job.get("approval_mode") == "faq":
            require(settings.enable_auto_replies and profile["policy"].get("auto_replies")
                    and faq_answer(job, profile, job["result"].get("classification", {})) == text,
                    "Automatic reply permission changed.")
        claimed = await rpc("begin_dispatch", tenant=db.id, job=job["id"], action=job["approval_id"],
                            attempt=job["delivery_attempts"], container=creation_id)
        job.update(claimed)
        result = await client.post(path, json=body)
        result.raise_for_status()
        receipt = result.json()["message_id" if path.endswith("/messages") else "id"]
        if not receipt:
            raise ValueError("Missing delivery receipt")
        return str(receipt)


async def container_status(db, job):
    identifier, token = await connected(db.id)
    require(job["account_id"] == identifier, "Account changed.")
    container = job["container_id"]
    require(container.isdecimal(), "Invalid container ID.")
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(f"{settings.instagram_api_url}/{container}", params={"fields": "status_code"},
                                    headers={"Authorization": "Bearer " + token})
        response.raise_for_status()
        return response.json()["status_code"]
