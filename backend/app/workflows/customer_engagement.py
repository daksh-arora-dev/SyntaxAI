import httpx
from pydantic import ValidationError

from ..ai.ollama_inference import classify


async def screen_message(prompt, result, finish):
    try:
        classification = await classify(prompt)
    except (httpx.HTTPError, ValidationError, KeyError, ValueError):
        return finish("escalated", "Classification unavailable. Owner response required.")
    result["classification"] = classification.model_dump()
    if classification.intent == "spam":
        return finish("quarantined", "Potential spam.")
    if classification.urgent or classification.intent in ("sensitive", "complaint"):
        return finish("escalated", "Owner response required.")


async def add_reply_history(db, data, ctx, result):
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
