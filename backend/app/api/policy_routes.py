"""Versioned business controls. Changing a rule invalidates pending approvals."""
from fastapi import APIRouter, Query
from pydantic import NonNegativeInt

from ..config import settings
from ..database.supabase_client import require, rpc
from ..schemas import Input
from ..security.access_control import BusinessStore
from ..security.input_sanitization import redact, suspicious
from ..workflows.policy import Policy

router = APIRouter(prefix="/businesses/{business_id}/policy", tags=["owner controls"])


class Change(Input):
    version: NonNegativeInt
    policy: Policy


class Restore(Input):
    version: NonNegativeInt
    from_version: NonNegativeInt


@router.get("")
async def current(db: BusinessStore):
    db.owner()
    profile = await db.profile()
    return {"version": profile["policy_version"], "profile_revision": profile["revision"],
            "policy": Policy.model_validate(profile["policy"]), "creative_locks": profile["creative_rules"],
            "automation_enabled_on_server": settings.enable_auto_replies and settings.enable_delivery}


@router.get("/versions")
async def history(db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    return await db.rows("policy_versions", order="version.desc", offset=offset, limit=50)


@router.put("")
async def change(body: Change, db: BusinessStore):
    db.owner()
    profile = await db.profile()
    require(profile["policy_version"] == body.version, "Policy changed. Reload it first.")
    rules = body.policy
    require(not rules.auto_replies or rules.faq, "Add at least one verified FAQ.", 422)
    seen = set()
    for faq in rules.faq:
        key = faq.question.casefold()
        require(key not in seen and not suspicious(key) and redact(key) == key,
                "Use unique, safe FAQ questions.", 422)
        seen.add(key)
        require(profile["data"].get("facts", {}).get(faq.fact_key) == faq.answer
                and not suspicious(faq.answer) and redact(faq.answer) == faq.answer,
                "FAQ answers must exactly match safe, saved brand facts.", 422)
    version = await rpc("save_policy", tenant=db.id, actor=db.user_id, expected=body.version,
                        rules=rules.model_dump(mode="json"))
    return {"version": version, "policy": rules}


@router.post("/restore")
async def restore(body: Restore, db: BusinessStore):
    db.owner()
    rows = await db.rows("policy_versions", version=f"eq.{body.from_version}")
    require(rows or body.from_version == 0, "Policy version unavailable.", 404)
    rules = Policy.model_validate(rows[0]["policy"] if rows else {})
    # Restoring a previous style must never silently enable automation.
    rules.auto_replies = False
    return await change(Change(version=body.version, policy=rules), db)
