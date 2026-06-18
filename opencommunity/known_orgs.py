"""
normalize/known_orgs.py
-----------------------
Named-actor enrichment for org names extracted from government meeting documents.

Architecture
------------
NATIONAL_ORGS  — orgs that appear in all 50 states: hyperscale operators, major
                 commercial RE brokers, national ISPs, federal agencies, edtech.
                 Defined here as a dict so imports stay fast.

normalize/orgs/{state}.yaml  — state-specific actors: local utilities, state
                 agencies, regional employers/developers. Contributors add their
                 state's key players here without touching Python.

Usage
-----
    from opencommunity.known_orgs import enrich_named_orgs
    enriched = enrich_named_orgs(names, state="ca")   # national + CA orgs
    enriched = enrich_named_orgs(names)                # national only

Matching
--------
Multi-word keys use substring matching.
Single-word keys use word-boundary matching to avoid false positives
(e.g., the key "google" won't match "googleable" or part of a compound).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# National org registry — orgs that appear across all 50 states
# ---------------------------------------------------------------------------
NATIONAL_ORGS: dict[str, dict] = {

    # ── Hyperscale data center operators ─────────────────────────────────────
    "amazon data services":  {"label": "Amazon AWS data center subsidiary", "type": "data-center-operator", "signal": "data-center"},
    "amazon web services":   {"label": "Amazon cloud/data center division", "type": "data-center-operator", "signal": "data-center"},
    "amazon":                {"label": "data center developer (Amazon AWS)", "type": "data-center-operator", "signal": "data-center"},
    "microsoft":             {"label": "data center & AI cloud developer", "type": "data-center-operator", "signal": "data-center"},
    "meta platforms":        {"label": "data center developer (Meta/Facebook)", "type": "data-center-operator", "signal": "data-center"},
    "google":                {"label": "data center & AI cloud developer", "type": "data-center-operator", "signal": "data-center"},
    "apple inc":             {"label": "data center developer (Apple)", "type": "data-center-operator", "signal": "data-center"},
    "nvidia":                {"label": "AI chip maker / data center infrastructure", "type": "data-center-operator", "signal": "data-center"},
    "coreweave":             {"label": "AI cloud & data center operator", "type": "data-center-operator", "signal": "data-center"},
    "equinix":               {"label": "data center colocation operator", "type": "data-center-operator", "signal": "data-center"},
    "digital realty":        {"label": "data center REIT operator", "type": "data-center-operator", "signal": "data-center"},
    "iron mountain":         {"label": "data center & records storage operator", "type": "data-center-operator", "signal": "data-center"},
    "mastercard":            {"label": "financial tech / data center operator", "type": "data-center-operator", "signal": "data-center"},
    "flexential":            {"label": "data center colocation operator", "type": "data-center-operator", "signal": "data-center"},
    "vantage data":          {"label": "hyperscale data center developer", "type": "data-center-operator", "signal": "data-center"},
    "qts realty":            {"label": "data center REIT", "type": "data-center-operator", "signal": "data-center"},
    "cyrusone":              {"label": "data center REIT operator", "type": "data-center-operator", "signal": "data-center"},
    "compass datacenters":   {"label": "hyperscale data center developer", "type": "data-center-operator", "signal": "data-center"},

    # ── Commercial real estate / site selectors ───────────────────────────────
    # These brokers surface BEFORE a deal is public — high signal value.
    "jones lang lasalle":    {"label": "JLL — commercial RE; major data-center site-selection practice", "type": "site-selector", "signal": "data-center"},
    "jll":                   {"label": "JLL — commercial RE; major data-center site-selection practice", "type": "site-selector", "signal": "data-center"},
    "cbre":                  {"label": "CBRE — commercial RE; data-center site-selection practice", "type": "site-selector", "signal": "data-center"},
    "cushman":               {"label": "Cushman & Wakefield — commercial RE broker", "type": "site-selector", "signal": "development"},
    "colliers":              {"label": "Colliers — commercial RE broker", "type": "site-selector", "signal": "development"},
    "newmark":               {"label": "Newmark — commercial RE broker", "type": "site-selector", "signal": "development"},
    "avison young":          {"label": "Avison Young — commercial RE broker", "type": "site-selector", "signal": "development"},

    # ── National ISPs / telecoms ──────────────────────────────────────────────
    "charter communications": {"label": "Charter/Spectrum — national cable & internet provider", "type": "isp", "signal": "broadband"},
    "comcast":                {"label": "Comcast/Xfinity — national cable & internet provider", "type": "isp", "signal": "broadband"},
    "at&t":                   {"label": "AT&T — national telecom & internet provider", "type": "isp", "signal": "broadband"},
    "frontier communications":{"label": "Frontier — broadband/telecom provider", "type": "isp", "signal": "broadband"},
    "lumen":                  {"label": "Lumen Technologies — national fiber network provider", "type": "isp", "signal": "broadband"},
    "verizon":                {"label": "Verizon — national telecom & internet provider", "type": "isp", "signal": "broadband"},
    "t-mobile":               {"label": "T-Mobile — national wireless provider", "type": "isp", "signal": "broadband"},

    # ── Federal agencies (appear in local docs everywhere) ───────────────────
    "us army corps":          {"label": "US Army Corps of Engineers — wetland/waterway permits", "type": "federal-agency", "signal": "environment"},
    "environmental protection agency": {"label": "US EPA — environmental regulator", "type": "federal-agency", "signal": "environment"},
    "hud":                    {"label": "US Dept. of Housing and Urban Development", "type": "federal-agency", "signal": "housing"},
    "department of housing":  {"label": "HUD — federal housing programs", "type": "federal-agency", "signal": "housing"},
    "fema":                   {"label": "FEMA — disaster relief & flood insurance", "type": "federal-agency", "signal": "environment"},

    # ── AI / EdTech (school board docs, AI policy) ──────────────────────────
    "openai":                 {"label": "OpenAI — maker of ChatGPT (AI policy context)", "type": "tech-company", "signal": "ai"},
    "anthropic":              {"label": "Anthropic — AI safety company", "type": "tech-company", "signal": "ai"},
    "khan academy":           {"label": "Khan Academy — AI tutoring tools in schools", "type": "edtech", "signal": "ai"},
    "renaissance learning":   {"label": "Renaissance — school assessment & AI tools", "type": "edtech", "signal": "ai"},
    "turnitin":               {"label": "Turnitin — AI detection & academic integrity", "type": "edtech", "signal": "ai"},
    "powerschool":            {"label": "PowerSchool — student information system", "type": "edtech", "signal": "ai"},
    "instructure":            {"label": "Instructure/Canvas — learning management system", "type": "edtech", "signal": "ai"},
    "clever":                 {"label": "Clever — school identity/SSO platform", "type": "edtech", "signal": "ai"},
}

# ---------------------------------------------------------------------------
# State-specific org loader
# ---------------------------------------------------------------------------
_ORG_DIR = Path(__file__).parent / "orgs"


def load_state_orgs(state: str) -> dict[str, dict]:
    """Load state-specific org registry from normalize/orgs/{state}.yaml."""
    path = _ORG_DIR / f"{state}.yaml"
    if not path.exists():
        return {}
    try:
        import yaml
        data = yaml.safe_load(path.read_text()) or {}
        return {k.lower(): v for k, v in (data.get("orgs") or {}).items()}
    except Exception:
        return {}


def _matches(name_lower: str, key: str) -> bool:
    """Word-boundary-aware match. Multi-word keys: substring. Single-word: \b."""
    if " " in key:
        return key in name_lower
    return bool(re.search(r"\b" + re.escape(key) + r"\b", name_lower))


def enrich_named_orgs(names: list[str], state: Optional[str] = None) -> list[dict]:
    """Match raw extracted org names against national + optional state-specific lookup.

    Returns a list of dicts. Recognized names get label/type/signal fields.
    Unrecognized names pass through as {name: ...}.
    Known actors are sorted first.
    """
    # Merge: national base + state-specific overrides (state can add or replace entries)
    orgs: dict[str, dict] = {**NATIONAL_ORGS}
    if state:
        orgs.update(load_state_orgs(state))

    # Longer/more-specific keys take priority
    sorted_keys = sorted(orgs.keys(), key=len, reverse=True)

    enriched: list[dict] = []
    for name in names:
        name_lower = name.lower()
        match = None
        for key in sorted_keys:
            if _matches(name_lower, key):
                match = orgs[key]
                break
        if match:
            enriched.append({"name": name, **match})
        else:
            enriched.append({"name": name})

    # Known actors first (they have a "label" key), then unknowns
    name_index = {n: i for i, n in enumerate(names)}
    enriched.sort(key=lambda x: (0 if "label" in x else 1, name_index.get(x["name"], 0)))
    return enriched
