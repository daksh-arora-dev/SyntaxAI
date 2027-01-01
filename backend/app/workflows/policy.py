"""Owner rules are mandatory. Inferred memory is never an authorization source."""
from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import Field

from ..config import settings
from ..database.supabase_client import now
from ..schemas import Input, Text

Short = Annotated[str, Field(min_length=1, max_length=200)]


class Restrictions(Input):
    banned_phrases: list[Short] = Field(default_factory=list, max_length=100)
    locks: dict[Short, Text] = Field(default_factory=dict, max_length=30)


class FAQ(Input):
    question: Short
    fact_key: Short
    answer: str = Field(min_length=1, max_length=500)


class Policy(Input):
    paused: bool = False
    rules: dict[Literal["all", "post", "reply", "campaign", "design"], Restrictions] = Field(default_factory=dict)
    formats: list[Literal["image", "reel", "video", "carousel", "text"]] = Field(default_factory=list)
    accent: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    auto_replies: bool = False
    daily_limit: int = Field(default=5, ge=1, le=50)
    faq: list[FAQ] = Field(default_factory=list, max_length=50)


def effective_brand(profile, task):
    policy = profile.get("policy") or {}
    brand = dict(profile["data"])
    rules = [*brand.get("rules", []), *profile.get("creative_rules", {}).values()]
    banned = list(brand.get("banned_phrases", []))
    scopes = ["all", task]
    if task in ("design", "campaign"):
        scopes.insert(1, "post")
    for scope in scopes:
        restriction = policy.get("rules", {}).get(scope, {})
        rules.extend(f"{k}: {v}" for k, v in restriction.get("locks", {}).items())
        banned.extend(restriction.get("banned_phrases", []))
    brand.update(rules=rules, banned_phrases=banned,
                 paused=bool(brand.get("paused") or policy.get("paused")))
    if task in ("post", "campaign", "design"):
        brand.update(allowed_formats=policy.get("formats", []), required_accent=policy.get("accent"))
    return brand


def design_failure(brand, design):
    formats = brand.get("allowed_formats")
    if formats and design["kind"] not in formats:
        return "Format not permitted by owner policy."
    accent = brand.get("required_accent")
    if accent and design.get("accent", "").casefold() != accent.casefold():
        return "Use the locked accent colour."
    return None


def faq_answer(job, profile, label):
    """Only a first-turn exact question with a matching, owner-verified answer can qualify."""
    data = job["input"]
    if (job["kind"] != "reply" or job.get("version", 1) != 1 or job.get("parent_id")
            or label.get("intent") != "question" or label.get("sentiment") not in ("neutral", "positive")
            or any(label.get(k) for k in ("urgent", "sarcasm", "human_requested", "product_query"))
            or data.get("manual_text") or data.get("selected_text") or data.get("reprocessed")):
        return None
    for faq in profile.get("policy", {}).get("faq", []):
        if (data["brief"].strip().casefold() == faq["question"].strip().casefold()
                and profile["data"].get("facts", {}).get(faq["fact_key"]) == faq["answer"]):
            return faq["answer"]
    return None


async def automatic_permission(db, job, profile):
    from ..integrations.instagram_publishing import accounts

    data = job["input"]
    if not (settings.enable_delivery and settings.enable_auto_replies and profile.get("policy_author")
            and profile.get("policy", {}).get("auto_replies") and not profile["data"]["paused"]):
        return False
    if data["channel"] == "dm" and datetime.fromisoformat(data["received_at"]) + timedelta(hours=24) <= now():
        return False
    if accounts().get(data["account_id"], (None,))[0] == db.id:
        return True
    return settings.managed_instagram and bool(await db.rows("instagram_connections",
        account_id="eq." + data["account_id"], expires_at="gt." + now().isoformat(), select="account_id"))
