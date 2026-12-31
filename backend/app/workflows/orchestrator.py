"""Route one queued request. Only the delivery worker can publish."""
from ..ai.groq_inference import Writer
from ..intelligence.customer_insights import generate_insights
from ..intelligence.performance_analysis import report
from ..schemas import Copy
from .brand_onboarding import suggest_brand
from .campaign_planning import plan_campaign
from .content_generation import process_media, write_draft
from .content_validation import validate
from .context_builder import context
from .customer_engagement import add_reply_history, screen_message
from .rejection_analysis import analyze_rejection


async def run_job(db, job):
    kind, data = job["kind"], job["input"]
    if kind in ("image", "video", "index"):
        return {"status": "ready", "result": await process_media(db, kind, data)}

    if kind == "post" and data.get("studio_schedule"):
        from .design_generation import scheduled_design
        return await scheduled_design(db, job)

    records = [] if kind in ("campaign", "post") else None
    writer = Writer(records)
    result = {"calls": writer.calls, "workflow_version": 1}
    if records is not None:
        result["records"] = records
    if kind == "brand":
        return await suggest_brand(db, writer, data, result)

    profile = await db.profile()
    brand = profile["data"]

    def finish(status, reason=None):
        return dict(status=status, result=result, reason=reason, profile_revision=profile["revision"])

    prompt = data["brief"]
    manual = data.get("manual_text")
    if kind == "reply" and not manual:
        decision = await screen_message(prompt, result, finish)
        if decision:
            return decision

    if manual:
        draft = Copy(text=manual)
    elif data.get("planned_post") and not job["parent_id"]:
        draft = Copy.model_validate(data["planned_post"])
    else:
        ctx = await context(db, brand, prompt, data.get("asset_id"))
        ctx.update(brief=prompt, style=data.get("style"))
        if kind == "insights":
            await generate_insights(db, writer, ctx, result)
            return finish("ready")
        if kind != "reply":
            ctx["inferred_preferences"] = (await report(db))["preferences"]
        if kind == "campaign":
            await plan_campaign(writer, data, ctx, result)
            return finish("ready")

        if kind == "reply":
            await add_reply_history(db, data, ctx, result)
        if job["parent_id"]:
            await analyze_rejection(db, writer, job, ctx)
        draft = await write_draft(writer, kind, ctx)

    result.update(draft.model_dump())
    if kind == "reply" and len(draft.text) > 1000:
        return finish("blocked", "Shorten the reply.")
    problem = await validate(writer, draft.text, brand)
    if problem:
        return finish("escalated" if job["version"] >= 4 else "blocked", problem)
    return finish("review")
