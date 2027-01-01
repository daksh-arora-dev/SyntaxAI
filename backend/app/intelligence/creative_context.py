"""Resolve live facts, explicit rules and temporary creative direction for a single job."""
from collections import defaultdict
from datetime import datetime

from ..database.supabase_client import now, require
from ..workflows.policy import effective_brand

FIELDS = "id,evidence_key,session_id,revision,action,instruction,style,refs,job_id,expires_at,created_at"


def earliest(*values):
    dates = [datetime.fromisoformat(v) for v in values if v]
    return min(dates).isoformat() if dates else None


def preferences(rows):
    """Newest vote wins per distinct project. Never infer a mandatory rule."""
    votes = defaultdict(dict)
    remembered = {}
    for item in rows:
        key = item["style"].casefold()
        if not key:
            continue
        if item["action"] in ("remember", "forget"):
            remembered.setdefault(key, item)
        elif item["action"] in ("choose", "approve", "reject"):
            root = item.get("evidence_key")
            if not root or not active(item):
                continue
            votes[key].setdefault(root, item["action"] != "reject")
    result = []
    for key, item in remembered.items():
        if item["action"] == "remember" and active(item):
            result.append(dict(style=key, instruction=item["instruction"], source="owner", id=item["id"]))
    for key, choices in votes.items():
        score = (1 + sum(choices.values())) / (2 + len(choices))
        if key not in remembered and len(choices) >= 3 and score >= .75:
            result.append(dict(style=key, confidence=score, source="repeated", evidence=list(choices)))
    return result


def active(item):
    return not item.get("expires_at") or datetime.fromisoformat(item["expires_at"]) > now()


async def session_scope(db, data, thread_id=None):
    scopes = []
    if data.get("session_id"):
        session = await db.one("creative_sessions", data["session_id"])
        require(not session["thread_id"] or session["thread_id"] == thread_id,
                "This session belongs to another conversation.")
        require(not session["campaign_id"] or session["campaign_id"] == data.get("campaign_id"),
                "This session belongs to another campaign.")
        scopes.append(session["id"])
    for key, value in (("campaign_id", data.get("campaign_id")), ("thread_id", thread_id)):
        if value:
            sessions = await db.rows("creative_sessions", select="id", order="updated_at.desc",
                                     limit=10, **{key: "eq." + value})
            scopes.extend(s["id"] for s in sessions)
    return list(dict.fromkeys(scopes))


async def direction(db, data, thread_id=None, remembered=None):
    ids = await session_scope(db, data, thread_id)
    changes, refs = [], {}
    if ids:
        rows = await db.rows("creative_feedback", select=FIELDS, order="created_at.desc",
                             session_id="in.(" + ",".join(ids) + ")", limit=100)
        for row in rows:
            if not active(row) or row["action"] in ("lock", "unlock", "remember", "forget"):
                continue
            if row["refs"] is not None:
                refs.setdefault(row["session_id"], row["refs"])
            changes.append({k: row[k] for k in ("id", "action", "instruction", "style", "job_id")})
    history = await db.rows("creative_feedback", select=FIELDS + ",creative_sessions!inner(campaign_id)",
                            **{"creative_sessions.campaign_id": "is.null"}, order="created_at.desc",
                            action="in.(remember,forget)", limit=500)
    explicit = [dict(item, style=style, action="remember") for style, item in (remembered or {}).items()]
    return {"recent_edits": changes[:20][::-1], "preferences": preferences([*explicit, *history]),
            "references": list(dict.fromkeys(x for group in refs.values() for x in group))[:8]}


async def live_profile(db, data, *, thread_id=None, at=None, task="post"):
    profile = await db.profile()
    if data.get("campaign_id"):
        profile = {**profile, "creative_rules": dict(profile.get("creative_rules", {})),
                   "remembered_styles": dict(profile.get("remembered_styles", {}))}
        for preference in await db.rows("campaign_preferences", campaign_id="eq." + data["campaign_id"]):
            if preference["action"] == "lock":
                profile["creative_rules"].setdefault(preference["style"], preference["instruction"])
            elif preference["action"] == "remember" and active(preference):
                profile["remembered_styles"][preference["style"]] = preference
    brand = effective_brand(profile, task)
    product_ids = set(data.get("product_ids", []))
    query = {"id": "in.(" + ",".join(product_ids) + ")"} if product_ids else {}
    at = max(at or now(), now())
    products = await db.rows("products", order="updated_at.desc", limit=30,
                             **{"or": f"(valid_until.is.null,valid_until.gt.{at.isoformat()})", **query})
    require(product_ids.issubset({p["id"] for p in products}), "Product unavailable or expired.")
    brand["products"] = products
    brand["valid_until"] = earliest(brand.get("valid_until"), data.get("expires_at"),
                                    *(p.get("valid_until") for p in products))
    current = await direction(db, data, thread_id, profile.get("remembered_styles"))
    current["assets"] = []
    if current["references"]:
        current["assets"] = await db.rows("marketing_assets", select="id,label,mime",
                                          id="in.(" + ",".join(current["references"]) + ")")
    if profile.get("direction"):
        current["onboarding"] = profile["direction"]
    brand["creative_direction"] = current
    return {**profile, "data": brand}


async def check_release(db, job, at):
    """Run before authorization, manual export and the final Instagram request."""
    data = job["input"]
    until = earliest(data.get("expires_at"), (job.get("result") or {}).get("expires_at"))
    require(not until or datetime.fromisoformat(until) > at, "Offer or product expired.")
    if data.get("slot_id"):
        slot = await db.one("campaign_slots", data["slot_id"])
        require(not slot["paused"], "Calendar slot paused.")
        if slot["expires_at"]:
            require(datetime.fromisoformat(slot["expires_at"]) > at, "Calendar slot expired.")
    if job.get("thread_id"):
        thread = await db.one("customer_threads", job["thread_id"])
        require(thread["state"] == "open" or (thread["state"] == "human" and data.get("manual_text")),
                "Thread resolved or assigned to a human.")
        require(data.get("manual_text") or not (job.get("result") or {}).get("human_required"),
                "Owner-written text required.")
