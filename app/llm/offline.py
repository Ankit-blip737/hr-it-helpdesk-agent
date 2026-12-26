"""Deterministic fallback used when no model endpoint is configured.

The assignment expects a working agent, so the app must not collapse into a
stack trace just because there is no API key on the machine that runs it. This
class answers the two prompts the graph sends (routing and composition) with
simple heuristics: keyword routing, then an extractive answer built from the
retrieved chunks and tool results that the prompt already carries.

It is deliberately dumb. It exists so the retrieval, MCP and guardrail layers
can be run and tested end to end without a paid model; every answer it produces
is quoted from a real retrieved chunk and carries that chunk's citation, so it
cannot invent policy text.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.llm.client import LLMReply

_DOC_RE = re.compile(
    r'<document id="(?P<id>[^"]+)" section="(?P<section>[^"]*)"[^>]*?score="(?P<score>[\d.]+)"[^>]*>'
    r"(?P<text>.*?)</document>",
    re.DOTALL,
)

# Below this retrieval score a chunk is treated as "not really about the question".
WEAK_MATCH = 0.40
_TOOL_RE = re.compile(r'<tool_result name="(?P<name>[^"]+)">(?P<body>.*?)</tool_result>', re.DOTALL)
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from", "how",
    "i", "if", "in", "is", "it", "my", "of", "on", "or", "that", "the", "their", "there", "to",
    "we", "what", "when", "where", "which", "who", "will", "with", "you", "your", "have", "has",
}


def _fmt(value: Any) -> str:
    """Print 17.0 as 17 and 8.5 as 8.5."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return str(int(number)) if number.is_integer() else f"{number:g}"


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOPWORDS and len(w) > 2}


class OfflineLLM:
    """Keyword router plus extractive answerer. No network, no randomness."""

    name = "offline-extractive"

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMReply:
        system = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "system")
        user = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "user")

        if "Reply with JSON only" in system:
            return LLMReply(content=json.dumps(self._route(user)), model=self.name)
        return LLMReply(content=self._compose(user), model=self.name)

    # -- routing ------------------------------------------------------------
    @staticmethod
    def _route(user: str) -> dict[str, Any]:
        from app.agent.routing import heuristic_route
        from app.guardrails.scope import heuristic_scope

        question = user.split("Employee message:")[-1].strip()
        verdict = heuristic_scope(question)
        return {
            "in_scope": verdict.in_scope,
            "route": heuristic_route(question),
            "reason": f"offline heuristic: {verdict.reason}",
        }

    # -- composition --------------------------------------------------------
    def _compose(self, user: str) -> str:
        question = user.split("Employee question:")[-1].strip() or user
        documents = [
            {
                "id": m.group("id"),
                "section": m.group("section").strip(),
                "text": m.group("text").strip(),
                "score": float(m.group("score") or 0),
            }
            for m in _DOC_RE.finditer(user)
        ]
        tool_results = []
        for match in _TOOL_RE.finditer(user):
            try:
                body = json.loads(match.group("body").strip())
            except json.JSONDecodeError:
                body = {"raw": match.group("body").strip()}
            tool_results.append({"name": match.group("name"), "result": body})

        parts: list[str] = []
        parts.extend(self._tool_sentences(tool_results))

        wanted = _words(question)
        # Only consider documents that are actually about the question; a weak
        # match is worse than admitting we do not know.
        documents = [doc for doc in documents if doc["score"] >= WEAK_MATCH]
        best_doc, best_sentences = None, []
        for doc in documents:
            sentences = [s.strip() for s in _SENTENCE_RE.split(doc["text"]) if len(s.strip()) > 25]
            ranked = sorted(sentences, key=lambda s: len(wanted & _words(s)), reverse=True)
            chosen = [s for s in ranked[:2] if wanted & _words(s)] or ranked[:1]
            if chosen and (best_doc is None or len(wanted & _words(" ".join(chosen))) > len(wanted & _words(" ".join(best_sentences)))):
                best_doc, best_sentences = doc, chosen

        # Only quote a document that is clearly on topic, and when records are
        # already in hand only if the question also asks about policy.
        asks_policy = bool(re.search(r"policy|entitled|carry|notice|rule|allowed|permitted|limit", question, re.I))
        use_docs = (
            best_doc is not None
            and best_doc["score"] >= WEAK_MATCH
            and (not tool_results or asks_policy)
        )
        if best_sentences and best_doc and use_docs:
            quoted = " ".join(best_sentences)
            parts.append(f"{quoted} [{best_doc['id']} \u00a7{best_doc['section']}]")

        if not parts:
            return (
                "I couldn't find an answer to that in the HR and IT policy documents I have access to. "
                "I can raise a ticket with the helpdesk if you'd like someone to look into it."
            )
        if best_doc is None and tool_results:
            return " ".join(parts) + " (Source: employee records)"
        return " ".join(parts)

    @staticmethod
    def _tool_sentences(tool_results: list[dict[str, Any]]) -> list[str]:
        out: list[str] = []
        for item in tool_results:
            result = item["result"]
            if not isinstance(result, dict) or result.get("error"):
                if isinstance(result, dict) and result.get("error"):
                    out.append(f"The records lookup returned: {result['error']}.")
                continue
            balances = result.get("balances")
            if balances:
                as_of = result.get("as_of", "today")
                lines = [
                    f"{b.get('leave_type', 'leave').title()} leave: {_fmt(b.get('remaining'))} days remaining "
                    f"out of {_fmt(b.get('entitled'))} ({_fmt(b.get('used'))} used, "
                    f"{_fmt(b.get('carried_forward', 0))} carried forward)"
                    for b in balances
                ]
                out.append(
                    f"For {result.get('employee_id')}, as of {as_of}: " + "; ".join(lines) + "."
                )
                continue
            if result.get("ticket_id"):
                out.append(
                    f"Ticket {result['ticket_id']} is now {result.get('status', 'open')} "
                    f"({result.get('priority', 'medium')} priority, category {result.get('category', 'general')})."
                )
                continue
            if result.get("full_name"):
                fields = [
                    f"name {result.get('full_name')}",
                    f"department {result.get('department')}",
                    f"designation {result.get('designation')}",
                    f"manager {result.get('manager')}",
                    f"location {result.get('location')}",
                ]
                for key, label in (("work_email", "work email"), ("personal_email", "personal email"), ("phone", "phone")):
                    if result.get(key):
                        fields.append(f"{label} {result[key]}")
                out.append(f"Employee record for {result.get('employee_id')}: " + ", ".join(fields) + ".")
                continue
            out.append("Records lookup: " + json.dumps(result, ensure_ascii=False))
        return out
