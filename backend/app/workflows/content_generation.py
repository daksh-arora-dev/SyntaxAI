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

    if data.get("source_id"):
        from ..database.supabase_client import now, require
        from ..ai.groq_inference import Writer
        from ..intelligence.creative_context import check_release, live_profile
        from .content_validation import validate

        job = await db.one("marketing_jobs", data["source_id"])
        profile = await live_profile(db, job["input"])
        require(profile["revision"] == data["profile_revision"], "Brand or products changed.")
        await check_release(db, job, now())
        copy = "\n".join([data["brief"], data.get("narration", ""), *data.get("slides", []),
                          *[s["title"] for s in data.get("scenes", [])]])
        problem = await validate(Writer(), copy, profile["data"])
        require(not problem, problem)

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
        if settings.enable_retrieval and kind == "image":
            await db.enqueue("index", {"asset_id": asset["id"]})
        return {"asset_id": asset["id"], "mime": mime}
