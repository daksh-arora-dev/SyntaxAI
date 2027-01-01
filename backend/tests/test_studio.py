"""Isolated Studio flow. No account, queue or paid model calls."""
import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.studio_routes import Edit, edit
from app.database.database_operations import Store
from app.database.supabase_client import now
from app.security.access_control import UserStore
from app.workers.generation_scheduler import queue_due
from app.workflows.design_generation import Design, document_text, scheduled_design


def uid():
    return str(uuid4())


def owner():
    db = UserStore(uid(), uid(), "owner")
    db.profile = AsyncMock(return_value={"revision": uid(), "data": {
        "banned_phrases": ["prohibited"], "paused": False,
    }})
    db.one = AsyncMock()
    db.rows = AsyncMock(return_value=[])
    db.insert = AsyncMock(side_effect=lambda _, row: dict(row, id=uid(), updated_at=now().isoformat()))
    db.transition = AsyncMock(side_effect=lambda job, **changes: dict(job, **changes))
    return db


async def submit(db, **kwargs):
    events = [event async for event in edit(db, Edit(**kwargs))]
    return events[-1]["job"]


def test_owner_and_stale_writes():
    with pytest.raises(HTTPException) as denial:
        UserStore(uid(), uid(), "member").owner()
    assert denial.value.status_code == 403
    db = owner()
    db.one.return_value = {"kind": "post", "status": "ready", "updated_at": "newer"}
    with pytest.raises(HTTPException, match="Reload"):
        asyncio.run(submit(db, action="save", design=Design(), post_id=uid(), updated_at="old"))
    db.transition.assert_not_called()


def test_turn_preserves_input_and_multiple_branches():
    db = owner()

    async def ask(self, task, data, schema):
        self.records.append({"type": "chat", "request": data})
        return schema(reply="Changed the title", design={"headline": "Second"})

    with patch("app.ai.groq_inference.Writer.ask", ask):
        saved = asyncio.run(submit(db, action="generate", instruction="Change the title",
                                   design=Design(headline="First", caption="Keep me")))
    versions = saved["result"]["studio"]["versions"]
    assert len(versions) == 2
    assert versions[0]["design"]["headline"] == "First"
    assert versions[1]["records"][0]["request"]["design"]["headline"] == "First"
    assert versions[1]["design"]["caption"] == "Keep me"
    assert versions[1]["design"]["headline"] == "Second"
    db.one.return_value = saved
    branch = asyncio.run(submit(db, action="save", post_id=saved["id"], parent=0,
                                updated_at=saved["updated_at"], design=Design(headline="Third")))
    assert [v["parent"] for v in branch["result"]["studio"]["versions"]] == [-1, 0, 0]


def test_approval_checks_overlay_and_is_manual_by_default():
    db = owner()
    media = uid()
    db.one.return_value = {"id": media, "mime": "image/jpeg", "path": f"{db.id}/{media}.jpg"}
    design = Design(headline="Prohibited", caption="Caption")
    with pytest.raises(HTTPException, match="prohibited"):
        asyncio.run(submit(db, action="approve", design=design, render=media))
    db.insert.assert_not_called()
    design.headline = "Verified"
    with pytest.raises(HTTPException, match="Save the current design"):
        asyncio.run(submit(db, action="approve", design=design, render=media))
    post = asyncio.run(submit(db, action="save", design=design))
    post.update(version=1, attempts=0)
    asset = db.one.return_value
    db.one.side_effect = lambda table, *args, **kwargs: post if table == "marketing_jobs" else asset
    with patch("app.api.studio_routes.validate", AsyncMock(return_value=None)), patch(
        "app.api.studio_routes.confirm_media", AsyncMock(return_value={"id": uid()})
    ):
        saved = asyncio.run(submit(db, action="approve", design=design, render=media, post_id=post["id"],
                                   updated_at=post["updated_at"], parent=0, review_id=uid(), confirmed_media=True))
    assert saved["status"] == "approved"
    assert saved["input"]["asset_id"] == media
    assert saved["account_id"] is None
    assert saved["approved_by"] == db.user_id


def test_scheduled_post_is_a_review_draft():
    campaign = {"business_id": uid(), "id": uid(), "input": {"brief": "Launch", "lead_hours": 2},
                "result": {"suggested_times": [(now()+timedelta(hours=n)).isoformat() for n in (1, 5)],
                           "posts": [{"text": "First"}, {"text": "Later"}]}}
    with patch.object(Store, "enqueue", AsyncMock()) as enqueue, patch.object(
        Store, "rows", AsyncMock(return_value=[])
    ):
        asyncio.run(queue_due(campaign))
    enqueue.assert_awaited_once()
    kind, data, key = enqueue.await_args.args
    assert kind == "post" and key.endswith(":0")
    assert data["planned_post"]["text"] == "First"

    async def generate(*args):
        yield {"version": {"design": {"headline": "Launch"}}}

    with patch("app.workflows.design_generation.generate", generate), patch(
        "app.workflows.content_validation.validate", AsyncMock(return_value=None)
    ):
        result = asyncio.run(scheduled_design(owner(), {"input": data}))
    assert result["scheduled_at"] == data["studio_schedule"]
    assert result["status"] == "ready"
    assert result["result"]["studio"]["versions"][0]["design"]["caption"] == "First"

    with patch.object(Store, "rows", AsyncMock(side_effect=[[], [], [], [{"id": uid()}]])), patch.object(
        Store, "enqueue", AsyncMock()
    ) as second:
        asyncio.run(queue_due(campaign))
    second.assert_not_called()


def test_text_reference_is_bounded():
    assert document_text(b"abc", "text/plain") == "abc"
    assert len(document_text(b"x" * 9000, "text/plain")) == 8000
