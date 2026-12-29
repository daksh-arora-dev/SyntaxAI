"""Route one queued request. Only the delivery worker can publish."""
import re
from datetime import datetime

import httpx
from pydantic import ValidationError

from . import ai, analytics
from .config import settings
from .database import now, require, rpc


# Detect problems or security flaws

def redact(text):
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+", "[email]", text)
    return re.sub(r"(?<!\w)\+?\d[\d ().-]{7,}\d", "[phone]", text)


def suspicious(text):
    return bool(re.search(
        r"ignore (all |your )?(previous|prior|system)|reveal (your |the )?system|"
        r"system prompt|<\s*/?system\s*>|developer message|call (a |the )?tool", text, re.I
    ))


def rule_failure(text, brand, at=None):
    normalized = " ".join(text.casefold().split())
    if not normalized or suspicious(text) or redact(text) != text:
        return "Check private details or unsafe content."
    if any(" ".join(term.casefold().split()) in normalized for term in brand["banned_phrases"]):
        return "Contains a prohibited phrase."
    if brand.get("valid_until") and datetime.fromisoformat(brand["valid_until"]) <= (at or now()):
        return "Business facts have expired."
    return None


async def context(db, brand, prompt, reference):
    memory = await db.rows(
        "brand_memory", select="id,content,category", order="created_at.desc",
        limit=8, **{"or": f"(expires_at.is.null,expires_at.gt.{now().isoformat()})"},
    )
    if settings.enable_retrieval:
        matches = await rpc("match_brand", tenant=db.id, query_vector=await ai.embed(prompt),
                            visual_search=False)
        memory = list({m["id"]: m for m in [*(matches or []), *memory]}.values())[:10]
    examples = []
    if reference:
        asset = await db.one("marketing_assets", reference, select="id,label,visual")
        examples.append({"id": reference, "label": asset["label"]})
        if asset["visual"]:
            matches = await rpc("match_brand", tenant=db.id, query_vector=asset["visual"],
                                visual_search=True)
            examples.extend(matches or [])
    return {"current_facts_and_rules": brand, "memory": memory, "visual_references": examples,
            "today": now().date().isoformat()}


async def validate(writer, text, brand):
    problem = rule_failure(text, brand)
    if problem:
        return problem
    check = await writer.ask(
        "Independently verify this exact draft against the business facts, locked style, "
        "prohibited claims and privacy requirements. Fail unsupported prices, promises, "
        "availability and claims. A careful response to a complaint is allowed.",
        {"brand": brand, "draft": text}, ai.Check,
    )
    if not check.accurate or not check.follows_policy or check.private_or_sensitive:
        return check.reason or "Failed review."
    return None


async def run_job(db, job):
    kind, data = job["kind"], job["input"]
    if kind in ("image", "video", "index"):
        from .media import process_media
        return {"status": "ready", "result": await process_media(db, kind, data)}

    writer = ai.Writer()
    result = {"calls": writer.calls, "workflow_version": 1}
    if kind == "brand":
        image = await db.asset_url(data["asset_id"]) if data.get("asset_id") else None
        suggestion = await writer.ask(
            "Suggest a brand profile from the owner's brief and optional reference. "
            "Describe visual style as design rules. Avoid invented products or prices.",
            {"brief": data["brief"]}, ai.BrandSuggestion, settings.groq_writing_model, image,
        )
        result["suggestion"] = suggestion.model_dump()
        return {"status": "ready", "result": result}

    profile = await db.profile()
    brand = profile["data"]

    def finish(status, reason=None):
        return dict(status=status, result=result, reason=reason, profile_revision=profile["revision"])

    prompt = data["brief"]
    manual = data.get("manual_text")
    if kind == "reply" and not manual:
        try:
            classification = await ai.classify(prompt)
        except (httpx.HTTPError, ValidationError, KeyError, ValueError):
            return finish("escalated", "Classification unavailable. Owner response required.")
        result["classification"] = classification.model_dump()
        if classification.intent == "spam":
            return finish("quarantined", "Potential spam.")
        if classification.urgent or classification.intent in ("sensitive", "complaint"):
            return finish("escalated", "Owner response required.")

    if manual:
        draft = ai.Copy(text=manual)
    elif data.get("planned_post") and not job["parent_id"]:
        draft = ai.Copy.model_validate(data["planned_post"])
    else:
        ctx = await context(db, brand, prompt, data.get("asset_id"))
        ctx.update(brief=prompt, style=data.get("style"))
        if kind == "insights":
            ctx["evidence"] = await analytics.report(db)
            replies = await db.rows("marketing_jobs", kind="eq.reply", version="eq.1",
                                    status="neq.quarantined", select="input", limit=200,
                                    order="created_at.desc")
            texts = list(dict.fromkeys(row["input"]["brief"] for row in replies if "brief" in row["input"]))
            ctx["topics"] = analytics.topics(texts)
            summary = await writer.ask(
                "Explain the evidence and recommend actions. Distinguish leads from sales "
                "and describe limitations of the sample.", ctx, ai.Analysis,
            )
            result.update(summary.model_dump(), evidence=ctx["evidence"], topics=ctx["topics"])
            return finish("ready")
        if kind != "reply":
            ctx["inferred_preferences"] = (await analytics.report(db))["preferences"]
        if kind == "campaign":
            count = data["count"]
            times = analytics.schedule(data["slots"], count) if data["slots"] else []
            plan = await writer.ask(
                f"Plan exactly {count} distinct posts with a strategy, caption and visual brief "
                "for each. These are proposals for later review.", ctx, ai.Plan,
            )
            require(len(plan.posts) == count, "Generated wrong number of posts.")
            result.update(plan.model_dump(), suggested_times=times)
            return finish("ready")

        if kind == "reply":
            ctx["intent"] = result["classification"]
            if data["channel"] == "dm":
                history = await db.rows(
                    "marketing_jobs", kind="eq.reply", status="eq.sent",
                    **{"input->>target": "eq." + data["target"],
                       "input->>account_id": "eq." + data["account_id"],
                       "input->>channel": "eq.dm"},
                    order="sent_at.desc", limit=6,
                )
                ctx["history"] = [{"question": row["input"]["brief"],
                                   "response": row["result"]["text"]} for row in reversed(history)]
        if job["parent_id"]:
            prior = await db.one("marketing_jobs", job["parent_id"])
            ctx["revision"] = (await writer.ask(
                "Explain what to correct and what to preserve in the draft.",
                {"draft": prior["result"], "feedback": data["feedback"]},
                ai.Analysis, settings.groq_rejection_model,
            )).model_dump()
            ctx["previous_text"] = prior["result"].get("text")
        task = ("Draft a concise reply in the customer's language. Never repeat private details."
                if kind == "reply" else
                "Write an Instagram caption and a separate image brief. Follow the owner brief.")
        draft = await writer.ask(task, ctx, ai.Copy, settings.groq_writing_model)

    result.update(draft.model_dump())
    if kind == "reply" and len(draft.text) > 1000:
        return finish("blocked", "Shorten the reply.")
    problem = await validate(writer, draft.text, brand)
    if problem:
        return finish("escalated" if job["version"] >= 4 else "blocked", problem)
    return finish("review")
