"""Independent observations → provisional patterns or scoped, expiring guidance."""
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid5

from ..security.input_sanitization import redact, suspicious

CATEGORIES = {"owner": "brand", "customer": "audience", "community": "community",
              "content": "performance", "business": "decision"}
DESCRIPTIONS = {
    "owner": ("Owners repeatedly preferred", "Owners repeatedly rejected"),
    "customer": ("Customers repeatedly requested or raised", "Customers repeatedly disliked"),
    "community": ("Positive community response to", "Negative response or fatigue around"),
    "content": ("Above comparable content baseline", "Below comparable content baseline"),
    "business": ("Positive attributed business outcomes for", "Negative attributed business outcomes for"),
}
WINDOW = timedelta(days=90)


@dataclass(frozen=True)
class Observation:
    stream: str
    topic: str
    source: str
    subject: str
    positive: bool
    at: datetime
    scope: str = "all"
    campaign_id: str | None = None
    attributed: bool = False
    fingerprint: str = ""
    expires: datetime | None = None
    asset_id: str | None = None


def normalize(value):
    return " ".join(value.casefold().split())


def safe_topic(value):
    return (0 < len(value) <= 100 and not suspicious(value) and redact(value) == value
            and bool(re.fullmatch(r"[\w #.:&+/-]+", value)))


def overlaps(a, b):
    return (a["scope"] in ("all", b["scope"]) or b["scope"] == "all") and (
        not a.get("campaign_id") or not b.get("campaign_id") or a["campaign_id"] == b["campaign_id"])


def assess(tenant, observations, profile, memory, now):
    groups = defaultdict(list)
    ignored = Counter()
    deleted = {row["pattern_key"] for row in memory if row.get("deleted_at")}
    controls = {normalize(s) for s in profile.get("creative_rules", {})}
    controls.update(normalize(k) for k, v in profile.get("remembered_styles", {}).items()
                    if not v.get("expires_at") or datetime.fromisoformat(v["expires_at"]) > now)
    banned = [normalize(s) for s in profile["data"].get("banned_phrases", [])]
    for item in observations:
        topic = normalize(item.topic)
        if not safe_topic(topic) or not item.subject:
            ignored["invalid"] += 1
        elif not now - WINDOW < item.at <= now or (item.expires and item.expires <= now):
            ignored["out_of_window"] += 1
        elif item.stream == "business" and not item.attributed:
            ignored["unattributed"] += 1
        else:
            groups[item.stream, topic, item.scope, item.campaign_id].append(item)

    patterns = []
    for (stream, topic, scope, campaign), group in groups.items():
        key = str(uuid5(UUID(tenant), f"{stream}|{scope}|{campaign}|{topic}"))
        if key in deleted:
            ignored["deleted"] += len(group)
            continue
        # A single account, edited project or resubmitted event contributes at most one vote.
        votes, fingerprints, sources = {}, {}, set()
        for item in sorted(group, key=lambda row: (row.at, row.source), reverse=True):
            if item.subject in votes or item.source in sources:
                ignored["duplicate"] += 1
                continue
            last = fingerprints.get(item.fingerprint)
            if item.fingerprint and last and last - item.at < timedelta(hours=24):
                ignored["coordinated"] += 1
                continue
            fingerprints[item.fingerprint] = item.at
            sources.add(item.source)
            votes[item.subject] = item
        yes = no = 0.
        for item in votes.values():
            # Thirty-day buckets prevent a new revision merely because another second passed.
            weight = .5 ** ((now - item.at).days // 30)
            if item.positive:
                yes += weight
            else:
                no += weight
        negative = no > yes
        confidence = (1 + max(yes, no)) / (2 + yes + no)
        latest = next(iter(votes.values()))
        pattern = dict(key=key, stream=stream, topic=topic, scope=scope, campaign_id=campaign,
                       category=CATEGORIES[stream], counterexample=negative, confidence=round(confidence, 4),
                       evidence={"sources": sorted(sources), "independent": len(votes),
                                 "support": yes, "opposition": no, "latest": latest.at.isoformat()})
        rules = profile.get("policy", {}).get("rules", {})
        relevant = [rule for key, rule in rules.items() if scope == "all" or key in ("all", scope)
                    or (key == "post" and scope in ("design", "campaign"))]
        locked = any(topic in {normalize(k) for k in rule.get("locks", {})} or
                     any(normalize(term) in topic for term in rule.get("banned_phrases", []))
                     for rule in relevant)
        blocked = locked or topic in controls or any(term in topic for term in banned) or any(
            row["source"] == "owner" and not row.get("deleted_at") and not row["retired"]
            and (not row.get("expires_at") or datetime.fromisoformat(row["expires_at"]) > now)
            and (row.get("pattern_key") == key or (row["topic"] == topic and overlaps(row, pattern)))
            for row in memory)
        state = "hypothesis"
        if blocked:
            state = "owner_override"
        elif len(votes) >= 3 and confidence >= .75:
            state = "verified"
        elif yes and no:
            state = "conflict"
        expiry = min(min(v.at + WINDOW, v.expires or v.at + WINDOW) for v in votes.values())
        asset = next((v.asset_id for v in votes.values() if v.asset_id and v.positive != negative), None)
        pattern.update(state=state, expires_at=expiry.isoformat(), asset_id=asset,
                       content=f"{DESCRIPTIONS[stream][int(negative)]} {topic}.")
        patterns.append(pattern)
    return {"patterns": patterns, "discarded": dict(ignored)}
