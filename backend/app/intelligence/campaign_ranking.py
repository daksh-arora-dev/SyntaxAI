"""Use observed engagement and customer demand without passing private messages to the planner."""
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher

from .knowledge_retrieval import verified
from ..workflows.content_validation import rule_failure


async def audience_evidence(db):
    posts = await db.rows("marketing_jobs", kind="eq.post", status="eq.sent", limit=250,
                          order="sent_at.desc", select="id,input->>style,sent_at,result->>text")
    hourly, styles, needs = {}, {}, []
    for row in await verified(db, "campaign"):
        if row["counterexample"]:
            continue
        topic = row["topic"]
        if row["category"] == "audience":
            needs.append(topic)
        elif row["category"] == "performance":
            label = topic.split(": ", 1)[-1]
            hour = re.fullmatch(r"hour (\d{1,2}) utc", label)
            if hour:
                hourly[int(hour[1])] = row["confidence"]
            else:
                styles[label] = row["confidence"]
    return {"topics": needs, "hourly_utc": hourly, "style_engagement": styles,
            "recent_copy": [r["text"] for r in posts[:10] if r.get("text")]}


def adjusted_slots(slots, evidence):
    hourly = evidence["hourly_utc"]
    peak = max(hourly.values(), default=0)
    for slot in slots:
        hour = datetime.fromisoformat(slot["at"]).astimezone(timezone.utc).hour
        bonus = round(25 * hourly.get(hour, 0) / peak) if peak else 0
        yield {**slot, "score": slot["score"] + bonus}


def tokens(text):
    return {word for word in re.findall(r"\w+", text.casefold()) if len(word) > 2}


def rank(options, ctx, previous):
    evidence = ctx["audience"]
    brand = ctx["current_facts_and_rules"]
    goals = tokens(" ".join([ctx["brief"], brand.get("goals", ""), brand.get("audience", "")]))
    topics = tokens(" ".join(evidence["topics"]))
    scored = []
    for option in options:
        if brand.get("allowed_formats") and option.get("format") not in brand["allowed_formats"]:
            continue
        text = option["text"]
        copy = " ".join([text, option["headline"], option["cta"], option["narration"], *option["slides"]])
        if rule_failure(copy, brand):
            continue
        words = tokens(text + " " + option["visual_brief"])
        overlap = max((SequenceMatcher(None, text.casefold(), t.casefold()).ratio()
                       for t in previous), default=0)
        styles = evidence["style_engagement"]
        style = (option.get("style") or ctx.get("style") or "").casefold()
        performance = max((v for k, v in styles.items() if k.casefold() == style), default=0)
        breakdown = {"fit": min(40, 8 * len(words & goals)), "relevance": min(15, 5 * len(words & topics)),
                     "variety": round(30 * (1 - overlap)),
                     "performance": round(15 * performance / (max(styles.values(), default=0) or 1))}
        if not any(prior["text"].casefold() == text.casefold() for prior in scored):
            scored.append({**option, "score": sum(breakdown.values()), "breakdown": breakdown})
    return sorted(scored, key=lambda x: -x["score"])
