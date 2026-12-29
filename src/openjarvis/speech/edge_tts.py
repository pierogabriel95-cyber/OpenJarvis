"""Microsoft Edge neural voices: free, natural and light on CPU and memory.

The text to speak is sent to Microsoft's online service, so this backend is
never picked as an automatic fallback: it only runs when it is configured with
``speech.tts_backend = "edge_tts"``. Requires ``pip install edge-tts``.
"""

from __future__ import annotations

import io
from typing import List

from openjarvis.core.registry import TTSRegistry
from openjarvis.speech.tts import TTSBackend, TTSResult

DEFAULT_VOICE = "es-ES-AlvaroNeural"


def _fetch_mp3(text: str, voice_id: str, rate: str) -> bytes:
    import edge_tts

    stream = edge_tts.Communicate(text, voice_id, rate=rate).stream_sync()
    return b"".join(chunk["data"] for chunk in stream if chunk["type"] == "audio")


@TTSRegistry.register("edge_tts")
class EdgeTTSBackend(TTSBackend):
    """Online neural voices from Microsoft Edge (no key needed)."""

    backend_id = "edge_tts"

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str = "",
        speed: float = 1.0,
        output_format: str = "mp3",
    ) -> TTSResult:
        voice = voice_id or DEFAULT_VOICE
        audio = _fetch_mp3(text, voice, f"{round((speed - 1) * 100):+d}%")
        if not audio:
            raise RuntimeError("Edge TTS returned no audio")
        sample_rate = 24000
        if output_format != "mp3":
            import soundfile as sf

            data, sample_rate = sf.read(io.BytesIO(audio), dtype="float32")
            buf = io.BytesIO()
            sf.write(buf, data, sample_rate, format=output_format.upper())
            audio = buf.getvalue()
        return TTSResult(
            audio=audio,
            format=output_format,
            voice_id=voice,
            sample_rate=sample_rate,
            metadata={"backend": self.backend_id},
        )

    def available_voices(self) -> List[str]:
        return [
            "es-ES-AlvaroNeural",
            "es-ES-ElviraNeural",
            "es-MX-JorgeNeural",
            "es-MX-DaliaNeural",
            "en-GB-RyanNeural",
            "en-US-GuyNeural",
        ]

    def health(self) -> bool:
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            return False
        return True
