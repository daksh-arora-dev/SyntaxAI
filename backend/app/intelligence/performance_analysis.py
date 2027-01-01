from collections import Counter

from .knowledge_retrieval import verified


def summarize(jobs, outcomes):
    counts = Counter()
    tokens = 0
    for job in jobs:
        counts[job["status"]] += 1
        tokens += sum(c["tokens"] for c in (job.get("result") or {}).get("calls", []))
    metrics, revenue = Counter(), Counter()
    satisfaction = []
    for outcome in outcomes:
        if outcome["metric"] == "satisfaction":
            satisfaction.append(outcome["value"])
        elif outcome["metric"] == "revenue":
            revenue[outcome.get("currency") or "unspecified"] += outcome["value"]
        else:
            metrics[outcome["metric"]] += outcome["value"]
    if satisfaction:
        metrics["satisfaction"] = sum(satisfaction) / len(satisfaction)
    if len(revenue) == 1:
        metrics["revenue"] = next(iter(revenue.values()))
    return {"statuses": dict(counts), "tokens": tokens, "preferences": [],
            "metrics": dict(metrics), "revenue_by_currency": dict(revenue), "jobs_sampled": len(jobs), "events_sampled": len(outcomes)}


async def report(db):
    jobs = await db.rows("marketing_jobs", order="created_at.desc", limit=500)
    outcomes = await db.rows("marketing_outcomes", order="observed_at.desc", limit=500)
    summary = summarize(jobs, outcomes)
    summary["preferences"] = [
        {"style": row["topic"], "observations": row["evidence"]["independent"], "confidence": row["confidence"]}
        for row in await verified(db, "insights") if row["category"] == "brand" and not row["counterexample"]
    ]
    return summary
