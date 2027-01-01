import hashlib
import hmac
import json

from fastapi import HTTPException, Request

from ..config import settings
from ..database.supabase_client import require


async def verify(request: Request):
    params = request.query_params
    token = settings.meta_verify_token.get_secret_value()
    require(token and params.get("hub.mode") == "subscribe" and
            hmac.compare_digest(token.encode(), params.get("hub.verify_token", "").encode()),
            "Verification failed.", 403)
    return params.get("hub.challenge", "")


async def bounded_body(request, maximum):
    body = bytearray()
    async for chunk in request.stream():
        require(len(body) + len(chunk) <= maximum, "Payload too large.", 413)
        body.extend(chunk)
    return bytes(body)


async def verify_payload(request: Request):
    secret = settings.meta_app_secret.get_secret_value()
    require(secret, "Configure META_APP_SECRET.", 503)
    raw = await bounded_body(request, 2_000_000)
    signature = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    require(hmac.compare_digest(signature.encode(), request.headers.get(
        "x-hub-signature-256", "").encode()), "Invalid signature.", 403)
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(400, "Invalid event JSON.") from exc
    require(isinstance(payload, dict) and isinstance(payload.get("entry"), list) and payload.get("object") == "instagram", "Invalid source.", 400)
    return payload
