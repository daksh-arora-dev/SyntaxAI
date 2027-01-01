from uuid import UUID, uuid4

from fastapi import HTTPException

from ..config import settings
from .supabase_client import require, service_request


def checked_path(db, item_id, path):
    stem = f"{db.id}/{UUID(str(item_id))}"
    require(path in {stem + ext for ext in (".jpg", ".png", ".pdf", ".txt", ".mp4")}, "Invalid asset path.")
    return path


async def image_bytes(db, asset_id):
    asset = await db.one("marketing_assets", asset_id, select="path,mime")
    require(asset["mime"] == "image/jpeg", "Select an image.")
    result = await service_request("GET", "/storage/v1/object/authenticated/marketing-assets/" +
                                   checked_path(db, asset_id, asset["path"]))
    return result.content


class FileStorage:
    async def save_asset(self, content, mime, label, visual=None):
        item_id = str(uuid4())
        suffix = {"image/jpeg": "jpg", "video/mp4": "mp4", "image/png": "png",
                  "application/pdf": "pdf", "text/plain": "txt"}[mime]
        path = f"{self.id}/{item_id}.{suffix}"
        await service_request("POST", "/storage/v1/object/marketing-assets/" + path,
                              headers={"Content-Type": mime}, content=content)
        try:
            saved = await self.insert("marketing_assets", dict(
                id=item_id, path=path, mime=mime, label=label, visual=visual, size_bytes=len(content),
            ))
        except HTTPException:
            # A timed-out insert may have committed. Check before cleaning up the upload.
            existing = await self.rows("marketing_assets", id=f"eq.{item_id}")
            if existing:
                return existing[0]
            await service_request("DELETE", "/storage/v1/object/marketing-assets",
                                  json={"prefixes": [path]})
            raise

        if settings.enable_retrieval and mime in ("image/jpeg", "image/png", "video/mp4"):
            try:
                await self.enqueue("index", {"asset_id": item_id}, "visual:" + item_id)
            except HTTPException:
                import logging
                logging.warning("Asset %s saved. Reindex required.", item_id)
        return saved

    async def asset_url(self, item_id):
        asset = await self.one("marketing_assets", item_id, select="path,mime")
        response = await service_request(
            "POST", "/storage/v1/object/sign/marketing-assets/" + checked_path(self, item_id, asset["path"]),
            json={"expiresIn": 3600},
        )
        return settings.supabase_url.rstrip("/") + "/storage/v1" + response.json()["signedURL"]
