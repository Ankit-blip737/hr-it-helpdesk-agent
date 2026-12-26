"""The helpdesk agent.

    guard_input -> route -> retrieve -> tools -> compose -> guard_output

Every node does one thing:

* guard_input   blocks prompt injection and obvious off-topic requests before
                any model call, and logs the decision.
* route         asks the model (or a keyword rule) whether the answer needs
                policy documents, employee records, or both.
* retrieve      vector search over the policy index, with instruction-like
                text inside documents neutralised before it reaches the model.
* tools         lets the model pick MCP tools; the results come from Postgres.
* compose       writes the answer from the retrieved chunks and tool results.
* guard_output  redacts PII, checks that citations point at real documents and
                appends a source when the model forgot one.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.agent import prompts
from app.agent.routing import EMPLOYEE_ID_RE, heuristic_route
from app.agent.state import AgentState
from app.config import Settings, get_settings
from app.guardrails.audit import GuardrailAudit
from app.guardrails.citations import extract_citations, strip_unknown_citations, validate_citations
from app.guardrails.injection import check_injection, sanitise_text
from app.guardrails.pii import redact, redact_value
from app.guardrails.scope import heuristic_scope
from app.llm import LLMError, get_llm
from app.mcp_client.client import MCPToolbox
from app.rag.store import PolicyStore

log = logging.getLogger(__name__)

WEAK_MATCH_SCORE = 0.45

# Phrases that mean "no answer found". A refusal must not get a source bolted on.
NO_ANSWER_PHRASES = (
    "couldn't find",
    "could not find",
    "no information",
    "not in the policy",
    "don't have",
    "do not have",
    "unable to find",
)


@dataclass
class AgentResult:
    answer: str
    blocked: bool = False
    block_reason: str = ""
    route: str = ""
    model: str = ""
    citations: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    tool_calls: list[dict] = field(default_factory=list)
    guardrail_events: list[dict] = field(default_factory=list)
    redactions: dict[str, int] = field(default_factory=dict)
    latency_ms: int = 0

    def as_dict(self) -> dict:
        return {
            "answer": self.answer,
            "blocked": self.blocked,
            "block_reason": self.block_reason,
            "route": self.route,
            "model": self.model,
            "citations": self.citations,
            "sources": self.sources,
            "tool_calls": self.tool_calls,
            "guardrail_events": self.guardrail_events,
            "redactions": self.redactions,
            "latency_ms": self.latency_ms,
        }


def _parse_json_object(text: str) -> dict | None:
    """Pull the first JSON object out of a model reply."""
    if not text:
        return None
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


class HelpdeskAgent:
    def __init__(
        self,
        settings: Settings | None = None,
        store: PolicyStore | None = None,
        audit: GuardrailAudit | None = None,
        llm=None,
    ) -> None:
        self.settings = settings or get_settings()
        self.store = store or PolicyStore(self.settings)
        self.audit = audit or GuardrailAudit(self.settings.audit_log_path)
        self.llm = llm or get_llm(self.settings)
        self.toolbox = MCPToolbox(self.settings)
        self._known_doc_ids: set[str] | None = None
        self.graph = self._build_graph()

    # -- public API ---------------------------------------------------------
    async def ask(self, question: str, session_id: str = "default", history: list[dict] | None = None) -> AgentResult:
        started = time.perf_counter()
        final: AgentState = await self.graph.ainvoke(
            {
                "question": question,
                "session_id": session_id,
                "history": history or [],
                "guardrail_events": [],
                "tool_calls": [],
                "tool_results": [],
                "retrieved": [],
            }
        )
        result = AgentResult(
            answer=final.get("answer", ""),
            blocked=bool(final.get("blocked")),
            block_reason=final.get("block_reason", ""),
            route=final.get("route", ""),
            model=final.get("model", self.llm.name),
            citations=final.get("citations") or [],
            sources=self._sources_for(final),
            tool_calls=final.get("tool_calls") or [],
            guardrail_events=final.get("guardrail_events") or [],
            redactions=final.get("redactions") or {},
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        self.audit.record(
            "turn",
            session_id=session_id,
            route=result.route,
            blocked=result.blocked,
            latency_ms=result.latency_ms,
        )
        return result

    # -- graph --------------------------------------------------------------
    def _build_graph(self):
        graph = StateGraph(AgentState)
        graph.add_node("guard_input", self._guard_input)
        graph.add_node("route", self._route)
        graph.add_node("retrieve", self._retrieve)
        graph.add_node("tools", self._tools)
        graph.add_node("compose", self._compose)
        graph.add_node("guard_output", self._guard_output)
        graph.add_node("blocked_response", self._blocked_response)

        graph.add_edge(START, "guard_input")
        graph.add_conditional_edges(
            "guard_input", self._after_input_guard, {"blocked": "blocked_response", "ok": "route"}
        )
        graph.add_conditional_edges(
            "route",
            self._after_route,
            {"blocked": "blocked_response", "policy": "retrieve", "employee": "tools", "both": "retrieve"},
        )
        graph.add_conditional_edges("retrieve", self._after_retrieve, {"tools": "tools", "compose": "compose"})
        graph.add_edge("tools", "compose")
        graph.add_edge("compose", "guard_output")
        graph.add_edge("guard_output", END)
        graph.add_edge("blocked_response", END)
        return graph.compile()

    # -- nodes --------------------------------------------------------------
    async def _guard_input(self, state: AgentState) -> dict:
        question = state["question"]
        events = list(state.get("guardrail_events") or [])

        verdict = check_injection(question, self.settings.injection_threshold)
        if verdict.blocked:
            self.audit.record(
                "injection_blocked", question=question[:300], score=verdict.score, matches=verdict.matches
            )
            events.append({"stage": "input", "guardrail": "prompt_injection", "action": "blocked", **verdict.as_dict()})
            return {
                "blocked": True,
                "block_reason": "prompt_injection",
                "answer": prompts.REFUSAL_INJECTION,
                "guardrail_events": events,
            }

        scope = heuristic_scope(question)
        if not scope.in_scope:
            self.audit.record("out_of_scope_blocked", question=question[:300], reason=scope.reason)
            events.append({"stage": "input", "guardrail": "scope", "action": "blocked", **scope.as_dict()})
            return {
                "blocked": True,
                "block_reason": "out_of_scope",
                "answer": prompts.REFUSAL_OUT_OF_SCOPE,
                "guardrail_events": events,
            }

        return {"blocked": False, "guardrail_events": events}

    async def _route(self, state: AgentState) -> dict:
        question = state["question"]
        events = list(state.get("guardrail_events") or [])
        heuristic = self._heuristic_route(question)

        decision: dict[str, Any] | None = None
        try:
            reply = self.llm.chat(
                [
                    {"role": "system", "content": prompts.ROUTER_SYSTEM},
                    {"role": "user", "content": prompts.router_user(question)},
                ],
                temperature=0.0,
                max_tokens=150,
            )
            decision = _parse_json_object(reply.content)
        except LLMError as exc:
            log.warning("router model call failed, using heuristic route: %s", exc)
            events.append({"stage": "route", "guardrail": "model", "action": "fallback", "detail": str(exc)[:160]})

        if not decision:
            decision = {"in_scope": True, "route": heuristic, "reason": "heuristic fallback"}

        if decision.get("in_scope") is False:
            self.audit.record("out_of_scope_blocked", question=question[:300], reason=str(decision.get("reason", ""))[:160])
            events.append(
                {
                    "stage": "route",
                    "guardrail": "scope",
                    "action": "blocked",
                    "reason": str(decision.get("reason", ""))[:160],
                }
            )
            return {
                "blocked": True,
                "block_reason": "out_of_scope",
                "answer": prompts.REFUSAL_OUT_OF_SCOPE,
                "route": "out_of_scope",
                "guardrail_events": events,
            }

        route = str(decision.get("route", heuristic)).lower()
        if route not in {"policy", "employee", "both"}:
            route = heuristic
        employee_id = self._employee_id(question, state.get("history") or [])
        return {
            "route": route,
            "needs_employee_id": route in {"employee", "both"} and not employee_id,
            "guardrail_events": events,
        }

    async def _retrieve(self, state: AgentState) -> dict:
        question = state["question"]
        events = list(state.get("guardrail_events") or [])
        retrieved: list[dict] = []
        for chunk in self.store.search(question):
            text, hits = sanitise_text(chunk.text)
            if hits:
                self.audit.record("indirect_injection_neutralised", doc_id=chunk.doc_id, matches=hits[:3])
                events.append(
                    {
                        "stage": "retrieval",
                        "guardrail": "indirect_injection",
                        "action": "neutralised",
                        "doc_id": chunk.doc_id,
                        "matches": hits[:3],
                    }
                )
            retrieved.append({**chunk.as_dict(), "text": text})
        return {"retrieved": retrieved, "guardrail_events": events}

    async def _tools(self, state: AgentState) -> dict:
        if self.settings.uses_offline_model:
            return await self._tools_heuristic(state)
        if state.get("needs_employee_id"):
            return {"tool_calls": [], "tool_results": []}

        events = list(state.get("guardrail_events") or [])
        tool_results: list[dict] = []
        tool_calls: list[dict] = []

        model_failed = False
        try:
            async with self.toolbox.session() as session:
                messages: list[dict] = [
                    {"role": "system", "content": prompts.TOOL_SYSTEM},
                    {"role": "user", "content": self._tool_question(state)},
                ]
                for _ in range(self.settings.max_tool_iterations):
                    try:
                        reply = self.llm.chat(messages, tools=session.openai_tools(), temperature=0.0, max_tokens=300)
                    except LLMError as exc:
                        log.warning("tool selection failed, falling back to keyword lookup: %s", exc)
                        events.append(
                            {"stage": "tools", "guardrail": "model", "action": "fallback", "detail": str(exc)[:160]}
                        )
                        model_failed = True
                        break
                    if not reply.tool_calls:
                        break
                    messages.append(
                        {
                            "role": "assistant",
                            "content": reply.content or "",
                            "tool_calls": [
                                {
                                    "id": call.id,
                                    "type": "function",
                                    "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
                                }
                                for call in reply.tool_calls
                            ],
                        }
                    )
                    for call in reply.tool_calls:
                        result = await session.call(call.name, call.arguments)
                        findings: dict[str, int] = {}
                        safe_result = redact_value(result, findings)
                        if findings:
                            self.audit.record("tool_output_redacted", tool=call.name, counts=findings)
                            events.append(
                                {
                                    "stage": "tools",
                                    "guardrail": "pii",
                                    "action": "redacted",
                                    "tool": call.name,
                                    "findings": findings,
                                }
                            )
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": call.id,
                                "content": json.dumps(safe_result, ensure_ascii=False, default=str),
                            }
                        )
                        tool_calls.append({"name": call.name, "arguments": call.arguments})
                        tool_results.append({"name": call.name, "arguments": call.arguments, "result": safe_result})
        except Exception as exc:  # noqa: BLE001 - MCP or database failure must not kill the turn
            log.warning("MCP tool call failed: %s", exc)
            self.audit.record("mcp_error", detail=str(exc)[:200])
            events.append({"stage": "tools", "guardrail": "mcp", "action": "error", "detail": str(exc)[:200]})

        if model_failed and not tool_results:
            fallback = await self._tools_heuristic(state)
            fallback["guardrail_events"] = events + list(fallback.get("guardrail_events") or [])
            return fallback

        return {"tool_calls": tool_calls, "tool_results": tool_results, "guardrail_events": events}

    async def _compose(self, state: AgentState) -> dict:
        retrieved = state.get("retrieved") or []
        tool_results = state.get("tool_results") or []
        history = state.get("history") or []
        best_score = max((float(chunk.get("score", 0)) for chunk in retrieved), default=0.0)
        context = prompts.context_block(retrieved, tool_results, best_score < WEAK_MATCH_SCORE, best_score)
        user_content = prompts.compose_user(
            state["question"], context, history, bool(state.get("needs_employee_id"))
        )

        if self.settings.uses_offline_model and state.get("needs_employee_id") and not tool_results:
            return {"answer": prompts.NEEDS_EMPLOYEE_ID, "model": self.llm.name}

        try:
            reply = self.llm.chat(
                [
                    {"role": "system", "content": prompts.COMPOSE_SYSTEM},
                    {"role": "user", "content": user_content},
                ],
                max_tokens=self.settings.llm_max_tokens,
            )
            answer = (reply.content or "").strip()
        except LLMError as exc:
            log.warning("compose model call failed, using extractive answer: %s", exc)
            from app.llm.offline import OfflineLLM

            answer = OfflineLLM().chat(
                [
                    {"role": "system", "content": prompts.COMPOSE_SYSTEM},
                    {"role": "user", "content": user_content},
                ]
            ).content
            events = list(state.get("guardrail_events") or [])
            events.append({"stage": "compose", "guardrail": "model", "action": "fallback", "detail": str(exc)[:160]})
            return {"answer": answer or prompts.REFUSAL_EMPTY, "model": "offline-extractive", "guardrail_events": events}

        return {"answer": answer or prompts.REFUSAL_EMPTY, "model": self.llm.name}

    async def _guard_output(self, state: AgentState) -> dict:
        answer = state.get("answer") or ""
        events = list(state.get("guardrail_events") or [])
        redactions: dict[str, int] = {}

        if self.settings.redact_pii:
            redacted = redact(answer)
            answer = redacted.text
            redactions = redacted.findings
            if redacted.total:
                self.audit.record("pii_redacted", counts=redacted.findings)
                events.append({"stage": "output", "guardrail": "pii", "action": "redacted", "findings": redacted.findings})

        known = self._doc_ids()
        report = validate_citations(answer, known)
        if report.unknown:
            unknown = [citation.label() for citation in report.unknown]
            self.audit.record("unknown_citation_stripped", citations=unknown)
            events.append({"stage": "output", "guardrail": "citations", "action": "stripped", "citations": unknown})
            answer = strip_unknown_citations(answer, known)
            report = validate_citations(answer, known)

        retrieved = state.get("retrieved") or []
        tool_results = state.get("tool_results") or []
        # A records-only answer must not borrow a policy citation it never used.
        no_answer = any(phrase in answer.lower() for phrase in NO_ANSWER_PHRASES)
        if state.get("route") in {"policy", "both"} and report.missing and retrieved and not tool_results and not no_answer:
            top = retrieved[0]
            answer = f"{answer}\n\nSource: [{top['doc_id']} \u00a7{top['section']}]"
            self.audit.record("citation_appended", doc_id=top["doc_id"])
            events.append(
                {
                    "stage": "output",
                    "guardrail": "citations",
                    "action": "appended",
                    "doc_id": top["doc_id"],
                }
            )

        citations = [
            {"doc_id": citation.doc_id, "section": citation.section}
            for citation in extract_citations(answer)
        ]
        return {"answer": answer, "citations": citations, "redactions": redactions, "guardrail_events": events}

    async def _blocked_response(self, state: AgentState) -> dict:
        return {"citations": [], "retrieved": []}

    # -- edges --------------------------------------------------------------
    @staticmethod
    def _after_input_guard(state: AgentState) -> str:
        return "blocked" if state.get("blocked") else "ok"

    @staticmethod
    def _after_route(state: AgentState) -> str:
        if state.get("blocked"):
            return "blocked"
        return state.get("route") or "policy"

    @staticmethod
    def _after_retrieve(state: AgentState) -> str:
        return "tools" if state.get("route") == "both" else "compose"

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _sources_for(state: AgentState) -> list[dict]:
        """Only show the documents that were actually cited (or the top matches)."""
        retrieved = state.get("retrieved") or []
        cited = {citation["doc_id"] for citation in state.get("citations") or []}
        if cited:
            chosen = [chunk for chunk in retrieved if chunk.get("doc_id") in cited]
        elif state.get("route") == "policy":
            chosen = retrieved[:3]
        else:
            chosen = []
        return [{k: v for k, v in chunk.items() if k != "text"} for chunk in chosen]

    def _doc_ids(self) -> set[str]:
        if self._known_doc_ids is None:
            self._known_doc_ids = {document["doc_id"] for document in self.store.documents()}
        return self._known_doc_ids

    @staticmethod
    def _employee_id(question: str, history: list[dict]) -> str | None:
        match = EMPLOYEE_ID_RE.search(question)
        if match:
            return match.group(0).upper()
        for turn in reversed(history):
            match = EMPLOYEE_ID_RE.search(str(turn.get("content", "")))
            if match:
                return match.group(0).upper()
        return None

    @staticmethod
    def _heuristic_route(question: str) -> str:
        return heuristic_route(question)

    @staticmethod
    def _tool_question(state: AgentState) -> str:
        history = state.get("history") or []
        if history:
            recent = "; ".join(f"{turn['role']}: {turn['content']}" for turn in history[-4:])
            return f"Conversation so far: {recent}\n\nCurrent message: {state['question']}"
        return state["question"]

    async def _tools_heuristic(self, state: AgentState) -> dict:
        """Keyword tool choice, used offline and as a fallback when the model fails."""
        question = state["question"]
        employee_id = self._employee_id(question, state.get("history") or [])
        if not employee_id:
            return {"tool_calls": [], "tool_results": []}

        lowered = question.lower()
        plan: list[tuple[str, dict]] = []
        if re.search(r"leave|holiday|day off|balance", lowered):
            plan.append(("get_leave_balance", {"employee_id": employee_id}))
        if re.search(r"raise|create|open|log", lowered) and re.search(r"ticket|issue|request", lowered):
            plan.append(
                (
                    "create_ticket",
                    {
                        "employee_id": employee_id,
                        "subject": question[:120],
                        "description": question[:1000],
                        "category": "general",
                        "priority": "P3",
                    },
                )
            )
        elif re.search(r"ticket", lowered):
            plan.append(("get_tickets", {"employee_id": employee_id}))
        if not plan and re.search(
            r"manager|join|department|designation|who is|profile|email|phone|contact|record", lowered
        ):
            plan.append(("get_employee", {"employee_id": employee_id}))
        if not plan:
            return {"tool_calls": [], "tool_results": []}

        events = list(state.get("guardrail_events") or [])
        tool_calls: list[dict] = []
        tool_results: list[dict] = []
        try:
            async with self.toolbox.session() as session:
                for name, arguments in plan[:2]:
                    result = await session.call(name, arguments)
                    findings: dict[str, int] = {}
                    safe_result = redact_value(result, findings)
                    if findings:
                        self.audit.record("tool_output_redacted", tool=name, counts=findings)
                        events.append(
                            {
                                "stage": "tools",
                                "guardrail": "pii",
                                "action": "redacted",
                                "tool": name,
                                "findings": findings,
                            }
                        )
                    tool_calls.append({"name": name, "arguments": arguments})
                    tool_results.append({"name": name, "arguments": arguments, "result": safe_result})
        except Exception as exc:  # noqa: BLE001
            log.warning("MCP tool call failed: %s", exc)
            self.audit.record("mcp_error", detail=str(exc)[:200])
            events.append({"stage": "tools", "guardrail": "mcp", "action": "error", "detail": str(exc)[:200]})

        return {"tool_calls": tool_calls, "tool_results": tool_results, "guardrail_events": events}
