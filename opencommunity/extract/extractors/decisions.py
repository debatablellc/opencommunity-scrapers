"""extract/extractors/decisions.py — formal decisions and ordinance/resolution numbers."""
from __future__ import annotations
import re

_RESOLUTION_RE = re.compile(
    r"(?:Resolution|Ordinance|Order)\s+"
    r"(?:No\.?|Number|#)?\s*"
    r"(\d{4}[-–]\d+|\d+[-–]\d{4}|\d{4}-[A-Z]-\d+)",
    re.IGNORECASE,
)

_OUTCOME_VERBS = (
    "approved", "denied", "tabled", "authorized", "adopted",
    "rejected", "accepted", "rescinded", "awarded", "amended",
)
_DECISION_RE = re.compile(
    r"\b(" + "|".join(_OUTCOME_VERBS) + r")\s+"
    r"(?:the\s+|a\s+|an\s+)?"
    r"([A-Z][^.\n]{15,120}?)(?=[.;\n]|$)",
    re.IGNORECASE | re.MULTILINE,
)


class ResolutionExtractor:
    def extract(self, text: str) -> list[str]:
        """Return deduplicated list of resolution/ordinance reference numbers."""
        return list(dict.fromkeys(m.group(1) for m in _RESOLUTION_RE.finditer(text)))


class ActionItemExtractor:
    def extract(self, text: str) -> list[dict]:
        """Return up to 20 formal decisions {action, subject}."""
        items: list[dict] = []
        seen: set[str] = set()
        for m in _DECISION_RE.finditer(text):
            action  = m.group(1).strip().title()
            subject = m.group(2).strip()
            key     = subject[:40].lower()
            if key in seen:
                continue
            seen.add(key)
            items.append({"action": action, "subject": subject[:120]})
            if len(items) >= 20:
                break
        return items
