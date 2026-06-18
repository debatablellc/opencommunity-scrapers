"""extract/extractors/summary.py — TF-IDF extractive meeting summary (requires scikit-learn)."""
from __future__ import annotations
import re

_BOILERPLATE_RE = re.compile(
    r"(?:call to order|roll call|pledge of allegiance|"
    r"approval of (?:the )?(?:agenda|minutes)|"
    r"next (?:regular )?meeting|meeting (?:was )?adjourned|"
    r"there being no further|open to the public|"
    r"meeting was called to order|public notice)",
    re.IGNORECASE,
)
_BILLING_RE = re.compile(
    r"^\s*\d{3,}-\d{3,}|ACCT\s*#|INVOICE\s*#|\bPO\s*#\s*\d"
    r"|\bVENDOR\b.*\d{4}|^\s*\d+\s+\d{3,}-\d{3,}|^\s*\$[\d,]+\.\d{2}\s*$",
    re.IGNORECASE | re.MULTILINE,
)


class MeetingSummaryGenerator:
    def generate(self, text: str, record: dict, extracted: dict) -> str:
        """Return a 1–3 sentence extractive summary. Falls back to header only."""
        body   = record.get("body_name", "Meeting")
        date   = (record.get("meeting_date") or "")[:10]
        header = f"{body}" + (f" — {date}" if date else "")

        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
        except ImportError:
            return header

        sentences = [
            s.strip()
            for s in re.split(r"(?<=[.!?])\s+|\n", text)
            if len(s.strip()) > 40
        ]
        if not sentences:
            return header

        cap = max(40, len(sentences) * 2 // 5) if len(sentences) > 80 else len(sentences)
        filtered = [
            s for s in sentences[:cap]
            if not _BOILERPLATE_RE.search(s) and not _BILLING_RE.search(s)
        ]
        if not filtered:
            filtered = sentences[:15]
        if len(filtered) < 2:
            return (header + ". " + (filtered[0][:300] if filtered else "")).strip()

        try:
            vec = TfidfVectorizer(stop_words="english", max_features=300, sublinear_tf=True)
            tfidf = vec.fit_transform(filtered)
            scores = tfidf.mean(axis=1).A1
            top_idx = sorted(
                sorted(range(len(filtered)), key=lambda i: scores[i], reverse=True)[:3]
            )
            return (header + ". " + " ".join(filtered[i] for i in top_idx)[:500]).strip()
        except Exception:
            return header
