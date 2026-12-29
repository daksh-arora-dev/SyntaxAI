from uuid import UUID

from fastapi import APIRouter

from ..config import settings
from ..schemas import Memory
from ..security.access_control import BusinessStore

router = APIRouter(prefix="/businesses/{business_id}", tags=["marketing"])


@router.get("/memory")
async def memories(db: BusinessStore):
    db.owner()
    return await db.rows("brand_memory", select="id,category,content,expires_at,created_at",
                         order="created_at.desc")


@router.post("/memory", status_code=201)
async def remember(body: Memory, db: BusinessStore):
    db.owner()
    item = await db.insert("brand_memory", body.model_dump(mode="json"))
    if settings.enable_retrieval:
        await db.enqueue("index", {"memory_id": item["id"]})
    return item


@router.delete("/memory/{memory_id}")
async def forget(memory_id: UUID, db: BusinessStore):
    db.owner()
    await db.change("brand_memory", memory_id)
    return {"deleted": memory_id}
