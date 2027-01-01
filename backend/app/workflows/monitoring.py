"""Per-execution usage and governance. Never copy inputs, outputs or credentials into traces."""
import hashlib
import logging
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import datetime
from time import monotonic

from ..database.supabase_client import now, require

_calls = ContextVar("model_calls", default=None)
WORKFLOW_VERSION = "2027.01.01.1"


def record_call(model, instruction=None, tokens=0, media=False):
    calls = _calls.get()
    if calls is not None:
        digest = hashlib.sha256(instruction.encode()).hexdigest() if instruction else None
        calls.append(dict(model=model, prompt_version=digest, tokens=tokens or 0, media=media))


def estimate(limits, tokens, images):
    if (tokens and limits.get("inr_per_million_tokens") is None
            or images and limits.get("inr_per_image") is None):
        return None
    return tokens * (limits.get("inr_per_million_tokens") or 0) / 1_000_000 + images * (limits.get("inr_per_image") or 0)


async def control(db, task):
    rows = await db.rows("workflow_controls", task="eq." + task, order="revision.desc", limit=1)
    return rows[0] if rows else {"revision": 0, "paused": False, "limits": {}, "task": task}


@asynccontextmanager
async def monitor(db, task, job=None):
    active = await control(db, task)
    require(not active["paused"], f"{task} paused. Review monitoring alerts before retrying.", 423)
    job = job or {}
    calls = []
    token = _calls.set(calls)
    start = monotonic()
    trace = dict(task=task, job_id=job.get("id"), attempt=job.get("attempts"), status="failed",
                 workflow_version=WORKFLOW_VERSION, control_revision=active["revision"])
    try:
        if job.get("attempts") == 1 and job.get("created_at"):
            delay = now() - datetime.fromisoformat(job["created_at"])
            trace["queue_ms"] = max(0, int(delay.total_seconds() * 1000))
        yield trace
    finally:
        _calls.reset(token)
        tokens = sum(call["tokens"] for call in calls)
        images = sum(call["media"] for call in calls)
        trace.update(calls=calls, tokens=tokens, duration_ms=int((monotonic() - start) * 1000),
                     estimated_inr=estimate(active["limits"], tokens, images))
        try:
            await db.insert("workflow_runs", trace)
        except Exception as exc:
            # A telemetry outage must never retry a completed job or an external send.
            logging.error("trace failed business=%s task=%s error=%s", db.id, task, type(exc).__name__)
