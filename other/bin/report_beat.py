"""
tools/report_beat.py
--------------------
Journalist beat sheet generator for OpenCommunity data.

Produces a structured, per-topic briefing aimed at local reporters.
For each beat (data centers, housing, schools, budget, etc.) it surfaces:

  - All relevant records from the window
  - Key facts pulled from extracted PDF content
  - Open questions: agenda items with no follow-up minutes
  - Story angles: automatically suggested based on patterns in the data
  - Suggested FOIA/records requests
  - Source documents with direct links

This is the "reporter's notebook" tool — not a newsletter, not analytics,
but a practical working document for chasing local stories.

Beats
-----
  data-centers   Data center and AI infrastructure approvals, moratoriums
  housing        Housing development, variances, density, affordability
  budget         Budget adoptions, millage, tax abatements, contracts
  planning       Planning commission and ZBA cases, zoning changes
  schools        School board: millage, curriculum, staff, closures
  broadband      Broadband/fiber expansion and grants
  environment    Environmental permits, PFAS, water quality
  public-safety  Police, fire, EMS: staffing, contracts, incidents
  all            All beats in one report

Usage
-----
  # Data center beat sheet to terminal
  python -m tools.report_beat --segment-dir output/mi --beat data-centers

  # All beats as HTML
  python -m tools.report_beat --segment-dir output/mi --beat all --format html --output reports/beats.html

  # Housing beat, last 60 days
  python -m tools.report_beat --segment-dir output/mi --beat housing --since 60

Dependencies: stdlib only
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)


# ── Beat definitions ──────────────────────────────────────────────────────────

_BEATS: dict[str, dict] = {
    "data-centers": {
        "label":    "Data Centers & AI Infrastructure",
        "tags":     ["data-center", "moratorium", "ai", "energy"],
        "keywords": ["data center", "moratorium", "hyperscale", "computing", "microsoft",
                     "meta", "google", "amazon", "power", "megawatt", "colocation"],
        "angles": [
            "Who is applying for permits and from what company?",
            "What is the total power demand being requested?",
            "Have any moratoriums been adopted — and do they have sunset clauses?",
            "Which townships are next likely to see applications?",
            "What tax abatements are being negotiated alongside permits?",
            "Are any applications being fast-tracked without public hearings?",
        ],
        "foia_tips": [
            "Special use permit application files for any data center applicant",
            "Communications between township officials and applicant reps",
            "Power utility (Consumers Energy / AEP) grid upgrade requests in the area",
            "Tax abatement financial impact assessments (required under PA 198)",
        ],
    },
    "housing": {
        "label":    "Housing & Development",
        "tags":     ["housing", "development", "zoning", "special-use", "dda", "bra"],
        "keywords": ["housing", "apartment", "condominium", "affordable", "density",
                     "variance", "rezoning", "blight", "brownfield", "TIF", "DDA"],
        "angles": [
            "Are affordability conditions attached to any approved developments?",
            "How many units are being approved vs. requested — any reductions?",
            "Are brownfield or DDA funds being used, and what are the public benefit terms?",
            "Which developments are generating public opposition?",
            "Are any variances being granted that set new precedents?",
        ],
        "foia_tips": [
            "Site plan applications and submitted traffic studies",
            "DDA or BRA board meeting minutes for subsidy approvals",
            "Affordability deed restrictions for any approved projects",
        ],
    },
    "budget": {
        "label":    "Budget & Finance",
        "tags":     ["budget", "ordinance", "tax-abatement", "millage"],
        "keywords": ["budget", "millage", "appropriation", "contract", "bid",
                     "abatement", "bond", "levy", "fiscal", "fund", "grant"],
        "angles": [
            "Are any departments seeing significant budget cuts or additions?",
            "What contracts exceeded the bid threshold and were they competitive?",
            "Are millage renewals on the ballot — what do they fund?",
            "What is the total value of tax abatements approved this year?",
            "Are any funds being transferred in ways that obscure actual spending?",
        ],
        "foia_tips": [
            "Itemized budget line documents and fund transfer resolutions",
            "Competitive bid waivers and sole-source justifications",
            "PA 198 tax abatement applications and fiscal impact statements",
        ],
    },
    "planning": {
        "label":    "Planning Commission & Zoning",
        "tags":     ["planning-commission", "zba", "zoning", "special-use", "public-hearing"],
        "keywords": ["planning commission", "zoning board", "ZBA", "special use",
                     "rezoning", "variance", "site plan", "PUD", "master plan"],
        "angles": [
            "Are any special use permits being granted without standard conditions?",
            "How many variances have been approved vs. denied this year?",
            "Is the planning commission seeing a spike in any particular use type?",
            "Are public hearings generating significant community opposition?",
            "Are any master plan amendments moving that change density rules?",
        ],
        "foia_tips": [
            "Case files for any approved special use permits",
            "ZBA meeting audio or video recordings",
            "Staff reports and recommendations that differ from commission decisions",
        ],
    },
    "schools": {
        "label":    "Schools",
        "tags":     ["school-board"],
        "keywords": ["school", "district", "curriculum", "millage", "bond", "closure",
                     "superintendent", "enrollment", "staff", "teacher", "pupil"],
        "angles": [
            "Are any school buildings being considered for closure or consolidation?",
            "What is the trend in enrollment — declining, stable, growing?",
            "Are any millage or bond proposals being discussed?",
            "What curriculum or policy changes are being adopted?",
            "Are there any administrator contracts or departures to track?",
        ],
        "foia_tips": [
            "Superintendent employment contract and any separation agreements",
            "Enrollment projections used in any consolidation planning",
            "Contracts with outside curriculum vendors",
        ],
    },
    "broadband": {
        "label":    "Broadband & Connectivity",
        "tags":     ["broadband"],
        "keywords": ["broadband", "fiber", "internet", "connectivity", "BEAD",
                     "grant", "ISP", "underserved", "digital equity"],
        "angles": [
            "Which areas are being targeted for broadband expansion?",
            "What grant funding is being applied for or received?",
            "Are local governments partnering with ISPs or building their own infrastructure?",
            "What is the timeline and are there buildout benchmarks in any contracts?",
        ],
        "foia_tips": [
            "Grant applications to USDA ReConnect or state BEAD program",
            "ISP partnership agreements and buildout maps",
        ],
    },
    "environment": {
        "label":    "Environment & Natural Resources",
        "tags":     ["environment"],
        "keywords": ["PFAS", "contamination", "water quality", "wetland", "stormwater",
                     "erosion", "drain", "DEQ", "EGLE", "permit", "environmental"],
        "angles": [
            "Are any PFAS or contamination sites being discussed without public notice?",
            "What environmental permits are being reviewed by local planning bodies?",
            "Are drain or stormwater projects being approved that affect residents?",
        ],
        "foia_tips": [
            "EGLE correspondence about any permits under review",
            "Environmental assessments for development sites near wetlands",
        ],
    },
    "public-safety": {
        "label":    "Public Safety",
        "tags":     ["public-safety"],
        "keywords": ["police", "fire", "EMS", "sheriff", "contract", "staffing",
                     "mutual aid", "dispatch", "equipment", "millage"],
        "angles": [
            "Are any public safety millages up for renewal?",
            "What are the staffing levels — any vacancies being discussed?",
            "Are any inter-governmental service agreements changing?",
            "What major equipment purchases are being approved?",
        ],
        "foia_tips": [
            "Police department staffing reports and any attrition data",
            "Dispatch center contracts and any consolidation studies",
        ],
    },
}


# ── Data loading ──────────────────────────────────────────────────────────────

def _load_records(segment_dir: Path, since: Optional[str] = None) -> list[dict]:
    records = []
    for f in sorted(segment_dir.glob("*/*/meetings.json")):
        level = f.parts[-3]
        try:
            recs = json.loads(f.read_text())
        except Exception:
            continue
        for r in recs:
            r.setdefault("level", level)
            if since:
                d = (r.get("meeting_date") or "")[:10]
                if d and d < since:
                    continue
            records.append(r)
    return records


def _match_beat(r: dict, beat_def: dict) -> bool:
    """Return True if a record is relevant to a beat."""
    tags = set(r.get("tags") or [])
    if any(t in tags for t in beat_def["tags"]):
        return True
    title_lower = (r.get("title") or "").lower()
    body_lower  = (r.get("body_name") or "").lower()
    text = title_lower + " " + body_lower
    return any(kw.lower() in text for kw in beat_def["keywords"])


# ── Open questions detector ────────────────────────────────────────────────────

def _find_open_questions(beat_records: list[dict], all_records: list[dict]) -> list[dict]:
    """
    Detect agenda items that have no corresponding minutes from the same body
    within 45 days — a sign the outcome was never published.
    """
    # Build minutes lookup: org_slug → set of dates with minutes
    minutes_by_org: dict[str, set] = defaultdict(set)
    for r in all_records:
        if r.get("asset_type") == "minutes":
            d = (r.get("meeting_date") or "")[:10]
            if d:
                minutes_by_org[r.get("org_slug", "")].add(d)

    open_q = []
    for r in beat_records:
        if r.get("asset_type") not in ("agenda", "packet"):
            continue
        d = (r.get("meeting_date") or "")[:10]
        if not d:
            continue
        slug = r.get("org_slug", "")
        # Check if minutes exist within 45 days after this meeting
        try:
            meeting_dt = datetime.strptime(d, "%Y-%m-%d").date()
        except ValueError:
            continue
        cutoff = (meeting_dt + timedelta(days=45)).isoformat()
        has_minutes = any(
            d <= m <= cutoff
            for m in minutes_by_org.get(slug, set())
        )
        if not has_minutes and meeting_dt < date.today() - timedelta(days=7):
            open_q.append(r)
    return open_q


# ── Beat analysis ──────────────────────────────────────────────────────────────

def _fmt_date(d: str) -> str:
    if not d:
        return ""
    try:
        return datetime.strptime(d, "%Y-%m-%d").strftime("%B %-d, %Y")
    except (ValueError, TypeError):
        return d


def _dollars_from(r: dict) -> list[str]:
    ex = r.get("extracted") or {}
    amounts = ex.get("dollar_amounts") or []
    return [a.get("amount", "") for a in amounts if a.get("amount")]


def _votes_from(r: dict) -> list[str]:
    ex = r.get("extracted") or {}
    votes = ex.get("vote_records") or []
    out = []
    for v in votes:
        parts = []
        if v.get("result"):
            parts.append(v["result"])
        y, n = v.get("yeas"), v.get("nays")
        if y is not None and n is not None:
            parts.append(f"{y}–{n}")
        if parts:
            out.append("  ".join(parts))
    return out


def analyze_beat(beat_name: str, beat_def: dict, all_records: list[dict]) -> dict:
    """Run analysis for a single beat. Returns a dict for rendering."""
    beat_records = [r for r in all_records if _match_beat(r, beat_def)]
    beat_records.sort(key=lambda r: (r.get("meeting_date") or ""), reverse=True)

    open_questions = _find_open_questions(beat_records, all_records)

    # Extract all dollar amounts in this beat
    dollars: list[tuple[str, str, str]] = []  # (amount, place, date)
    for r in beat_records:
        for amt in _dollars_from(r):
            dollars.append((amt, r.get("place", ""), (r.get("meeting_date") or "")[:10]))

    # Split votes in this beat
    split_votes: list[dict] = []
    for r in beat_records:
        ex = r.get("extracted") or {}
        for v in (ex.get("vote_records") or []):
            nays = v.get("nays") or 0
            abstains = v.get("abstains") or 0
            if nays > 0 or abstains > 0 or (v.get("result") or "").lower() in ("failed", "denied"):
                split_votes.append({**v, "_place": r.get("place", ""), "_body": r.get("body_name", ""),
                                     "_date": (r.get("meeting_date") or "")[:10],
                                     "_url": r.get("url", "")})

    # Active orgs
    orgs_seen: dict[str, list] = defaultdict(list)
    for r in beat_records:
        orgs_seen[r.get("org_slug", "")].append(r)

    return {
        "name":          beat_name,
        "label":         beat_def["label"],
        "records":       beat_records,
        "open_questions": open_questions,
        "dollars":       dollars,
        "split_votes":   split_votes,
        "orgs":          orgs_seen,
        "angles":        beat_def["angles"],
        "foia_tips":     beat_def["foia_tips"],
    }


# ── Text rendering ─────────────────────────────────────────────────────────────

def _render_beat_text(analysis: dict) -> list[str]:
    lines = []
    records = analysis["records"]
    label = analysis["label"]

    lines.append(f"\n{'█' * 72}")
    lines.append(f"  BEAT: {label.upper()}")
    lines.append(f"  {len(records)} record(s) matching this beat")
    lines.append(f"{'█' * 72}")

    if not records:
        lines.append("  No records found for this beat in the specified window.")
        return lines

    # Recent records
    lines.append(f"\n  ▸ RECENT ACTIVITY  ({min(len(records), 10)} most recent)")
    lines.append("  " + "─" * 68)
    for r in records[:10]:
        place = r.get("place", "")
        body = r.get("body_name", "")
        d = _fmt_date((r.get("meeting_date") or "")[:10])
        atype = (r.get("asset_type") or "").upper()
        title = r.get("title", "")[:80]
        lines.append(f"\n  {place.upper()}  —  {body}")
        lines.append(f"  {d}  |  {atype}")
        lines.append(f"  {title}")
        # Extracted highlights
        dollars = _dollars_from(r)
        if dollars:
            lines.append(f"  💰 " + "  |  ".join(dollars[:4]))
        votes = _votes_from(r)
        for v in votes[:2]:
            lines.append(f"  🗳  {v}")
        ex = r.get("extracted") or {}
        comments = ex.get("public_comments") or []
        if comments:
            opp = sum(1 for c in comments if c.get("sentiment") == "opposed")
            sup = sum(1 for c in comments if c.get("sentiment") == "support")
            line = f"  👥 {len(comments)} public comments"
            if opp or sup:
                parts = []
                if sup: parts.append(f"{sup} in favor")
                if opp: parts.append(f"{opp} opposed")
                line += " (" + ", ".join(parts) + ")"
            lines.append(line)
        url = r.get("url", "")
        if url:
            lines.append(f"  🔗 {url[:75]}")

    # Open questions
    open_q = analysis["open_questions"]
    if open_q:
        lines.append(f"\n  ▸ OPEN QUESTIONS — no minutes published yet  ({len(open_q)} items)")
        lines.append("  " + "─" * 68)
        for r in open_q[:8]:
            place = r.get("place", "")
            body = r.get("body_name", "")
            d = _fmt_date((r.get("meeting_date") or "")[:10])
            title = r.get("title", "")[:80]
            lines.append(f"  ⚠  {place}  —  {body}  |  {d}")
            lines.append(f"     {title}")
            url = r.get("url", "")
            if url:
                lines.append(f"     Agenda: {url[:70]}")

    # Dollar amounts
    if analysis["dollars"]:
        lines.append(f"\n  ▸ DOLLAR AMOUNTS IN PLAY  ({len(analysis['dollars'])} mentions)")
        lines.append("  " + "─" * 68)
        for amt, place, d in analysis["dollars"][:12]:
            lines.append(f"  {amt:<15}  {place}  ({_fmt_date(d)})")

    # Split votes
    if analysis["split_votes"]:
        lines.append(f"\n  ▸ CONTESTED VOTES  ({len(analysis['split_votes'])} split/failed)")
        lines.append("  " + "─" * 68)
        for v in analysis["split_votes"][:6]:
            place = v.get("_place", "")
            body = v.get("_body", "")
            d = _fmt_date(v.get("_date", ""))
            result = v.get("result", "")
            yeas, nays = v.get("yeas"), v.get("nays")
            score = f"{yeas}–{nays}" if (yeas is not None and nays is not None) else ""
            motion = (v.get("motion") or "")[:80]
            lines.append(f"  {place}  —  {body}  |  {d}")
            lines.append(f"    {result}  {score}  {motion}")
            nay_names = v.get("nay_names") or []
            if nay_names:
                lines.append(f"    Nay: {', '.join(nay_names)}")

    # Story angles
    lines.append(f"\n  ▸ SUGGESTED STORY ANGLES")
    lines.append("  " + "─" * 68)
    for i, angle in enumerate(analysis["angles"], 1):
        lines.append(f"  {i}. {angle}")

    # FOIA tips
    lines.append(f"\n  ▸ SUGGESTED RECORDS REQUESTS (FOIA)")
    lines.append("  " + "─" * 68)
    for tip in analysis["foia_tips"]:
        lines.append(f"  → {tip}")

    # Active orgs
    lines.append(f"\n  ▸ ACTIVE COMMUNITIES  ({len(analysis['orgs'])} org(s))")
    lines.append("  " + "─" * 68)
    for slug, org_records in sorted(analysis["orgs"].items(), key=lambda x: -len(x[1])):
        place = org_records[0].get("place", slug)
        lines.append(f"  {place:<35}  {len(org_records)} record(s)")

    return lines


def format_text(beats_analysis: list[dict], title: str = None) -> str:
    today = date.today().strftime("%B %-d, %Y")
    header = [
        "═" * 72,
        f"  JOURNALIST BEAT SHEET  —  {title or today}",
        f"  West Michigan Civic Watch  |  {len(beats_analysis)} beat(s)",
        "═" * 72,
    ]
    body = []
    for analysis in beats_analysis:
        body.extend(_render_beat_text(analysis))
    return "\n".join(header + body + ["", "═" * 72])


# ── HTML rendering ─────────────────────────────────────────────────────────────

_HTML_COLORS = {
    "header_bg":    "#1e3a5f",
    "header_text":  "#ffffff",
    "accent":       "#1e50a0",
    "light_bg":     "#f4f7fb",
    "border":       "#d0dce8",
    "cat_bg":       "#eef3fa",
    "text":         "#222222",
    "subtext":      "#555555",
    "open_q_bg":    "#fff8e6",
    "open_q_border":"#d4a020",
    "split_bg":     "#fff4f2",
    "split_border": "#c04030",
    "angle_bg":     "#f0f4ff",
    "foia_bg":      "#f0fff4",
}


def _render_beat_html(analysis: dict) -> str:
    c = _HTML_COLORS
    records = analysis["records"]
    label = analysis["label"]
    open_q = analysis["open_questions"]

    if not records:
        return f"""
<div style="margin:20px 0;padding:16px;background:#f8f8f8;border:1px solid {c['border']};border-radius:6px">
  <h3 style="color:{c['subtext']};margin:0">{label}</h3>
  <p style="color:{c['subtext']};font-size:13px">No records in this window.</p>
</div>"""

    # Record cards
    record_cards = ""
    for r in records[:10]:
        place = r.get("place", "")
        body = r.get("body_name", "")
        d = _fmt_date((r.get("meeting_date") or "")[:10])
        atype = (r.get("asset_type") or "").capitalize()
        title = r.get("title", "")[:100]
        url = r.get("url", "")
        tags = r.get("tags") or []

        tag_pills = " ".join(
            f'<span style="background:#dde8f5;color:#1e3a5f;padding:1px 5px;border-radius:8px;'
            f'font-size:10px;font-family:monospace">{t}</span>'
            for t in tags[:5]
        )

        # Extracted highlights
        highlights = ""
        dollars = _dollars_from(r)
        if dollars:
            highlights += f'<div style="margin:4px 0;font-size:12px">💰 <strong>' + " &nbsp;|&nbsp; ".join(dollars[:4]) + "</strong></div>"
        votes = _votes_from(r)
        for v in votes[:2]:
            highlights += f'<div style="margin:4px 0;font-size:12px">🗳 {v}</div>'
        ex = r.get("extracted") or {}
        comments = ex.get("public_comments") or []
        if comments:
            opp = sum(1 for c2 in comments if c2.get("sentiment") == "opposed")
            sup = sum(1 for c2 in comments if c2.get("sentiment") == "support")
            cline = f"{len(comments)} public comments"
            if opp or sup:
                parts = []
                if sup: parts.append(f"{sup} in favor")
                if opp: parts.append(f"{opp} opposed")
                cline += " (" + ", ".join(parts) + ")"
            highlights += f'<div style="margin:4px 0;font-size:12px">👥 {cline}</div>'

        link_html = f'<a href="{url}" style="color:{c["accent"]};font-size:11px">🔗 {atype} document</a>' if url else ""

        record_cards += f"""
<div style="margin:8px 0;padding:12px 14px;background:#ffffff;border:1px solid {c['border']};border-radius:5px">
  <div style="font-weight:bold;color:{c['accent']}">{place} <span style="font-weight:normal;color:{c['subtext']}">— {body}</span></div>
  <div style="font-size:12px;color:{c['subtext']};margin-bottom:4px">{d} &middot; {atype}</div>
  <div style="font-size:13px;margin-bottom:4px">{title}</div>
  <div style="margin-bottom:4px">{tag_pills}</div>
  {highlights}
  <div style="margin-top:6px">{link_html}</div>
</div>"""

    # Open questions section
    open_q_html = ""
    if open_q:
        open_q_items = ""
        for r in open_q[:6]:
            place = r.get("place", "")
            body = r.get("body_name", "")
            d = _fmt_date((r.get("meeting_date") or "")[:10])
            title = r.get("title", "")[:100]
            url = r.get("url", "")
            link = f' &mdash; <a href="{url}" style="color:{c["accent"]}">agenda</a>' if url else ""
            open_q_items += f"""
<div style="margin:6px 0;padding:8px 12px;background:#fff;border-left:3px solid {c['open_q_border']};font-size:13px">
  <strong>{place}</strong> &mdash; {body} &mdash; {d}{link}<br>
  <span style="color:{c['subtext']}">{title}</span>
</div>"""
        open_q_html = f"""
<div style="margin:16px 0;padding:14px;background:{c['open_q_bg']};
    border:1px solid {c['open_q_border']};border-radius:5px">
  <div style="font-weight:bold;color:#b08000;margin-bottom:8px">
    ⚠ No minutes published yet ({len(open_q)} meeting(s))
    <span style="font-weight:normal;font-size:12px;color:{c['subtext']}">
      — these meetings happened but outcomes haven't been publicly documented
    </span>
  </div>
  {open_q_items}
</div>"""

    # Dollar amounts
    dollars_html = ""
    if analysis["dollars"]:
        dollar_items = "".join(
            f'<div style="padding:3px 0;font-size:13px"><strong>{amt}</strong> &mdash; {place} ({_fmt_date(d)})</div>'
            for amt, place, d in analysis["dollars"][:10]
        )
        dollars_html = f"""
<div style="margin:16px 0">
  <div style="font-weight:bold;color:{c['accent']};margin-bottom:6px">
    💰 Dollar amounts in play ({len(analysis['dollars'])} mentions)
  </div>
  {dollar_items}
</div>"""

    # Split votes
    split_html = ""
    if analysis["split_votes"]:
        split_items = ""
        for v in analysis["split_votes"][:5]:
            place = v.get("_place", "")
            body = v.get("_body", "")
            d = _fmt_date(v.get("_date", ""))
            result = v.get("result", "")
            yeas, nays = v.get("yeas"), v.get("nays")
            score = f"{yeas}–{nays}" if (yeas is not None and nays is not None) else ""
            motion = (v.get("motion") or "")[:100]
            nay_names = v.get("nay_names") or []
            nay_str = f' &mdash; Nay: <em>{", ".join(nay_names)}</em>' if nay_names else ""
            url = v.get("_url", "")
            link = f' <a href="{url}" style="color:{c["accent"]};font-size:11px">source</a>' if url else ""
            split_items += f"""
<div style="margin:6px 0;padding:8px 12px;background:#fff;
    border-left:3px solid {c['split_border']};font-size:13px">
  <strong>{place}</strong> &mdash; {body} &mdash; {d}{link}<br>
  <span style="color:#c04030;font-weight:bold">{result} {score}</span>{nay_str}<br>
  <span style="color:{c['subtext']}">{motion}</span>
</div>"""
        split_html = f"""
<div style="margin:16px 0;padding:14px;background:{c['split_bg']};
    border:1px solid {c['split_border']};border-radius:5px">
  <div style="font-weight:bold;color:#c04030;margin-bottom:8px">
    🗳 Contested votes ({len(analysis['split_votes'])})
  </div>
  {split_items}
</div>"""

    # Story angles
    angle_items = "".join(
        f'<li style="margin:6px 0">{angle}</li>'
        for angle in analysis["angles"]
    )
    angles_html = f"""
<div style="margin:16px 0;padding:14px;background:{c['angle_bg']};
    border:1px solid {c['border']};border-radius:5px">
  <div style="font-weight:bold;color:{c['accent']};margin-bottom:8px">Story angles to explore</div>
  <ol style="margin:0;padding-left:20px;font-size:13px">{angle_items}</ol>
</div>"""

    # FOIA tips
    foia_items = "".join(
        f'<li style="margin:5px 0">{tip}</li>'
        for tip in analysis["foia_tips"]
    )
    foia_html = f"""
<div style="margin:16px 0;padding:14px;background:{c['foia_bg']};
    border:1px solid {c['border']};border-radius:5px">
  <div style="font-weight:bold;color:#308050;margin-bottom:8px">Suggested records requests (FOIA)</div>
  <ul style="margin:0;padding-left:20px;font-size:13px">{foia_items}</ul>
</div>"""

    # Active orgs list
    orgs_html = ""
    if analysis["orgs"]:
        org_items = "".join(
            f'<span style="display:inline-block;margin:2px;padding:2px 8px;background:#eef3fa;'
            f'border:1px solid {c["border"]};border-radius:3px;font-size:12px">'
            f'{recs[0].get("place", slug)} ({len(recs)})</span>'
            for slug, recs in sorted(analysis["orgs"].items(), key=lambda x: -len(x[1]))
        )
        orgs_html = f'<div style="margin:12px 0">{org_items}</div>'

    return f"""
<div style="margin:28px 0;padding:20px 24px;background:{c['light_bg']};
    border:1px solid {c['border']};border-radius:8px">
  <h2 style="color:{c['header_bg']};margin:0 0 4px 0;font-size:20px">{label}</h2>
  <div style="font-size:12px;color:{c['subtext']};margin-bottom:12px">
    {len(records)} record(s) matching this beat
  </div>
  {orgs_html}
  {open_q_html}
  {split_html}
  {dollars_html}
  <h4 style="color:{c['accent']};margin:16px 0 8px 0">Recent records</h4>
  {record_cards}
  {angles_html}
  {foia_html}
</div>"""


def format_html(beats_analysis: list[dict], title: str = None) -> str:
    c = _HTML_COLORS
    today = date.today().strftime("%B %-d, %Y")
    display_title = title or f"Journalist Beat Sheet — {today}"

    beats_html = "".join(_render_beat_html(a) for a in beats_analysis)

    # Nav bar
    nav_items = " &nbsp;|&nbsp; ".join(
        f'<a href="#{a["name"]}" style="color:#a0b8d8;font-size:13px">{a["label"]}</a>'
        for a in beats_analysis
    )

    footer_date = datetime.now().strftime("%B %-d, %Y at %-I:%M %p")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{display_title}</title>
</head>
<body style="margin:0;padding:0;background:#e8edf5;font-family:Georgia,serif">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#e8edf5">
<tr><td align="center" style="padding:24px 12px">
<table width="760" cellpadding="0" cellspacing="0" style="background:#ffffff;
    border-radius:8px;overflow:hidden;max-width:760px;width:100%">

  <tr>
    <td style="background:{c['header_bg']};padding:28px 32px">
      <div style="font-family:Helvetica,Arial,sans-serif;color:{c['header_text']};
          font-size:26px;font-weight:bold">Beat Sheet</div>
      <div style="color:#a0b8d8;font-size:13px;margin-top:4px">
          West Michigan Civic Watch &mdash; debatable
      </div>
      <div style="margin-top:12px">{nav_items}</div>
    </td>
  </tr>

  <tr>
    <td style="background:{c['cat_bg']};padding:10px 32px;
        border-bottom:1px solid {c['border']}">
      <span style="font-size:13px;color:{c['subtext']}">{display_title}</span>
    </td>
  </tr>

  <tr>
    <td style="padding:24px 32px">
      {beats_html}
    </td>
  </tr>

  <tr>
    <td style="background:{c['light_bg']};padding:16px 32px;
        border-top:1px solid {c['border']}">
      <p style="margin:0;font-size:11px;color:{c['subtext']};
          font-family:Helvetica,Arial,sans-serif">
        Generated by OpenCommunity &mdash; {footer_date}<br>
        Sourced from public government meeting documents.
        FOIA tips are suggestions only — confirm jurisdiction and office before filing.
      </p>
    </td>
  </tr>

</table>
</td></tr>
</table>
</body>
</html>"""


# ── CLI ────────────────────────────────────────────────────────────────────────

_ALL_BEAT_NAMES = list(_BEATS.keys())


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    parser = argparse.ArgumentParser(
        description="OpenCommunity journalist beat sheet generator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
Available beats: {', '.join(_ALL_BEAT_NAMES)}, all

Examples:
  %(prog)s --segment-dir output/mi --beat data-centers
  %(prog)s --segment-dir output/mi --beat housing --since 60
  %(prog)s --segment-dir output/mi --beat all --format html --output reports/beats.html
  %(prog)s --segment-dir output/mi --beat budget --beat planning --format html -o reports/budget_planning.html
        """,
    )
    parser.add_argument("--segment-dir", dest="segment_dir", required=True,
                        help="Segment directory (e.g. output/mi)")
    parser.add_argument("--beat", action="append", default=None, dest="beats",
                        help="Beat name(s) to include. Repeat for multiple. Use 'all' for everything.")
    parser.add_argument("--since", type=int, default=60, metavar="DAYS",
                        help="Look back N days (default: 60)")
    parser.add_argument("--since-date", dest="since_date", default=None,
                        help="Look back to this date YYYY-MM-DD (overrides --since)")
    parser.add_argument("--format", choices=["text", "html"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--output", "-o", default=None,
                        help="Output file path (default: stdout)")
    parser.add_argument("--title", default=None,
                        help="Custom report title")
    args = parser.parse_args()

    # Resolve beats
    requested = args.beats or ["all"]
    if "all" in requested:
        beat_names = _ALL_BEAT_NAMES
    else:
        beat_names = []
        for b in requested:
            if b not in _BEATS:
                print(f"Unknown beat '{b}'. Available: {', '.join(_ALL_BEAT_NAMES)}, all",
                      file=sys.stderr)
                return 1
            beat_names.append(b)

    # Resolve date window
    if args.since_date:
        since = args.since_date
    else:
        since = (date.today() - timedelta(days=args.since)).isoformat()

    records = _load_records(Path(args.segment_dir), since=since)
    if not records:
        print("No records found.", file=sys.stderr)
        return 0

    log.info("Loaded %d records", len(records))

    beats_analysis = [
        analyze_beat(name, _BEATS[name], records)
        for name in beat_names
    ]

    if args.format == "html":
        content = format_html(beats_analysis, title=args.title)
    else:
        content = format_text(beats_analysis, title=args.title)

    if args.output:
        p = Path(args.output)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        print(f"Written → {p}", file=sys.stderr)
    else:
        print(content)

    return 0


if __name__ == "__main__":
    sys.exit(main())
