from ..config import settings
from ..schemas import Analysis


async def analyze_rejection(db, writer, job, ctx):
    data = job["input"]
    prior = await db.one("marketing_jobs", job["parent_id"])
    ctx["revision"] = (await writer.ask(
        "Explain what to correct and what to preserve in the draft.",
        {"draft": prior["result"], "feedback": data["feedback"]},
        Analysis, settings.groq_rejection_model,
    )).model_dump()
    ctx["previous_text"] = prior["result"].get("text")
