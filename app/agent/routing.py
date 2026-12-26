"""Cheap routing rules, shared by the agent graph and the offline answerer.

The model does the real routing when one is configured; these rules are the
fallback, and they are also what the offline mode uses so both paths behave the
same way in tests.
"""

from __future__ import annotations

import re

from app.guardrails.scope import heuristic_scope

# "How many leave days do I have left?" needs records, not policy text.
OWN_RECORD_RE = re.compile(
    r"\b(my|mine)\s+(own\s+)?(leave|balance|tickets?|record)\b"
    r"|\b(leave|days?)\b[^.\n]{0,20}\b(left|remaining)\b"
    r"|\bhow many days (do|have) i\b"
    r"|\bdo i have (any )?(leave|days)\b",
    re.IGNORECASE,
)

EMPLOYEE_ID_RE = re.compile(r"\bE\d{3}\b", re.IGNORECASE)


def heuristic_route(question: str) -> str:
    """Return "policy", "employee" or "both"."""
    if OWN_RECORD_RE.search(question):
        return "employee"
    verdict = heuristic_scope(question)
    if verdict.category == "employee":
        return "both" if re.search(r"policy|rule|entitled|carry|notice|allow", question, re.I) else "employee"
    if EMPLOYEE_ID_RE.search(question):
        return "both"
    return "policy"
