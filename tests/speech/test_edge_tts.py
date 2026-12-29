"""Edge voices are opt-in, and their MP3 is turned into the asked format."""

from __future__ import annotations

import io

import pytest

from openjarvis.speech import edge_tts
from openjarvis.speech._tts_discovery import TTS_BACKEND_ORDER, default_voice_for


def test_never_an_automatic_fallback():
    assert "edge_tts" not in TTS_BACKEND_ORDER
    assert default_voice_for("edge_tts") == edge_tts.DEFAULT_VOICE


def test_wav_output_and_rate(monkeypatch):
    np = pytest.importorskip("numpy")
    sf = pytest.importorskip("soundfile")
    asked = []

    def fetch(text, voice, rate):
        asked.append((text, voice, rate))
        buf = io.BytesIO()
        sf.write(buf, np.zeros(2400, dtype="float32"), 24000, format="MP3")
        return buf.getvalue()

    monkeypatch.setattr(edge_tts, "_fetch_mp3", fetch)
    result = edge_tts.EdgeTTSBackend().synthesize(
        "hola", speed=1.1, output_format="wav"
    )
    assert asked == [("hola", "es-ES-AlvaroNeural", "+10%")]
    assert result.audio[:4] == b"RIFF"
    assert result.sample_rate == 24000


def test_empty_audio_is_an_error(monkeypatch):
    monkeypatch.setattr(edge_tts, "_fetch_mp3", lambda *_: b"")
    with pytest.raises(RuntimeError):
        edge_tts.EdgeTTSBackend().synthesize("hola")
