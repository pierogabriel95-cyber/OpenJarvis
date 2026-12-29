"""``jarvis voice``: hands-free conversation and voice ID."""

from __future__ import annotations

import io
import logging
import re
import time
import wave
from typing import Any, Callable

import click

logger = logging.getLogger(__name__)

_PHRASES = {
    "es": {
        "yes": "¿Sí?",
        "offline": "No puedo conectar con el servidor.",
        "pilot": "Voy. Pulsa Escape dos veces para pararme.",
        "style": "(Petición por voz: responde en una o dos frases, sin formato.)",
    },
    "en": {
        "yes": "Yes?",
        "offline": "I can't reach the server.",
        "pilot": "On it. Press Escape twice to stop me.",
        "style": "(Spoken request: answer in one or two sentences, no formatting.)",
    },
}
_ENROL_LINES = {
    "es": (
        "Jarvis, dime qué tiempo va a hacer hoy en casa.",
        "Jarvis, abre mi correo y lee el último mensaje.",
        "Jarvis, avísame dentro de diez minutos para sacar la comida.",
    ),
    "en": (
        "Jarvis, tell me what the weather is like today.",
        "Jarvis, open my email and read the latest message.",
        "Jarvis, remind me in ten minutes to take the food out.",
    ),
}
_STOP = re.compile(
    r"^(?:para|calla|silencio|nada|nada más|gracias|adiós|stop|nothing|thanks|"
    r"thank you|bye)[\s.!]*$",
    re.I,
)
_PILOT = re.compile(r"^(?:modo piloto|pilot mode)[\s,.:]+(.+)$", re.I | re.S)
_HISTORY = 12


def _language(config: Any) -> str:
    """Fixed phrases exist in Spanish and English."""
    return "es" if (config.speech.language or "").lower().startswith("es") else "en"


def speakable(text: str) -> str:
    """Drop the Markdown that would be read aloud."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*(?:#{1,6}|[-*+]|>)\s+", "", text, flags=re.M)
    return re.sub(r"[*_`]{1,3}", "", text).strip()


class VoiceAssistant:
    """Answers one spoken request at a time, remembering the last few turns."""

    def __init__(
        self,
        client: Any,
        say: Callable[[str], None],
        *,
        language: str = "es",
        pilot: Callable[[str], str] | None = None,
    ) -> None:
        self._client = client
        self._say = say
        self._phrases = _PHRASES[language]
        self._pilot = pilot
        self._history: list[dict[str, str]] = []

    def greet(self) -> None:
        self._say(self._phrases["yes"])

    def handle(self, request: str) -> bool:
        """Answer *request*. False when the user ended the conversation."""
        if _STOP.match(request):
            return False
        command = _PILOT.match(request)
        if command and self._pilot is not None:
            self._say(self._phrases["pilot"])
            try:
                answer = self._pilot(command[1])
            except Exception as exc:
                logger.warning("Pilot failed", exc_info=True)
                answer = str(exc)
            self._say(speakable(answer))
            return True
        turn = {"role": "user", "content": request}
        asked = {**turn, "content": f"{request}\n\n{self._phrases['style']}"}
        try:
            reply = self._client.chat([*self._history, asked])
        except Exception:
            logger.warning("Chat request failed", exc_info=True)
            self._say(self._phrases["offline"])
            return True
        answer = speakable(str(reply.get("content") or ""))
        turns = [*self._history, turn, {"role": "assistant", "content": answer}]
        self._history = turns[-_HISTORY:]
        if answer:
            self._say(answer)
        return True


@click.group("voice")
def voice() -> None:
    """Talk hands-free, and teach Jarvis your voice."""


@voice.command("listen")
@click.option("--url", default="", help="Server address (default: this machine).")
@click.option("--model", default="", help="Model to answer with.")
@click.option("--mic", default=None, help="Microphone name or number.")
def listen(url: str, model: str, mic: str | None) -> None:
    """Wait for "Jarvis", answer out loud, and keep listening for a moment."""
    try:
        import sounddevice as sd

        from openjarvis.speech.faster_whisper import FasterWhisperBackend
        from openjarvis.speech.voice_id import SAMPLE_RATE, VoiceID
        from openjarvis.speech.wake_listener import CHUNK, WakeListener
    except (ImportError, OSError) as exc:
        raise click.ClickException(
            f"Voice needs extra packages (uv sync --extra hands-free): {exc}"
        ) from exc
    from rich.console import Console

    from openjarvis.cli._server_client import ServerClient
    from openjarvis.cli._voice_chat import VoiceSession, speak
    from openjarvis.cli.pilot_cmd import run_pilot
    from openjarvis.core.config import load_config

    config = load_config()
    speech = config.speech
    console = Console()
    client = ServerClient.from_config(config, url, model)
    session = VoiceSession(config)
    stt = session.get_stt_backend()
    # The wake word is always looked for on this machine, whatever ``stt`` is.
    wake_stt = FasterWhisperBackend(speech.wake_model, "cpu", "int8")
    if stt is None or not wake_stt.health():
        raise click.ClickException(
            "No speech-to-text available. Install it with: uv sync --extra hands-free"
        )

    def say(text: str) -> None:
        console.print("[cyan]Jarvis:[/cyan]", end=" ")
        console.print(text, markup=False, highlight=False)
        speak(text, console, session)

    voice_id = VoiceID(threshold=speech.voice_id_threshold)
    assistant = VoiceAssistant(
        client,
        say,
        language=_language(config),
        pilot=lambda request: run_pilot(request, config, client),
    )
    device: int | str | None = int(mic) if mic and mic.isdigit() else mic
    try:
        while True:
            try:
                with sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=CHUNK,
                    device=device,
                ) as stream:

                    def away_from_mic(action: Callable[[], Any]) -> Any:
                        """Run *action* with the microphone off, so it hears no echo."""
                        stream.stop()
                        try:
                            return action()
                        finally:
                            stream.start()

                    ears = WakeListener(
                        lambda: stream.read(CHUNK)[0][:, 0].copy(),
                        wake_stt,
                        stt,
                        wake_words=speech.wake_words.split(","),
                        language=session.get_stt_language(),
                        voice_id=voice_id,
                        follow_up_seconds=speech.follow_up_seconds,
                    )
                    console.print(
                        f"Listening for: {speech.wake_words}. Voice ID: "
                        f"{'on' if voice_id.enrolled else 'off'}. Ctrl+C to quit."
                    )
                    while True:
                        request = ears.next_request(
                            on_wake=lambda: away_from_mic(assistant.greet)
                        )
                        console.print("[bold]You:[/bold]", end=" ")
                        console.print(request, markup=False, highlight=False)
                        if away_from_mic(lambda: assistant.handle(request)):
                            ears.open_follow_up()
            except sd.PortAudioError as exc:
                console.print(f"[yellow]Microphone error, retrying: {exc}[/yellow]")
                time.sleep(5)
    except KeyboardInterrupt:
        console.print("Bye.")


@voice.command("enroll")
def enroll() -> None:
    """Learn your voice from three sentences read aloud. It stays on this machine."""
    from openjarvis.core.config import load_config

    try:
        import numpy as np

        from openjarvis.speech.voice_id import VoiceID
        from openjarvis.speech.voice_io import record_until_silence
    except ImportError as exc:
        raise click.ClickException(
            f"Voice needs extra packages (uv sync --extra hands-free): {exc}"
        ) from exc

    clips = []
    for line in _ENROL_LINES[_language(load_config())]:
        click.prompt(f'Press Enter and read: "{line}"', default="", show_default=False)
        try:
            recorded = record_until_silence()
        except Exception as exc:
            raise click.ClickException(f"Microphone error: {exc}") from exc
        with wave.open(io.BytesIO(recorded)) as wav:
            samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
        clips.append(samples.astype(np.float32) / 32768.0)
    try:
        VoiceID().enroll(clips)
    except Exception as exc:
        raise click.ClickException(f"Could not learn your voice: {exc}") from exc
    click.echo("Done. Jarvis now ignores other voices. Undo: jarvis voice forget")


@voice.command("forget")
def forget() -> None:
    """Delete your voiceprint: Jarvis listens to everyone again."""
    from openjarvis.speech.voice_id import VoiceID

    click.echo("Voiceprint deleted." if VoiceID().forget() else "There was none.")
