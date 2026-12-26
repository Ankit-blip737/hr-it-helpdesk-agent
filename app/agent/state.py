"""State that travels through the graph."""

from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    # input
    question: str
    session_id: str
    history: list[dict]

    # control flow
    blocked: bool
    block_reason: str
    route: str
    needs_employee_id: bool

    # evidence
    retrieved: list[dict]
    tool_calls: list[dict]
    tool_results: list[dict]

    # output
    answer: str
    citations: list[dict]
    guardrail_events: list[dict]
    redactions: dict[str, int]
    model: str
    extra: dict[str, Any]
