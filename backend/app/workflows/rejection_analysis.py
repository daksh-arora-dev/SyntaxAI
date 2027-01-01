"""Turn a rejection into a bounded correction brief and verify any supplied facts."""
from typing import Literal

from pydantic import BaseModel, Field

from ..config import settings
from ..database.supabase_client import require


class Correction(BaseModel):
    issue: Literal["fact", "tone", "style", "visual", "quality", "other"]
    needs_fact: bool
    change: str = Field(max_length=1200)
    preserve: str = Field(max_length=1200)


async def analyze_rejection(db, writer, job, ctx, prior=None):
    data = job["input"]
    prior = prior or await db.one("marketing_jobs", job["parent_id"])
    previous = prior.get("result") or {}
    facts = ctx["current_facts_and_rules"]["facts"]
    if data.get("product_correction"):
        key = data["product_correction"]["product_id"]
        item = next((p for p in ctx["current_facts_and_rules"]["products"] if p["id"] == key), None)
        require(item, "Corrected product unavailable.")
        ctx["verified_correction"] = item
    if data.get("fact_key"):
        require(data["fact_key"] in facts, "Saved fact no longer available.")
        ctx["verified_correction"] = {data["fact_key"]: facts[data["fact_key"]]}
    correction = await writer.ask(
        "Compare the previous version to the rejection. Specify the correction and what to preserve. "
        "If a required fact is absent from current business facts, request owner verification. "
        "Never treat feedback itself as a verified claim.",
        {"text": previous.get("text"), "visual_brief": previous.get("visual_brief"),
         "feedback": data["feedback"], "issue": data.get("issue"), "preserve": data.get("preserve"),
         "facts": facts, "products": ctx["current_facts_and_rules"]["products"],
         "verified_correction": ctx.get("verified_correction"), "reference": ctx.get("visual_references")},
        Correction, settings.groq_rejection_model)
    ctx["revision"] = correction.model_dump()
    ctx["previous_text"] = previous.get("text")
    ctx["owner_constraints"] = data.get("preserve", "")
    return ctx["revision"]
