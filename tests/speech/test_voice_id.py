"""Voice ID: enrolment, comparison and the clips it cannot judge."""

from __future__ import annotations

import pytest

np = pytest.importorskip("numpy")

from openjarvis.speech import voice_id  # noqa: E402
from openjarvis.speech.voice_id import VoiceID, fbank, speech_seconds  # noqa: E402

LOUD = np.sin(np.arange(16000 * 2) * 0.1).astype(np.float32)


@pytest.fixture
def owner(tmp_path, monkeypatch):
    vid = VoiceID(tmp_path)
    monkeypatch.setattr(vid, "ensure_model", lambda: None)
    # The "speaker" is told by the sign of the first sample that is not zero.
    monkeypatch.setattr(
        vid, "embed", lambda a: np.array([1.0, 0.0] if a[1] > 0 else [0.0, 1.0])
    )
    return vid


def test_features_have_the_shape_the_model_expects():
    feats = fbank(LOUD)
    assert feats.shape == (198, 80)
    assert feats.dtype == np.float32
    assert np.allclose(feats.mean(axis=0), 0, atol=1e-3)
    with pytest.raises(ValueError):
        fbank(LOUD[:100])


def test_off_until_enrolled(owner):
    assert not owner.enrolled
    assert owner.is_owner(LOUD) is None


def test_owner_and_stranger(owner):
    owner.enroll([LOUD, LOUD])
    assert owner.is_owner(LOUD) is True
    assert owner.is_owner(-LOUD) is False
    assert VoiceID(owner.directory).enrolled
    assert owner.forget() and not owner.enrolled


def test_too_little_speech(owner):
    silence_with_a_click = np.zeros(32000, dtype=np.float32)
    silence_with_a_click[:3200] = 0.5
    assert speech_seconds(silence_with_a_click) == pytest.approx(0.2)
    with pytest.raises(ValueError):
        owner.enroll([silence_with_a_click])
    owner.enroll([LOUD])
    assert owner.is_owner(silence_with_a_click) is None


def test_a_download_with_another_checksum_is_refused(tmp_path, monkeypatch):
    import httpx

    monkeypatch.setattr(
        httpx,
        "get",
        lambda url, **_: httpx.Response(
            200, content=b"evil", request=httpx.Request("GET", url)
        ),
    )
    vid = voice_id.VoiceID(tmp_path)
    with pytest.raises(RuntimeError, match="checksum"):
        vid.ensure_model()
    assert not vid.model_path.exists()
