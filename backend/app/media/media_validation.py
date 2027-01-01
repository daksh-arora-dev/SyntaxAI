"""Validate private media, fingerprint the bytes and sample video for visual review."""
import asyncio
import hashlib
import json
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image

from ..config import settings
from ..database.file_storage import checked_path
from ..database.supabase_client import require, service_request


async def read_asset(db, asset_id, mime):
    asset = await db.one("marketing_assets", asset_id, select="path,mime")
    require(asset["mime"] == mime and mime in ("image/jpeg", "video/mp4"), "Media type changed.")
    path = checked_path(db, asset_id, asset["path"])
    response = await service_request("GET", "/storage/v1/object/authenticated/marketing-assets/" + path)
    return response.content


async def check_bytes(db, file):
    data = await read_asset(db, file["id"], file["mime"])
    require(hashlib.sha256(data).hexdigest() == file["sha256"], "Media changed. Review the file again.")


async def command(*args, writes_files=False):
    proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE,
                                                 stderr=asyncio.subprocess.DEVNULL)
    try:
        output, _ = await asyncio.wait_for(proc.communicate(), 45)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    require(proc.returncode == 0 and (output or writes_files), "Invalid media or missing video frames.")
    return output


async def inspect_media(db, asset_id, mime):
    data = await read_asset(db, asset_id, mime)
    info = dict(id=str(asset_id), mime=mime, sha256=hashlib.sha256(data).hexdigest())
    if mime == "image/jpeg":
        try:
            with Image.open(BytesIO(data), formats=["JPEG"]) as image:
                require(image.width * image.height <= 25_000_000, "Image too large.")
                info.update(width=image.width, height=image.height)
                image.thumbnail((1600, 1600))
                output = BytesIO()
                image.convert("RGB").save(output, "JPEG", quality=92)
                return info, output.getvalue()
        except (OSError, Image.DecompressionBombError):
            require(False, "JPEG validation failed.")

    probe = Path(settings.ffmpeg_binary).with_name("ffprobe")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "render.mp4"
        path.write_bytes(data)
        args = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov"]
        try:
            raw = await command(str(probe), *args, "-select_streams", "v:0", "-show_entries",
                                "stream=width,height:format=duration", "-of", "json", str(path))
            metadata = json.loads(raw)
            stream = metadata["streams"][0]
            seconds = float(metadata["format"]["duration"])
            require(0 < stream["width"] * stream["height"] <= 25_000_000 and seconds > 0, "Invalid video.")
            info.update(width=stream["width"], height=stream["height"], seconds=seconds)
            # One contact sheet for model review. The owner still reviews all frames and sound.
            scale = "scale=480:-2" if stream["width"] >= stream["height"] else "scale=-2:480"
            await command(settings.ffmpeg_binary, *args, "-i", str(path), "-map", "0:v:0",
                          "-vf", scale, "-r", str(9 / seconds), "-fps_mode", "cfr", "-frames:v", "9",
                          "-c:v", "mjpeg", str(Path(tmp) / "sample%02d.jpg"), writes_files=True)
            frames = sorted(Path(tmp).glob("sample*.jpg"))
            require(frames, "Missing video frames.")
            sheet = Image.new("RGB", (1440, 1440))
            for i, frame in enumerate(frames):
                with Image.open(frame) as picture:
                    sheet.paste(picture, (480 * (i % 3), 480 * (i // 3)))
            output = BytesIO()
            sheet.save(output, "JPEG", quality=92)
            return info, output.getvalue()
        except (OSError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
            require(False, "Cannot inspect MP4. Check the file, FFmpeg and ffprobe.")
