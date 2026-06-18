"""
extract/extractors/comments.py
-------------------------------
PublicCommentExtractor: extract named public commenters from minutes text.
CommentSentimentAnalyzer: aggregate comment list into a sentiment summary.

Default patterns target Robert's Rules–style municipal minutes:
  "Perry Beachum, who resides at 924 Riverside, spoke and congratulated…"
  "Bruce Matthews, who lives in Vergennes Township, thanked the Council…"

For large-city formats (NYC Council testimony, LA board public comment),
subclass PublicCommentExtractor and override _extract_primary / _extract_fallback.
"""
from __future__ import annotations
import re


class PublicCommentExtractor:
    # "Name, who resides at Address, [verb]…"
    _PRIMARY_RE = re.compile(
        r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)"
        r",\s+who\s+(?:resides?\s+at|lives?\s+(?:at|in))\s+"
        r"(\d+\s+[A-Za-z0-9. ]{2,50}?)"
        r"(?:,|\s*(?:spoke|stated|said|commented|noted|addressed|"
        r"thanked|believes?|views?|suggested|asked|presented|expressed|appeared))",
        re.IGNORECASE,
    )
    # Fallback: "Name, 123 Main St, spoke…" on a single line
    _FALLBACK_RE = re.compile(
        r"^([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+),?\s+"
        r"(\d+\s+(?:[A-Za-z]+\s+){1,4}"
        r"(?:St|Ave|Rd|Blvd|Dr|Ln|Ct|Way|Pl|Cir|Trail|Ter|Loop)\.?)"
        r".*?(?:spoke|stated|addressed|appeared|commented|noted)",
        re.IGNORECASE,
    )

    def extract(self, text: str) -> list[dict]:
        comments = self._extract_primary(text)
        if not comments:
            comments = self._extract_fallback(text)
        return comments

    def _extract_primary(self, text: str) -> list[dict]:
        comments = []
        seen: set[str] = set()
        for m in self._PRIMARY_RE.finditer(text):
            name = m.group(1).strip()
            addr = m.group(2).strip().rstrip(",")
            if name in seen:
                continue
            seen.add(name)
            end = m.end()
            sentence_end = text.find("\n", end)
            topic = text[end:sentence_end if sentence_end > 0 else end + 200].strip()
            topic = re.sub(r"^[,\s]+", "", topic)[:200]
            comments.append({"name": name, "address": addr, "topic": topic or None})
        return comments

    def _extract_fallback(self, text: str) -> list[dict]:
        comments = []
        seen: set[str] = set()
        for line in text.split("\n"):
            line = line.strip()
            if len(line) < 20:
                continue
            m = self._FALLBACK_RE.match(line)
            if m:
                name = m.group(1)
                addr = m.group(2).strip()
                if name not in seen:
                    seen.add(name)
                    comments.append({"name": name, "address": addr, "topic": None})
        return comments


_FAVOR_RE = re.compile(
    r"\b(?:support|in favor|favor|appreciate|agree|endorse|thank|glad|"
    r"pleased|welcome|positive|benefit|great|good|excellent|approve)\b",
    re.IGNORECASE,
)
_OPPOSE_RE = re.compile(
    r"\b(?:oppos|against|concern|object|disagree|not support|worried|worry|"
    r"fear|danger|impact|problem|issue|traffic|noise|safety|flood|drain|"
    r"value|property value|too many|too much|too large|too tall|too close|"
    r"incompatible|inappropriate|should not|should be denied)\b",
    re.IGNORECASE,
)


class CommentSentimentAnalyzer:
    def analyze(self, comments: list[dict]) -> dict:
        """Return {count, in_favor, opposed, neutral, highlights}."""
        if not comments:
            return {}
        sentiments = [self._sentiment(c.get("topic") or "") for c in comments]
        highlights: list[dict] = []
        opp = fav = 0
        for c, s in zip(comments, sentiments):
            topic = (c.get("topic") or "").strip()
            if not topic:
                continue
            if s == "opposed" and opp < 2:
                highlights.append({"name": c["name"], "topic": topic[:120], "sentiment": s})
                opp += 1
            elif s == "support" and fav < 1:
                highlights.append({"name": c["name"], "topic": topic[:120], "sentiment": s})
                fav += 1
            if len(highlights) >= 3:
                break
        return {
            "count":     len(comments),
            "in_favor":  sentiments.count("support"),
            "opposed":   sentiments.count("opposed"),
            "neutral":   sentiments.count("neutral"),
            "highlights": highlights,
        }

    def _sentiment(self, topic: str) -> str:
        has_favor  = bool(_FAVOR_RE.search(topic))
        has_oppose = bool(_OPPOSE_RE.search(topic))
        if has_oppose and not has_favor:
            return "opposed"
        if has_favor and not has_oppose:
            return "support"
        return "neutral"
