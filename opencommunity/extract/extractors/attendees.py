"""extract/extractors/attendees.py — extract officials present at a meeting."""
from __future__ import annotations
import re

_PRESENT_RE = re.compile(
    r"(?:PRESENT|MEMBERS PRESENT|IN ATTENDANCE)[:\s]+"
    r"((?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+(?:\s*,\s*|\s*;\s*|\s+and\s+))+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)",
    re.IGNORECASE,
)


class AttendeeExtractor:
    def extract(self, text: str) -> list[dict]:
        """Return list of {name, role} for officials listed as present."""
        m = _PRESENT_RE.search(text)
        if not m:
            return []
        attendees = []
        for raw in re.split(r"[,;]|\s+and\s+", m.group(1)):
            raw = raw.strip()
            if not raw or len(raw) < 4:
                continue
            role_m = re.search(r"\(([^)]+)\)", raw)
            role = role_m.group(1).strip() if role_m else None
            name = re.sub(r"\s*\([^)]+\)", "", raw).strip()
            if name:
                attendees.append({"name": name, "role": role})
        return attendees
