from ..config import settings
from ..schemas import BrandSuggestion


async def suggest_brand(db, writer, data, result):
    image = await db.asset_url(data["asset_id"]) if data.get("asset_id") else None
    suggestion = await writer.ask(
        "Suggest a brand profile from the owner's brief and optional reference. "
        "Describe visual style as design rules. Avoid invented products or prices.",
        {"brief": data["brief"]}, BrandSuggestion, settings.groq_writing_model, image,
    )
    result["suggestion"] = suggestion.model_dump()
    return {"status": "ready", "result": result}
