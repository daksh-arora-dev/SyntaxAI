"""Owner memory, exclusions, version history and task-specific retrieval."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import Field, PositiveInt

from ..config import settings
from ..database.supabase_client import now, require
from ..intelligence.evidence_checks import normalize, safe_topic
from ..intelligence.knowledge_retrieval import search
from ..schemas import Input, Memory, Text
from ..security.access_control import BusinessStore
from ..security.input_sanitization import redact, suspicious

router = APIRouter(prefix="/businesses/{business_id}", tags=["memory"])
FIELDS = ("id,category,content,topic,scope,source,revision,confidence,evidence,author,asset_id,"
          "campaign_id,counterexample,created_at,updated_at,expires_at,retired")


class Search(Input):
    prompt: Text
    task: Literal["post", "reply", "campaign", "design", "insights"]
    campaign_id: UUID | None = None
    asset_id: UUID | None = None
    limit: int = Field(default=10, ge=1, le=30)


class Restore(Input):
    revision: PositiveInt
    from_revision: PositiveInt


async def campaign_access(db, campaign_id):
    if campaign_id:
        row = await db.one("marketing_jobs", campaign_id, select="kind")
        require(row["kind"] == "campaign", "Select a campaign.", 422)


async def owner_data(db, body):
    await campaign_access(db, body.campaign_id)
    require(not body.expires_at or body.expires_at > now(), "Choose a future expiry.", 422)
    require(not suspicious(body.content) and redact(body.content) == body.content,
            "Remove private or unsafe content.", 422)
    if body.asset_id:
        asset = await db.one("marketing_assets", body.asset_id, select="mime")
        require(asset["mime"] == "image/jpeg", "Choose a JPEG example.", 422)
    topic = normalize(body.topic) if body.topic else None
    require(not topic or safe_topic(topic), "Use a short descriptive topic.", 422)
    data = body.model_dump(mode="json")
    data.update(source="owner", author=db.user_id, evidence={}, confidence=1, retired=False, topic=topic)
    return data


async def index(db, item):
    if settings.enable_retrieval:
        await db.enqueue("index", {"memory_id": item["id"], "revision": item["revision"]},
                         f"memory:{item['id']}:{item['revision']}")
        if item["asset_id"]:
            await db.enqueue("index", {"asset_id": item["asset_id"]},
                             f"visual:{item['id']}:{item['revision']}")
    return {k: v for k, v in item.items() if k != "embedding"}


@router.post("/memory/reindex", status_code=202)
async def reindex(db: BusinessStore, offset: int = Query(0, ge=0)):
    from ..database.supabase_client import rpc
    db.owner()
    require(settings.enable_retrieval, "Enable retrieval on both API and worker.", 422)
    return await rpc("reindex_library", tenant=db.id, actor=db.user_id, page_start=offset)


@router.post("/memory/assets")
async def media_search(body: Search, db: BusinessStore):
    from ..intelligence.knowledge_retrieval import matching_media
    db.owner()
    if body.asset_id:
        await db.one("marketing_assets", body.asset_id, select="id")
    return (await matching_media(db, body.prompt, body.asset_id, False))[:body.limit]


@router.get("/memory")
async def memories(db: BusinessStore, include_retired: bool = False, offset: int = Query(0, ge=0)):
    db.owner()
    active = {} if include_retired else {"retired": "eq.false",
                                         "or": f"(expires_at.is.null,expires_at.gt.{now().isoformat()})"}
    return await db.rows("brand_memory", select=FIELDS, deleted_at="is.null", offset=offset,
                         order="updated_at.desc,id", limit=100, **active)


@router.post("/memory/search")
async def retrieve(body: Search, db: BusinessStore):
    db.owner()
    await campaign_access(db, body.campaign_id)
    return await search(db, body.prompt, body.task, str(body.campaign_id) if body.campaign_id else None,
                        body.asset_id, body.limit)


@router.post("/memory", status_code=201)
async def remember(body: Memory, db: BusinessStore):
    db.owner()
    return await index(db, await db.insert("brand_memory", await owner_data(db, body)))


@router.put("/memory/{memory_id}")
async def replace(memory_id: UUID, body: Memory, db: BusinessStore, revision: PositiveInt):
    """An explicit edit takes ownership of the record, including an inferred one."""
    db.owner()
    row = await db.change("brand_memory", memory_id, await owner_data(db, body),
                          revision=f"eq.{revision}", deleted_at="is.null")
    return await index(db, row)


@router.get("/memory/{memory_id}/versions")
async def versions(memory_id: UUID, db: BusinessStore, offset: int = Query(0, ge=0)):
    db.owner()
    await db.one("brand_memory", memory_id, select="id", deleted_at="is.null")
    return await db.rows("memory_versions", memory_id=f"eq.{memory_id}", order="revision.desc",
                         limit=50, offset=offset)


@router.post("/memory/{memory_id}/restore")
async def restore(memory_id: UUID, body: Restore, db: BusinessStore):
    db.owner()
    rows = await db.rows("memory_versions", memory_id=f"eq.{memory_id}", revision=f"eq.{body.from_revision}")
    require(rows, "Version unavailable.", 404)
    snapshot = rows[0]["snapshot"]
    memory = Memory.model_validate({k: snapshot[k] for k in Memory.model_fields})
    return await replace(memory_id, memory, db, body.revision)


@router.delete("/memory/{memory_id}")
async def forget(memory_id: UUID, db: BusinessStore, revision: PositiveInt | None = None):
    db.owner()
    guard = {"revision": f"eq.{revision}"} if revision else {}
    await db.change("brand_memory", memory_id, {"deleted_at": now().isoformat(), "author": db.user_id},
                    deleted_at="is.null", **guard)
    return {"deleted": memory_id}
