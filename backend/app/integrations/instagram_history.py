"""Browse a connected account and copy only owner-selected media to private storage."""
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

from ..config import settings
from ..database.supabase_client import require
from ..media.graphic_composition import clean_image
from ..security.input_sanitization import redact, suspicious
from .instagram_publishing import account

FIELDS = "id,caption,media_type,timestamp,like_count,comments_count,media_url,children{id,media_type,media_url}"


async def media_page(db, after=None):
    identifier, token = account(db.id)
    params = {"fields": FIELDS, "limit": 20}
    if after:
        params["after"] = after
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            response = await client.get(f"{settings.instagram_api_url}/{identifier}/media",
                                        headers={"Authorization": "Bearer " + token}, params=params)
            response.raise_for_status()
            data = response.json()
            paging = data.get("paging", {})
            cursor = paging.get("cursors", {}).get("after") if paging.get("next") else None
            return data["data"], cursor
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(502, "Instagram history unavailable. Check account permissions.") from exc


def describe(post):
    return {"external_id": str(post["id"]), "caption": redact(post.get("caption", "")[:4000]),
            "published_at": post["timestamp"], "media_type": post["media_type"],
            "metrics": {field: post[field] for field in ("like_count", "comments_count") if field in post}}


async def download(item):
    url = item.get("media_url", "")
    parts = urlsplit(url)
    require(parts.scheme == "https" and (parts.hostname or "").endswith((".cdninstagram.com", ".fbcdn.net"))
            and not parts.username and not parts.password and parts.port in (None, 443),
            "Unsupported Instagram media origin.", 422)
    content = bytearray()
    try:
        # No Graph credential is forwarded to media hosts. Do not follow redirects.
        async with httpx.AsyncClient(timeout=35, follow_redirects=False) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes(65536):
                    require(len(content) + len(chunk) <= 40_000_000, "Media exceeds 40 MB.", 413)
                    content.extend(chunk)
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Media unavailable. Refresh the source page.") from exc
    if item["media_type"] == "VIDEO":
        require(content[4:8] == b"ftyp", "Invalid video.", 422)
        return bytes(content), "video/mp4"
    require(item["media_type"] == "IMAGE", "Unsupported Instagram media.", 422)
    return clean_image(content), "image/jpeg"


async def import_post(db, external_id, after):
    existing = await db.rows("brand_examples", source="eq.instagram", external_id="eq." + external_id)
    if existing:
        return existing[0]
    posts, _ = await media_page(db, after)
    post = next((p for p in posts if str(p["id"]) == external_id), None)
    require(post, "Choose a post from the current account page.", 404)
    record = describe(post)
    require(not suspicious(record["caption"]), "Unsafe caption. Upload reviewed references instead.", 422)
    kind = record.pop("media_type")
    children = post.get("children", {}) if kind == "CAROUSEL_ALBUM" else {}
    items = children.get("data", []) if kind == "CAROUSEL_ALBUM" else [post]
    require(1 <= len(items) <= 20 and not children.get("paging", {}).get("next"),
            "Incomplete carousel. Upload the individual assets.", 422)
    assets = []
    for item in items:
        content, mime = await download(item)
        saved = await db.save_asset(content, mime, "Instagram " + str(item["id"]))
        assets.append(saved["id"])
    return await db.insert("brand_examples", {**record, "asset_ids": assets, "source": "instagram"})
