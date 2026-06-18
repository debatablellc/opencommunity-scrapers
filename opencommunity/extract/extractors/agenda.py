"""extract/extractors/agenda.py — extract numbered agenda items from meeting documents."""
from __future__ import annotations
import re

_AGENDA_ITEM_RE = re.compile(
    r"^(?:\s*)(?:ARTICLE\s+(\d+)|(\d+|[A-Z])[.\):]|\bItem\s+(\d+)[:\.])"
    r"[.\s]+(.+)$",
    re.MULTILINE,
)


class AgendaItemExtractor:
    def extract(self, text: str) -> list[dict]:
        """Return up to 50 {section, number, item} agenda items."""
        items = []
        current_section = None
        for line in text.split("\n"):
            line = line.strip()
            if not line:
                continue
            if re.match(r"^[A-Z][A-Z\s\-&]{4,49}$", line):
                current_section = line.title()
                continue
            m = _AGENDA_ITEM_RE.match(line)
            if m:
                number = m.group(1) or m.group(2) or m.group(3) or ""
                item_text = (m.group(4) or "").strip()
                if item_text:
                    items.append({"section": current_section, "number": number, "item": item_text})
        return items[:50]
