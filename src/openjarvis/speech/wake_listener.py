"""Hands-free listening: wait for the wake word, then hand over the request.

Every burst of sound is transcribed by a small local speech model and searched
for the wake word, so nothing is sent anywhere until the assistant is called.
Audio is not recorded to disk by this module. The approach follows Open Ultron
(https://github.com/codeWithNitish01/OpenUltron, Apache-2.0).
"""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from collections import deque
from typing import Any, Callable, Iterable

import numpy as np

from openjarvis.speech.voice_id import SAMPLE_RATE, VoiceID
from openjarvis.speech.voice_io import _frames_to_wav

logger = logging.getLogger(__name__)

CHUNK = 1280  # 80 ms
_CHUNKS_PER_SECOND = SAMPLE_RATE / CHUNK
_MIN_LEVEL = 400.0  # RMS of 16-bit samples
_PRE_ROLL = 5  # chunks kept from before the trigger: a word starts softly
_MAX_REQUEST_SECONDS = 20
_START_TIMEOUT_SECONDS = 5

# How speech models spell "Jarvis" when it is said in Spanish or English.
_JARVIS_SPELLINGS = r"(?:dj|ch|ll|j|y|h|g)[ae]r+[vbw][ie]s?"


def _plain(text: str) -> str:
    """Lowercase and drop accents, keeping one character per character."""
    return "".join(
        unicodedata.normalize("NFD", char)[0].lower() if char else char for char in text
    )


def wake_pattern(words: Iterable[str]) -> re.Pattern[str]:
    """Pattern that finds any wake word, with an optional greeting before it."""
    options = [
        _JARVIS_SPELLINGS if _plain(word) == "jarvis" else re.escape(_plain(word))
        for word in (word.strip() for word in words)
        if word
    ]
    if not options:
        raise ValueError("At least one wake word is needed")
    return re.compile(
        rf"(?:\b(?:hey|oye|hola|ok|okay|eh)\b[\s,]*)?\b(?:{'|'.join(options)})\b"
    )


def split_wake(text: str, pattern: re.Pattern[str]) -> str | None:
    """What follows the wake word ("" if nothing), or None if it was not said."""
    match = pattern.search(_plain(text))
    return None if match is None else text[match.end() :].strip(" ,.:;!¡?¿-")


def _level(chunk: np.ndarray) -> float:
    return float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))


class WakeListener:
    """Turn a stream of microphone chunks into spoken requests.

    ``read`` returns the next 80 ms of 16 kHz mono ``int16`` audio.
    """

    def __init__(
        self,
        read: Callable[[], np.ndarray],
        wake_stt: Any,
        stt: Any,
        *,
        wake_words: Iterable[str] = ("jarvis",),
        language: str | None = None,
        voice_id: VoiceID | None = None,
        follow_up_seconds: float = 8.0,
        pause_seconds: float = 0.9,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._read = read
        self._wake_stt = wake_stt
        self._stt = stt
        self._wake_words = [word.strip() for word in wake_words if word.strip()]
        self._pattern = wake_pattern(self._wake_words)
        self._language = language
        self._voice_id = voice_id
        self._follow_up_seconds = follow_up_seconds
        self._pause_chunks = max(1, round(pause_seconds * _CHUNKS_PER_SECOND))
        self._clock = clock
        self._follow_until = 0.0
        self._noise = 150.0

    def open_follow_up(self) -> None:
        """For a few seconds, accept a request without the wake word."""
        self._follow_until = self._clock() + self._follow_up_seconds

    def next_request(self, on_wake: Callable[[], None] | None = None) -> str:
        """Block until the owner asks for something, and return its text."""
        pre: deque[np.ndarray] = deque(maxlen=_PRE_ROLL)
        while True:
            chunk = self._read()
            level = _level(chunk)
            if level <= max(self._noise * 3, _MIN_LEVEL):
                self._noise = self._noise * 0.98 + level * 0.02
                pre.append(chunk)
                continue
            following = self._clock() < self._follow_until
            frames = self._until_pause([*pre, chunk])
            pre.clear()
            text = self._understand(frames, following, on_wake)
            if text:
                self._follow_until = 0.0
                return text

    def _understand(
        self,
        frames: list[np.ndarray],
        following: bool,
        on_wake: Callable[[], None] | None,
    ) -> str | None:
        called = split_wake(self._transcribe(self._wake_stt, frames), self._pattern)
        if called is None and not following:
            return None
        if not self._from_owner(frames):
            logger.info("Ignored: not the owner's voice")
            return None
        text = self._transcribe(self._stt, frames)
        # The bigger model may not spell the wake word the same way; its text is
        # still the request, the wake word was already heard.
        asked = split_wake(text, self._pattern)
        request = text if asked is None else asked
        if called is not None and not called and len(request.split()) <= 1:
            request = ""  # only the name was said
        if request:
            return request
        if called is None:
            return None
        if on_wake is not None:
            on_wake()
        frames = self._wait_for_speech()
        if not frames or not self._from_owner(frames):
            return None
        return self._transcribe(self._stt, frames).strip() or None

    def _until_pause(self, frames: list[np.ndarray]) -> list[np.ndarray]:
        quiet = 0
        limit = int(_MAX_REQUEST_SECONDS * _CHUNKS_PER_SECOND)
        while quiet < self._pause_chunks and len(frames) < limit:
            chunk = self._read()
            frames.append(chunk)
            # Staying in needs a lower level than getting in: quiet laptop
            # microphones dip in the middle of a word.
            loud = _level(chunk) > max(self._noise * 1.8, _MIN_LEVEL / 2)
            quiet = 0 if loud else quiet + 1
        return frames

    def _wait_for_speech(self) -> list[np.ndarray]:
        pre: deque[np.ndarray] = deque(maxlen=_PRE_ROLL)
        for _ in range(int(_START_TIMEOUT_SECONDS * _CHUNKS_PER_SECOND)):
            chunk = self._read()
            if _level(chunk) > max(self._noise * 3, _MIN_LEVEL):
                return self._until_pause([*pre, chunk])
            pre.append(chunk)
        return []

    def _from_owner(self, frames: list[np.ndarray]) -> bool:
        if self._voice_id is None or not self._voice_id.enrolled:
            return True
        audio = np.concatenate(frames).astype(np.float32) / 32768.0
        # None: too short to judge ("yes", "stop"). Only a clear mismatch is refused.
        return self._voice_id.is_owner(audio) is not False

    def _transcribe(self, backend: Any, frames: list[np.ndarray]) -> str:
        wav = _frames_to_wav([frame.tobytes() for frame in frames], SAMPLE_RATE)
        kwargs: dict[str, Any] = {"format": "wav", "language": self._language}
        if backend is self._wake_stt and getattr(backend, "supports_hotwords", False):
            kwargs["hotwords"] = " ".join(self._wake_words)
        return backend.transcribe(wav, **kwargs).text.strip()


__all__ = ["CHUNK", "WakeListener", "split_wake", "wake_pattern"]
