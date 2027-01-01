"""Exercise blocks 06–08 with FastAPI, the actual worker router and local optimization."""
import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.ai.ollama_inference import Classification
from app.database.supabase_client import now
from app.intelligence.creative_context import check_release, live_profile, preferences
from app.intelligence.scheduling_optimizer import schedule
from app.integrations.instagram_webhooks import messages
from app.main import app
from app.schemas import Check, Plan
from app.security.access_control import UserStore, business_store
from app.workflows.customer_engagement import ReplyOptions
from app.workflows.orchestrator import run_job


def uid():
    return str(uuid4())


@pytest.fixture
def db():
    db = UserStore(uid(), uid(), "owner")
    db.one = AsyncMock()
    db.rows = AsyncMock(return_value=[])
    db.enqueue = AsyncMock(return_value={"status": "queued"})
    db.insert = AsyncMock(side_effect=lambda table, row: row)
    db.change = AsyncMock(side_effect=lambda table, key, data, **kw: data)
    db.profile = AsyncMock(return_value={"revision": uid(), "creative_rules": {"tone": "No slang"},
                                         "data": {"rules": [], "banned_phrases": ["banned"]}})
    return db


@pytest.fixture
def api(db):
    app.dependency_overrides[business_store] = lambda: db
    with TestClient(app, base_url=f"http://testserver/businesses/{db.id}/") as client:
        yield client
    app.dependency_overrides.clear()


def test_routes_and_permissions(api, db):
    schema = app.openapi()["paths"]
    for path in ("inbox", "sessions", "events", "products", "slots/{slot_id}", "jobs/{job_id}/render"):
        assert "/businesses/{business_id}/" + path in schema
    db.role = "member"
    for path in ("inbox", "sessions", "events", "products"):
        assert api.get(path).status_code == 403
    assert api.post("sessions", json={"title": "Campaign"}).status_code == 403
    db.rows.assert_not_called()


def test_cursor_and_session_conflict(api, db):
    db.rows.return_value = [{"id": 99}]
    assert api.get("events?after=90").json()["next_cursor"] == 99
    assert db.rows.await_args.kwargs["id"] == "gt.90"
    db.one.return_value = {"revision": 2, "thread_id": None}
    body = {"action": "lock", "style": "tone", "instruction": "Concise", "revision": 1}
    url = f"sessions/{uid()}/feedback"
    assert api.post(url, json=body).status_code == 409
    db.insert.assert_not_called()
    body["revision"] = 2
    assert api.post(url, json=body).json()["revision"] == 3


def test_independent_preferences():
    def vote(key, action="choose", **extra):
        return dict(id=uid(), style="quiet", evidence_key=key, action=action, **extra)
    assert not preferences([vote("one")] * 5)
    assert not preferences([vote(None)] * 5)
    votes = [vote(uid()) for _ in range(3)]
    assert preferences(votes)[0]["confidence"] == .8
    assert not preferences([vote(None, "forget"), *votes])
    assert not preferences([vote(uid(), "reject"), *votes])
    assert preferences([vote(None, "remember", instruction="Muted")])[0]["source"] == "owner"


def test_temporary_scope_and_product_expiry(db):
    db.one.return_value = {"id": uid(), "thread_id": uid(), "campaign_id": None}
    with pytest.raises(HTTPException, match="another conversation"):
        asyncio.run(live_profile(db, {"session_id": uid()}))
    with pytest.raises(HTTPException, match="Product"):
        asyncio.run(live_profile(db, {"product_ids": [uid()]}))
    job = {"input": {}, "result": {"expires_at": (now() + timedelta(hours=1)).isoformat()}}
    with pytest.raises(HTTPException, match="expired"):
        asyncio.run(check_release(db, job, now() + timedelta(hours=2)))


def test_recurrence_and_optimizer(api, db):
    start = now() + timedelta(days=1)
    response = api.post("jobs", json=dict(kind="campaign", brief="Launch", count=2, variants=2,
        auto_generate=True, recurrence=dict(start=start.isoformat(), every_days=1, occurrences=3)))
    assert response.status_code == 202
    slots = db.enqueue.await_args.args[1]["slots"]
    assert len(slots) == 3
    pytest.importorskip("ortools")
    assert schedule(slots, 2, 36) == [slots[0]["at"], slots[2]["at"]]
    with pytest.raises(ValueError):
        schedule(slots, 3, 36)


def test_ranked_campaign_runs_through_worker(db):
    async def ask(self, task, data, schema, *args):
        assert schema is Plan
        assert "No slang" in data["current_facts_and_rules"]["rules"]
        text = "Try our coffee" if data.get("other_directions") else "Hello"
        return Plan(strategy="Launch", posts=[{"text": text}])
    job = {"kind": "campaign", "input": {"brief": "coffee", "slots": [], "count": 1, "variants": 2}}
    with patch("app.ai.groq_inference.Writer.ask", ask), patch(
        "app.workflows.orchestrator.context", AsyncMock(side_effect=lambda db, b, *_: {"current_facts_and_rules": b})
    ):
        output = asyncio.run(run_job(db, job))
    assert output["status"] == "ready"
    result = output["result"]
    assert result["posts"][0]["text"] == "Try our coffee"
    assert len(result["candidates"][0]) == 2


def test_webhook_keeps_original_and_thread():
    event = {"changes": [{"field": "comments", "value": {"id": "456", "parent_id": "123",
             "media": {"id": "789"}, "from": {"id": "32"}, "text": "How much?"}}]}
    assert list(messages(event))[0][-2:] == ("123", "789")


def inbound(db):
    thread = {"id": uid(), "state": "open", "lead": "none", "urgent": False, "updated_at": now().isoformat()}
    db.one.return_value = thread
    db.change.side_effect = lambda table, key, data, **kw: {**thread, **data}
    return dict(id=uid(), kind="reply", thread_id=thread["id"], parent_id=None, version=1,
                input={"channel": "dm", "brief": "A booking please", "target": "1"})


@pytest.mark.parametrize("label,status", [
    (Classification(intent="conversation", sentiment="negative", sarcasm=True, urgent=False), "escalated"),
    (Classification(intent="spam", sentiment="neutral", urgent=False), "quarantined"),
    (Classification(intent="lead", sentiment="neutral", urgent=True), "escalated"),
    (ValueError("unavailable"), "escalated"),
])
def test_gate_before_cloud(db, label, status):
    job = inbound(db)
    with patch("app.workflows.customer_engagement.classify", AsyncMock(side_effect=[label])), patch(
        "app.ai.groq_inference.Writer.ask", AsyncMock()
    ) as ask:
        assert asyncio.run(run_job(db, job))["status"] == status
    ask.assert_not_called()
    if status == "escalated":
        assert db.change.await_args.args[2]["state"] == "human"


def test_lead_options_and_takeover(db):
    job = inbound(db)
    label = Classification(intent="lead", sentiment="positive", urgent=False)
    async def ask(self, task, ctx, schema, *args):
        if schema is ReplyOptions:
            return schema(replies=[{"text": "banned"}, {"text": "What day?"}])
        assert schema is Check
        return Check(accurate=True, follows_policy=True, private_or_sensitive=False, reason="")
    with patch("app.workflows.customer_engagement.classify", AsyncMock(return_value=label)), patch(
        "app.workflows.orchestrator.context", AsyncMock(return_value={})
    ), patch("app.ai.groq_inference.Writer.ask", ask):
        output = asyncio.run(run_job(db, job))
    assert db.change.await_args.args[2]["lead"] == "new"
    assert output["status"] == "review"
    assert output["result"]["options"] == ["What day?"]
    db.one.return_value = {"state": "human"}
    with pytest.raises(HTTPException, match="human"):
        asyncio.run(check_release(db, job, now()))
    job["input"]["manual_text"] = "From owner"
    asyncio.run(check_release(db, job, now()))



def test_calendar_rebalance_preserves_owner_choices(db):
    pytest.importorskip("ortools")
    from app.workflows.campaign_planning import rebalance_calendar
    times = [(now() + timedelta(days=i)).isoformat() for i in range(2, 6)]
    slots = [dict(id=uid(), updated_at=now().isoformat(), scheduled_at=t, locked=(i == 0),
                  paused=False) for i, t in enumerate(times[:3])]
    db.one.return_value = {"input": {"slots": [{"at": t, "score": i+1} for i, t in enumerate(times)]},
                           "result": {}}
    db.rows.side_effect = [slots, [{"slot_id": slots[1]["id"]}], [], [], [], [], [], []]
    with patch("app.workflows.campaign_planning.rpc", AsyncMock(return_value=1)):
        result = asyncio.run(rebalance_calendar(db, uid()))
    assert result["frozen"] == 2
    assert [x["at_time"] for x in result["changes"]] == [None, None, times[-1]]


def test_session_direction_applies_refs_and_skips_expired_edits(db):
    from app.intelligence.creative_context import direction
    sid, ref = uid(), uid()
    db.one.return_value = {"id": sid, "thread_id": None, "campaign_id": None}
    def event(instruction, refs=None, expires_at=None):
        return dict(id=uid(), session_id=sid, job_id=None, action="instruct", refs=refs,
                    expires_at=expires_at, instruction=instruction, style="")
    db.rows.side_effect = [[event("Wrong", [uid()], (now()-timedelta(days=1)).isoformat()),
                            event("Use blue", [ref]), event("Short title", [uid()])], []]
    current = asyncio.run(direction(db, {"session_id": sid}))
    assert current["references"] == [ref]
    assert [e["instruction"] for e in current["recent_edits"]] == ["Short title", "Use blue"]


def test_owner_reply_is_revalidated(api, db):
    job = inbound(db)
    job.update(status="escalated", version=1)
    db.one.side_effect = [{"state": "human"}, job, job, {"state": "human"}]
    response = api.post(f"inbox/{job['thread_id']}/messages/{job['id']}/respond",
                        json={"text": "Let me check that for you."})
    assert response.status_code == 202
    assert db.enqueue.await_args.kwargs["previous"] == job["id"]
    assert db.enqueue.await_args.args[1]["manual_text"] == "Let me check that for you."
    db.change.assert_not_called()


def test_private_render_preserves_slide_order(api, db):
    key = uid()
    job = dict(id=key, kind="post", status="review", profile_revision=db.profile.return_value["revision"],
               input={"asset_id": uid()}, result={"text": "Caption",
                                               "concept": {"format": "carousel", "slides": ["A", "B"]}})
    db.one.side_effect = [job, {"mime": "image/jpeg"}]
    response = api.post(f"jobs/{key}/render")
    assert response.status_code == 202
    kind, data, _ = db.enqueue.await_args.args
    assert kind == "image" and data["slides"] == ["A", "B"]
    assert data["source_id"] == key


def test_slot_must_be_available_before_delivery(db):
    db.one.return_value = {"paused": True}
    job = {"input": {"slot_id": uid()}}
    with pytest.raises(HTTPException, match="paused"):
        asyncio.run(check_release(db, job, now()))
