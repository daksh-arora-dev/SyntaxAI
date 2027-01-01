from datetime import datetime

from ..database.supabase_client import now, require, rpc
from ..intelligence.campaign_ranking import adjusted_slots, audience_evidence, rank
from ..intelligence.scheduling_optimizer import schedule
from ..schemas import Plan


async def plan_campaign(db, writer, data, ctx, result):
    count = data["count"]
    evidence = ctx["audience"] = await audience_evidence(db)
    ctx["events"] = data.get("events", [])
    brand = ctx["current_facts_and_rules"]
    expires = brand.get("valid_until")
    slots = [s for s in data["slots"] if datetime.fromisoformat(s["at"]) > now()
             and (not expires or datetime.fromisoformat(s["at"]) < datetime.fromisoformat(expires))]
    times = []
    if data["slots"]:
        booked = await db.rows("marketing_jobs", select="scheduled_at", kind="eq.post",
                               status="in.(approved,sending)", scheduled_at="gt." + now().isoformat())
        gap = data.get("min_gap_hours", 0)
        available = [s for s in slots if all(
            abs((datetime.fromisoformat(s["at"]) - datetime.fromisoformat(b["scheduled_at"]))
                .total_seconds()) >= max(1, gap * 3600) for b in booked)]
        try:
            times = schedule(list(adjusted_slots(available, evidence)), count, gap)
        except ValueError:
            require(False, "Insufficient free dates before expiry. Check posting frequency.")
    ctx["publishing_times"] = times
    plans = []
    for _ in range(data.get("variants", 1)):
        plan = await writer.ask(
            f"Plan exactly {count} distinct posts in publishing order. Include target audience, "
            "themes, a short style tag and strategy. Use current products, events, session edits, repeated customer needs "
            "and engagement. Avoid prior options. Supply complete captions with CTAs and suitable hashtags, "
            "visual direction, two or more slides for carousels, timed scenes with titles and narration for reels. "
            "Never promote out-of-stock products.", ctx, Plan)
        require(len(plan.posts) == count, "Generated wrong number of posts.")
        plans.append(plan)
        ctx.setdefault("other_directions", []).append([p.text[:200] for p in plan.posts])
    choices, posts = [], []
    previous = list(evidence["recent_copy"])
    for index in range(count):
        options = [plan.posts[index].model_dump() for plan in plans]
        ranked = rank(options, ctx, previous)
        require(ranked, "No candidate passed the brand and privacy checks.")
        choices.append(ranked)
        posts.append(ranked[0])
        previous.append(ranked[0]["text"])
    result.update(strategy=plans[0].strategy, posts=posts, candidates=choices, suggested_times=times,
                  expires_at=expires, evidence={k: v for k, v in evidence.items() if k != "recent_copy"})


async def rebalance_calendar(db, campaign_id):
    campaign = await db.one("marketing_jobs", campaign_id)
    data = campaign["input"]
    slots = await db.rows("campaign_slots", campaign_id="eq." + campaign_id, order="scheduled_at")
    drafts = await db.rows("marketing_jobs", kind="eq.post", select="input->>slot_id",
                           **{"input->>campaign_id": "eq." + campaign_id})
    used = {d["slot_id"] for d in drafts}
    frozen = [s for s in slots if s["paused"] or s["locked"] or s["id"] in used
              or datetime.fromisoformat(s["scheduled_at"]) <= now()]
    editable = [s for s in slots if s not in frozen]
    if not editable:
        return {"moved": 0, "frozen": len(frozen)}
    from ..intelligence.creative_context import live_profile
    brand = (await live_profile(db, data))["data"]
    booked = await db.rows("marketing_jobs", select="scheduled_at", kind="eq.post",
                           status="in.(approved,sending)", scheduled_at="gt." + now().isoformat())
    occupied = [datetime.fromisoformat(b["scheduled_at"]) for b in [*booked, *frozen]]
    gap = data.get("min_gap_hours", 0)
    evidence = await audience_evidence(db)
    available = []
    for candidate in adjusted_slots(data["slots"], evidence):
        at = datetime.fromisoformat(candidate["at"])
        if at <= now() or any(at.date() == t.astimezone(at.tzinfo).date()
                              or abs((at - t).total_seconds()) < gap * 3600 for t in occupied):
            continue
        if any(v and at >= datetime.fromisoformat(v)
               for v in (brand.get("valid_until"), campaign["result"].get("expires_at"))):
            continue
        available.append(candidate)
    try:
        times = schedule(available, len(editable), gap)
    except ValueError:
        require(False, "Not enough future times for a safe calendar change.")
    changes = [{"id": s["id"], "updated_at": s["updated_at"], "at_time": None} for s in frozen]
    for slot, at in zip(editable, times, strict=True):
        same = datetime.fromisoformat(slot["scheduled_at"]) == datetime.fromisoformat(at)
        changes.append({"id": slot["id"], "updated_at": slot["updated_at"], "at_time": None if same else at})
    moved = await rpc("rebalance_calendar", tenant=db.id, campaign=campaign_id, changes=changes)
    return {"moved": moved, "frozen": len(frozen), "changes": changes, "hourly_utc": evidence["hourly_utc"]}


async def campaign_draft(db, campaign, index, asset_id=None, slot=None, automatic=False, choice=0):
    result, data = campaign["result"], campaign["input"]
    key = f"campaign:{campaign['id']}:{index}"
    existing = await db.rows("marketing_jobs", request_key="eq." + key)
    if existing:
        return existing[0]
    if slot:
        require(not slot["paused"], "Slot is paused.")
        require(datetime.fromisoformat(slot["scheduled_at"]) > now(), "Move the elapsed slot first.")
    choice = slot["choice"] if slot else choice
    post = result["candidates"][index][choice] if result.get("candidates") else result["posts"][index]
    draft = dict(brief=data["brief"], planned_post=post, campaign_id=campaign["id"], choice=choice,
                 style=post.get("style") or data.get("style") or "", asset_id=asset_id or data.get("asset_id"),
                 session_id=data.get("session_id"), product_ids=data.get("product_ids", []),
                 expires_at=result.get("expires_at"))
    if slot:
        draft.update(slot_id=slot["id"])
    if automatic:
        draft["scheduled_trigger"] = True
    if automatic and post.get("format") not in ("text", "carousel"):
        draft["studio_schedule"] = slot["scheduled_at"] if slot else result["suggested_times"][index]
    return await db.enqueue("post", draft, key)
