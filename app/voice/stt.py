"""Speech to text.

Two providers, chosen with `STT_PROVIDER`:

* "openai" - the Whisper / transcribe endpoint of the configured model provider.
* "local"  - faster-whisper on CPU, no key and no network once the model is
             cached. Default, so a voice demo works without any credentials.

Audio arrives from the browser as webm/opus, which both providers decode.
"""

from __future__ import annotations

import asyncio
import logging

from app.config import Settings

log = logging.getLogger(__name__)


class STTError(RuntimeError):
    pass


class Transcriber:
    name = "none"

    async def transcribe(self, audio_path: str) -> str:  # pragma: no cover - interface
        raise NotImplementedError


class OpenAITranscriber(Transcriber):
    name = "openai-whisper"

    def __init__(self, settings: Settings) -> None:
        from openai import OpenAI

        self._client = OpenAI(
            api_key=settings.llm_api_key or "not-needed",
            base_url=settings.llm_base_url,
            timeout=60.0,
        )
        self._model = settings.stt_model if settings.stt_model in {"whisper-1", "gpt-4o-transcribe", "gpt-4o-mini-transcribe"} else "whisper-1"

    async def transcribe(self, audio_path: str) -> str:
        def _call() -> str:
            with open(audio_path, "rb") as handle:
                result = self._client.audio.transcriptions.create(
                    model=self._model,
                    file=handle,
                    response_format="text",
                )
            return result if isinstance(result, str) else getattr(result, "text", "")

        try:
            text = await asyncio.to_thread(_call)
        except Exception as exc:  # noqa: BLE001
            raise STTError(str(exc)) from exc
        return (text or "").strip()


class LocalWhisperTranscriber(Transcriber):
    name = "faster-whisper"

    def __init__(self, settings: Settings) -> None:
        self._model_size = settings.stt_model or "base.en"
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            log.info("loading faster-whisper model %s (first run downloads it)", self._model_size)
            self._model = WhisperModel(self._model_size, device="cpu", compute_type="int8")
        return self._model

    async def transcribe(self, audio_path: str) -> str:
        def _call() -> str:
            model = self._load()
            segments, _info = model.transcribe(audio_path, beam_size=1, language="en", vad_filter=True)
            return " ".join(segment.text.strip() for segment in segments).strip()

        try:
            return await asyncio.to_thread(_call)
        except Exception as exc:  # noqa: BLE001
            raise STTError(str(exc)) from exc


class NullTranscriber(Transcriber):
    name = "disabled"

    async def transcribe(self, audio_path: str) -> str:
        raise STTError("speech to text is disabled (STT_PROVIDER=off)")


def get_transcriber(settings: Settings) -> Transcriber:
    provider = settings.stt_provider
    if provider == "openai" and settings.llm_api_key:
        return OpenAITranscriber(settings)
    if provider == "off":
        return NullTranscriber()
    return LocalWhisperTranscriber(settings)
