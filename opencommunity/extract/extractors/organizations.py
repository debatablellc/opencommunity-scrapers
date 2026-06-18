"""extract/extractors/organizations.py — extract company/org names via suffix pattern."""
from __future__ import annotations
import re

_ORG_SUFFIX_RE = re.compile(
    r"\b([A-Z][a-zA-Z&.,\-]{1,30}(?:\s+[A-Z][a-zA-Z&.,\-]{1,30}){0,4})\s+"
    r"(?:LLC|L\.L\.C\.|Inc\.?|Corp\.?|Company|Co\.|Association|"
    r"Energy|Electric|Power|Networks?|Communications?|Wireless|Solar|"
    r"Development|Properties|Investments?|Holdings?|Ventures?|Group|Partners?)\b"
)
_GENERIC_RE = re.compile(
    r"^(?:City|Township|County|Village|State|Federal|Board|"
    r"Commission|Committee|Department|Office|District)\b",
    re.IGNORECASE,
)


class NamedOrgExtractor:
    def extract(self, text: str, n: int = 10) -> list[str]:
        """Return the N most-mentioned org names found via suffix matching."""
        counts: dict[str, int] = {}
        for m in _ORG_SUFFIX_RE.finditer(text):
            name = m.group(0).strip()
            if _GENERIC_RE.match(name) or len(name) < 5:
                continue
            counts[name] = counts.get(name, 0) + 1
        return [k for k, _ in sorted(counts.items(), key=lambda x: -x[1])][:n]
