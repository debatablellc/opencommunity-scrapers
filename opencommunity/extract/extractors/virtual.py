"""extract/extractors/virtual.py — extract virtual meeting join URLs."""
from __future__ import annotations
import re
from typing import Optional

_VIRTUAL_URL_RE = re.compile(
    r"https?://"
    r"(?:"
    r"[\w-]+\.zoom\.us/[jw]/\d[\w?=&%-]*"
    r"|teams\.microsoft\.com/l/meetup-join/[^\s]+"
    r"|[\w-]+\.webex\.com/[^\s]+"
    r"|meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}"
    r"|youtube\.com/live/[^\s]+"
    r"|youtu\.be/[^\s]+"
    r")",
    re.IGNORECASE,
)


class VirtualURLExtractor:
    def extract(self, text: str) -> Optional[str]:
        """Return the first virtual meeting join URL found, or None."""
        m = _VIRTUAL_URL_RE.search(text)
        return m.group(0).rstrip(".,;)>\"'") if m else None
