"""Check private media bytes before the worker gives Instagram a signed link."""
import asyncio
import json
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image

from ..config import settings
from ..database.supabase_client import require, service_request


async def inspect_media(db, asset_id, mime):
    asset = await db.one("marketing_assets", asset_id, select="path,mime")
    require(asset["mime"] == mime, "Media type changed.")
    response = await service_request("GET", "/storage/v1/object/authenticated/marketing-assets/" + asset["path"])
    if mime == "image/jpeg":
        try:
            with Image.open(BytesIO(response.content), formats=["JPEG"]) as picture:
                require(picture.width * picture.height <= 25_000_000, "Image too large.")
                picture.verify()
        except (OSError, Image.DecompressionBombError):
            require(False, "JPEG validation failed.")
        return
    require(mime == "video/mp4", "Unsupported media.")
    probe = Path(settings.ffmpeg_binary).with_name("ffprobe")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "render.mp4"
        path.write_bytes(response.content)
        try:
            proc = await asyncio.create_subprocess_exec(
                str(probe), "-v", "error", "-protocol_whitelist", "file", "-f", "mov",
                "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                "-of", "json", str(path), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            try:
                stdout, _ = await asyncio.wait_for(proc.communicate(), 30)
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
            info = json.loads(stdout)
            stream = info["streams"][0]
            require(proc.returncode == 0 and min(stream["width"], stream["height"]) > 0
                    and float(info["format"]["duration"]) > 0, "Invalid video.")
        except (OSError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
            require(False, "Video validation failed. Check the MP4 and worker ffprobe installation.")
