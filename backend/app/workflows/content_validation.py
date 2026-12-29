from datetime import datetime

from ..database.supabase_client import now
from ..schemas import Check
from ..security.input_sanitization import redact, suspicious


def rule_failure(text, brand, at=None):
    normalized = " ".join(text.casefold().split())
    if not normalized or suspicious(text) or redact(text) != text:
        return "Check private details or unsafe content."
    if any(" ".join(term.casefold().split()) in normalized for term in brand["banned_phrases"]):
        return "Contains a prohibited phrase."
    if brand.get("valid_until") and datetime.fromisoformat(brand["valid_until"]) <= (at or now()):
        return "Business facts have expired."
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
