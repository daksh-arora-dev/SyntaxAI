import wave
import textwrap

from ..config import settings
from ..database.supabase_client import require


async def generate_voiceover(data, directory, run):
    require(settings.piper_binary and settings.piper_voice_path, "Configure Piper TTS.")
    voice = directory / "voice.wav"
    cues, samples = [], 0
    with wave.open(str(voice), "wb") as output:
        for index, line in enumerate(textwrap.wrap(data["narration"], width=68, break_long_words=False)):
            segment = directory / f"line{index}.wav"
            await run(settings.piper_binary, "--model", settings.piper_voice_path,
                      "--output_file", str(segment), stdin=line.encode())
            with wave.open(str(segment)) as source:
                if index == 0:
                    output.setparams(source.getparams())
                    rate = source.getframerate()
                require(output.getparams()[:3] == source.getparams()[:3], "Voice format changed.")
                start = samples
                samples += source.getnframes()
                require(samples <= rate * 90, "Keep narration under 90 seconds.")
                output.writeframes(source.readframes(source.getnframes()))
                cues.append({"text": line, "start": round(30 * start / rate), "end": round(30 * samples / rate)})
    return voice, samples / rate, cues
