"""The wake word, what follows it, and who said it."""

from __future__ import annotations

import pytest

np = pytest.importorskip("numpy")

from openjarvis.speech._stubs import TranscriptionResult  # noqa: E402
from openjarvis.speech.wake_listener import (  # noqa: E402
    CHUNK,
    WakeListener,
    split_wake,
    wake_pattern,
)

PATTERN = wake_pattern(["jarvis"])


@pytest.mark.parametrize(
    ("heard", "rest"),
    [
        ("Jarvis, ¿qué hora es?", "qué hora es"),
        ("Oye Yarvis enciende la luz", "enciende la luz"),
        ("Járvis.", ""),
        ("Llarbis pon música", "pon música"),
        ("Hola, ¿qué tal?", None),
        ("Vamos a hervir agua", None),
        ("Tengo que servirlo", None),
    ],
)
def test_split_wake(heard, rest):
    assert split_wake(heard, PATTERN) == rest


def test_custom_wake_words():
    pattern = wake_pattern([" Viernes ", ""])
    assert split_wake("viernes, hola", pattern) == "hola"
    assert split_wake("jarvis, hola", pattern) is None
    with pytest.raises(ValueError):
        wake_pattern([""])


class _Stt:
    supports_hotwords = False

    def __init__(self, *texts):
        self.texts = list(texts)

    def transcribe(self, _audio, **_kwargs):
        return TranscriptionResult(text=self.texts.pop(0))


class _Voice:
    enrolled = True

    def __init__(self, *answers):
        self.answers = list(answers)

    def is_owner(self, _audio):
        return self.answers.pop(0)


class _MicOver(Exception):
    pass


def _listener(plan, wake, stt, **kwargs):
    """*plan* is a string: ``#`` is a loud chunk, ``.`` a quiet one."""
    chunks = iter(plan)

    def read():
        try:
            loud = next(chunks) == "#"
        except StopIteration:
            raise _MicOver from None
        return np.full(CHUNK, 5000 if loud else 20, dtype=np.int16)

    return WakeListener(read, wake, stt, pause_seconds=0.24, **kwargs)


BURST = "..####...."


def test_request_in_the_same_breath():
    ears = _listener(BURST, _Stt("jarvis que hora"), _Stt("Jarvis, ¿qué hora es?"))
    assert ears.next_request() == "qué hora es"


def test_speech_without_the_wake_word_never_reaches_the_main_model():
    main = _Stt()
    ears = _listener(BURST * 2, _Stt("hola", "qué tal"), main)
    with pytest.raises(_MicOver):
        ears.next_request()


def test_only_the_name_then_the_request():
    woke = []
    ears = _listener(BURST * 2, _Stt("Jarvis"), _Stt("Jarvis.", "Pon un temporizador."))
    assert ears.next_request(lambda: woke.append(1)) == "Pon un temporizador."
    assert woke == [1]


def test_another_voice_is_ignored():
    ears = _listener(
        BURST * 2,
        _Stt("jarvis abre", "jarvis cierra"),
        _Stt("Jarvis, cierra"),
        voice_id=_Voice(False, True),
    )
    assert ears.next_request() == "cierra"


def test_follow_up_needs_no_wake_word_until_it_expires():
    now = [0.0]
    ears = _listener(
        BURST * 2,
        _Stt("y mañana", "y pasado"),
        _Stt("¿Y mañana?"),
        clock=lambda: now[0],
    )
    ears.open_follow_up()
    assert ears.next_request() == "¿Y mañana?"
    now[0] = 100.0
    with pytest.raises(_MicOver):
        ears.next_request()
