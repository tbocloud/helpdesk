# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""A Teams recording turned into text by Azure LLM Speech, for the AI MOM
(docs/meeting-ai-minutes.md). Teams' own transcript has no Malayalam; Azure's LLM Speech
understands Malayalam and English in one recording.

1. `to_flac`: ffmpeg takes the sound out of the MP4 as mono 16 kHz FLAC (Azure doesn't take
   MP4, and telling speakers apart needs one channel).
2. `transcribe`: the FLAC goes to Azure's fast transcription with `enhancedMode` on (that is
   what picks LLM Speech), speakers told apart, and the meeting's names as phrases.
3. `as_text`: Azure's phrases as "[mm:ss] Speaker 1: …" lines for the AI.

The key stays on the server (HD Meeting Settings, a Password field) and never goes into an
error message.
"""

import json
import os
import shutil
import subprocess

import requests
from frappe import _

API_VERSION = "2025-10-15"
TRANSCRIBE_PATH = "/speechtotext/transcriptions:transcribe"
# Azure's limits for one request: under 500 MB and under 5 hours of audio
MAX_BYTES = 500 * 1024 * 1024
# a minute to connect; Azure answers once the whole recording is transcribed
TIMEOUT = (60, 1800)
FFMPEG_TIMEOUT_SECONDS = 1800
LOCALES = {"Malayalam (ml-IN)": ["ml-IN"]}
# Azure tells apart up to 35 speakers; a meeting has at least two
MIN_SPEAKERS, MAX_SPEAKERS = 2, 35


class SpeechError(Exception):
    """Azure (or ffmpeg) couldn't turn the recording into text; the message is safe to
    show and never carries the key."""

    def __init__(
        self, message: str, retryable: bool = False, status: int | None = None
    ):
        super().__init__(message)
        # too many requests, an outage or no answer: the next run tries again
        self.retryable = retryable
        self.status = status


def ffmpeg() -> str:
    """The server's ffmpeg, or the one the imageio-ffmpeg package brings along."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def to_flac(source: str, target: str):
    """The recording's sound as mono 16 kHz FLAC."""
    try:
        subprocess.run(
            [
                ffmpeg(),
                "-nostdin",
                "-loglevel",
                "error",
                "-y",
                "-i",
                source,
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "flac",
                target,
            ],
            check=True,
            capture_output=True,
            timeout=FFMPEG_TIMEOUT_SECONDS,
        )
    except subprocess.CalledProcessError as e:
        detail = (e.stderr or b"").decode(errors="replace").strip()[-500:]
        raise SpeechError(
            _("Couldn't take the sound out of the recording: {0}").format(detail)
        ) from e
    except subprocess.TimeoutExpired as e:
        raise SpeechError(
            _("Taking the sound out of the recording took too long."), retryable=True
        ) from e


def transcribe(
    path: str, settings, speakers: int, phrases: list[str] | None = None
) -> list[dict]:
    """Azure LLM Speech's phrases for the FLAC at `path`: [{text, offsetMilliseconds,
    durationMilliseconds, speaker, locale}], in order."""
    if os.path.getsize(path) >= MAX_BYTES:
        raise SpeechError(
            _("The recording is too long for Azure Speech (500 MB of sound at most).")
        )
    endpoint = (settings.get("azure_speech_endpoint") or "").strip().rstrip("/")
    key = settings.get_password("azure_speech_key", raise_exception=False)
    if not endpoint or not key:
        raise SpeechError(
            _(
                "Azure Speech isn't set up: add its endpoint and key in HD Meeting Settings."
            )
        )
    definition = {
        # LLM Speech: without it Azure uses its default model, which mixes languages worse
        "enhancedMode": {"enabled": True, "task": "transcribe"},
        "diarization": {
            "enabled": True,
            "maxSpeakers": max(MIN_SPEAKERS, min(MAX_SPEAKERS, speakers)),
        },
    }
    locales = LOCALES.get(settings.get("speech_language") or "")
    if locales:
        definition["locales"] = locales
    phrases = [p for p in dict.fromkeys(p.strip() for p in phrases or []) if p]
    if phrases:
        definition["phraseList"] = {"phrases": phrases}
    with open(path, "rb") as audio:
        try:
            response = requests.post(
                f"{endpoint}{TRANSCRIBE_PATH}",
                params={"api-version": API_VERSION},
                headers={"Ocp-Apim-Subscription-Key": key},
                files={
                    "audio": (os.path.basename(path), audio, "audio/flac"),
                    "definition": (None, json.dumps(definition), "application/json"),
                },
                timeout=TIMEOUT,
            )
        except requests.RequestException as e:
            raise SpeechError(
                _("Azure Speech didn't answer: {0}").format(type(e).__name__),
                retryable=True,
            ) from e
    data = _json(response)
    if response.status_code >= 300:
        status = response.status_code
        raise SpeechError(
            _refusal(status, data),
            retryable=status == 429 or status >= 500,
            status=status,
        )
    phrases_out = data.get("phrases")
    return phrases_out if isinstance(phrases_out, list) else []


def as_text(phrases: list[dict], offset_ms: int = 0) -> str:
    """Azure's phrases as lines for the AI: "[mm:ss] Speaker 1: what they said", a
    speaker's phrases in a row joined, the time being where they began (plus
    `offset_ms`, for a meeting recorded in parts)."""
    turns: list[list] = []
    for phrase in phrases:
        said = str(phrase.get("text") or "").strip()
        if not said:
            continue
        speaker = phrase.get("speaker")
        if turns and turns[-1][1] == speaker:
            turns[-1][2] += " " + said
        else:
            start = offset_ms + int(phrase.get("offsetMilliseconds") or 0)
            turns.append([start, speaker, said])
    return "\n".join(
        f"[{_clock(start)}] {_who(speaker)}: {said}" for start, speaker, said in turns
    )


def _who(speaker) -> str:
    # Azure numbers the voices; the AI works out who is who from what they say
    return f"Speaker {speaker}" if speaker is not None else "Someone"


def _clock(ms: int) -> str:
    seconds = ms // 1000
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def _refusal(status: int, data: dict) -> str:
    error = data.get("error") if isinstance(data.get("error"), dict) else {}
    reason = error.get("message") or error.get("code") or data.get("message") or status
    if status in (401, 403):
        return _(
            "Azure Speech refused the key ({0}): it is wrong or was replaced. Ask IT for the current key and put it in HD Meeting Settings."
        ).format(reason)
    if status == 429:
        return _("Azure Speech is busy (too many requests); it will try again.")
    return _("Azure Speech couldn't transcribe the recording: {0}").format(reason)


def _json(response) -> dict:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
