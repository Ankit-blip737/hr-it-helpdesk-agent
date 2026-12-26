"""Model access.

The whole app talks to one small interface, `LLM.chat()`. The default
implementation speaks the OpenAI chat-completions API, which means OpenAI,
Groq, Together, vLLM, LM Studio and a local Ollama all work by changing
`OPENAI_BASE_URL` and `LLM_MODEL`. If no key is configured we swap in
`OfflineLLM` so the pipeline still runs end to end without a paid model.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from openai import OpenAI

from app.config import Settings

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Raised when the model endpoint fails; callers degrade gracefully."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMReply:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = ""


class LLM(Protocol):
    """Minimal surface the agent graph needs from a model."""

    name: str

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMReply: ...


class OpenAICompatLLM:
    """Chat completions against any OpenAI-compatible endpoint."""

    name = "openai-compatible"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = OpenAI(
            api_key=settings.llm_api_key or "not-needed",
            base_url=settings.llm_base_url,
            timeout=60.0,
            max_retries=2,
        )

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMReply:
        payload: dict[str, Any] = {
            "model": self._settings.llm_model,
            "messages": messages,
            "temperature": self._settings.llm_temperature if temperature is None else temperature,
            "max_tokens": self._settings.llm_max_tokens if max_tokens is None else max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        try:
            response = self._client.chat.completions.create(**payload)
        except Exception as exc:  # noqa: BLE001 - surfaced as a domain error
            log.warning("model call failed: %s", exc)
            raise LLMError(str(exc)) from exc

        message = response.choices[0].message
        calls: list[ToolCall] = []
        for call in message.tool_calls or []:
            try:
                arguments = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                log.warning("dropping tool call with invalid JSON arguments: %s", call.function.arguments)
                continue
            calls.append(ToolCall(id=call.id, name=call.function.name, arguments=arguments))

        return LLMReply(content=message.content or "", tool_calls=calls, model=payload["model"])


def get_llm(settings: Settings) -> LLM:
    """Return the configured model, or the offline fallback when none is set."""
    from app.llm.offline import OfflineLLM  # local import keeps the module graph simple

    if settings.uses_offline_model:
        log.warning(
            "no model credentials found (OPENAI_API_KEY is empty or LLM_PROVIDER=offline); "
            "using the offline extractive answerer"
        )
        return OfflineLLM()
    return OpenAICompatLLM(settings)
