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

    with tempfile.TemporaryDirectory() as temp:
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
