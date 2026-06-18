"""
extract/extractors/tags.py
---------------------------
FullTextTagger: derive topic tags from full PDF body text.

Complements normalize/tagger.py (which tags from title/body_name metadata)
with tags derived from the actual content of the document — useful for
catching topics mentioned in the body but not the title.
"""
from __future__ import annotations
import re

# (tag, [keyword patterns matched against full text, lowercase])
_PATTERNS: list[tuple[str, list[str]]] = [
    ("data-center", [
        "data center", "data centre", "computing campus", "server farm",
        "colocation", "co-location", "hyperscale", "crypto mining",
        "cryptocurrency mining", "bitcoin mining", "cloud computing facility",
        "digital infrastructure", "cloud infrastructure",
    ]),
    ("ai", [
        "artificial intelligence", "machine learning", "large language model",
        "generative ai", "chatgpt", "openai", r"\bai policy\b",
        r"\bai use policy\b", r"\bai tools?\b", "ai in the classroom",
        "ai workforce", "ai governance", "ai regulation",
    ]),
    ("broadband", [
        r"\bbroadband\b", "fiber internet", "internet infrastructure",
        "digital divide", "high-speed internet", r"\bfixed wireless\b",
    ]),
    ("moratorium", [r"\bmoratorium\b", "temporary ban", "study period"]),
    ("tax-abatement", [
        "tax abatement", "industrial facilities exemption",
        "tax incentive", "tax capture", "tax increment financing",
        "pilot agreement", "payment in lieu of taxes",
        "opportunity zone", "enterprise zone",
    ]),
    ("energy", [
        r"\bmegawatt\b", r"\bsubstation\b", "electrical capacity",
        "power demand", "utility upgrade", "power grid",
        "renewable energy", "clean energy", "power purchase agreement",
    ]),
    ("housing", [
        "affordable housing", "workforce housing", "residential development",
        "apartment complex", "housing units", "low-income housing",
        "accessory dwelling", r"\bADU\b", "housing element", r"\bRHNA\b",
        "transit-oriented development",
    ]),
    ("homelessness", [
        "homeless encampment", "unsheltered", "point-in-time count",
        "safe parking", "safe sleep", "navigation center",
        "permanent supportive housing", "emergency shelter",
    ]),
    ("police-accountability", [
        "consent decree", "use of force policy", "civilian oversight",
        "police reform", "civilian complaint", r"\bCPRA\b",
    ]),
    ("rent-control", [
        "rent control", "rent stabilization", "rent cap",
        "just cause eviction", "eviction moratorium", "rent board",
    ]),
    ("immigration", [
        "sanctuary city", "ice detainer", "ice cooperation",
        "immigrant services", "immigration enforcement", "migrant shelter",
    ]),
    ("environment", [
        r"\bpfas\b", r"\bcontamination\b", "wetland mitigation",
        r"\bstormwater\b", "environmental impact", r"\bgroundwater\b",
        r"\bclimate\b",
    ]),
    ("budget", [
        r"\bmillage\b", "general fund", "capital improvement plan",
        "fiscal year budget", r"\bappropriation\b",
    ]),
    ("public-safety", [
        "police department", "fire department", "emergency services",
        "public safety", "law enforcement",
    ]),
    ("solar", [
        r"\bsolar\b", "photovoltaic", r"\bpv panel\b", "solar farm", "solar array",
    ]),
    ("warehouse", [
        "warehouse", "fulfillment center", "distribution center",
        "logistics park", "loading dock", "truck terminal",
    ]),
]


class FullTextTagger:
    def extract(self, text: str) -> list[str]:
        """Return sorted list of topic tags triggered by full document text."""
        tags: set[str] = set()
        text_lower = text.lower()
        for tag, patterns in _PATTERNS:
            for p in patterns:
                if re.search(p, text_lower):
                    tags.add(tag)
                    break
        return sorted(tags)
