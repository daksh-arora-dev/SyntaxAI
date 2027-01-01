"""Blocks 09–14. No real Instagram sends or paid model calls."""
import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.database.supabase_client import now
from app.intelligence.continuous_learning import decision_signals
from app.intelligence.owner_briefing import summarize_outcomes
from app.main import app
from app.security.access_control import UserStore, business_store
from app.workers.scheduled_delivery import deliver, reconcile
from app.workflows.content_validation import rule_failure
from app.workflows.orchestrator import run_job
from app.workflows.policy import effective_brand, faq_answer


def uid():
    return str(uuid4())


def profile():
    return {"data": {"rules": [], "facts": {"hours": "Nine to five"}, "banned_phrases": [],
                     "paused": False}, "revision": uid(), "policy_version": 2, "policy_author": uid(),
            "creative_rules": {}, "policy": {"auto_replies": True, "daily_limit": 1,
                "faq": [{"question": "Opening hours?", "fact_key": "hours", "answer": "Nine to five"}],
                "rules": {"reply": {"banned_phrases": ["guarantee"]}}}}


def store():
    db = UserStore(uid(), uid(), "owner")
    db.profile = AsyncMock(return_value=profile())
    db.rows = AsyncMock(return_value=[])
    db.one = AsyncMock()
    db.transition = AsyncMock(side_effect=lambda job, status, **kw: {**job, **kw, "status": status})
    db.insert = AsyncMock(side_effect=lambda table, data: data)
    db.enqueue = AsyncMock(return_value={"status": "queued"})
    return db


@pytest.fixture
def api():
    db = store()
    app.dependency_overrides[business_store] = lambda: db
    with TestClient(app, base_url=f"http://testserver/businesses/{db.id}/") as client:
        yield db, client
    app.dependency_overrides.clear()


def reply():
    return {"kind": "reply", "id": uid(), "thread_id": uid(), "version": 1, "parent_id": None,
            "input": {"brief": "Opening hours?", "account_id": "123", "channel": "comment", "target": "789"}}


def test_scoped_policy_stock_and_price():
    record = profile()
    assert rule_failure("Guarantee", effective_brand(record, "reply"))
    assert not rule_failure("Guarantee", effective_brand(record, "post"))
    brand = effective_brand(record, "post")
    brand["products"] = [{"name": "tea", "stock": 0, "price": 90, "currency": "INR"}]
    assert rule_failure("Tea is in stock", brand)
    assert rule_failure("Tea costs ₹100", brand)
    assert not rule_failure("Tea costs ₹90", brand)


@pytest.mark.parametrize("override", [{"urgent": True}, {"intent": "complaint"}, {"sarcasm": True},
                                      {"human_requested": True}, {"product_query": True}])
def test_no_risky_faq(override):
    label = {"intent": "question", "sentiment": "neutral", **override}
    assert not faq_answer(reply(), profile(), label)


@pytest.mark.parametrize("enabled", [False, True])
def test_low_risk_needs_both_opt_ins(enabled):
    job, db = reply(), store()
    async def screened(db, job, result, finish):
        result["classification"] = {"intent": "question", "sentiment": "neutral"}
        return None, {}
    with patch("app.workflows.orchestrator.screen_message", screened), patch(
        "app.workflows.orchestrator.validate", AsyncMock(return_value=None)
    ), patch("app.workflows.policy.settings") as settings, patch(
        "app.integrations.instagram_publishing.accounts", return_value={"123": (db.id, "test")}
    ):
        settings.enable_delivery = True
        settings.enable_auto_replies = enabled
        response = asyncio.run(run_job(db, job))
    assert response["status"] == ("approved" if enabled else "review")
    assert response["risk"] == "low"
    assert response["result"]["text"] == "Nine to five"
    if enabled:
        assert response["approved_by"] == db.profile.return_value["policy_author"]
        assert response["approval_mode"] == "faq"


def test_policy_restore_does_not_activate_replies(api):
    db, client = api
    db.rows.return_value = [{"policy": profile()["policy"]}]
    with patch("app.api.policy_routes.rpc", AsyncMock(return_value=3)) as save:
        assert client.post("policy/restore", json={"version": 1, "from_version": 1}).status_code == 409
        response = client.post("policy/restore", json={"version": 2, "from_version": 1})
    assert response.status_code == 200
    assert save.await_args.kwargs["rules"]["auto_replies"] is False


def test_verify_fact_and_limit_revisions(api):
    db, client = api
    job = {"version": 1, "kind": "post", "input": {"brief": "Hours"}, "status": "blocked"}
    db.one.return_value = job
    path = f"jobs/{uid()}/revise"
    body = {"feedback": "Use new hours", "issue": "fact"}
    assert client.post(path, json=body).status_code == 422
    body.update(fact_name="hours", fact_value="9-5", profile_revision=uid())
    with patch("app.api.approval_routes.rpc", AsyncMock(return_value={"status": "queued"})) as rpc:
        assert client.post(path, json=body).status_code == 202
        assert rpc.await_args.kwargs["payload"]["fact_key"] == "hours"
    job.update(version=4, failed_revisions=0)
    with patch("app.api.approval_routes.rpc", AsyncMock(return_value={"status": "queued"})):
        assert client.post(path, json=body).status_code == 202
    job["failed_revisions"] = 3
    assert client.post(path, json=body).status_code == 409
    assert client.post(path, json={"feedback": "Manual edit", "manual_text": "Open 9-5"}).status_code == 202


def test_owner_only_and_duplicate_outcome(api):
    db, client = api
    db.role = "member"
    for path in ("policy", "decisions", "dashboard/briefing", "dashboard/review", "outcomes"):
        assert client.get(path).status_code == 403
    db.role = "owner"
    event = {"source_id": uid(), "metric": "orders", "value": 1, "observed_at": now().isoformat()}
    result = client.post("outcomes", json=event)
    assert result.status_code == 201
    db.rows.return_value = [result.json()]
    assert client.post("outcomes", json=event).status_code == 201
    assert client.post("outcomes", json={**event, "value": 2}).status_code == 409
    db.insert.assert_awaited_once()


def test_attribution_and_satisfaction_ranges(api):
    db, client = api
    event = {"source_id": uid(), "metric": "orders", "value": 1, "observed_at": now().isoformat()}
    db.one.return_value = {"status": "approved", "kind": "post"}
    assert client.post("outcomes", json={**event, "job_id": uid()}).status_code == 422
    assert client.post("outcomes", json={**event, "metric": "satisfaction", "value": 9}).status_code == 422
    db.insert.assert_not_called()


def test_distinguish_interest_sales_and_repeat_customers():
    customer = uid()
    rows = [dict(metric=k, value=v, source="crm", currency=currency, customer_id=customer) for k,v,currency in
            [("leads", 7, None), ("orders", 1, None), ("satisfaction", 4, None),
             ("revenue", 70, "INR"), ("revenue", 1, "USD")]]
    result = summarize_outcomes(rows, {customer})
    assert result["purchasers"] == result["repeat_purchasers"] == 1
    assert result["metrics"]["leads"] == 7 and result["satisfaction"] == 4
    assert result["revenue_by_currency"] == {"INR": 70, "USD": 1}


def test_learning_requires_a_measured_decision():
    decision = dict(id=uid(), created_at=(now()-timedelta(days=1)).isoformat(), learning_topic="tasting")
    event = dict(decision_id=decision["id"], observed_at=now().isoformat(), metric="leads", value=3)
    assert not list(decision_signals([decision], [event]))
    signal, = decision_signals([decision], [{**event, "metric": "orders"}])
    assert signal.attributed and signal.positive


@pytest.mark.parametrize("code,expected", [("ERROR", "failed"), ("EXPIRED", "failed"),
                                            ("FINISHED", "uncertain"), ("PUBLISHED", "sent")])
def test_reconciliation_only_reads_platform(code, expected):
    job = dict(status="uncertain", container_id="123", recovery_checks=0, dispatched_at=now().isoformat())
    with patch("app.workers.scheduled_delivery.container_status", AsyncMock(return_value=code)), patch(
        "app.workers.scheduled_delivery.publish", AsyncMock()
    ) as publish:
        result = asyncio.run(reconcile(store(), job))
    assert result["status"] == expected
    publish.assert_not_called()


def test_post_timeout_never_resends():
    db = store()
    job = dict(business_id=db.id, id=uid(), approval_id=uid(), status="sending", delivery_attempts=1)
    db.one.return_value = job
    async def timeout(db, current):
        current["dispatched_at"] = now().isoformat()
        raise httpx.ReadTimeout("timeout")
    with patch("app.workers.scheduled_delivery.Store", return_value=db), patch(
        "app.workers.scheduled_delivery.publish", AsyncMock(side_effect=timeout)
    ) as send:
        asyncio.run(deliver(job))
        assert db.transition.await_args.args[1] == "uncertain"
        asyncio.run(deliver(job))
        send.assert_awaited_once()


def test_stale_dispatch_ignored():
    db = store()
    job = dict(business_id=db.id, id=uid(), approval_id=uid(), status="sending", delivery_attempts=1)
    db.one.return_value = {**job, "delivery_attempts": 2}
    with patch("app.workers.scheduled_delivery.Store", return_value=db), patch(
        "app.workers.scheduled_delivery.publish", AsyncMock()
    ) as send:
        asyncio.run(deliver(job))
        send.assert_not_called()



def test_documented_routes_and_payload_examples():
    import json
    import re
    from pathlib import Path

    guide = (Path(__file__).parents[1] / "WORKFLOWS.md").read_text(encoding="utf-8")
    paths = app.openapi()["paths"]
    def normalize(path):
        return re.sub(r"\{[^}]+\}", "{}", path).split("?")[0]
    registered = {(method.upper(), normalize(path)) for path, entry in paths.items() for method in entry}
    for method, path in re.findall(r"`(GET|POST|PUT|DELETE) (/[^ `]+)`", guide):
        full = path if path.startswith("/webhooks") else "/businesses/{business_id}" + path
        assert (method, normalize(full)) in registered
    for example in re.findall(r"```json\n(.*?)\n```", guide, re.S):
        json.loads(example)
