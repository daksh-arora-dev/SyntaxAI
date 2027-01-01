import base64

import httpx
from fastapi import HTTPException

from ..config import settings
from ..workflows.monitoring import record_call
from ..database.file_storage import image_bytes
from ..database.supabase_client import require
from .graphic_composition import poster
from .video_rendering import run


async def cloud_image(prompt, mode):
    token = settings.cloudflare_api_token.get_secret_value()
    account = settings.cloudflare_account_id
    require(token and account, "Configure Cloudflare or select local image generation.", 503)
    if mode == "quality":
        model = settings.cloudflare_quality_model
        fields = {"prompt": prompt, "width": "1024", "height": "1024"}
        body = {"files": {key: (None, value) for key, value in fields.items()}}
    else:
        model = settings.cloudflare_fast_model
        body = {"json": {"prompt": prompt}}
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(
            f"{settings.cloudflare_base_url.rstrip('/')}/accounts/{account}/ai/run/{model}",
            headers={"Authorization": "Bearer " + token}, **body,
        )
        response.raise_for_status()
        record_call(model, media=True)
        if response.headers.get("content-type", "").startswith("image/"):
            return response.content
        return base64.b64decode(response.json()["result"]["image"])


async def generate_image(db, data, directory):
    mode, prompt = data["image_mode"], data["brief"]
    if mode == "poster":
        require(data.get("asset_id"), "A poster requires a background image.")
        return await poster(prompt, await image_bytes(db, data["asset_id"]), data.get("orientation"))
    if mode != "local":
        try:
            return await cloud_image(prompt, mode)
        except (httpx.HTTPError, HTTPException):
            if not settings.sd_cpp_binary or not settings.sd_model_path:
                raise
    require(settings.sd_cpp_binary and settings.sd_model_path, "Configure stable-diffusion.cpp.")
    output = directory / "image.png"
    await run(settings.sd_cpp_binary, "-m", settings.sd_model_path, "-p", prompt, "-o", str(output))
    record_call("stable-diffusion.cpp", media=True)
    return output.read_bytes()
