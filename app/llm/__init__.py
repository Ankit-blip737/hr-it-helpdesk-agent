"""Model layer: one chat interface, two implementations."""

from app.llm.client import LLM, LLMError, LLMReply, OpenAICompatLLM, ToolCall, get_llm
from app.llm.offline import OfflineLLM

__all__ = ["LLM", "LLMError", "LLMReply", "OpenAICompatLLM", "OfflineLLM", "ToolCall", "get_llm"]
