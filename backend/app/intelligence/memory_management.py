import asyncio

from ..ai.image_embeddings import visual_embedding
from ..ai.text_embeddings import embed
from ..config import settings
from ..database.file_storage import checked_path
from ..database.supabase_client import require, service_request


async def index_memory(db, data):
    if "memory_id" in data:
        memory = await db.one("brand_memory", data["memory_id"])
        if memory["deleted_at"] or memory["retired"] or data.get("revision", memory["revision"]) != memory["revision"]:
            return {"skipped": True}
        await db.change("brand_memory", memory["id"], {"embedding": await embed(memory["content"])},
                        revision=f"eq.{memory['revision']}", deleted_at="is.null")
    else:
        key = data["asset_id"]
        asset = await db.one("marketing_assets", key, select="mime,path")
        updates = {}
        if asset["mime"] == "video/mp4":
            from ..media.media_validation import inspect_media
            _, content = await inspect_media(db, key, "video/mp4")
            if settings.groq_transcription_model:
                speech = await speech_text(db, key)
                if speech:
                    updates["speech_embedding"] = await embed(speech)
        else:
            require(asset["mime"] in ("image/jpeg", "image/png"), "Select an image or video.")
            path = checked_path(db, key, asset["path"])
            content = (await service_request("GET", "/storage/v1/object/authenticated/marketing-assets/" + path)).content
        updates["visual"] = await asyncio.to_thread(visual_embedding, content)
        await db.change("marketing_assets", key, updates)
    return data


async def speech_text(db, key):
    """Opt-in speech search. Keep neither the audio extraction nor the transcript."""
    import tempfile
    from pathlib import Path
    import httpx
    from ..media.media_validation import command, read_asset
    from ..security.input_sanitization import redact, suspicious
    from ..workflows.monitoring import record_call
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "clip.mp4"
        path.write_bytes(await read_asset(db, key, "video/mp4"))
        args = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov"]
        streams = await command(str(Path(settings.ffmpeg_binary).with_name("ffprobe")), *args,
                                "-select_streams", "a", "-show_entries", "stream=index", "-of", "json", str(path))
        import json
        if not json.loads(streams).get("streams"):
            return None
        wav = await command(settings.ffmpeg_binary, *args, "-i", str(path), "-t", "120",
                            "-vn", "-ac", "1", "-ar", "16000", "-f", "wav", "pipe:1")
    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(settings.groq_base_url.rstrip("/") + "/audio/transcriptions",
            headers={"Authorization": "Bearer " + settings.groq_api_key.get_secret_value()},
            data={"model": settings.groq_transcription_model}, files={"file": ("speech.wav", wav, "audio/wav")})
        response.raise_for_status()
        record_call(settings.groq_transcription_model)
        text = redact(response.json()["text"][:4000])
        require(not suspicious(text), "Review the audio manually before using this file.")
        return text.strip()
