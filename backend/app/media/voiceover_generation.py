import wave

from ..config import settings
from ..database.supabase_client import require


async def generate_voiceover(data, directory, run):
    require(settings.piper_binary and settings.piper_voice_path, "Configure Piper TTS.")
    voice = directory / "voice.wav"
    await run(settings.piper_binary, "--model", settings.piper_voice_path,
              "--output_file", str(voice), stdin=data["narration"].encode())
    with wave.open(str(voice)) as wav:
        seconds = wav.getnframes() / wav.getframerate()
    require(seconds <= 90, "Keep narration under 90 seconds.")
    return voice, seconds
