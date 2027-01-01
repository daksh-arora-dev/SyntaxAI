import tempfile
from pathlib import Path

from ..ai.prompt_templates import DRAFT_POST, DRAFT_REPLY
from ..config import settings
from ..schemas import Copy


async def write_draft(writer, kind, ctx):
    task = DRAFT_REPLY if kind == "reply" else DRAFT_POST
    return await writer.ask(task, ctx, Copy, settings.groq_writing_model)


async def process_media(db, kind, data):
    if kind == "index":
        from ..intelligence.memory_management import index_memory
        return await index_memory(db, data)

    from ..media.graphic_composition import clean_image
    from ..media.image_generation import generate_image
    from ..media.video_rendering import reel

    if not data.get("source_id") and data.get("brief"):
        from ..database.supabase_client import require
        from ..ai.groq_inference import Writer
        from ..intelligence.creative_context import live_profile
        from .content_validation import validate
        brand = (await live_profile(db, data, task="design"))["data"]
        require(not brand["paused"], "Generation paused.")
        problem = await validate(Writer(), data["brief"] + "\n" + data.get("narration", ""), brand)
        require(not problem, problem)

    if data.get("source_id"):
        from ..database.supabase_client import now, require
        from ..ai.groq_inference import Writer
        from ..intelligence.creative_context import check_release, live_profile
        from .content_validation import validate

        job = await db.one("marketing_jobs", data["source_id"])
        require(job["status"] in ("ready", "review"), "This render request is no longer current.")
        require(not data.get("source_updated_at") or job["updated_at"] == data["source_updated_at"],
                "The draft changed before rendering. Render the current version.")
        profile = await live_profile(db, job["input"], task="design" if job["result"].get("studio") else "post")
        require(profile["revision"] == data["profile_revision"], "Brand or products changed.")
        await check_release(db, job, now())
        copy = "\n".join([data["brief"], data.get("narration", ""), *data.get("slides", []),
                          *[s["title"] for s in data.get("scenes", [])]])
        problem = await validate(Writer(), copy, profile["data"])
        require(not problem, problem)
        if data.get("image_mode") == "studio":
            from ..media.graphic_composition import studio_image
            from .content_validation import outbound_copy
            from .policy import design_failure
            studio = job["result"]["studio"]
            design = studio["versions"][studio["current"]]["design"]
            problem = design_failure(profile["data"], design) or await validate(
                Writer(), outbound_copy(job), profile["data"])
            require(not problem, problem)
            picture = await studio_image(db, design, data.get("asset_id"), data["orientation"])
            asset = await db.save_asset(picture, "image/jpeg", data["brief"][:150])
            return dict(asset_id=asset["id"], mime="image/jpeg", version=studio["current"],
                        orientation=data["orientation"], source_updated_at=job["updated_at"])

    with tempfile.TemporaryDirectory() as temp:
        if data.get("slides"):
            assets = []
            for slide in data["slides"]:
                content = clean_image(await generate_image(db, {**data, "brief": slide}, Path(temp)))
                image = await db.save_asset(content, "image/jpeg", slide[:150])
                assets.append(image["id"])
            return {"asset_id": assets[0], "asset_ids": assets, "mime": "image/jpeg"}
        if kind == "image":
            content = clean_image(await generate_image(db, data, Path(temp)))
            mime = "image/jpeg"
        else:
            content = await reel(db, data, Path(temp))
            mime = "video/mp4"
        asset = await db.save_asset(content, mime, data["brief"][:250])
        return {"asset_id": asset["id"], "mime": mime}
