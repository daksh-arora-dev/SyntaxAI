"""Owner ingestion, signed integrations, customer privacy and event tracing."""
import re
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, Query, Request
from pydantic import AwareDatetime, Field, TypeAdapter, ValidationError

from ..database.database_operations import Store
from ..database.supabase_client import now, require, rpc
from ..schemas import Input, Outcome
from ..security.access_control import BusinessStore
from ..security.input_sanitization import redact, suspicious
from ..security.source_verification import verify_source
from ..security.webhook_verification import bounded_body

router = APIRouter(prefix="/businesses/{business_id}", tags=["intake"])
hooks = APIRouter(tags=["source webhooks"])


class Disposition(Input):
    action: Literal["dismiss", "reprocess"]
    replacement: str | None = Field(default=None, min_length=1, max_length=4000)


@router.post("/intake/receipts/{receipt_id}/review")
async def review_quarantine(receipt_id: UUID, body: Disposition, db: BusinessStore):
    db.owner()
    text = body.replacement
    require((body.action == "reprocess") == bool(text), "Supply replacement text only for reprocessing.", 422)
    require(not text or (redact(text) == text and not suspicious(text)), "Remove unsafe or private content.", 422)
    return await rpc("review_quarantine", tenant=db.id, actor=db.user_id,
                     receipt=str(receipt_id), replacement=text)


class Privacy(Input):
    comments: bool = True
    direct_messages: bool = True
    learn_comments: bool = True
    learn_private: bool = False
    private_days: int = Field(default=30, ge=1, le=365)
    messages_per_minute: int = Field(default=15, ge=1, le=120)


class Consent(Input):
    contact: bool
    learning: bool


class ProductChange(Input):
    kind: Literal["product"]
    event_id: UUID
    occurred_at: AwareDatetime
    product_id: UUID
    updated_at: AwareDatetime
    stock: int | None = Field(default=None, ge=0, le=2147483647)
    price: float | None = Field(default=None, ge=0, lt=1e12, allow_inf_nan=False)
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")
    valid_until: AwareDatetime | None = None


class Feedback(Input):
    kind: Literal["review_feedback"]
    event_id: UUID
    occurred_at: AwareDatetime
    participant: UUID
    channel: Literal["review", "survey"]
    consent: bool
    text: str = Field(min_length=1, max_length=20000)


class Measurement(Outcome):
    kind: Literal["outcome"]


Event = Annotated[ProductChange | Feedback | Measurement, Field(discriminator="kind")]


async def accept(db, event, source):
    reason = None
    if isinstance(event, Measurement):
        event_id, occurred = event.source_id, event.observed_at
        require(not event.follow_up, "Use the owner outcomes endpoint for follow-up work.", 422)
        require(not event.window_start or event.window_start <= occurred, "Invalid measurement window.", 422)
        require(event.metric == "revenue" or (not event.currency and event.value.is_integer()), "Use whole counts.", 422)
        require(event.metric != "satisfaction" or 1 <= event.value <= 5, "Use a 1–5 satisfaction score.", 422)
        payload = event.model_dump(mode="json", exclude={"kind", "follow_up"})
    else:
        event_id, occurred = event.event_id, event.occurred_at
        if isinstance(event, ProductChange):
            require(event.stock is not None or event.price is not None or event.valid_until,
                    "Supply stock, price or expiry.", 422)
            require(bool(event.currency) == (event.price is not None), "Price and currency must be paired.", 422)
            payload = event.model_dump(mode="json", exclude_none=True, exclude={"kind", "event_id", "occurred_at"})
        else:
            text = redact(event.text)
            if not event.consent or not text.strip() or suspicious(text) or len(text) > 4000:
                reason = "Missing consent" if not event.consent else "Unsafe or oversized input"
            payload = {"channel": event.channel, "participant": str(event.participant), "consent": event.consent,
                       "brief": text[:4000] if event.consent else "",
                       "fingerprint": str(uuid5(UUID(db.id), " ".join(re.findall(r"\w+", text.casefold()))))
                       if event.consent else None}
    require(occurred <= now() + timedelta(seconds=30), "Event timestamp is in the future.", 422)
    return await rpc("accept_input", tenant=db.id, origin=source, event_id=str(event_id),
                     event_kind=event.kind, happened=occurred.isoformat(), payload=payload, hold_reason=reason)


@router.post("/intake", status_code=202)
async def ingest(body: Event, db: BusinessStore):
    db.owner()
    return await accept(db, body, "owner")


@hooks.post("/webhooks/sources/{source_id}", status_code=202)
async def external(source_id: UUID, request: Request):
    raw = await bounded_body(request, 96000)
    tenant, kinds = verify_source(source_id, request.headers.get("x-timestamp", ""),
                                  request.headers.get("x-signature", ""), raw)
    try:
        body = TypeAdapter(Event).validate_json(raw)
    except ValidationError:
        require(False, "Invalid source event.", 422)
    require(body.kind in kinds, "Source cannot submit this event type.", 403)
    return await accept(Store(tenant), body, str(source_id))


@router.get("/intake/privacy")
async def privacy(db: BusinessStore):
    db.owner()
    settings = await db.rows("intake_settings")
    return settings[0] if settings else Privacy()


@router.put("/intake/privacy")
async def configure(body: Privacy, db: BusinessStore):
    db.owner()
    return await db.insert("intake_settings", body.model_dump(), upsert=True)


@router.put("/intake/permissions/{participant}")
async def consent(participant: UUID, body: Consent, db: BusinessStore):
    db.owner()
    require(body.contact or not body.learning, "Learning requires contact permission.", 422)
    return await db.insert("customer_permissions", dict(participant=str(participant), **body.model_dump(),
                           updated_at=now().isoformat()), upsert=True)


@router.get("/intake/receipts")
async def receipts(db: BusinessStore, offset: int = Query(0, ge=0), quarantined: bool = False):
    db.owner()
    filters = {"disposition": "eq.quarantined"} if quarantined else {}
    return await db.rows("intake_receipts", order="created_at.desc,id", limit=100, offset=offset, **filters)


@router.get("/intake/receipts/{receipt_id}")
async def trace(receipt_id: UUID, db: BusinessStore):
    db.owner()
    receipt = await db.one("intake_receipts", receipt_id)
    job = await db.one("marketing_jobs", receipt["job_id"],
                       select="id,kind,status,attempts,reason,event_type,event_source,occurred_at,updated_at")
    return {"receipt": receipt, "workflow": job}
