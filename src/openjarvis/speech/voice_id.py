"""Voice identification: tell the owner's voice from everyone else's.

The owner reads a few sentences; the average speaker embedding is kept in
``<config dir>/voiceid/owner.npy`` and never leaves the machine. Later clips are
compared with it. This filters out the TV and other people. It is *not*
authentication: a recording of the owner would pass.

Adapted from Open Ultron (https://github.com/codeWithNitish01/OpenUltron,
Copyright 2026 Nitish, Apache-2.0). Speaker model: WeSpeaker ResNet34 trained on
VoxCeleb, CC BY 4.0, downloaded on enrolment and used unmodified.
"""

from __future__ import annotations

import hashlib
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from openjarvis.core.paths import get_config_dir

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
DEFAULT_THRESHOLD = 0.3
MIN_SPEECH_SECONDS = 0.8  # shorter clips cannot be judged reliably
MODEL_URL = (
    "https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM"
    "/resolve/main/voxceleb_resnet34_LM.onnx"
)
MODEL_SHA256 = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"


@lru_cache(maxsize=1)
def _mel_bank() -> np.ndarray:
    """Kaldi's 80 triangular mel filters over 256 FFT bins (20 Hz to 8 kHz)."""

    def mel(freq: Any) -> np.ndarray:
        return 1127.0 * np.log(1.0 + np.asarray(freq) / 700.0)

    edges = np.linspace(mel(20.0), mel(SAMPLE_RATE / 2), 82)
    bins = mel(np.arange(256) * SAMPLE_RATE / 512)
    low, mid, high = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    return np.maximum(
        0.0, np.minimum((bins - low) / (mid - low), (high - bins) / (high - mid))
    )


def fbank(audio: np.ndarray) -> np.ndarray:
    """Return (frames, 80) mean-normalized log-mel features, as WeSpeaker expects."""
    samples = audio.astype(np.float64) * 32768.0
    if len(samples) < 400:
        raise ValueError("Audio clip is too short")
    count = 1 + (len(samples) - 400) // 160
    frames = samples[np.arange(400)[None, :] + 160 * np.arange(count)[:, None]]
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= 0.97 * frames[:, :-1].copy()
    frames[:, 0] *= 0.03
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(400) / 399)) ** 0.85
    power = np.abs(np.fft.rfft(frames * window, 512)) ** 2
    feats = np.log(np.maximum(power[:, :256] @ _mel_bank().T, 1.19e-7))
    return (feats - feats.mean(axis=0)).astype(np.float32)


def speech_seconds(audio: np.ndarray) -> float:
    """Seconds of actual voice: 20 ms frames above 15% of the loudest one."""
    frames = audio[: len(audio) // 320 * 320].reshape(-1, 320)
    if not len(frames):
        return 0.0
    rms = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1))
    return float((rms > 0.15 * rms.max()).sum() * 0.02) if rms.max() > 0 else 0.0


class VoiceID:
    """The owner's voiceprint, and the check of a clip against it."""

    def __init__(
        self,
        directory: Path | None = None,
        threshold: float = DEFAULT_THRESHOLD,
    ) -> None:
        self.directory = directory or get_config_dir() / "voiceid"
        self.threshold = threshold
        self.model_path = self.directory / "voxceleb_resnet34_LM.onnx"
        self.print_path = self.directory / "owner.npy"
        self._session: Any = None
        self._owner: np.ndarray | None = None

    @property
    def enrolled(self) -> bool:
        return self.print_path.exists()

    def ensure_model(self) -> None:
        """Download the speaker model once and check it against its checksum."""
        if self.model_path.exists():
            if self._checksum(self.model_path.read_bytes()) == MODEL_SHA256:
                return
            logger.warning("Speaker model is corrupt; downloading it again")
        import httpx

        response = httpx.get(MODEL_URL, follow_redirects=True, timeout=120)
        response.raise_for_status()
        if self._checksum(response.content) != MODEL_SHA256:
            raise RuntimeError("The speaker model did not match its checksum")
        self.directory.mkdir(parents=True, exist_ok=True)
        partial = self.model_path.with_suffix(".part")
        partial.write_bytes(response.content)
        partial.replace(self.model_path)

    @staticmethod
    def _checksum(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def embed(self, audio: np.ndarray) -> np.ndarray:
        """Unit-length embedding of one 16 kHz float clip."""
        if self._session is None:
            import onnxruntime

            self._session = onnxruntime.InferenceSession(
                str(self.model_path), providers=["CPUExecutionProvider"]
            )
        out = self._session.run(None, {"feats": fbank(audio)[None]})[0][0]
        return out / np.linalg.norm(out)

    def enroll(self, clips: Sequence[np.ndarray]) -> None:
        """Save the average embedding of *clips* as the owner's voiceprint."""
        if not clips:
            raise ValueError("At least one clip is needed")
        if any(speech_seconds(clip) < MIN_SPEECH_SECONDS for clip in clips):
            raise ValueError("A clip has too little speech")
        self.ensure_model()
        mean = np.mean([self.embed(clip) for clip in clips], axis=0)
        self._owner = mean / np.linalg.norm(mean)
        self.directory.mkdir(parents=True, exist_ok=True)
        np.save(self.print_path, self._owner)

    def forget(self) -> bool:
        """Delete the voiceprint. True if there was one."""
        existed = self.print_path.exists()
        self.print_path.unlink(missing_ok=True)
        self._owner = None
        return existed

    def is_owner(self, audio: np.ndarray) -> bool | None:
        """True/False, or None when voice ID is off or the clip is too short.

        A broken model raises: the caller decides, it is never a silent pass.
        """
        if not self.enrolled or speech_seconds(audio) < MIN_SPEECH_SECONDS:
            return None
        if self._owner is None:
            self._owner = np.load(self.print_path)
        score = float(self.embed(audio) @ self._owner)
        logger.info("Voice ID score %.2f (threshold %.2f)", score, self.threshold)
        return score >= self.threshold


__all__ = ["DEFAULT_THRESHOLD", "SAMPLE_RATE", "VoiceID", "fbank", "speech_seconds"]
