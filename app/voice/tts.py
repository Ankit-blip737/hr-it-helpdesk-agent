"""Text to speech.

Providers (`TTS_PROVIDER`):

* "openai" - the audio speech endpoint of the configured provider.
* "edge"   - edge-tts, free, no key, needs internet. Default.
* "off"    - no audio; the UI still shows the text answer.

The text handed to the synthesiser is the answer after the output guardrail has
redacted it, so a spoken answer can never contain PII the written answer hid.
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile

from app.config import Settings

log = logging.getLogger(__name__)


class TTSError(RuntimeError):
    pass


class Speaker:
    name = "none"
    content_type = "audio/mpeg"

    async def synthesize(self, text: str) -> bytes:  # pragma: no cover - interface
        raise NotImplementedError


class OpenAISpeaker(Speaker):
    name = "openai-tts"

    def __init__(self, settings: Settings) -> None:
        from openai import OpenAI

        self._client = OpenAI(
            api_key=settings.llm_api_key or "not-needed",
            base_url=settings.llm_base_url,
            timeout=60.0,
        )
        self._voice = settings.tts_voice if settings.tts_voice in {"alloy", "echo", "fable", "onyx", "nova", "shimmer"} else "alloy"
        self._model = "gpt-4o-mini-tts"

    async def synthesize(self, text: str) -> bytes:
        def _call() -> bytes:
            with self._client.audio.speech.with_streaming_response.create(
                model=self._model, voice=self._voice, input=text
            ) as response:
                return response.read()

        try:
            return await asyncio.to_thread(_call)
        except Exception as exc:  # noqa: BLE001
            raise TTSError(str(exc)) from exc


class EdgeSpeaker(Speaker):
    name = "edge-tts"

    def __init__(self, settings: Settings) -> None:
        self._voice = settings.tts_voice or "en-IN-NeerjaNeural"

    async def synthesize(self, text: str) -> bytes:
        import edge_tts

        try:
            communicate = edge_tts.Communicate(text, self._voice)
            audio = bytearray()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])
            if not audio:
                raise TTSError("edge-tts returned no audio")
            return bytes(audio)
        except Exception as exc:  # noqa: BLE001
            raise TTSError(str(exc)) from exc


class FileSpeaker(Speaker):
    """Test helper: writes the text to a file instead of synthesising it."""

    name = "file"
    content_type = "text/plain"

    def __init__(self, directory: str | None = None) -> None:
        self._directory = directory or tempfile.gettempdir()

    async def synthesize(self, text: str) -> bytes:
        path = os.path.join(self._directory, "tts_output.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return text.encode("utf-8")


class NullSpeaker(Speaker):
    name = "disabled"
    content_type = "text/plain"

    async def synthesize(self, text: str) -> bytes:
        return b""


def get_speaker(settings: Settings) -> Speaker:
    provider = settings.tts_provider
    if provider == "openai" and settings.llm_api_key:
        return OpenAISpeaker(settings)
    if provider == "off":
        return NullSpeaker()
    return EdgeSpeaker(settings)
