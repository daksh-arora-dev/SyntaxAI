from collections import Counter, defaultdict

from .preference_learning import style_preferences


def summarize(jobs, outcomes):
    votes = defaultdict(Counter)
    observed = set()
    counts = Counter()
    tokens = 0
    for job in jobs:
        counts[job["status"]] += 1
        tokens += sum(c["tokens"] for c in (job.get("result") or {}).get("calls", []))
        tag = (job["input"].get("style") or "").casefold()
        root = job["input"].get("root", job["id"])
        if not tag or root in observed:
            continue
        if job["approved_at"] or job["status"] == "rejected":
            observed.add(root)
            votes[tag]["yes" if job["approved_at"] else "no"] += 1
    preferences = style_preferences(votes)
    metrics = Counter()
    for outcome in outcomes:
        metrics[outcome["metric"]] += outcome["value"]
    return {"statuses": dict(counts), "tokens": tokens, "preferences": preferences,
            "metrics": dict(metrics), "jobs_sampled": len(jobs), "events_sampled": len(outcomes)}


async def report(db):
    jobs = await db.rows("marketing_jobs", order="created_at.desc", limit=500)
    outcomes = await db.rows("marketing_outcomes", order="observed_at.desc", limit=500)
    return summarize(jobs, outcomes)
