"""Time-bounded owner reports with auditable sources and distinct-customer counts."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import mean

from ..database.supabase_client import now, require
from .continuous_learning import collected

PENDING = {"or": "(and(kind.in.(post,reply),status.in.(review,ready,blocked,escalated,uncertain,failed)),"
                 "and(kind.eq.review_feedback,status.in.(escalated,failed),retain_until.gt.now))"}


def window(start, end):
    end = end or now()
    start = start or end - timedelta(days=1)
    require(timedelta(0) < end - start <= timedelta(days=366), "Select a range of up to 366 days.", 422)
    return start, end


def summarize_outcomes(rows, prior_customers=()):
    totals, money, sources, purchases = Counter(), Counter(), Counter(), Counter()
    customers, scores, repeats = set(), [], set()
    linked = 0
    for row in rows:
        metric, value, customer = row["metric"], row["value"], row.get("customer_id")
        sources[row["source"]] += 1
        linked += int(bool(row.get("job_id") or row.get("decision_id")))
        if customer:
            customers.add(customer)
        if metric == "revenue":
            money[row.get("currency") or "unspecified"] += value
        elif metric == "satisfaction":
            scores.append(value)
        else:
            totals[metric] += value
        if metric == "orders" and customer and value:
            purchases[customer] += value
            if purchases[customer] > 1 or customer in prior_customers:
                repeats.add(customer)
    return dict(metrics=dict(totals), revenue_by_currency=dict(money), distinct_customers=len(customers),
                purchasers=len(purchases), repeat_purchasers=len(repeats), satisfaction=mean(scores) if scores else None,
                satisfaction_responses=len(scores), source_counts=dict(sources), linked_events=linked, events=len(rows))


async def compare_outcomes(db, start, end, **filters):
    previous = start - (end - start)
    rows = [r async for r in collected(db, "marketing_outcomes", order="observed_at,source_id",
            **{"and": f"(observed_at.gte.{previous.isoformat()},observed_at.lt.{end.isoformat()})", **filters})]
    before, current = [], []
    for row in rows:
        (before if datetime.fromisoformat(row["observed_at"]) < start else current).append(row)
    customers = {r["customer_id"] for r in current if r.get("customer_id") and r["metric"] == "orders"}
    prior_buyers = set()
    if customers:
        prior_buyers = {r["customer_id"] async for r in collected(
            db, "marketing_outcomes", metric="eq.orders", customer_id="not.is.null", value="gt.0",
            observed_at="lt." + start.isoformat(), order="source_id", select="customer_id")}
    def period(events, buyers=()):
        return summarize_outcomes([r for r in events if r.get("source") != "instagram"], buyers)

    periods = [period(before), period(current, prior_buyers)]
    if "decision_id" not in filters:
        latest = {}
        for index, boundary in enumerate((start, end)):
            lower = previous if not index else start
            change, unknown = Counter(), Counter()
            async for sample in collected(db, "instagram_changes", order="observed_at,job_id,metric",
                    observed_at="lt." + boundary.isoformat(), **filters,
                    **({"and": f"(observed_at.gte.{start.isoformat()})"} if index else {})):
                name = sample["metric"]
                latest[sample["job_id"], name] = sample["value"]
                if datetime.fromisoformat(sample["observed_at"]) >= lower:
                    if sample["delta"] is None:
                        unknown[name] += 1
                    else:
                        change[name] += sample["delta"]
            lifetime = Counter()
            for (_, name), value in latest.items():
                lifetime[name] += value
            periods[index].update(instagram_change=dict(change), instagram_lifetime=dict(lifetime),
                                  missing_baselines=dict(unknown))
            for key, value in change.items():
                periods[index]["metrics"][key] = periods[index]["metrics"].get(key, 0) + value
    return dict(start=start.isoformat(), end=end.isoformat(), previous_start=previous.isoformat(),
                current=periods[1], previous=periods[0])


async def briefing(db, start, end):
    activity = Counter()
    customers, topics = set(), defaultdict(set)
    async for job in collected(db, "marketing_jobs", kind="in.(post,reply)", order="id",
            select="id,kind,status,version,input->>participant,result->classification",
            **{"and": f"(created_at.gte.{start.isoformat()},created_at.lt.{end.isoformat()})"}):
        if job["status"] == "quarantined":
            continue
        activity[f"{job['kind']}.{job['status']}"] += 1
        if job["kind"] == "reply" and job["version"] == 1 and job.get("participant"):
            customers.add(job["participant"])
            label = job.get("classification") or {}
            topics[label.get("topic", "other")].add(job["participant"])
    pending = Counter()
    async for row in collected(db, "marketing_jobs", order="id", select="status", **PENDING):
        pending[row["status"]] += 1
    tasks = await db.rows("owner_decisions", status="in.(open,active)", order="due_at.asc.nullslast,id", limit=20)
    urgent = await db.rows("customer_threads", urgent="eq.true", state="neq.resolved", select="id,lead,updated_at",
                           order="updated_at.desc", limit=20)
    learning = await db.rows("learning_state", select="report,evaluated_at")
    trends = [p for p in (learning[0]["report"].get("patterns", []) if learning else [])
              if p["state"] == "verified" and datetime.fromisoformat(p["expires_at"]) > now()]
    return {"outcomes": await compare_outcomes(db, start, end), "activity": dict(activity),
            "distinct_inbound_accounts": len(customers), "accounts_per_topic": {k: len(v) for k, v in topics.items()},
            "pending_now": dict(pending), "urgent_threads": urgent, "open_decisions": tasks,
            "current_trends": trends, "evaluated_at": learning[0]["evaluated_at"] if learning else None}


async def sources(db, key, offset):
    rows = await db.rows("learning_state", select="report,evaluated_at")
    pattern = next((p for p in rows[0]["report"].get("patterns", []) if p["key"] == str(key)), None) if rows else None
    require(pattern, "Unknown or retired pattern.", 404)
    ids = pattern["evidence"]["sources"][offset:offset+50]
    if not ids:
        return {"pattern": pattern, "sources": []}
    pick = "in.(" + ",".join(ids) + ")"
    jobs = await db.rows("marketing_jobs", id=pick, select="id,kind,thread_id,created_at,status,input->>brief,result->>text")
    votes = await db.rows("creative_feedback", id=pick, select="id,action,session_id,style,instruction,created_at")
    external = await db.rows("learning_evidence", source_id=pick)
    outcomes = await db.rows("marketing_outcomes", job_id=pick, order="observed_at.desc", limit=100)
    decisions = await db.rows("owner_decisions", id=pick)
    decision_metrics = await db.rows("marketing_outcomes", decision_id=pick, order="observed_at.desc", limit=100)
    return {"decisions": decisions, "decision_measurements": decision_metrics,
            "pattern": pattern, "evaluated_at": rows[0]["evaluated_at"], "jobs": jobs,
            "choices": votes, "external": external, "linked_measurements": outcomes}
