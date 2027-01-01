import asyncio

from ..ai.image_embeddings import visual_embedding
from ..ai.text_embeddings import embed
from ..database.file_storage import image_bytes


async def index_memory(db, data):
    if "memory_id" in data:
        memory = await db.one("brand_memory", data["memory_id"])
        if memory["deleted_at"] or memory["retired"] or data.get("revision", memory["revision"]) != memory["revision"]:
            return {"skipped": True}
        await db.change("brand_memory", memory["id"], {"embedding": await embed(memory["content"])},
                        revision=f"eq.{memory['revision']}", deleted_at="is.null")
    else:
        content = await image_bytes(db, data["asset_id"])
        vector = await asyncio.to_thread(visual_embedding, content)
        await db.change("marketing_assets", data["asset_id"], {"visual": vector})
    return data
