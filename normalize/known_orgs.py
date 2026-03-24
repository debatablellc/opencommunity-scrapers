"""
normalize/known_orgs.py
-----------------------
Curated lookup table of significant actors that appear in West Michigan
government meeting documents. Maps normalized name fragments to context
labels and topic signals.

Used by extract/pdf_extract.py to enrich raw extracted org names with
story context — turning "Jones Lang LaSalle Americas, Inc" into
"commercial real estate broker (JLL — often site-selects for hyperscale
data centers)" with signal="data-center".

These are the names that, when they appear in a planning packet, tell you
something is happening before the press release goes out.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Known actor registry
# Each key is a lowercase fragment that may appear inside the extracted name.
# Longer/more-specific keys take priority (matched in order of key length desc).
# ---------------------------------------------------------------------------
KNOWN_ORGS: dict[str, dict] = {
    # ── Data center operators & hyperscale developers ────────────────────────
    "amazon data services":    {"label": "Amazon AWS data center subsidiary", "type": "data-center-operator", "signal": "data-center"},
    "amazon web services":     {"label": "Amazon cloud/data center division", "type": "data-center-operator", "signal": "data-center"},
    "amazon":                  {"label": "data center developer (Amazon AWS)", "type": "data-center-operator", "signal": "data-center"},
    "microsoft":               {"label": "data center & AI cloud developer", "type": "data-center-operator", "signal": "data-center"},
    "meta platforms":          {"label": "data center developer (Meta/Facebook)", "type": "data-center-operator", "signal": "data-center"},
    "google":                  {"label": "data center & AI cloud developer", "type": "data-center-operator", "signal": "data-center"},
    "apple":                   {"label": "data center developer", "type": "data-center-operator", "signal": "data-center"},
    "nvidia":                  {"label": "AI chip maker / data center infrastructure", "type": "data-center-operator", "signal": "data-center"},
    "coreweave":               {"label": "AI cloud & data center operator", "type": "data-center-operator", "signal": "data-center"},
    "equinix":                 {"label": "data center colocation operator", "type": "data-center-operator", "signal": "data-center"},
    "digital realty":          {"label": "data center REIT operator", "type": "data-center-operator", "signal": "data-center"},
    "iron mountain":           {"label": "data center & records storage operator", "type": "data-center-operator", "signal": "data-center"},
    "switch":                  {"label": "data center operator (Nevada/Michigan presence)", "type": "data-center-operator", "signal": "data-center"},
    "mastercard":              {"label": "financial tech / data center operator", "type": "data-center-operator", "signal": "data-center"},
    "flexential":              {"label": "data center colocation operator", "type": "data-center-operator", "signal": "data-center"},
    "vantage data":            {"label": "hyperscale data center developer", "type": "data-center-operator", "signal": "data-center"},
    "qts realty":              {"label": "data center REIT", "type": "data-center-operator", "signal": "data-center"},

    # ── Commercial real estate / site selection ───────────────────────────────
    # These brokers appear BEFORE a data center deal is public knowledge.
    # JLL and CBRE specifically have dedicated data center practice groups.
    "jones lang lasalle":      {"label": "JLL — commercial RE broker; data center site-selection practice", "type": "site-selector", "signal": "data-center"},
    "jll":                     {"label": "JLL — commercial RE broker; data center site-selection practice", "type": "site-selector", "signal": "data-center"},
    "cbre":                    {"label": "CBRE — commercial RE broker; data center site-selection practice", "type": "site-selector", "signal": "data-center"},
    "cushman":                 {"label": "Cushman & Wakefield — commercial RE broker", "type": "site-selector", "signal": "development"},
    "colliers":                {"label": "Colliers — commercial RE broker", "type": "site-selector", "signal": "development"},
    "newmark":                 {"label": "Newmark — commercial RE broker", "type": "site-selector", "signal": "development"},
    "avison young":            {"label": "Avison Young — commercial RE broker", "type": "site-selector", "signal": "development"},
    "lee & associates":        {"label": "Lee & Associates — commercial RE broker", "type": "site-selector", "signal": "development"},

    # ── Michigan / West Michigan utilities ────────────────────────────────────
    # Power capacity upgrades are a reliable early signal of data center interest.
    "consumers energy":        {"label": "Michigan electric & gas utility", "type": "utility", "signal": "energy"},
    "dte energy":              {"label": "Michigan electric & gas utility", "type": "utility", "signal": "energy"},
    "dte electric":            {"label": "Michigan electric utility (DTE)", "type": "utility", "signal": "energy"},
    "indiana michigan power":  {"label": "AEP subsidiary serving SW Michigan", "type": "utility", "signal": "energy"},
    "midwest energy":          {"label": "Michigan electric cooperative", "type": "utility", "signal": "energy"},
    "wolverine power":         {"label": "Michigan electric cooperative", "type": "utility", "signal": "energy"},
    "great lakes energy":      {"label": "Michigan electric cooperative (rural)", "type": "utility", "signal": "energy"},

    # ── Broadband / ISP ───────────────────────────────────────────────────────
    "charter communications":  {"label": "Charter/Spectrum — cable & internet provider", "type": "isp", "signal": "broadband"},
    "comcast":                 {"label": "Comcast/Xfinity — cable & internet provider", "type": "isp", "signal": "broadband"},
    "at&t":                    {"label": "AT&T — telecom & internet provider", "type": "isp", "signal": "broadband"},
    "frontier communications": {"label": "Frontier — telecom/broadband provider", "type": "isp", "signal": "broadband"},
    "wightman":                {"label": "Wightman — West Michigan fiber ISP", "type": "isp", "signal": "broadband"},
    "merit network":           {"label": "Merit Network — Michigan research & education network", "type": "isp", "signal": "broadband"},
    "lumen":                   {"label": "Lumen Technologies — fiber network provider", "type": "isp", "signal": "broadband"},
    "zito media":              {"label": "Zito Media — rural cable/internet provider", "type": "isp", "signal": "broadband"},

    # ── State economic development / incentive agencies ───────────────────────
    "michigan economic development":    {"label": "MEDC — state economic development agency (administers tax incentives)", "type": "state-agency", "signal": "tax-abatement"},
    "michigan strategic fund":          {"label": "Michigan Strategic Fund — state incentive vehicle", "type": "state-agency", "signal": "tax-abatement"},
    "medc":                             {"label": "MEDC — Michigan Economic Development Corporation", "type": "state-agency", "signal": "tax-abatement"},
    "right place":                      {"label": "The Right Place — West Michigan economic development org", "type": "econ-dev", "signal": "development"},
    "grand rapids economic development":{"label": "Grand Rapids economic development office", "type": "econ-dev", "signal": "development"},

    # ── AI / EdTech companies (appearing in school board docs) ────────────────
    "openai":                  {"label": "OpenAI — maker of ChatGPT (AI policy context)", "type": "tech-company", "signal": "ai"},
    "anthropic":               {"label": "Anthropic — AI safety company", "type": "tech-company", "signal": "ai"},
    "khan academy":            {"label": "Khan Academy — AI tutoring tools in schools", "type": "edtech", "signal": "ai"},
    "renaissance learning":    {"label": "Renaissance — school assessment & AI tools", "type": "edtech", "signal": "ai"},
    "turnitin":                {"label": "Turnitin — AI detection & academic integrity", "type": "edtech", "signal": "ai"},
    "powerschool":             {"label": "PowerSchool — student information system", "type": "edtech", "signal": "ai"},
    "instructure":             {"label": "Instructure/Canvas — learning management system", "type": "edtech", "signal": "ai"},

    # ── Environmental / regulatory agencies ──────────────────────────────────
    "egle":                    {"label": "Michigan Dept. of Environment, Great Lakes & Energy", "type": "state-agency", "signal": "environment"},
    "michigan department of environment": {"label": "Michigan EGLE — environmental regulator", "type": "state-agency", "signal": "environment"},
    "michigan dnr":            {"label": "Michigan Dept. of Natural Resources", "type": "state-agency", "signal": "environment"},
    "us army corps":           {"label": "US Army Corps of Engineers — wetland/waterway permits", "type": "federal-agency", "signal": "environment"},

    # ── Known West Michigan developers & contractors ──────────────────────────
    "rockford construction":   {"label": "West Michigan construction & development company", "type": "developer", "signal": "development"},
    "wolverine building":      {"label": "West Michigan general contractor", "type": "contractor", "signal": "development"},
    "crown enterprises":       {"label": "West Michigan commercial developer", "type": "developer", "signal": "development"},
    "portfolio west":          {"label": "West Michigan developer", "type": "developer", "signal": "development"},
    "lmb group":               {"label": "West Michigan commercial developer", "type": "developer", "signal": "development"},
    "wdi":                     {"label": "Wisinski Development Inc — West Michigan developer", "type": "developer", "signal": "development"},
    "rivertown":               {"label": "Rivertown Crossings area development (Grandville)", "type": "developer", "signal": "development"},

    # ── Known West Michigan employers / large institutions ───────────────────
    "spectrum health":         {"label": "Spectrum Health (now Corewell) — major West Michigan health system", "type": "healthcare", "signal": "development"},
    "corewell health":         {"label": "Corewell Health — West Michigan's largest employer", "type": "healthcare", "signal": "development"},
    "spartan nash":            {"label": "SpartanNash — West Michigan grocery distributor", "type": "local-business", "signal": "development"},
    "meijer":                  {"label": "Meijer — West Michigan retail chain", "type": "local-business", "signal": "development"},
    "amway":                   {"label": "Amway — Ada Township-based direct sales company", "type": "local-business", "signal": "development"},
    "alticor":                 {"label": "Alticor — Amway parent company (Ada Township)", "type": "local-business", "signal": "development"},
    "steelcase":               {"label": "Steelcase — Grand Rapids office furniture manufacturer", "type": "local-business", "signal": "development"},
    "gentex":                  {"label": "Gentex — Zeeland-based auto tech manufacturer", "type": "local-business", "signal": "development"},
    "grand valley state":      {"label": "Grand Valley State University", "type": "institution", "signal": "development"},
    "calvin university":       {"label": "Calvin University — Grand Rapids Christian university", "type": "institution", "signal": "development"},
}


def enrich_named_orgs(names: list[str]) -> list[dict]:
    """Match raw extracted org names against the known actor lookup.

    Returns a list of dicts. Recognized names include label/type/signal fields.
    Unrecognized names are passed through with just {name: ...}.
    Recognized actors are sorted first.
    """
    # Sort keys by length desc so longer/more-specific keys match first
    sorted_keys = sorted(KNOWN_ORGS.keys(), key=len, reverse=True)

    enriched: list[dict] = []
    for name in names:
        name_lower = name.lower()
        match = None
        for key in sorted_keys:
            if key in name_lower:
                match = KNOWN_ORGS[key]
                break
        if match:
            enriched.append({"name": name, **match})
        else:
            enriched.append({"name": name})

    # Known actors first (they have a "label" key), then unknowns
    enriched.sort(key=lambda x: (0 if "label" in x else 1, names.index(x["name"])))
    return enriched
