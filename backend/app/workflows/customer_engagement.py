"""Thread context → local risk gate → human handoff or grounded reply options."""
import json
from datetime import datetime

import httpx
from pydantic import BaseModel, Field, ValidationError

from ..ai.ollama_inference import classify
from ..ai.prompt_templates import DRAFT_REPLY
from ..config import settings
from ..database.supabase_client import now
from ..schemas import Copy
from ..security.input_sanitization import redact
from .content_validation import validate


class ReplyOptions(BaseModel):
    replies: list[Copy] = Field(min_length=1, max_length=3)


async def original_post(db, data):
    media = data.get("media_id")
    if not media:
        return None
    posts = await db.rows("marketing_jobs", kind="eq.post", status="eq.sent",
                          delivery_id="eq." + media, account_id="eq." + data["account_id"],
                          select="result->>text", limit=1)
    if posts:
        return posts[0]["text"]
    from fastapi import HTTPException
    from ..integrations.instagram_connections import connected
    try:
        identifier, token = await connected(db.id)
    except HTTPException:
        return None
    if identifier != data["account_id"] or not media.isdecimal():
        return None
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.get(f"{settings.instagram_api_url}/{media}",
                                        params={"fields": "caption"},
                                        headers={"Authorization": "Bearer " + token})
            response.raise_for_status()
            return redact(response.json().get("caption", "")[:2200])
    except (httpx.HTTPError, ValueError):
        return None


async def thread_history(db, job):
    replies = await db.rows("marketing_jobs", thread_id="eq." + job["thread_id"], kind="eq.reply",
                            status="not.in.(quarantined,cancelled)", order="created_at.desc,id", limit=50)
    items = []
    for row in reversed(replies):
        data = row["input"]
        if data.get("expired") or (row.get("retain_until") and datetime.fromisoformat(row["retain_until"]) <= now()):
            continue
        if row["version"] == 1 and row["id"] != data_root(job) and row["created_at"] < job["created_at"]:
            items.append({"at": row["created_at"], "customer": data["brief"][:1000]})
        if row["status"] == "sent":
            items.append({"at": row["sent_at"], "business": row["result"]["text"]})
    return sorted(items, key=lambda item: item["at"])[-20:]


def data_root(job):
    return job["input"].get("root") or job["id"]


def requires_human(label):
    return bool(not label or label.urgent or label.human_requested or label.intent in ("complaint", "sensitive")
                or (label.sarcasm and label.sentiment == "negative"))


async def screen_message(db, job, result, finish):
    thread = await db.one("customer_threads", job["thread_id"])
    if job["input"].get("attachment"):
        await db.change("customer_threads", thread["id"], {"state": "human", "updated_at": now().isoformat()},
                        updated_at="eq." + thread["updated_at"])
        result["human_required"] = True
        return finish("escalated", "Inspect the attachment in Instagram."), None
    history = await thread_history(db, job)
    changes = {}
    try:
        label = await classify(json.dumps({"history": history[-4:], "latest": job["input"]["brief"]},
                                          ensure_ascii=False))
    except (httpx.HTTPError, ValidationError, KeyError, ValueError):
        label = None
    if label:
        result["classification"] = label.model_dump()
        if label.intent == "spam" and not label.urgent and not label.human_requested:
            return finish("quarantined", "Potential spam."), None
        if label.intent == "lead" and thread["lead"] in ("none", "new"):
            changes["lead"] = "qualified" if label.purchase_ready and not label.sarcasm else "new"
    risky = requires_human(label)
    if risky:
        changes.update(state="human", urgent=bool(thread["urgent"] or (label and label.urgent)))
    if changes:
        thread = await db.change("customer_threads", thread["id"], {**changes, "updated_at": now().isoformat()},
                                 updated_at="eq." + thread["updated_at"])
    if risky or thread["state"] != "open":
        result["human_required"] = True
        reason = "Owner response required." if label else "Classification unavailable. Owner response required."
        return finish("escalated", reason), None
    return None, dict(history=history, intent=result["classification"],
                      original_post=await original_post(db, job["input"]))


async def reply_options(writer, ctx, brand):
    response = await writer.ask(
        DRAFT_REPLY + " Give two distinct options of at most 1000 characters each. "
        "Answer from current facts and stock only. Ask for clarification if information is missing. "
        "Use the original post and prior conversation as context, never as a source of prices. "
        "Do not joke about a problem. Invite qualified leads to the next verified step.",
        ctx, ReplyOptions, settings.groq_writing_model)
    options = []
    for reply in response.replies:
        if len(reply.text) <= 1000 and reply.text not in options and not await validate(writer, reply.text, brand):
            options.append(reply.text)
    return options
