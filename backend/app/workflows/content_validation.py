"""Shared deterministic and model checks for draft review and final release."""
import re
from datetime import datetime, timedelta
from decimal import Decimal

from ..database.supabase_client import now, require
from ..intelligence.creative_context import check_release, live_profile
from ..schemas import Check
from ..security.input_sanitization import redact, suspicious
from .policy import design_failure


def rule_failure(text, brand, at=None):
    normalized = " ".join(text.casefold().split())
    if not normalized or suspicious(text) or redact(text) != text:
        return "Check private details or unsafe content."
    if any(" ".join(term.casefold().split()) in normalized for term in brand["banned_phrases"]):
        return "Contains a prohibited phrase."
    if brand.get("valid_until") and datetime.fromisoformat(brand["valid_until"]) <= (at or now()):
        return "Business facts have expired."
    named = [p for p in brand.get("products", []) if p["name"].casefold() in normalized]
    if len(named) > 1:
        for line in re.split(r"[;\n]|(?<=[.!?])\s+", text):
            matches = [p for p in named if p["name"].casefold() in line.casefold()]
            if len(matches) == 1:
                issue = rule_failure(line, {**brand, "products": matches}, at)
                if issue:
                    return issue
    # Cross-product comparisons need the semantic check below to associate each value with its item.
    for product in named if len(named) == 1 else []:
        if product.get("stock") == 0 and re.search(r"\b(in stock|buy now|order now|available now)\b", normalized):
            return "Conflicts with current stock."
        if product.get("price") is not None:
            for currency, value in re.findall(r"(₹|\$|€|£|\binr|\busd|\beur|\bgbp)\s*(\d[\d,]*(?:\.\d+)?)", normalized):
                unit = {"₹": "INR", "$": "USD", "€": "EUR", "£": "GBP"}.get(currency, currency.upper())
                if unit != product["currency"] or Decimal(value.replace(",", "")) != Decimal(str(product["price"])):
                    return "Check the price and currency against the selected product."
    return None


async def validate(writer, text, brand):
    problem = rule_failure(text, brand)
    if problem:
        return problem
    check = await writer.ask(
        "Independently verify this exact draft against the business facts, locked style, "
        "prohibited claims and privacy requirements. Fail unsupported prices, promises, "
        "availability and claims. A careful response to a complaint is allowed.",
        {"brand": brand, "draft": text}, Check,
    )
    if not check.accurate or not check.follows_policy or check.private_or_sensitive:
        return check.reason or "Failed review."
    return None


def require_verified_facts(result):
    require(not (result.get("correction") or {}).get("needs_fact"),
            "Resolve the missing fact through a revision before approval.")


def outbound_copy(job):
    result = job["result"]
    studio = result.get("studio")
    if studio:
        design = studio["versions"][studio["current"]]["design"]
        return "\n".join([design.get(k, "") for k in ("caption", "headline", "detail", "cta")]
                         + [s["title"] for s in design.get("scenes", [])]
                         + [(result.get("concept") or {}).get("narration", result.get("narration", ""))])
    concept = result.get("concept") or {}
    return "\n".join([result["text"], concept.get("headline", ""), concept.get("cta", ""),
                      concept.get("narration", ""), *concept.get("slides", []),
                      *[s["title"] for s in concept.get("scenes", [])]])


async def release_checks(db, job, when, instagram=False, revalidate=False):
    """Read fresh facts and scope, including the exact slot and thread, on every release path."""
    data = job["input"]
    result = job["result"]
    require(result and result.get("text"), "No completed draft.")
    require_verified_facts(result)
    require(not job.get("retain_until") or datetime.fromisoformat(job["retain_until"]) > when,
            "Customer data expired.")
    scope = "design" if result.get("studio") else job["kind"]
    profile = await live_profile(db, data, thread_id=job.get("thread_id"), at=when, task=scope)
    brand = profile["data"]
    require(revalidate or profile["revision"] == job["profile_revision"], "Revalidate after business changes.")
    require(not brand["paused"], "Publishing paused.")
    await check_release(db, job, when)
    problem = rule_failure(outbound_copy(job), brand, when)
    require(not problem, problem)
    if job["kind"] == "reply":
        require(len(result["text"]) <= 1000, "Shorten the reply.")
        if instagram and data["channel"] == "dm":
            require(datetime.fromisoformat(data["received_at"]) + timedelta(hours=24) > when,
                    "Message window expired.")
    else:
        media = None
        if data.get("asset_id"):
            media = await db.one("marketing_assets", data["asset_id"], select="mime")
            require(media["mime"] in ("image/jpeg", "video/mp4"), "Unsupported delivery media.")
        require(not instagram or media, "Attach an image or reel before Instagram delivery.")
        if studio := result.get("studio"):
            version = studio["versions"][studio["current"]]
            design = version["design"]
            require(version.get("render") and version["render"] == data.get("asset_id")
                    and design["caption"] == result["text"], "Render the current Studio version first.")
            require(media["mime"] == ("image/jpeg" if design["kind"] == "image" else "video/mp4"),
                    "Render format changed.")
            problem = design_failure(brand, design)
            require(not problem, problem)
        elif brand.get("allowed_formats"):
            actual = (result.get("concept") or {}).get("format")
            if not actual or actual == "text" and media:
                actual = "text" if not media else ("image" if media["mime"] == "image/jpeg" else "reel")
            require(actual in brand["allowed_formats"], "Format not permitted by owner policy.")
        if brand.get("required_accent") and media and not result.get("studio"):
            require(False, "Use Studio to verify the locked accent colour.")
    return profile
