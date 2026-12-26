"""Application configuration.

Every value comes from the environment, so nothing secret lives in the repo.
`.env.example` documents the full set; copy it to `.env` to override defaults.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


def _str(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # model
    llm_provider: str = "openai"
    llm_model: str = "gpt-4o-mini"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_temperature: float = 0.1
    llm_max_tokens: int = 700

    # retrieval
    policy_dir: str = "data/policies"
    chroma_dir: str = "data/chroma"
    collection_name: str = "hr_it_policies"
    embedding_provider: str = "local"
    embedding_model: str = "text-embedding-3-small"
    top_k: int = 4
    min_relevance: float = 0.15
    auto_ingest: bool = True

    # data
    database_url: str = "postgresql://helpdesk:helpdesk@localhost:5432/helpdesk"
    mcp_server_module: str = "mcp_server.server"
    max_tool_iterations: int = 3

    # voice
    stt_provider: str = "local"
    stt_model: str = "base.en"
    tts_provider: str = "edge"
    tts_voice: str = "en-IN-NeerjaNeural"

    # guardrails
    injection_threshold: float = 0.8
    redact_pii: bool = True

    # misc
    log_level: str = "INFO"
    audit_log_path: str = "logs/guardrail_audit.jsonl"

    @property
    def uses_offline_model(self) -> bool:
        """True when there is no usable model endpoint and we run the fallback."""
        return self.llm_provider.lower() == "offline" or not self.llm_api_key

    def public_summary(self) -> dict:
        """Safe-to-expose view of the configuration (no secrets)."""
        return {
            "llm_provider": "offline" if self.uses_offline_model else self.llm_provider,
            "llm_model": "offline-extractive" if self.uses_offline_model else self.llm_model,
            "llm_base_url": None if self.uses_offline_model else self.llm_base_url,
            "embedding_provider": self.embedding_provider,
            "collection": self.collection_name,
            "top_k": self.top_k,
            "min_relevance": self.min_relevance,
            "stt_provider": self.stt_provider,
            "tts_provider": self.tts_provider,
            "injection_threshold": self.injection_threshold,
            "redact_pii": self.redact_pii,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        llm_provider=_str("LLM_PROVIDER", "openai").lower(),
        llm_model=_str("LLM_MODEL", "gpt-4o-mini"),
        llm_api_key=_str("OPENAI_API_KEY"),
        llm_base_url=_str("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        llm_temperature=_float("LLM_TEMPERATURE", 0.1),
        llm_max_tokens=_int("LLM_MAX_TOKENS", 700),
        policy_dir=_str("POLICY_DIR", "data/policies"),
        chroma_dir=_str("CHROMA_DIR", "data/chroma"),
        collection_name=_str("COLLECTION_NAME", "hr_it_policies"),
        embedding_provider=_str("EMBEDDING_PROVIDER", "local").lower(),
        embedding_model=_str("EMBEDDING_MODEL", "text-embedding-3-small"),
        top_k=_int("TOP_K", 4),
        min_relevance=_float("MIN_RELEVANCE", 0.15),
        auto_ingest=_bool("AUTO_INGEST", True),
        database_url=_str("DATABASE_URL", "postgresql://helpdesk:helpdesk@localhost:5432/helpdesk"),
        mcp_server_module=_str("MCP_SERVER_MODULE", "mcp_server.server"),
        max_tool_iterations=_int("MAX_TOOL_ITERATIONS", 3),
        stt_provider=_str("STT_PROVIDER", "local").lower(),
        stt_model=_str("STT_MODEL", "base.en"),
        tts_provider=_str("TTS_PROVIDER", "edge").lower(),
        tts_voice=_str("TTS_VOICE", "en-IN-NeerjaNeural"),
        injection_threshold=_float("INJECTION_THRESHOLD", 0.8),
        redact_pii=_bool("REDACT_PII", True),
        log_level=_str("LOG_LEVEL", "INFO").upper(),
        audit_log_path=_str("AUDIT_LOG_PATH", "logs/guardrail_audit.jsonl"),
    )
