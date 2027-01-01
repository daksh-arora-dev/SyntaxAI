"""Signed external events. Bind the sender to one tenant and an explicit set of operations."""
import hashlib
import hmac
import json
import time
from uuid import UUID

from fastapi import HTTPException

from ..config import settings
from ..database.supabase_client import require


def verify_source(source_id, timestamp, signature, raw):
    try:
        connection = json.loads(settings.source_connections.get_secret_value())[str(source_id)]
        tenant = str(UUID(connection["business_id"]))
        secret = connection["secret"].encode()
        kinds = connection["kinds"]
        seconds = int(timestamp)
    except (AttributeError, ValueError, TypeError, KeyError) as exc:
        raise HTTPException(403, "Unknown or invalid source.") from exc
    require(len(secret) >= 32 and isinstance(kinds, list) and abs(time.time() - seconds) <= 300,
            "Source unavailable or timestamp expired.", 403)
    signed = f"{source_id}.{timestamp}.".encode() + raw
    expected = "sha256=" + hmac.new(secret, signed, hashlib.sha256).hexdigest()
    require(hmac.compare_digest(expected.encode(), signature.encode()), "Invalid signature.", 403)
    return tenant, kinds
