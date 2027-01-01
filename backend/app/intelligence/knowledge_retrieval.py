"""Rank permitted examples by relevance, modality, age and evidence confidence."""
import re
from datetime import datetime

import httpx
from fastapi import HTTPException

from ..ai.text_embeddings import embed
from ..config import settings
from ..database.supabase_client import now, rpc
from ..security.input_sanitization import suspicious


def allowed(item, profile, task, campaign_id):
    if item.get("deleted_at") or item.get("retired") or item["scope"] not in ("all", task):
        return False
    if item.get("campaign_id") and item["campaign_id"] != campaign_id:
        return False
    if item.get("expires_at") and datetime.fromisoformat(item["expires_at"]) <= now():
        return False
    topic = item.get("topic")
    locked = profile.get("creative_rules", {})
    remembered = profile.get("remembered_styles", {}).get(topic)
    scopes = {"all", task}
    if task in ("campaign", "design"):
        scopes.add("post")
    restrictions = [rule for key, rule in profile.get("policy", {}).get("rules", {}).items() if key in scopes]
    if topic and any(topic.casefold() in {k.casefold() for k in r.get("locks", {})} for r in restrictions):
        return False
    if topic in locked or (remembered and (not remembered.get("expires_at") or
                                            datetime.fromisoformat(remembered["expires_at"]) > now())):
        return False
    text = item["content"].casefold()
    banned = [term for rule in restrictions for term in rule.get("banned_phrases", [])]
    return not suspicious(text) and not any(
        term.casefold() in text for term in [*banned, *profile["data"].get("banned_phrases", [])])


def rank_memory(rows, prompt, profile, task, campaign_id, limit):
    terms = set(re.findall(r"\w+", prompt.casefold()))
    ranked = []
    for item in rows:
        if not allowed(item, profile, task, campaign_id):
            continue
        words = set(re.findall(r"\w+", item["content"].casefold()))
        lexical = len(terms & words) / max(1, len(terms | words))
        match = max(0, item.get("semantic") or 0, item.get("visual_similarity") or 0, lexical)
        timestamp = item.get("last_observed") or item["updated_at"]
        age = max(0, (now() - datetime.fromisoformat(timestamp)).days)
        recency = .5 ** (age / 60)
        trust = 1 if item["source"] == "owner" else item["confidence"] * recency
        score = .55 * match + .25 * trust + .1 * recency + .1 * (item["scope"] == task)
        ranked.append({**item, "score": round(score, 5)})
    ranked.sort(key=lambda row: (-row["score"], row["id"]))
    return ranked[:limit]


async def matching_media(db, prompt, reference, selected=True, vector=None):
    if not selected and settings.enable_retrieval and settings.groq_transcription_model:
        vector = await embed(prompt)
    return await rpc("search_media", tenant=db.id, reference_id=str(reference) if reference else None,
                     query_vector=vector, phrase=prompt[:4000], selected_only=selected)


async def search(db, prompt, task, campaign_id=None, reference=None, limit=10, profile=None):
    """Use the text fallback when Ollama is offline. SQL enforces scope in both modes."""
    profile = profile or await db.profile()
    examples = []
    if reference:
        asset = await db.one("marketing_assets", reference, select="id,label")
        examples.append({"id": str(reference), "label": asset["label"], "provided": True})
    available = await db.rows("brand_memory", select="id", deleted_at="is.null", retired="eq.false", limit=1)
    vector = None
    if available and settings.enable_retrieval:
        try:
            vector = await embed(prompt)
        except (httpx.HTTPError, HTTPException, KeyError, IndexError, ValueError):
            pass
    rows = []
    if available:
        rows = await rpc("memory_candidates", tenant=db.id, task=task, campaign=campaign_id,
                         reference_id=str(reference) if reference else None, query_vector=vector,
                         search_text=prompt[:4000])
    memory = rank_memory(rows, prompt, profile, task, campaign_id, limit)
    for item in memory:
        if item["asset_id"] and item["asset_id"] != str(reference):
            examples.append({"id": item["asset_id"], "label": item["label"],
                             "counterexample": item["counterexample"], "memory_id": item["id"]})
    if settings.enable_retrieval and task == "design" and await db.rows(
            "brand_examples", selected="eq.true", select="id", limit=1):
        seen = {row["id"] for row in examples}
        for media in await matching_media(db, prompt, reference, vector=vector):
            if media["id"] in seen or media.get("mime") not in ("image/jpeg", "image/png"):
                continue
            from ..security.input_sanitization import redact
            label = redact(media["label"] + " " + (media.get("caption") or ""))
            if not suspicious(label):
                examples.append(dict(id=media["id"], label=label[:500], example_id=media["example_id"]))
    return {"memory": memory, "visual_references": examples, "text_embedding_used": vector is not None}



async def verified(db, task, campaign_id=None):
    """Structured signals for scheduling and insights use the same scope and policy checks."""
    rows = await db.rows("brand_memory", deleted_at="is.null", retired="eq.false",
                         select="id,topic,scope,campaign_id,category,content,source,confidence,"
                                "counterexample,expires_at,evidence", order="updated_at.desc")
    if not rows:
        return []
    profile = await db.profile()
    scoped = [item for item in rows if allowed(item, profile, task, campaign_id)]
    manual = {item["topic"] for item in scoped if item["source"] == "owner"}
    return [item for item in scoped if item["source"] == "learned" and item["topic"] not in manual]
