import re
from datetime import datetime, timezone
from uuid import UUID, uuid5

from fastapi import Request

from ..database.database_operations import Store
from ..database.supabase_client import now, rpc, service_request
from ..config import settings
from ..security.input_sanitization import redact, suspicious
from ..security.webhook_verification import verify_payload
from .instagram_publishing import accounts


def messages(entry):
    for change in entry.get("changes") or []:
        if not isinstance(change, dict) or change.get("field") != "comments":
            continue
        value = change.get("value")
        if not isinstance(value, dict) or not isinstance(value.get("from"), dict):
            continue
        media = value.get("media")
        yield ("comment", value.get("id"), value["from"].get("id"), value.get("text"), None,
               value.get("parent_id") or value.get("id"), media.get("id") if isinstance(media, dict) else None)
    for event in entry.get("messaging") or []:
        if not isinstance(event, dict) or not isinstance(event.get("sender"), dict):
            continue
        message = event.get("message")
        if isinstance(message, dict) and not message.get("is_echo") and not message.get("is_deleted"):
            sender = event["sender"].get("id")
            attachment = bool(message.get("attachments") or message.get("is_unsupported"))
            text = message.get("text") or ("Attachment requires review" if attachment else None)
            yield ("dm", message.get("mid"), sender, text, event.get("timestamp"), sender, attachment)


async def receive(request: Request):
    payload = await verify_payload(request)
    mapping = accounts()
    receipts = []
    for entry in payload["entry"]:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        identifier = str(entry["id"])
        if settings.managed_instagram and identifier.isdecimal():
            links = (await service_request("GET", "/rest/v1/instagram_connections", params={
                "account_id": "eq." + identifier, "select": "business_id"})).json()
            if links:
                mapping[identifier] = (links[0]["business_id"], None)
        if identifier not in mapping:
            continue
        db = Store(mapping[identifier][0])
        for channel, external, sender, text, timestamp, root, media in messages(entry):
            if not external or not sender or str(sender) == identifier or not isinstance(text, str) or not text:
                continue
            target = str(sender if channel == "dm" else external)
            if not target.isdecimal() or not str(sender).isdecimal() or len(str(external)) > 512:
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
                if media:
                    data["attachment"] = True
                if not isinstance(timestamp, int) or not 0 < timestamp <= (now().timestamp() + 30) * 1000:
                    continue
                data["received_at"] = datetime.fromtimestamp(timestamp / 1000, timezone.utc).isoformat()
            key = f"instagram:{identifier}:{channel}:{external}"
            unsafe = len(text) > 4000 or suspicious(text) or not data["brief"].strip()
            receipt = await rpc("accept_input", tenant=db.id, origin="instagram", event_id=key,
                                event_kind="reply", happened=data.get("received_at") or now().isoformat(),
                                payload=data, hold_reason="Unsafe or oversized input" if unsafe else None)
            receipts.append(receipt["id"])
    return {"received": True, "receipts": receipts}
