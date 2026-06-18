"""extract/extractors/finance.py — extract financial figures with context."""
from __future__ import annotations
import re

_DOLLAR_RE = re.compile(
    r"\$[\d,]+(?:\.\d+)?\s*(?:million|billion|thousand|M|B|K)?"
    r"|[\d,]+(?:\.\d+)?\s*(?:million|billion)\s+dollars?",
    re.IGNORECASE,
)


class DollarAmountExtractor:
    def extract(self, text: str) -> list[dict]:
        """Return up to 20 unique dollar amounts with ~120-char context window."""
        results: list[dict] = []
        seen: set[str] = set()
        for m in _DOLLAR_RE.finditer(text):
            amount = m.group(0).strip()
            if amount in seen:
                continue
            seen.add(amount)
            start = max(0, m.start() - 60)
            end   = min(len(text), m.end() + 60)
            context = text[start:end].replace("\n", " ").strip()
            results.append({"amount": amount, "context": context})
            if len(results) >= 20:
                break
        return results
