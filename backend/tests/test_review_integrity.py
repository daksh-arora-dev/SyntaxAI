"""Phase 1. Exercise real FastAPI routes and workers with isolated provider boundaries."""
import asyncio
from copy import deepcopy
from datetime import timedelta
from io import BytesIO
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from app.ai.ollama_inference import Classification
from app.api.studio_routes import Edit, edit
from app.database.supabase_client import now
from app.intelligence.owner_briefing import PENDING
from app.main import app
from app.schemas import Check, Copy
from app.security.access_control import UserStore, business_store
from app.workflows.design_generation import Design
from app.workflows.media_review import verify_files
from app.workflows.orchestrator import run_job


def uid():
    return str(uuid4())


@pytest.fixture
def db():
    store = UserStore(uid(), uid(), "owner")
    store.rows = AsyncMock(return_value=[])
    store.one = AsyncMock()
    store.change = AsyncMock(side_effect=lambda table, key, data, **kw: dict(id=str(key), **data))
    store.transition = AsyncMock(side_effect=lambda job, **kw: {**job, **kw})
    store.enqueue = AsyncMock(return_value={"status": "queued"})
    store.asset_url = AsyncMock(return_value="temporary-preview")
    store.insert = AsyncMock(side_effect=lambda table, row: dict(row, id=uid(), confirmed_at=None,
                             expires_at=(now() + timedelta(minutes=15)).isoformat()))
    store.profile = AsyncMock(return_value={"revision": uid(), "data": {
        "facts": {}, "banned_phrases": [], "rules": [], "paused": False}})
    return store


@pytest.fixture
def api(db):
    app.dependency_overrides[business_store] = lambda: db
    try:
        with TestClient(app, base_url=f"http://testserver/businesses/{db.id}/") as client:
            yield client
    finally:
        app.dependency_overrides.pop(business_store)


def design_job():
    design = Design(headline="House blend", caption="Coffee", kind="reel",
                    scenes=[dict(title="A", seconds=3), dict(title="B", seconds=4)]).model_dump(mode="json")
    return dict(id=uid(), kind="post", version=1, status="ready", updated_at=now().isoformat(),
                input={"brief": "Launch"}, result={"text": "Coffee", "studio": {"current": 0, "versions": [
                    dict(design=design, refs=[], records=[], parent=-1)]}})


def jpeg(color):
    buffer = BytesIO()
    Image.new("RGB", (120, 240), color).save(buffer, "JPEG")
    return buffer.getvalue()


def test_review_is_bound_to_actual_final_media_and_saved_version(db, api):
    job = design_job()
    design = job["result"]["studio"]["versions"][0]["design"]
    design.update(kind="image", scenes=[])
    media = uid()
    asset = {"id": media, "mime": "image/jpeg", "path": f"{db.id}/{media}.jpg"}
    tables = {"marketing_jobs": job, "marketing_assets": asset}
    db.one.side_effect = lambda table, *args, **kw: tables[table]
    def insert(table, data):
        tables[table] = dict(data, id=uid(), confirmed_at=None,
                             expires_at=(now() + timedelta(minutes=15)).isoformat())
        return tables[table]
    db.insert.side_effect = insert
    body = dict(action="approve", post_id=job["id"], updated_at=job["updated_at"], design=design,
                parent=0, render=media, confirmed_media=True)

    async def submit(**changes):
        request = Edit(**{**body, **changes})
        return [e async for e in edit(db, request)][-1]["job"]

    valid = Check(accurate=True, follows_policy=True, private_or_sensitive=False, reason="")
    with patch("app.media.media_validation.read_asset", AsyncMock(return_value=jpeg("red"))) as read, patch(
        "app.ai.groq_inference.Writer.ask", AsyncMock(return_value=valid)
    ) as model:
        url = f"jobs/{job['id']}/media-review"
        request = dict(updated_at=job["updated_at"], asset_ids=[media], orientation="portrait")
        assert api.post(url, json={**request, "orientation": "landscape"}).status_code == 409
        reviewed = api.post(url, json=request)
        assert reviewed.status_code == 200, reviewed.text
        assert reviewed.json()["files"][0]["url"] == "temporary-preview"
        assert model.await_args.args[-1].startswith("data:image/jpeg;base64,")
        assert "temporary-preview" not in str(tables["media_reviews"])
        assert "base64" not in str(tables["media_reviews"])
        body["review_id"] = reviewed.json()["review_id"]
        for changes in (dict(render=uid()), dict(orientation="landscape"), dict(confirmed_media=False),
                        dict(design={**design, "headline": "Different"}), dict(scheduled_at=now())):
            with pytest.raises(HTTPException):
                asyncio.run(submit(**changes))
        read.return_value = jpeg("blue")
        with pytest.raises(HTTPException, match="Media changed"):
            asyncio.run(submit())
        db.transition.assert_not_called()
        read.return_value = jpeg("red")
        saved = asyncio.run(submit())
        assert saved["status"] == "approved" and saved["input"]["asset_id"] == media
        read.return_value = jpeg("blue")
        with pytest.raises(HTTPException, match="Media changed"):
            asyncio.run(verify_files(db, saved, single=True))
        tables["media_reviews"]["confirmed_at"] = now().isoformat()
        with pytest.raises(HTTPException, match="expired"):
            asyncio.run(submit())


def test_carousel_cannot_be_released_as_one_image(db, api):
    job = design_job()
    job.update(status="review", profile_revision=db.profile.return_value["revision"],
               result={"text": "Caption", "concept": {"format": "carousel", "slides": ["A", "B"]}})
    db.one.return_value = job
    url = f"jobs/{job['id']}"
    assert api.post(url + "/approve", json={}).status_code == 422
    request = dict(updated_at=job["updated_at"], asset_ids=[uid()])
    assert api.post(url + "/media-review", json=request).status_code == 422
    request.update(asset_ids=[uid(), uid(), uid()], delivery="instagram")
    assert api.post(url + "/media-review", json=request).status_code == 422


def test_carousel_export_preserves_reviewed_order(db, api):
    job = design_job()
    slides = [uid(), uid()]
    job.update(status="review", profile_revision=db.profile.return_value["revision"],
               result={"text": "Caption", "slide_assets": slides,
                       "concept": {"format": "carousel", "slides": ["First", "Last"]}})
    tables = {"marketing_jobs": job}

    def lookup(table, key, **kwargs):
        if table == "marketing_assets":
            return {"id": str(key), "mime": "image/jpeg", "path": f"{db.id}/{key}.jpg"}
        return tables[table]

    def insert(table, data):
        tables[table] = dict(data, id=uid(), confirmed_at=None,
                             expires_at=(now() + timedelta(minutes=15)).isoformat())
        return tables[table]

    db.one.side_effect, db.insert.side_effect = lookup, insert
    db.asset_url.side_effect = lambda key: "preview/" + str(key)
    db.transition.side_effect = lambda job, status, **kw: dict(job, status=status, **kw)
    url = f"jobs/{job['id']}"
    request = dict(updated_at=job["updated_at"], asset_ids=slides[::-1])
    assert api.post(url + "/media-review", json=request).status_code == 422
    request.update(asset_ids=slides)
    valid = Check(accurate=True, follows_policy=True, private_or_sensitive=False, reason="")
    with patch("app.media.media_validation.read_asset", AsyncMock(return_value=jpeg("red"))), patch(
        "app.ai.groq_inference.Writer.ask", AsyncMock(return_value=valid)
    ):
        reviewed = api.post(url + "/media-review", json=request)
        assert reviewed.status_code == 200, reviewed.text
        proof = dict(review_id=reviewed.json()["review_id"], confirmed_media=True)
        approved = api.post(url + "/approve", json=proof)
        assert approved.status_code == 200, approved.text
        tables["marketing_jobs"] = approved.json()
        exported = api.get(url + "/export")
        assert exported.status_code == 200, exported.text
        assert exported.json()["files"] == ["preview/" + key for key in slides]


def test_missing_fact_cannot_be_bypassed_by_rechecking_old_copy(db, api):
    job = design_job()
    job["status"] = "blocked"
    job["result"]["correction"] = {"needs_fact": True}
    db.one.return_value = job
    url = f"jobs/{job['id']}"
    request = dict(updated_at=job["updated_at"], asset_ids=[uid()], orientation="portrait")
    assert api.post(url + "/media-review", json=request).status_code == 409
    assert api.post(url + "/recheck").status_code == 409
    assert api.post(url + "/revise", json={"feedback": "Try again"}).status_code == 422
    db.transition.assert_not_called()


def test_feedback_escalation_assignment_and_resolution(api, db):
    label = Classification(intent="complaint", sentiment="negative", urgent=True)
    with patch("app.workflows.event_routing.classify", AsyncMock(return_value=label)):
        case = asyncio.run(run_job(db, dict(kind="review_feedback", input=dict(consent=True, brief="Help"))))
    assert case["status"] == "escalated" and case["risk"] == "human"
    assert api.get("dashboard/review").status_code == 200
    assert "review_feedback" in db.rows.await_args.kwargs["or"] == PENDING["or"]
    path = "dashboard/feedback/" + uid()
    stamp, member = now().isoformat(), uid()
    assert api.put(path, json=dict(updated_at=stamp, assignee=member)).status_code == 422
    db.rows.return_value = [{"user_id": member}]
    assert api.put(path, json=dict(updated_at=stamp, assignee=member)).status_code == 200
    assert db.change.await_args.kwargs["status"] == "eq.escalated"
    db.role, db.user_id = "member", member
    assert api.put(path, json=dict(updated_at=stamp, assignee=uid())).status_code == 403
    assert api.get("dashboard/feedback").status_code == 200
    assert db.rows.await_args.kwargs["case_assignee"] == "eq." + member
    res = api.put(path, json=dict(updated_at=stamp, resolution="Handled by support"))
    assert res.json()["status"] == "ready"
    assert db.change.await_args.kwargs["case_assignee"] == "eq." + member
    assert db.change.await_args.kwargs["kind"] == "eq.review_feedback"
    db.enqueue.assert_not_called()


def test_catalog_correction_is_scoped_and_atomic(api, db):
    product = uid()
    job = dict(id=uid(), version=5, kind="post", status="blocked", updated_at=now().isoformat(),
               input=dict(brief="Coffee", product_ids=[product]))
    db.one.return_value = job
    path = f"jobs/{job['id']}/revise"
    body = dict(issue="fact", feedback="Update price", profile_revision=uid())
    assert api.post(path, json={**body, "fact_name": "Coffee price", "fact_value": "200"}).status_code == 422
    correction = dict(product_id=product, updated_at=now().isoformat(), price=200)
    body.update(product_correction=correction)
    assert api.post(path, json=body).status_code == 422
    correction.update(currency="INR", product_id=uid())
    assert api.post(path, json=body).status_code == 422
    correction["product_id"] = product
    with patch("app.api.approval_routes.rpc", AsyncMock(return_value={"status": "queued"})) as rpc:
        assert api.post(path, json=body).status_code == 202
        assert rpc.await_args.args[0] == "correct_and_revise"
        assert rpc.await_args.kwargs["payload"]["product_correction"]["price"] == 200
        assert rpc.await_args.kwargs["payload"]["parent_updated_at"] == job["updated_at"]
        assert rpc.await_args.kwargs["fact_name"] is None
        db.enqueue.assert_not_called()


def child(parent, **changes):
    return dict(id=uid(), version=2, kind="post", parent_id=parent["id"],
                input=dict(brief="Launch", feedback="Change background", issue="visual", **changes))


def test_reel_revision_preserves_edits_and_generates_new_art(db):
    job = design_job()
    db.one.return_value = job
    original = deepcopy(job)
    async def generate(*args, **kwargs):
        assert kwargs["regenerate"]
        yield {"version": {"design": {**args[2], "background": "#228800", "caption": "Changed!",
                                       "scenes": []}, "refs": [], "records": []}}
    with patch("app.workflows.post_revision.generate", generate), patch(
        "app.workflows.orchestrator.analyze_rejection", AsyncMock(return_value=dict(issue="visual", needs_fact=False))
    ), patch("app.workflows.orchestrator.validate", AsyncMock(return_value=None)), patch(
        "app.workflows.orchestrator.write_draft", AsyncMock()
    ) as copy:
        result = asyncio.run(run_job(db, child(job)))
    copy.assert_not_called()
    assert result["status"] == "ready" and job == original
    versions = result["result"]["studio"]["versions"]
    assert len(versions) == 2 and versions[1]["parent"] == 0
    assert versions[1]["design"] == {**versions[0]["design"], "background": "#228800"}


def test_scene_generation_preserves_timing_and_rejects_missing_scenes(db):
    parent = design_job()
    db.one.return_value = parent
    scenes = [dict(title="Unexpected", seconds=8), dict(title="New", seconds=9)]

    async def generate(*args, **kwargs):
        yield {"version": {"design": {**args[2], "scenes": deepcopy(scenes)}, "refs": [], "records": []}}

    with patch("app.workflows.post_revision.generate", generate), patch(
        "app.workflows.orchestrator.analyze_rejection", AsyncMock(return_value=dict(issue="visual", needs_fact=False))
    ), patch("app.workflows.orchestrator.validate", AsyncMock(return_value=None)):
        job = child(parent, scene_index=1)
        output = asyncio.run(run_job(db, job))
        changed = output["result"]["studio"]["versions"][-1]["design"]
        assert changed["scenes"] == [dict(title="A", seconds=3), dict(title="New", seconds=4)]
        scenes.pop()
        output = asyncio.run(run_job(db, job))
        assert output["status"] == "blocked" and output["revision_failed"]
        assert output["result"]["studio"] == parent["result"]["studio"]


def test_slide_correction_renders_only_changed_slide(db):
    job = design_job()
    job["result"] = {"text": "Caption", "concept": dict(text="Caption", format="carousel", slides=["A", "B", "C"]),
                     "slide_assets": ["first", "second", "third"], "slide_background": uid()}
    db.one.return_value = job
    with patch("app.workflows.orchestrator.validate", AsyncMock(return_value=None)), patch(
        "app.workflows.post_revision.process_media", AsyncMock(return_value={"asset_ids": ["new"]})
    ) as renderer:
        result = asyncio.run(run_job(db, child(job, manual_text="Updated", slide_index=1)))
    assert result["status"] == "review"
    assert result["result"]["concept"]["slides"] == ["A", "Updated", "C"]
    assert result["result"]["slide_assets"] == ["first", "new", "third"]
    assert renderer.await_args.args[2]["slides"] == ["Updated"]


def test_manual_scene_keeps_timing_and_is_rechecked(db):
    job = design_job()
    db.one.return_value = job
    with patch("app.workflows.orchestrator.validate", AsyncMock(return_value=None)) as validate:
        result = asyncio.run(run_job(db, child(job, manual_text="New", scene_index=1)))
    assert "New" in validate.await_args.args[1]
    design = result["result"]["studio"]["versions"][-1]["design"]
    assert design["scenes"] == [dict(title="A", seconds=3), dict(title="New", seconds=4)]


def test_three_validation_failures_escalate_even_with_many_successful_versions(db):
    parent = design_job()
    parent["result"] = {"text": "Caption"}
    db.one.return_value = parent
    job = child(parent)
    job.update(version=12, failed_revisions=1)
    job["input"]["issue"] = "tone"
    with patch("app.workflows.orchestrator.analyze_rejection", AsyncMock(return_value=dict(issue="tone", needs_fact=False))), patch(
        "app.workflows.orchestrator.write_draft", AsyncMock(return_value=Copy(text="New"))
    ), patch("app.workflows.orchestrator.validate", AsyncMock(return_value="Wrong price")):
        result = asyncio.run(run_job(db, job))
        assert result["status"] == "blocked" and result["revision_failed"]
        job["failed_revisions"] = 2
        assert asyncio.run(run_job(db, job))["status"] == "escalated"
