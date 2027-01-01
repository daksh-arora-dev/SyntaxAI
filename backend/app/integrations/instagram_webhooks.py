import re
from datetime import datetime, timezone
from uuid import UUID, uuid5

from fastapi import Request

from ..database.database_operations import Store
from ..security.input_sanitization import redact, suspicious
from ..security.webhook_verification import verify_payload
from .instagram_publishing import accounts


def messages(entry):
    for change in entry.get("changes", []):
        if change.get("field") == "comments":
            value = change["value"]
            yield ("comment", value.get("id"), value.get("from", {}).get("id"),
                   value.get("text"), None, value.get("parent_id") or value.get("id"),
                   (value.get("media") or {}).get("id"))
    for event in entry.get("messaging", []):
        message = event.get("message", {})
        if not message.get("is_echo") and not message.get("is_deleted"):
            yield ("dm", message.get("mid"), event["sender"]["id"], message.get("text"),
                   event.get("timestamp"), event["sender"]["id"], None)


async def receive(request: Request):
    payload = await verify_payload(request)
    mapping = accounts()
    for entry in payload["entry"]:
        identifier = str(entry["id"])
        if identifier not in mapping:
            continue
        db = Store(mapping[identifier][0])
        for channel, external, sender, text, timestamp, root, media in messages(entry):
            if not external or not sender or str(sender) == identifier or not text:
                continue
            target = str(sender if channel == "dm" else external)
            if not target.isdecimal():
                continue
            data = {"brief": redact(text[:4000]), "channel": channel, "target": target,
                    "account_id": identifier, "thread_root": str(root) if str(root).isdecimal() else target}
            # Tenant-local equality keys for detecting repeat senders and copied messages.
            data["participant"] = str(uuid5(UUID(db.id), f"{identifier}:{sender}"))
            normalized = " ".join(re.findall(r"\w+", data["brief"].casefold()))
            if normalized:
                data["fingerprint"] = str(uuid5(UUID(db.id), "message:" + normalized))
            if media and str(media).isdecimal():
                data["media_id"] = str(media)
            if channel == "dm":
                if not timestamp:
                    continue
                data["received_at"] = datetime.fromtimestamp(timestamp / 1000, timezone.utc).isoformat()
            key = f"instagram:{identifier}:{channel}:{external}"
            await db.enqueue("reply", data, key, quarantine=suspicious(text) or len(text) > 4000)
    return {"received": True}
