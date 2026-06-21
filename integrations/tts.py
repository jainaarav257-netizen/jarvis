"""TTS: Fish Audio → macOS Daniel → Web Speech API fallback."""
import asyncio
import base64
import os
import subprocess
import tempfile

import httpx

FISH_API_KEY = os.getenv("FISH_AUDIO_API_KEY", "")
FISH_MODEL_ID = os.getenv("FISH_AUDIO_MODEL_ID", "")
TTS_VOICE = os.getenv("TTS_VOICE", "Daniel")
TTS_RATE = int(os.getenv("TTS_RATE", "185"))


async def synthesize(text: str) -> tuple[bytes | None, str]:
    """Returns (audio_bytes, mime_type) or (None, '') to fall back to browser TTS."""
    if FISH_API_KEY and FISH_MODEL_ID:
        result = await _fish_tts(text)
        if result:
            return result, "audio/mpeg"

    result = await _macos_tts(text)
    if result:
        return result, "audio/mp4"

    return None, ""


async def _fish_tts(text: str) -> bytes | None:
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(
                "https://api.fish.audio/v1/tts",
                headers={"Authorization": f"Bearer {FISH_API_KEY}"},
                json={
                    "text": text,
                    "reference_id": FISH_MODEL_ID,
                    "format": "mp3",
                    "mp3_bitrate": 128,
                    "latency": "balanced",
                },
            )
            if r.status_code == 200:
                return r.content
    except Exception as e:
        print(f"Fish Audio error: {e}")
    return None


async def _macos_tts(text: str) -> bytes | None:
    """Use macOS say + afconvert to produce M4A audio bytes."""
    try:
        aiff = tempfile.mktemp(suffix=".aiff")
        m4a = tempfile.mktemp(suffix=".m4a")

        # Generate speech with Daniel (British) voice
        proc = await asyncio.create_subprocess_exec(
            "say", "-v", TTS_VOICE, "-r", str(TTS_RATE), "-o", aiff, text,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()

        # Convert AIFF → M4A/AAC (browser-compatible)
        proc2 = await asyncio.create_subprocess_exec(
            "afconvert", aiff, "-o", m4a, "-f", "m4af", "-d", "aac",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc2.wait()

        with open(m4a, "rb") as f:
            data = f.read()

        for path in (aiff, m4a):
            try:
                os.unlink(path)
            except Exception:
                pass

        return data if data else None
    except Exception as e:
        print(f"macOS TTS error: {e}")
        return None
