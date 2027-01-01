"""Combine owner briefs, past performance and selected references into a brand direction."""
from uuid import UUID, uuid4

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, Field, SecretStr

from ..database.supabase_client import now, require
from ..integrations.instagram_history import describe, import_post, media_page
from ..schemas import Input, Text
from ..security.access_control import BusinessStore
from ..security.input_sanitization import redact, suspicious
from .campaign_routes import Key

router = APIRouter(prefix="/businesses/{business_id}/onboarding", tags=["onboarding"])


class Connection(Input):
    token: SecretStr
    expires_at: AwareDatetime


@router.put("/instagram/connection")
async def link_instagram(body: Connection, db: BusinessStore):
    from ..integrations.instagram_connections import connect
    db.owner()
    return await connect(db, body.token.get_secret_value(), body.expires_at)


@router.get("/instagram/connection")
async def connection(db: BusinessStore):
    db.owner()
    return await db.rows("instagram_connections", select="account_id,updated_at,expires_at")


@router.delete("/instagram/connection")
async def unlink(db: BusinessStore):
    from ..database.supabase_client import rpc
    db.owner()
    await rpc("save_instagram", tenant=db.id, actor=db.user_id, identifier=None, token=None, expires=None)
    return {"disconnected": True}


class Example(Input):
    caption: str = Field(default="", max_length=4000)
    asset_ids: list[UUID] = Field(default_factory=list, max_length=20)
    published_at: AwareDatetime | None = None
    metrics: dict[str, int] = Field(default_factory=dict, max_length=12)


class InstagramImport(Input):
    external_id: str = Field(pattern="^[0-9]{1,32}$")
    after: str | None = Field(default=None, max_length=2048)


class Explore(Input):
    brief: Text
    previous: UUID | None = None
    count: int = Field(default=3, ge=2, le=4)


class Selection(Input):
    palette: int = Field(ge=0)
    layout: int = Field(ge=0)
    wording: int = Field(ge=0)


@router.get("")
async def overview(db: BusinessStore):
    db.owner()
    choices = await db.rows("brand_direction")
    return {"profile_saved": bool(await db.rows("brand_profiles", select="revision")),
            "direction": choices[0] if choices else None,
            "examples": await db.rows("brand_examples", order="created_at.desc", limit=100)}


@router.get("/instagram")
async def instagram(db: BusinessStore, after: str | None = Query(None, max_length=2048)):
    db.owner()
    posts, cursor = await media_page(db, after)
    return {"posts": [describe(p) for p in posts], "next_cursor": cursor}


@router.post("/instagram/import")
async def load_post(body: InstagramImport, db: BusinessStore):
    db.owner()
    return await import_post(db, body.external_id, body.after)


@router.post("/examples", status_code=201)
async def add_example(body: Example, db: BusinessStore, key: Key = None):
    db.owner()
    require(body.caption or body.asset_ids, "Provide a caption or reference.", 422)
    require(not suspicious(body.caption), "Remove unsafe instructions.", 422)
    require(all(k in ("likes", "reach", "views", "saves", "comments", "shares", "orders") and v >= 0
                for k, v in body.metrics.items()), "Use non-negative historical metrics.", 422)
    record = body.model_dump(mode="json")
    record.update(source="owner", external_id=str(key or uuid4()), caption=redact(body.caption))
    if key:
        prior = await db.rows("brand_examples", source="eq.owner", external_id=f"eq.{key}")
        if prior:
            require(all(record[k] == prior[0][k] for k in ("asset_ids", "caption", "metrics")),
                    "Key already used for a different example.")
            return prior[0]
    return await db.insert("brand_examples", record)


@router.put("/examples/{example_id}")
async def choose_example(example_id: UUID, selected: bool, db: BusinessStore):
    db.owner()
    return await db.change("brand_examples", example_id, {"selected": selected})


@router.post("/directions", status_code=202)
async def explore(body: Explore, db: BusinessStore, key: Key = None):
    db.owner()
    if body.previous:
        await db.one("marketing_jobs", body.previous, kind="eq.directions", status="eq.ready", select="id")
    return await db.enqueue("directions", body.model_dump(mode="json"), f"board:{key or uuid4()}")


@router.post("/directions/{job_id}/select")
async def choose(job_id: UUID, body: Selection, db: BusinessStore):
    db.owner()
    job = await db.one("marketing_jobs", job_id, kind="eq.directions", status="eq.ready")
    boards = job["result"]["boards"]
    require(max(body.palette, body.layout, body.wording) < len(boards), "Unknown direction.", 422)
    selection = {"palette": boards[body.palette]["palette"], "layout": boards[body.layout]["layout"],
                 "wording": boards[body.wording]["wording"], "examples": job["result"]["example_ids"]}
    return await db.insert("brand_direction", dict(job_id=str(job_id), data=selection,
                           author=db.user_id, updated_at=now().isoformat()), upsert=True)
