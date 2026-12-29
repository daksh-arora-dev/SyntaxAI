from ..ai.text_embeddings import embed
from ..config import settings
from ..database.supabase_client import now, rpc


async def retrieve_memory(db, prompt):
    memory = await db.rows(
        "brand_memory", select="id,content,category", order="created_at.desc",
        limit=8, **{"or": f"(expires_at.is.null,expires_at.gt.{now().isoformat()})"},
    )
    if settings.enable_retrieval:
        matches = await rpc("match_brand", tenant=db.id, query_vector=await embed(prompt),
                            visual_search=False)
        memory = list({m["id"]: m for m in [*(matches or []), *memory]}.values())[:10]
    return memory


async def visual_references(db, reference):
    examples = []
    if reference:
        asset = await db.one("marketing_assets", reference, select="id,label,visual")
        examples.append({"id": reference, "label": asset["label"]})
        if asset["visual"]:
            matches = await rpc("match_brand", tenant=db.id, query_vector=asset["visual"],
                                visual_search=True)
            examples.extend(matches or [])
    return examples
