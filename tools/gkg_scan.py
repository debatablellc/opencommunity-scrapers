"""
tools/gkg_scan.py
-----------------
Governance Knowledge Graph (GKG) research scanner.

Scans OpenCommunity meeting records for documents relevant to Debatable's
Governance Knowledge Graph — the cross-jurisdictional database of policy
claims and primary-source evidence. Prioritizes documents for human review
and GKG migration.

GKG claim domains
-----------------
  noise          data-center + (noise|decibel|dbc|dba) signals
  water-use      data-center + (water|cooling|evaporative) signals
  power-grid     data-center + (utility|grid|megawatt|substation) signals
  zoning         moratorium | ordinance | setback | special-use
  governance     moratorium | resolution | bridge | extension
  community      data-center + (farmland|acres|character|greenfield)
  economic       data-center + (jobs|tax|investment|abatement)
  solar-siting   solar + (moratorium|ordinance|setback|permit)

Research tiers
--------------
  TIER 1 — Highest value. Moratorium adoption, ordinance adoption or denial,
            first application filed, site plan decision. Write a GKG migration.
  TIER 2 — Planning commission recommendation, public hearing notice, staff
            report released. Investigate; may warrant migration.
  TIER 3 — General discussion, agenda item with no expected action. Note and
            backlog.

Usage
-----
  # Scan Michigan output for GKG-relevant documents
  python -m tools.gkg_scan --segment-dir output/mi

  # Only TIER 1 items, last 90 days
  python -m tools.gkg_scan --segment-dir output/mi --since-days 90 --tier 1

  # All states, JSON output for pipeline integration
  python -m tools.gkg_scan --segment-dir output --all-states --format json

  # Specific jurisdiction
  python -m tools.gkg_scan --segment-dir output/mi --slug cascade-township-mi

  # Show only jurisdictions not yet in a known GKG coverage list
  python -m tools.gkg_scan --segment-dir output/mi --exclude-known
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# GKG claim domain signal patterns
# ---------------------------------------------------------------------------

# (domain, title_patterns, text_patterns)
# A document scores for a domain when any title_pattern OR text_pattern fires
# AND the base_signal (if any) is present.

_DATA_CENTER_SIGNAL = [
    r"data.cen(?:ter|tre)", r"server.farm", r"colocation", r"hyperscale",
    r"computing.campus", r"digital.infrastructure",
]

_MORATORIUM_SIGNAL = [
    r"moratorium", r"temporary ban", r"temporary halt",
]

_ORDINANCE_SIGNAL = [
    r"\bordinance\b", r"zoning.amendment", r"text.amendment",
    r"special.use.permit", r"\bsup\b", r"special.land.use",
]

# Maps GKG domain → (requires_base, title_or_text patterns)
_DOMAIN_SIGNALS: dict[str, tuple[list[str] | None, list[str]]] = {
    "governance": (
        None,
        _MORATORIUM_SIGNAL + [
            r"\bbridge\b.*(?:regulation|ordinance|zoning)",
            r"zoning.study", r"interim.regulations",
        ],
    ),
    "zoning": (
        # Require data-center OR moratorium OR solar/wind context — prevents
        # matching generic ordinance adoptions unrelated to energy infrastructure
        _DATA_CENTER_SIGNAL + _MORATORIUM_SIGNAL + [
            r"\bsolar\b", r"wind.energy", r"battery.energy.storage",
        ],
        _ORDINANCE_SIGNAL + [r"\bsetback\b", r"overlay.zone", r"rezoning"],
    ),
    "noise": (
        _DATA_CENTER_SIGNAL,
        [r"\bnoise\b", r"\bdecibel\b", r"\bdbc\b", r"\bdba\b", r"sound.level", r"acoust"],
    ),
    "water-use": (
        _DATA_CENTER_SIGNAL,
        [r"water.use", r"water.consum", r"cooling.tower", r"evaporative", r"closed.loop"],
    ),
    "power-grid": (
        _DATA_CENTER_SIGNAL,
        [
            r"\butility\b", r"\bgrid\b", r"\bmegawatt\b", r"\bsubstation\b",
            r"electrical.capacity", r"power.demand", r"ratepayer",
        ],
    ),
    "community-character": (
        _DATA_CENTER_SIGNAL,
        [r"farmland", r"\bacres\b", r"greenfield", r"rural", r"community.character"],
    ),
    "economic": (
        _DATA_CENTER_SIGNAL,
        [r"\bjobs?\b", r"tax.revenue", r"investment", r"economic.development", r"\bpilot\b"],
    ),
    "solar-siting": (
        [r"\bsolar\b", r"photovoltaic", r"solar.farm", r"solar.array"],
        _MORATORIUM_SIGNAL + _ORDINANCE_SIGNAL + [r"\bsetback\b", r"\bsiting\b"],
    ),
    "wind-energy": (
        [r"\bwind.energy\b", r"\bwind.turbine\b", r"\bwind.farm\b"],
        _MORATORIUM_SIGNAL + _ORDINANCE_SIGNAL,
    ),
    "battery-storage": (
        [r"battery.energy.storage", r"\bbess\b", r"energy.storage.system"],
        _MORATORIUM_SIGNAL + _ORDINANCE_SIGNAL,
    ),
}

# ---------------------------------------------------------------------------
# Tier scoring
# ---------------------------------------------------------------------------

# (tier, label, title_patterns)
_TIER_RULES: list[tuple[int, str, list[str]]] = [
    (1, "moratorium-adoption", [
        r"moratorium.*(?:data.cen|solar|wind|energy)",
        r"(?:data.cen|solar|wind|energy).*moratorium",
        r"resolution.*moratorium", r"moratorium.*resolution",
    ]),
    (1, "ordinance-adoption", [
        r"adoption.*ordinance", r"ordinance.*adoption",
        r"(?:zoning|text).amendment.*(?:adopt|approv|enact)",
    ]),
    (1, "application-decision", [
        r"site.plan.*(?:approv|deni|reject|table)",
        r"special.use.*(?:approv|deni|reject|table)",
        r"rezoning.*(?:approv|deni|reject|table)",
    ]),
    (1, "moratorium-extension", [
        r"extend.*moratorium", r"moratorium.*extend",
        r"extension.*moratorium",
    ]),
    (2, "public-hearing", [
        r"public.hearing.*(?:data.cen|ordinance|moratorium|solar|wind)",
        r"(?:data.cen|ordinance|moratorium|solar|wind).*public.hearing",
        r"notice.*(?:public.hearing|hearing.notice)",
    ]),
    (2, "staff-report", [
        r"staff.report.*(?:data.cen|solar|wind|ordinance)",
        r"planning.commission.*(?:data.cen|solar|wind|ordinance)",
        r"pc.packet", r"planning.packet",
    ]),
    (2, "first-reading", [
        r"first.read(?:ing)?.*ordinance", r"ordinance.*first.read",
    ]),
    (3, "discussion", [
        r"(?:data.cen|solar|wind|energy|moratorium)",  # catch-all for Tier 3
    ]),
]


def _match_any(patterns: list[str], text: str) -> bool:
    tl = text.lower()
    return any(re.search(p, tl) for p in patterns)


def _score_document(record: dict) -> tuple[int, str, list[str]]:
    """Return (tier, tier_label, matched_domains) for a meeting record."""
    title = record.get("title", "") or ""
    full_text = record.get("full_text", "") or ""
    # Include URL slug so filename-based docs (e.g. 26-009_Resolution_Moratorium_Data_Center.pdf)
    # are matched even when title is the same filename
    url_slug = (record.get("url", "") or "").replace("_", " ").replace("-", " ")
    combined = (title + " " + full_text + " " + url_slug).lower()

    # Domains
    matched_domains: list[str] = []
    for domain, (base_pats, signal_pats) in _DOMAIN_SIGNALS.items():
        if base_pats:
            if not _match_any(base_pats, combined):
                continue
        if _match_any(signal_pats, combined):
            matched_domains.append(domain)

    if not matched_domains:
        return 0, "", []

    # Tier (use title for tier — more reliable than full text for action type)
    for tier, label, pats in _TIER_RULES:
        if _match_any(pats, title):
            return tier, label, matched_domains

    return 3, "discussion", matched_domains


# ---------------------------------------------------------------------------
# Known GKG slugs (jurisdictions already processed into Debatable's GKG)
# ---------------------------------------------------------------------------

_KNOWN_GKG_SLUGS: set[str] = {
    "cascade-township-mi",
    "cascade-twp",
    "jamestown-township-mi",
    "gladwin-county-mi",
    "lowell-township-mi",
    "lowell-twp",
    "gaines-township-mi",
    "gaines-twp",
    "lenox-township-mi",
    "dorr-twp",
    "washington-township-mi",
    "lyon-township-mi",
    "van-wert-county-oh",
    "jerome-township-oh",
    "pataskala-oh",
    "ohio-multiple",
    "prince-william-county-va",
    "augusta-richmond-county-ga",
    "sutton-ma",
    "jamestown-township-mi",
}

# ---------------------------------------------------------------------------
# Document loading
# ---------------------------------------------------------------------------


def _load_segment(segment_dir: Path, state_filter: str | None = None,
                  slug_filter: str | None = None) -> list[dict]:
    """Load all meetings.json records under segment_dir."""
    records: list[dict] = []
    for root, dirs, files in os.walk(segment_dir):
        # Apply state filter: segment_dir/STATE/LEVEL/SLUG/meetings.json
        parts = Path(root).relative_to(segment_dir).parts
        if state_filter and parts and parts[0] != state_filter:
            continue
        if "meetings.json" in files:
            slug = parts[-1] if parts else ""
            if slug_filter and slug != slug_filter:
                continue
            with open(Path(root) / "meetings.json") as fh:
                try:
                    data = json.load(fh)
                    records.extend(data)
                except json.JSONDecodeError:
                    pass
    return records


def _apply_since(records: list[dict], since_days: int | None) -> list[dict]:
    if not since_days:
        return records
    cutoff = (datetime.now() - timedelta(days=since_days)).date().isoformat()
    out = []
    for r in records:
        d = r.get("meeting_date") or r.get("scraped_at", "")[:10]
        if d and d >= cutoff:
            out.append(r)
    return out


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Scan OpenCommunity meeting records for GKG research candidates",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--segment-dir", default="output/mi",
                   help="Root of output directories (default: output/mi)")
    p.add_argument("--all-states", action="store_true",
                   help="Scan all states under segment-dir (ignore state subfolder assumption)")
    p.add_argument("--state", default=None,
                   help="Only scan this state code (e.g. oh, in)")
    p.add_argument("--slug", default=None,
                   help="Only scan this org slug")
    p.add_argument("--since-days", type=int, default=None,
                   help="Only include records scraped within N days")
    p.add_argument("--tier", type=int, choices=[1, 2, 3], default=None,
                   help="Only emit items at this tier or higher (1=highest)")
    p.add_argument("--exclude-known", action="store_true",
                   help="Exclude jurisdictions already in the GKG")
    p.add_argument("--format", choices=["text", "json", "csv"], default="text",
                   help="Output format (default: text)")
    p.add_argument("--out", default=None,
                   help="Write output to file instead of stdout")
    args = p.parse_args(argv)

    segment_dir = Path(args.segment_dir)
    if not segment_dir.exists():
        print(f"ERROR: segment-dir {segment_dir} not found", file=sys.stderr)
        return 1

    # State filter only applies when scanning across all states (segment_dir = output/)
    # When segment_dir is already output/mi, parts[0] is the level, not the state
    state = args.state if args.all_states else None
    records = _load_segment(segment_dir, state_filter=state, slug_filter=args.slug)
    records = _apply_since(records, args.since_days)

    hits: list[dict] = []
    for rec in records:
        slug = rec.get("org_slug", "")
        if args.exclude_known and slug in _KNOWN_GKG_SLUGS:
            continue
        tier, label, domains = _score_document(rec)
        if tier == 0:
            continue
        if args.tier and tier > args.tier:
            continue
        hits.append({
            "tier": tier,
            "tier_label": label,
            "gkg_domains": domains,
            "org_slug": slug,
            "body_name": rec.get("body_name", ""),
            "place": rec.get("place", ""),
            "state": rec.get("state", ""),
            "level": rec.get("level", ""),
            "asset_type": rec.get("asset_type", ""),
            "title": rec.get("title", ""),
            "date": rec.get("meeting_date") or (rec.get("scraped_at", "")[:10]),
            "url": rec.get("url", ""),
            "in_gkg": slug in _KNOWN_GKG_SLUGS,
        })

    # Sort by tier then date descending
    hits.sort(key=lambda x: (x["tier"], -(x["date"] or "").replace("-", "").__hash__() % 100000))

    # Output
    out_fh = open(args.out, "w") if args.out else sys.stdout

    if args.format == "json":
        json.dump(hits, out_fh, indent=2)
        print(file=out_fh)

    elif args.format == "csv":
        w = csv.DictWriter(out_fh, fieldnames=[
            "tier", "tier_label", "org_slug", "place", "state", "level",
            "asset_type", "date", "gkg_domains", "in_gkg", "title", "url"
        ])
        w.writeheader()
        for h in hits:
            h = h.copy()
            h["gkg_domains"] = "|".join(h["gkg_domains"])
            w.writerow(h)

    else:  # text
        tier_labels = {1: "TIER 1 — Write migration", 2: "TIER 2 — Investigate", 3: "TIER 3 — Note"}
        current_tier = None
        for h in hits:
            if h["tier"] != current_tier:
                current_tier = h["tier"]
                print(f"\n{'='*72}", file=out_fh)
                print(f"  {tier_labels[current_tier]}", file=out_fh)
                print(f"{'='*72}", file=out_fh)
            gkg_str = ", ".join(h["gkg_domains"])
            known_str = " [IN GKG]" if h["in_gkg"] else " [NEW]"
            print(f"\n  {h['date'] or '?':10s}  {h['org_slug']}{known_str}", file=out_fh)
            print(f"  {h['tier_label']:25s}  domains: {gkg_str}", file=out_fh)
            print(f"  {h['title'][:70]}", file=out_fh)
            if h["url"]:
                print(f"  {h['url'][:78]}", file=out_fh)

        if not hits:
            print("No GKG-relevant documents found.", file=out_fh)
        else:
            t1 = sum(1 for h in hits if h["tier"] == 1)
            t2 = sum(1 for h in hits if h["tier"] == 2)
            t3 = sum(1 for h in hits if h["tier"] == 3)
            new = sum(1 for h in hits if not h["in_gkg"])
            print(f"\n{'='*72}", file=out_fh)
            print(f"  {len(hits)} candidates: {t1} Tier 1 · {t2} Tier 2 · {t3} Tier 3", file=out_fh)
            print(f"  {new} from jurisdictions not yet in GKG", file=out_fh)

    if args.out:
        out_fh.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
