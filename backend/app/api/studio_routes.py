"""Owner-only design revisions, reference files and calendar review."""
import json
import logging
from io import BytesIO
from typing import Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from PIL import Image, ImageOps
from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from ..ai.groq_inference import Writer
from ..database.supabase_client import now, require
from ..intelligence.creative_context import check_release, live_profile, session_scope
from ..media.graphic_composition import clean_image
from ..security.access_control import BusinessStore
from ..security.input_sanitization import redact, suspicious
from ..workflows.policy import design_failure
from ..workflows.monitoring import monitor
from ..workflows.media_review import confirm_media
from ..workflows.content_validation import require_verified_facts, rule_failure, validate
from ..workflows.design_generation import Design, generate, load_assets

router = APIRouter(prefix="/businesses/{business_id}/studio", tags=["studio"])


@router.post("/files")
async def upload(request: Request, label: str, db: BusinessStore):
    db.owner()
    data = bytearray()
    async for chunk in request.stream():
        require(len(data) + len(chunk) <= 40_000_000, "File exceeds 40 MB.", 413)
        data.extend(chunk)
    mime = request.headers.get("content-type", "").split(";")[0]
    require(data and label.strip(), "Choose a non-empty file.", 422)
    if mime == "image/jpeg":
        data = clean_image(data)
    elif mime in ("image/png", "image/webp"):
        try:
            with Image.open(BytesIO(data), formats=["PNG", "WEBP"]) as source:
                require(source.width * source.height <= 25000000, "Image too large.", 413)
                output = BytesIO()
                picture = ImageOps.exif_transpose(source).convert("RGBA")
                picture.thumbnail((4096, 4096))
                picture.save(output, "PNG")
                data, mime = output.getvalue(), "image/png"
        except (OSError, Image.DecompressionBombError) as exc:
            raise HTTPException(422, "Invalid image.") from exc
    elif mime in ("text/plain", "text/markdown"):
        require(len(data) <= 1000000 and b"\0" not in data, "Use UTF-8 text under 1 MB.", 422)
        mime = "text/plain"
    elif mime == "application/pdf":
        require(data.startswith(b"%PDF-") and len(data) <= 8000000, "Use a PDF under 8 MB.", 422)
    else:
        require(mime == "video/mp4" and data[4:8] == b"ftyp", "Use JPEG, PNG, WebP, MP4, PDF or text.", 422)
    return await db.save_asset(bytes(data), mime, label[:150])


class Edit(BaseModel):
    action: Literal["save", "generate", "approve"]
    post_id: UUID | None = None
    session_id: UUID | None = None
    product_ids: list[UUID] | None = Field(default=None, max_length=20)
    updated_at: str | None = None
    parent: int = Field(default=-1, ge=-1)
    design: Design
    refs: list[UUID] = Field(default_factory=list, max_length=8)
    instruction: str = Field(default="", max_length=3000)
    regenerate: bool = False
    scheduled_at: AwareDatetime | None = None
    render: UUID | None = None
    review_id: UUID | None = None
    confirmed_media: bool = False
    orientation: Literal["portrait", "landscape"] = "portrait"
    instagram: bool = False


async def edit(db, body):
    require(not suspicious(body.instruction), "Remove unsafe instructions.", 422)
    body.instruction = redact(body.instruction)
    job = None
    design = body.design.model_dump(mode="json")
    if body.action == "generate":
        for field in ("headline", "caption", "detail", "cta"):
            require(redact(design[field]) == design[field] and not suspicious(design[field]),
                    "Remove private or unsafe design text before generating.", 422)
    data = {"brief": body.instruction or design["headline"] or "Studio design"}
    result = {}
    if body.post_id:
        job = await db.one("marketing_jobs", body.post_id)
        require(job["kind"] == "post" and job["status"] in ("ready", "review", "blocked", "escalated"),
                "This post is locked. Open a new draft.")
        require(job["updated_at"] == body.updated_at, "Post changed. Reload before editing.")
        from copy import deepcopy
        data, result = dict(job["input"]), deepcopy(job["result"] or {})
        require_verified_facts(result)
        if body.action != "approve":
            result.pop("revision_incomplete", None)
        else:
            require(not result.get("revision_incomplete"), "Complete the revision before approval.")
        require((result.get("concept") or {}).get("format") != "carousel",
                "Edit the carousel through slide revisions.")
        if body.action != "approve":
            result.pop("media_review", None)
            if result.get("studio"):
                data.pop("asset_id", None)
        if body.action == "generate":
            require(job.get("failed_revisions", 0) < 3, "Save a manual edit after three failed revisions.")
    if body.session_id:
        data = {**data, "session_id": str(body.session_id)}
        await session_scope(db, data)
    if body.product_ids is not None:
        data = {**data, "product_ids": list(map(str, body.product_ids))}
        for pid in data["product_ids"]:
            await db.one("products", pid, select="id")
    profile = None
    if body.action in ("generate", "approve"):
        profile = await live_profile(db, data, at=body.scheduled_at, task="design")
        result["expires_at"] = profile["data"].get("valid_until")
    studio = result.setdefault("studio", {"versions": [], "current": -1})
    versions = studio["versions"]
    require(0 <= body.parent < len(versions) or (not versions and body.parent == -1),
            "Unknown parent version.")
    refs = list(dict.fromkeys(map(str, body.refs)))
    if body.action == "generate":
        refs = list(dict.fromkeys([*refs, *profile["data"]["creative_direction"]["references"]]))[:8]
    scene_ids = [scene["asset_id"] for scene in design["scenes"] if scene.get("asset_id")]
    assets = await load_assets(db, [design["photo"], *refs, design["logo"], body.render, *scene_ids])
    require(all(assets[key]["mime"] in ("image/jpeg", "video/mp4") for key in scene_ids),
            "Use a JPEG or MP4 for scene footage.", 422)
    if design["photo"]:
        require(assets[design["photo"]]["mime"].startswith(("image/", "video/")), "Invalid background.")
    if design["logo"]:
        require(assets[design["logo"]]["mime"].startswith("image/"), "Invalid logo.")
    when = body.scheduled_at
    if data.get("slot_id"):
        from datetime import datetime
        slot = await db.one("campaign_slots", data["slot_id"])
        planned = datetime.fromisoformat(slot["scheduled_at"])
        if body.action == "approve":
            require(planned > now() and (not when or when == planned), "Move the calendar slot first.")
            await check_release(db, job, planned)
        when = planned
    updates = {"status": "ready", "scheduled_at": when.isoformat() if when else None, "reason": None}
    version = dict(design=design, refs=refs, records=[], label="Saved draft")
    parent = body.parent
    # Keep the editable input of an AI turn, including any unsaved manual changes.
    if body.action == "generate" and (not versions or versions[parent]["design"] != design
                                      or versions[parent]["refs"] != refs):
        versions.append(dict(version, parent=parent, label="Before edit" if versions else "Original",
                             created_at=now().isoformat()))
        parent = len(versions) - 1
    if body.action == "generate":
        require(body.instruction.strip(), "Describe the design change.", 422)
        history = []
        index = body.parent
        while index >= 0:
            prior = versions[index]
            if prior.get("instruction"):
                history.append({"user": prior["instruction"], "assistant": prior["reply"]})
            index = prior["parent"]
        logo = profile["data"].get("logo_id")
        if logo and logo not in assets:
            assets.update(await load_assets(db, [logo]))
        post = dict(input=data, id=str(body.post_id) if job else None, scheduled_at=updates["scheduled_at"],
                    visual_brief=result.get("visual_brief"), feedback=job and job.get("reason"))
        async for event in generate(db, profile, design, assets, refs, body.instruction,
                                    history[::-1], post, body.regenerate):
            if "phase" in event:
                yield event
            else:
                version = event["version"]
                version["label"] = body.instruction[:72]
        updates["profile_revision"] = profile["revision"]
    elif body.action == "approve":
        require(body.render and design["caption"].strip(), "Add a caption and render before approving.")
        media = assets[str(body.render)]
        require(media["mime"] == ("image/jpeg" if design["kind"] == "image" else "video/mp4"),
                "Wrong media format.")
        brand = profile["data"]
        require(not brand["paused"], "Publishing paused.")
        problem = design_failure(brand, design)
        require(not problem, problem)
        titles = [design["headline"], *[scene["title"] for scene in design["scenes"]]]
        narration = (result.get("concept") or {}).get("narration", result.get("narration", ""))
        text = "\n".join([design[k] for k in ("caption", "detail", "cta")] + titles + [narration])
        problem = rule_failure(text, brand, max(when or now(), now()))
        require(not problem, problem)
        require(job and not job.get("correction") and parent >= 0 and parent == studio["current"]
                and design == versions[parent]["design"] and design["caption"] == result.get("text")
                and data == job["input"] and refs == versions[parent]["refs"],
                "Save the current design and review that exact version first.")
        require(body.review_id and body.confirmed_media, "Preview and confirm the final render first.", 422)
        yield {"phase": "Checking copy against brand rules"}
        problem = await validate(Writer(version["records"]), text, brand)
        require(not problem, problem)
        account_id = None
        if body.instagram:
            from ..config import settings
            require(settings.enable_delivery, "Instagram delivery is disabled. Approve for the calendar only.")
            from ..integrations.instagram_connections import connected
            account_id, _ = await connected(db.id)
        result["media_review"] = await confirm_media(db, job, body, profile, account_id, when, body.orientation)
        data = {**data, "asset_id": str(body.render)}
        version.update(label="Approved", orientation=body.orientation, render=str(body.render))
        updates.update(status="approved", risk="standard", approval_mode="owner", approved_by=db.user_id, approved_at=now().isoformat(),
                       profile_revision=profile["revision"], account_id=account_id,
                       scheduled_at=(when or now()).isoformat())
    version.update(parent=parent, created_at=now().isoformat())
    if data.get("session_id"):
        action = {"save": "edit", "generate": "regenerate", "approve": "approve"}[body.action]
        version["feedback_event"] = dict(actor=db.user_id, action=action, instruction=body.instruction)
    studio["current"] = len(versions)
    versions.append(version)
    result["text"] = version["design"]["caption"]
    if job:
        if body.action != "approve":
            updates.update(approved_by=None, approved_at=None, account_id=None, correction=None)
        saved = await db.transition(job, input=data, result=result, **updates)
    else:
        saved = await db.insert("marketing_jobs", dict(kind="post", request_key="studio:" + str(uuid4()),
                                                       input=data, result=result, **updates))
    yield {"job": saved}


@router.post("/edit")
async def studio_edit(body: Edit, db: BusinessStore):
    db.owner()

    async def stream():
        try:
            if body.action == "save":
                async for event in edit(db, body):
                    yield json.dumps(event) + "\n"
            else:
                async with monitor(db, "studio") as trace:
                    async for event in edit(db, body):
                        if "job" in event:
                            saved = event["job"]
                            trace.update(job_id=saved["id"], status=saved["status"],
                                         profile_revision=saved.get("profile_revision"))
                        yield json.dumps(event) + "\n"
            return
        except HTTPException as exc:
            message = exc.detail
        except httpx.HTTPStatusError as exc:
            message = f"{exc.request.url.host} returned {exc.response.status_code}. Check credentials or quota."
        except (ValidationError, KeyError, ValueError):
            message = "The model returned an invalid design. Retry with a more specific instruction."
        except Exception as exc:
            logging.warning("Studio edit failed: %s", type(exc).__name__)
            message = "Studio request failed. Check the backend connection and retry."
        yield json.dumps({"error": message}) + "\n"
    return StreamingResponse(stream(), media_type="application/x-ndjson")
