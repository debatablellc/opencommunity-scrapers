"""
extract/extractors/cases.py
----------------------------
CaseExtractor: extract planning/zoning case records from agenda packets.

Parses structured case data and tags each case with relevant topic signals
(data-center, moratorium, rezoning, special-use, variance, etc.).
"""
from __future__ import annotations
import re

_CASE_RE = re.compile(
    r"Case\s+#?(\d{2}-\d{4})[^\n]*\n"
    r"(?:Applicant:\s*([^\n]+)\n)?"
    r"(?:Property Address:\s*([^\n]+)\n)?"
    r"(?:Parcel Number:\s*([^\n]+)\n)?"
    r"(?:Requested Action:\s*((?:[^\n]+\n?){1,4}))?",
    re.IGNORECASE,
)

# Maps keyword lists to topic tags
_TOPIC_KEYWORDS: list[tuple[list[str], str]] = [
    (["data center", "data centre", "computing campus", "server farm",
      "colocation", "co-location", "hyperscale", "crypto mining",
      "bitcoin mining", "cloud infrastructure", "digital infrastructure"], "data-center"),
    (["moratorium", "temporary ban", "study period"], "moratorium"),
    (["rezone", "rezoning", "zoning amendment", "zoning ordinance"], "rezoning"),
    (["special use", "special land use", "conditional use"], "special-use"),
    (["site plan", "pud", "planned unit"], "site-plan"),
    (["variance", "appeal"], "variance"),
    (["pfas", "contamina", "environmental"], "environment"),
    (["tax abatement", "personal property tax", "industrial facilities exemption",
      "tax incentive", "tax capture", "pilot agreement",
      "payment in lieu of taxes", "tif ", "opportunity zone"], "tax-abatement"),
    (["megawatt", " mw ", "substation", "utility upgrade", "power demand",
      "renewable energy", "clean energy"], "energy"),
    (["solar", "photovoltaic", "pv panel", "solar array"], "solar"),
    (["affordable housing", "low-income housing", "workforce housing",
      "inclusionary housing"], "housing"),
]


class CaseExtractor:
    def extract(self, text: str) -> list[dict]:
        """Return list of case records with topic tags."""
        cases = []
        for m in _CASE_RE.finditer(text):
            action = (m.group(5) or "").replace("\n", " ").strip()
            case = {
                "case_number": m.group(1),
                "applicant":   (m.group(2) or "").strip() or None,
                "address":     (m.group(3) or "").strip() or None,
                "parcel":      (m.group(4) or "").strip() or None,
                "requested_action": action or None,
                "topics": [],
            }
            if action:
                action_lower = action.lower()
                for keywords, tag in _TOPIC_KEYWORDS:
                    if any(kw in action_lower for kw in keywords):
                        case["topics"].append(tag)
            cases.append(case)
        return cases
