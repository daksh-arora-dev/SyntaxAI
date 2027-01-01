import asyncio
import base64
import json
import shutil
from pathlib import Path

from ..config import settings
from ..database.file_storage import image_bytes
from ..database.supabase_client import require
from .voiceover_generation import generate_voiceover

VIDEO = Path(__file__).resolve().parents[2] / "video"


async def run(*args, stdin=None, cwd=None):
    process = await asyncio.create_subprocess_exec(
        *args, cwd=cwd, stdin=asyncio.subprocess.PIPE if stdin else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await process.communicate(stdin)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    require(process.returncode == 0, f"{Path(args[0]).name} failed.")


async def reel(db, data, directory):
    node = shutil.which("node")
    cli = VIDEO / "node_modules/@remotion/cli/remotion-cli.js"
    require(node and cli.exists(), "Install Node and the pnpm workspace on the rendering worker.")
    props = directory / "props.json"
    scenes = data.get("scenes", [])
    duration = 30 * sum(s["seconds"] for s in scenes)
    params = {"headline": data["brief"], "frames": duration or 150, "scenes": scenes}
    if data.get("asset_id"):
        picture = await image_bytes(db, data["asset_id"])
        params["background"] = "data:image/jpeg;base64," + base64.b64encode(picture).decode()
    video = directory / "reel.mp4"
    if data["narration"]:
        voice, seconds = await generate_voiceover(data, directory, run)
        params["frames"] = max(params["frames"], int(seconds * 30) + 15)
    props.write_text(json.dumps(params), encoding="utf-8")
    options = []
    if settings.browser_executable:
        options = [f"--browser-executable={settings.browser_executable}", "--chrome-mode=chrome-for-testing"]
    await run(node, str(cli), "render", str(VIDEO / "src/index.ts"), "MarketingReel",
              str(video), f"--props={props}", "--concurrency=1", *options, cwd=VIDEO)
    if data["narration"]:
        output = directory / "narrated.mp4"
        await run(settings.ffmpeg_binary, "-i", str(video), "-i", str(voice), "-map", "0:v",
                  "-map", "1:a", "-c:v", "copy", "-c:a", "aac", str(output))
        video = output
    return video.read_bytes()
