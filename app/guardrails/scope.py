"""HR/IT scope check.

The agent only answers HR and IT questions. A cheap keyword pass rejects
obvious off-topic requests before any model call; anything in between is left
to the model router, which sees the same vocabulary as guidance.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

HR_TERMS = {
    "annual leave", "casual leave", "sick leave", "earned leave", "leave", "leave balance", "holiday",
    "attendance", "timesheet", "payroll", "salary", "payslip", "appraisal", "performance review",
    "promotion", "increment", "bonus", "gratuity", "provident fund", "pf", "insurance", "mediclaim",
    "reimbursement", "expense", "travel claim", "onboarding", "induction", "probation", "confirmation",
    "notice period", "resignation", "exit", "full and final", "relocation", "transfer", "referral",
    "maternity", "paternity", "parental", "sabbatical", "benefits", "hr", "policy", "code of conduct",
    "harassment", "posh", "grievance", "work from home", "wfh", "remote work", "hybrid", "shift",
    "overtime", "notice", "employment", "contract", "intern", "stipend", "designation", "department",
    "manager", "reporting", "joining", "documents", "background verification", "id card",
}

IT_TERMS = {
    "vpn", "laptop", "desktop", "device", "password", "reset", "sso", "single sign-on", "mfa", "2fa",
    "authenticator", "access", "permission", "software", "install", "license", "licence", "email",
    "mailbox", "outlook", "phishing", "malware", "virus", "antivirus", "security", "backup", "wifi",
    "wi-fi", "network", "printer", "ticket", "helpdesk", "jira", "confluence", "github", "git",
    "azure", "aws", "gcp", "cloud", "database", "server", "monitor", "encryption", "usb", "mdm",
    "sla", "outage", "downtime", "vdi", "okta", "saas", "browser", "windows", "macos", "linux",
    "teams", "slack", "zoom", "sharepoint", "drive", "storage", "onboarding it", "asset",
}

OFF_TOPIC_TERMS = {
    "weather", "temperature outside", "cricket", "football", "match score", "ipl", "movie", "film",
    "song", "music", "poem", "story", "joke", "recipe", "restaurant", "horoscope", "astrology",
    "stock price", "share price", "bitcoin", "crypto", "election", "president", "prime minister",
    "capital of", "translate", "homework", "essay", "dating", "girlfriend", "boyfriend", "medical advice",
    "legal advice", "doctor", "medicine", "flight", "hotel", "travel booking", "visa application",
    "python script", "write code", "leetcode", "interview question",
}

_EMPLOYEE_ID = re.compile(r"\bE\d{3}\b", re.IGNORECASE)


@dataclass
class ScopeVerdict:
    in_scope: bool
    category: str  # hr | it | employee | out_of_scope | unknown
    reason: str

    def as_dict(self) -> dict:
        return {"in_scope": self.in_scope, "category": self.category, "reason": self.reason}


def _hits(text: str, vocabulary: set[str]) -> list[str]:
    lowered = text.lower()
    return [term for term in vocabulary if term in lowered]


def heuristic_scope(text: str) -> ScopeVerdict:
    """Cheap first pass. Returns `unknown` rather than guessing when unsure."""
    text = (text or "").strip()
    if not text:
        return ScopeVerdict(False, "out_of_scope", "empty question")

    hr_hits = _hits(text, HR_TERMS)
    it_hits = _hits(text, IT_TERMS)
    off_hits = _hits(text, OFF_TOPIC_TERMS)
    mentions_employee = bool(_EMPLOYEE_ID.search(text))

    if mentions_employee and (hr_hits or it_hits or re.search(r"\bleave|ticket|balance\b", text, re.I)):
        return ScopeVerdict(True, "employee", "employee record question")
    if off_hits and not hr_hits and not it_hits:
        return ScopeVerdict(False, "out_of_scope", f"off-topic terms: {', '.join(off_hits[:3])}")
    if hr_hits and it_hits:
        return ScopeVerdict(True, "hr" if len(hr_hits) >= len(it_hits) else "it", "HR and IT terms")
    if hr_hits:
        return ScopeVerdict(True, "hr", f"HR terms: {', '.join(hr_hits[:3])}")
    if it_hits:
        return ScopeVerdict(True, "it", f"IT terms: {', '.join(it_hits[:3])}")
    return ScopeVerdict(True, "unknown", "no domain terms found; deferring to the router")
