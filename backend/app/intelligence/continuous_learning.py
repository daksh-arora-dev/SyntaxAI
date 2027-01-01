"""Read the existing job, feedback and outcome stores. No customer message bodies enter memory."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import median

from ..config import settings
from ..database.supabase_client import now, rpc
from .evidence_checks import WINDOW, Observation, assess


def date(value):
    return datetime.fromisoformat(value) if value else None


def owner_choices(feedback, posts):
    for row in feedback:
        if row.get("action") == "edit" or not row.get("evidence_key") or not row["style"]:
            continue
        yield Observation("owner", row["style"], row["id"], row["evidence_key"],
                          row["action"] != "reject", date(row["created_at"]),
                          campaign_id=row["creative_sessions"]["campaign_id"], expires=date(row.get("expires_at")),
                          asset_id=(row.get("refs") or [None])[0])
    for post in posts:
        if not post["style"] or (not post["approved_at"] and post["status"] != "rejected"):
            continue
        yield Observation("owner", post["style"], post["id"], post["root"] or post["id"],
                          post["status"] != "rejected", date(post["approved_at"] or post["updated_at"]),
                          campaign_id=post["campaign_id"], asset_id=post["asset_id"])


def audience_signals(replies):
    for row in replies:
        label = row.get("classification") or {}
        if (not row["participant"] or not label or row["status"] in ("quarantined", "cancelled")
                or label.get("intent") in ("spam", "sensitive")):
            continue
        topic = label.get("topic") or ("product" if label.get("product_query") else "other")
        common = dict(subject=row["participant"], source=row["id"], at=date(row["created_at"]),
                      fingerprint=row.get("fingerprint") or "")
        if label["intent"] in ("question", "lead", "complaint"):
            yield Observation("customer", f"{label['intent']} about {topic}", positive=True, **common)
        language = label.get("language", "unknown")
        if language and language != "unknown":
            yield Observation("community", "language " + language, positive=True, scope="reply", **common)
        if label.get("humour_response") in ("enjoyed", "fatigued"):
            yield Observation("community", "humour", positive=label["humour_response"] == "enjoyed",
                              scope="reply", **common)


def emerging_needs(rows):
    from .customer_insights import topics
    from .evidence_checks import safe_topic
    labels = []
    for row in rows:
        tag = row.get("classification") or {}
        value = (tag.get("need") or "").casefold().strip()
        if (row.get("participant") and row["status"] not in ("quarantined", "cancelled")
                and tag.get("intent") in ("lead", "question", "complaint") and safe_topic(value)
                and 2 <= len(value.split()) <= 4 and all(w.isalpha() for w in value.split())):
            labels.append((value, row))
    if len(labels) < 3:
        return
    try:
        names = topics([value for value, _ in labels])
    except ImportError:
        return
    for name in names:
        if " " not in name:
            continue
        matches = [row for value, row in labels if " " + name + " " in " " + value + " "]
        if len({r["participant"] for r in matches}) < 3:
            continue
        for row in matches:
            yield Observation("customer", "need " + name, row["id"], row["participant"], True,
                              date(row["created_at"]), fingerprint=row.get("fingerprint") or "")


def decision_signals(decisions, outcomes):
    """At most one attributed outcome per resolved owner decision, regardless of metric count."""
    for decision in decisions:
        if not decision.get("learning_topic"):
            continue
        relevant = [o for o in outcomes if o.get("decision_id") == decision["id"]
                    and date(o["observed_at"]) >= date(decision["created_at"])]
        measured = [o for o in relevant if o["metric"] in ("orders", "revenue", "resolved", "complaints", "satisfaction")]
        positive = any(o["value"] > 0 for o in measured if o["metric"] in ("orders", "revenue", "resolved"))
        negative = any(o["value"] > 0 for o in measured if o["metric"] == "complaints")
        scores = [o["value"] for o in measured if o["metric"] == "satisfaction"]
        if scores:
            positive |= median(scores) >= 4
            negative |= median(scores) <= 2
        if positive == negative:
            continue
        yield Observation("business", decision["learning_topic"], decision["id"], decision["id"],
                          positive, max(date(o["observed_at"]) for o in measured), attributed=True)


def result_signals(posts, outcomes, rejected, replies=()):
    metrics = defaultdict(Counter)
    by_id = {post["id"]: post for post in posts if post.get("sent_at") and post["status"] == "sent"}
    for reply in replies:
        if reply.get("sent_at") and reply.get("participant") and reply["status"] == "sent":
            by_id[reply["id"]] = reply
    for outcome in outcomes:
        job_id = outcome["job_id"]
        if job_id not in by_id or date(outcome["observed_at"]) < date(by_id[job_id]["sent_at"]):
            if not outcome.get("decision_id"):
                rejected["unlinked_outcome"] += 1
            continue
        metrics[job_id][outcome["metric"]] += outcome["value"]
    cohorts = defaultdict(list)
    for job_id, counts in metrics.items():
        post = by_id[job_id]
        at = date(post["sent_at"])
        if post.get("participant"):
            scores = [o["value"] for o in outcomes if o["job_id"] == job_id and o["metric"] == "satisfaction"
                      and date(o["observed_at"]) >= at]
            if scores and median(scores) != 3:
                yield Observation("business", "service satisfaction", job_id, post["participant"],
                                  median(scores) > 3, at, scope="reply", attributed=True)
            if counts["resolved"] or counts["complaints"]:
                yield Observation("business", "customer service replies", job_id, post["participant"],
                                  not counts["complaints"], at, scope="reply", attributed=True)
            continue
        style = post["style"]
        subject = post["root"] or job_id
        if style and any(k in counts for k in ("orders", "revenue", "resolved", "complaints")):
            good = counts["orders"] + counts["resolved"] + counts["revenue"] > 0
            if good or counts["complaints"]:
                yield Observation("business", style, job_id, subject, good and not counts["complaints"],
                                  at, attributed=True)
        actions = ("likes", "comments", "saves", "shares")
        if not any(k in counts for k in actions):
            continue
        total = sum(counts[k] for k in actions)
        reach = counts["reach"]
        value = total / reach if reach else total
        cohorts[post.get("format") or "post", bool(reach)].append((value, post, at, subject))
    for (kind, _), group in cohorts.items():
        if len(group) < 5:
            rejected["small_cohort"] += len(group)
            continue
        baseline = median(v for v, *_ in group)
        deviation = median(abs(v - baseline) for v, *_ in group)
        for value, post, at, subject in group:
            if value > baseline + max(6 * deviation, 4 * baseline, .01):
                rejected["outlier"] += 1
                continue
            if value == baseline:
                continue
            hour = at.astimezone(timezone.utc).hour
            for topic in [f"hour {hour} UTC", post["style"]]:
                if topic:
                    yield Observation("content", f"{kind}: {topic}", post["id"], subject,
                                      value > baseline, at, scope="campaign")


async def collected(db, table, **params):
    """PostgREST bounds each page. Keep the latest 90 days with deterministic ordering."""
    offset = 0
    while True:
        rows = await db.rows(table, **params, offset=offset, limit=500)
        for row in rows:
            yield row
        if len(rows) < 500:
            break
        offset += len(rows)


async def evaluate(db, token):
    current = now()
    cutoff = "gt." + (current - WINDOW).isoformat()
    profile = await db.profile()
    posts = [row async for row in collected(
        db, "marketing_jobs", kind="eq.post", updated_at=cutoff, order="id",
        select="id,status,approved_at,sent_at,updated_at,input->>style,input->>campaign_id,"
               "input->>root,input->>asset_id,input->planned_post->>format")]
    replies = [row async for row in collected(
        db, "marketing_jobs", kind="in.(reply,review_feedback)", learnable="eq.true", created_at=cutoff, order="id",
        **{"or": f"(retain_until.is.null,retain_until.gt.{current.isoformat()})"},
        select="id,version,status,created_at,sent_at,result->classification,input->>participant,input->>fingerprint")]
    feedback = [row async for row in collected(
        db, "creative_feedback", created_at=cutoff, action="in.(approve,choose,reject,edit)", order="id",
        select="id,action,evidence_key,created_at,style,refs,expires_at,creative_sessions!inner(campaign_id)")]
    outcomes = [row async for row in collected(db, "marketing_outcomes", observed_at=cutoff,
                                               order="source_id", **{"and": f"(observed_at.lte.{current.isoformat()})"})]
    memory = [row async for row in collected(db, "brand_memory", order="id",
                 select="source,topic,scope,campaign_id,pattern_key,deleted_at,retired,expires_at")]
    external = [Observation(row["stream"], row["topic"], row["source_id"], row["subject_id"],
                            row["positive"], date(row["observed_at"]), row["scope"],
                            row["campaign_id"], row["attributed"])
                async for row in collected(db, "learning_evidence", observed_at=cutoff, order="id")]
    rejected = Counter()
    decisions = [row async for row in collected(db, "owner_decisions", status="eq.resolved",
                  select="id,learning_topic,created_at", order="id", learning_topic="not.is.null")]
    originals = [row for row in replies if row["version"] == 1]
    observations = [*owner_choices(feedback, posts), *audience_signals(originals), *emerging_needs(originals),
                    *result_signals(posts, outcomes, rejected, replies), *decision_signals(decisions, outcomes), *external]
    preferences = await db.rows("campaign_preferences", action="in.(lock,remember)")
    for rule in preferences:
        memory.append(dict(source="owner", topic=rule["style"], scope="all", retired=False,
                           expires_at=rule.get("expires_at"), campaign_id=rule["campaign_id"]))
    report = assess(db.id, observations, profile, memory, current)
    # Only attach visuals that still exist, belong to the tenant and can be indexed by SigLIP.
    linked = [p for p in report["patterns"] if p.get("asset_id")]
    if linked:
        valid = {row["id"] async for row in collected(db, "marketing_assets", mime="eq.image/jpeg",
                                                       select="id", order="id")}
        for pattern in linked:
            if pattern["asset_id"] not in valid:
                pattern["asset_id"] = None
    report["discarded"] = dict(Counter(report["discarded"]) + rejected)
    return await rpc("save_learning", tenant=db.id, expected=token, assessment=report,
                     use_vectors=settings.enable_retrieval)
