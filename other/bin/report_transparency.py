"""
tools/report_transparency.py
------------------------------
Government transparency accountability report for OpenCommunity.

Answers the core accountability question: are government bodies actually
publishing meeting minutes as required by Michigan's Open Meetings Act?

Metrics computed for each registered body
------------------------------------------
  meetings_with_agenda   : unique meeting dates that have an agenda/packet doc
  meetings_with_minutes  : unique meeting dates that have published minutes
  minutes_coverage       : meetings_with_minutes / meetings_with_agenda (%)
  avg_minutes_lag_days   : avg days between meeting_date and minutes publication
                           (proxy: meetings with both agenda AND minutes, using
                            the meeting_date since we don't track upload date)
  open_meetings          : meetings > MIN_AGE days ago with agenda but no minutes
  special_no_minutes     : special meetings > MIN_AGE days ago without minutes
  days_since_any_minutes : days since most recent minutes record

Transparency grades (A–F)
--------------------------
  A  >= 85% coverage, no open meetings older than 60 days
  B  >= 70% coverage
  C  >= 50% coverage
  D  >= 30% coverage
  F  < 30% coverage OR never published minutes

The "open meeting" flag is the strongest accountability signal: it means
a meeting happened (because an agenda was published) but residents still
can't read what was decided — potentially a Michigan OMA issue.

Story angles
------------
  - Bodies with F grades warrant a records request (FOIA)
  - Special meetings without minutes are the highest-priority transparency gap
  - Bodies where grade dropped vs. prior period (need historical data for this)
  - Cross-community comparison: which county/township publishes fastest?

Usage
-----
  # All bodies — text output
  python -m tools.report_transparency --segment-dir output/mi

  # HTML scorecard (share with community groups)
  python -m tools.report_transparency --segment-dir output/mi \\
      --format html --output reports/transparency.html

  # Focus on bodies that haven't published minutes in 90+ days
  python -m tools.report_transparency --segment-dir output/mi --min-age 90

  # School boards only
  python -m tools.report_transparency --segment-dir output/mi --level school

  # Since a specific date (focus on recent meetings only)
  python -m tools.report_transparency --segment-dir output/mi --since 2025-09-01

Dependencies: stdlib only
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

# Meetings older than this many days with agenda but no minutes = flagged
DEFAULT_MIN_AGE = 45

_SPECIAL_RE = re.compile(
    r"\bspecial\b|\bemergency\b|\bextraordinary\b", re.IGNORECASE
)

_HTML_COLORS = {
    "header_bg":   "#1e3a5f",
    "header_text": "#ffffff",
    "accent":      "#1e50a0",
    "light_bg":    "#f4f7fb",
    "border":      "#d0dce8",
    "cat_bg":      "#eef3fa",
    "text":        "#222222",
    "subtext":     "#555555",
    "grade_a":     "#1a7a3a",
    "grade_b":     "#2e8b57",
    "grade_c":     "#d4820a",
    "grade_d":     "#c0520a",
    "grade_f":     "#a01818",
}

_GRADE_COLORS = {
    "A": _HTML_COLORS["grade_a"],
    "B": _HTML_COLORS["grade_b"],
    "C": _HTML_COLORS["grade_c"],
    "D": _HTML_COLORS["grade_d"],
    "F": _HTML_COLORS["grade_f"],
}


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def _load_records(
    segment_dir: Path,
    since: Optional[str] = None,
    level_filter: Optional[str] = None,
) -> list[dict]:
    records = []
    for f in sorted(segment_dir.glob("*/*/meetings.json")):
        level = f.parts[-3]
        if level_filter and level != level_filter:
            continue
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


# ---------------------------------------------------------------------------
# Transparency metrics
# ---------------------------------------------------------------------------

def compute_org_metrics(
    records: list[dict],
    min_age_days: int = DEFAULT_MIN_AGE,
) -> dict[str, dict]:
    """
    Compute per-org transparency metrics.

    Returns a dict keyed by org_slug with metrics and a letter grade.
    """
    today = date.today()
    cutoff = (today - timedelta(days=min_age_days)).isoformat()

    # Group by (org_slug, meeting_date)
    # meeting_docs[org_slug][meeting_date] = {asset_type: [records]}
    meeting_docs: dict[str, dict[str, dict[str, list]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    org_meta: dict[str, dict] = {}

    for r in records:
        slug = r.get("org_slug", "")
        if not slug:
            continue
        mdate = (r.get("meeting_date") or "")[:10]
        if not mdate:
            continue
        atype = r.get("asset_type", "")
        meeting_docs[slug][mdate][atype].append(r)

        # Capture org metadata from any record
        if slug not in org_meta:
            org_meta[slug] = {
                "place": r.get("place", ""),
                "level": r.get("level", ""),
                "body_name": r.get("body_name", ""),
            }

    results: dict[str, dict] = {}

    for slug, by_date in meeting_docs.items():
        all_dates = sorted(by_date.keys())
        old_dates = [d for d in all_dates if d <= cutoff]
        recent_dates = [d for d in all_dates if d > cutoff]

        # Meetings with an agenda/packet (confirming the meeting happened)
        agenda_types = {"agenda", "packet", "notice"}
        meetings_with_agenda = [
            d for d in old_dates
            if agenda_types & set(by_date[d].keys())
        ]
        meetings_with_minutes = [
            d for d in old_dates
            if "minutes" in by_date[d]
        ]
        # Open meetings: agenda but no minutes, old enough to be concerning
        open_meetings = [
            d for d in meetings_with_agenda
            if "minutes" not in by_date[d]
        ]
        # Special meetings without minutes
        special_open: list[dict] = []
        for d in open_meetings:
            recs_for_day = [
                rec for recs in by_date[d].values() for rec in recs
            ]
            titles = " ".join(r.get("title", "") for r in recs_for_day)
            body_names = " ".join(r.get("body_name", "") for r in recs_for_day)
            if _SPECIAL_RE.search(titles) or _SPECIAL_RE.search(body_names):
                special_open.append({
                    "date": d,
                    "title": recs_for_day[0].get("title", "")[:100] if recs_for_day else "",
                    "url": recs_for_day[0].get("source_url", "") if recs_for_day else "",
                })

        # All-time counts (not just old_dates, for has-ever-published check)
        all_with_agenda = [
            d for d in all_dates
            if agenda_types & set(by_date[d].keys())
        ]
        all_with_minutes = [
            d for d in all_dates
            if "minutes" in by_date[d]
        ]

        # Days since last minutes
        if all_with_minutes:
            last_minutes_date = max(all_with_minutes)
            try:
                days_since_minutes = (today - date.fromisoformat(last_minutes_date)).days
            except ValueError:
                days_since_minutes = None
        else:
            last_minutes_date = None
            days_since_minutes = None

        # Recent activity (last 30 days)
        recent_cutoff = (today - timedelta(days=30)).isoformat()
        recent_docs = sum(
            1 for d in all_dates
            if d > recent_cutoff
            for recs in by_date[d].values()
            for _ in recs
        )

        # Coverage ratio (using old enough meetings)
        n_with_agenda = len(meetings_with_agenda)
        n_with_minutes = len([d for d in meetings_with_minutes if d in set(meetings_with_agenda)])
        if n_with_agenda > 0:
            coverage_pct = 100.0 * n_with_minutes / n_with_agenda
        elif all_with_minutes:
            # Has minutes but no dateable agendas — count as "unknown" coverage
            coverage_pct = None
        else:
            coverage_pct = 0.0

        # Grade
        grade = _compute_grade(
            coverage_pct=coverage_pct,
            open_meetings=open_meetings,
            days_since_minutes=days_since_minutes,
            n_with_agenda=n_with_agenda,
            all_with_minutes=all_with_minutes,
            min_age_days=min_age_days,
        )

        # Oldest open meeting (longest transparency gap)
        oldest_open = min(open_meetings) if open_meetings else None

        results[slug] = {
            **org_meta.get(slug, {}),
            "org_slug": slug,
            "total_meeting_dates": len(all_dates),
            "meetings_with_agenda": n_with_agenda,
            "meetings_with_minutes": len(all_with_minutes),
            "open_meetings": open_meetings,
            "open_meetings_count": len(open_meetings),
            "special_open": special_open,
            "coverage_pct": coverage_pct,
            "grade": grade,
            "days_since_minutes": days_since_minutes,
            "last_minutes_date": last_minutes_date,
            "oldest_open_meeting": oldest_open,
            "recent_docs": recent_docs,
            "date_min": all_dates[0] if all_dates else None,
            "date_max": all_dates[-1] if all_dates else None,
        }

    return results


def _compute_grade(
    coverage_pct: Optional[float],
    open_meetings: list,
    days_since_minutes: Optional[int],
    n_with_agenda: int,
    all_with_minutes: list,
    min_age_days: int,
) -> str:
    # Never published minutes at all
    if not all_with_minutes and n_with_agenda > 0:
        return "F"
    if coverage_pct is None:
        return "?"  # Has minutes but no agenda context

    # Severe open meetings penalty — long-overdue items drop the grade
    severe_open = len([d for d in open_meetings
                       if _days_ago(d) > min_age_days * 2])

    if coverage_pct >= 85 and severe_open == 0:
        return "A"
    elif coverage_pct >= 70 and severe_open <= 1:
        return "B"
    elif coverage_pct >= 50:
        return "C"
    elif coverage_pct >= 30:
        return "D"
    else:
        return "F"


def _days_ago(date_str: str) -> int:
    try:
        return (date.today() - date.fromisoformat(date_str)).days
    except (ValueError, TypeError):
        return 0


def _fmt_date(d: Optional[str]) -> str:
    if not d:
        return "—"
    try:
        return datetime.strptime(d, "%Y-%m-%d").strftime("%b %-d, %Y")
    except (ValueError, TypeError):
        return d


def _grade_label(grade: str) -> str:
    return {
        "A": "Excellent",
        "B": "Good",
        "C": "Adequate",
        "D": "Concerning",
        "F": "Critical",
        "?": "Incomplete data",
    }.get(grade, grade)


# ---------------------------------------------------------------------------
# Text formatting
# ---------------------------------------------------------------------------

def format_text(org_metrics: dict[str, dict], title: str = None) -> str:
    today = date.today().strftime("%B %-d, %Y")
    lines = [
        "═" * 72,
        f"  TRANSPARENCY SCORECARD  —  {title or today}",
        f"  West Michigan Open Meetings Watch  |  debatable",
        "═" * 72,
    ]

    if not org_metrics:
        lines.append("\n  No data found. Run scrapers first.")
        return "\n".join(lines)

    # Summary
    grades = [m["grade"] for m in org_metrics.values()]
    grade_counts = {g: grades.count(g) for g in "ABCDF?"}
    total_open = sum(m["open_meetings_count"] for m in org_metrics.values())
    total_special_open = sum(len(m["special_open"]) for m in org_metrics.values())

    lines.append(f"\n  {len(org_metrics)} bodies tracked")
    lines.append(f"  Grade distribution: " +
                 "  ".join(f"{g}={grade_counts[g]}" for g in "ABCDF" if grade_counts[g] > 0))
    lines.append(f"  Open meetings (agenda published, minutes missing): {total_open}")
    if total_special_open:
        lines.append(f"  ⚠  Special meetings without minutes: {total_special_open}")

    # F-grade bodies — highest priority
    f_orgs = [m for m in org_metrics.values() if m["grade"] == "F"]
    if f_orgs:
        lines += ["", "▶ GRADE F — CRITICAL TRANSPARENCY GAPS", "─" * 72]
        for m in sorted(f_orgs, key=lambda x: x.get("days_since_minutes") or 9999, reverse=True):
            lines.append(f"\n  {m['place'].upper()}  [{m['level']}]")
            lines.append(f"  Coverage: {m['coverage_pct']:.0f}% of meetings have minutes"
                         if m['coverage_pct'] is not None else "  Coverage: no minutes ever published")
            lines.append(f"  {m['open_meetings_count']} open meeting(s) with no published minutes")
            if m["oldest_open_meeting"]:
                lines.append(f"  Oldest gap: {_fmt_date(m['oldest_open_meeting'])} "
                             f"({_days_ago(m['oldest_open_meeting'])} days ago)")
            if m["special_open"]:
                lines.append(f"  ⚠ {len(m['special_open'])} special meeting(s) without minutes:")
                for s in m["special_open"][:3]:
                    lines.append(f"      {_fmt_date(s['date'])}: {s['title'][:60]}")

    # D-grade
    d_orgs = [m for m in org_metrics.values() if m["grade"] == "D"]
    if d_orgs:
        lines += ["", "▶ GRADE D — CONCERNING", "─" * 72]
        for m in sorted(d_orgs, key=lambda x: x.get("coverage_pct") or 0):
            cov = f"{m['coverage_pct']:.0f}%" if m["coverage_pct"] is not None else "unknown"
            lines.append(f"  {m['place']:<35} coverage: {cov:<8}  open: {m['open_meetings_count']}")

    # C-grade
    c_orgs = [m for m in org_metrics.values() if m["grade"] == "C"]
    if c_orgs:
        lines += ["", "▶ GRADE C — ADEQUATE (room for improvement)", "─" * 72]
        for m in sorted(c_orgs, key=lambda x: x.get("coverage_pct") or 0):
            cov = f"{m['coverage_pct']:.0f}%" if m["coverage_pct"] is not None else "unknown"
            lines.append(f"  {m['place']:<35} coverage: {cov:<8}  open: {m['open_meetings_count']}")

    # A/B grade
    ab_orgs = [m for m in org_metrics.values() if m["grade"] in ("A", "B")]
    if ab_orgs:
        lines += ["", "▶ GRADES A/B — STRONG TRANSPARENCY", "─" * 72]
        for m in sorted(ab_orgs, key=lambda x: x.get("coverage_pct") or 0, reverse=True):
            cov = f"{m['coverage_pct']:.0f}%" if m["coverage_pct"] is not None else "unknown"
            lines.append(f"  [{m['grade']}] {m['place']:<33} coverage: {cov}")

    # Special meetings without minutes — the highest priority story leads
    special_items = [
        s | {"place": m["place"], "org_slug": m["org_slug"]}
        for m in org_metrics.values()
        for s in m.get("special_open", [])
    ]
    if special_items:
        lines += [
            "", "▶ SPECIAL MEETINGS WITH NO PUBLISHED MINUTES  ← story leads",
            "─" * 72,
            "  These are the highest-priority transparency gaps. Special meetings",
            "  often cover controversial or time-sensitive decisions.",
            "",
        ]
        for s in sorted(special_items, key=lambda x: x["date"]):
            lines.append(f"  {s['place'].upper()}  |  {_fmt_date(s['date'])}")
            lines.append(f"      {s['title'][:70]}")
            if s.get("url"):
                lines.append(f"      🔗 {s['url'][:70]}")

    lines += ["", "═" * 72,
              "  Source: OpenCommunity — opencommunityproject.org",
              "  Michigan OMA requires minutes within 8 business days of approval.",
              "═" * 72]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# HTML formatting
# ---------------------------------------------------------------------------

def format_html(org_metrics: dict[str, dict], title: str = None) -> str:
    c = _HTML_COLORS
    today = date.today().strftime("%B %-d, %Y")
    display_title = title or f"Transparency Scorecard — {today}"

    if not org_metrics:
        return f"<html><body><p>No data.</p></body></html>"

    grades = [m["grade"] for m in org_metrics.values()]
    grade_counts = {g: grades.count(g) for g in "ABCDF?"}
    total_open = sum(m["open_meetings_count"] for m in org_metrics.values())
    total_special = sum(len(m["special_open"]) for m in org_metrics.values())

    def grade_badge(g: str) -> str:
        bg = _GRADE_COLORS.get(g, "#888")
        label = _grade_label(g)
        return (f'<span style="background:{bg};color:#fff;padding:2px 8px;'
                f'border-radius:4px;font-weight:bold;font-size:13px">{g}</span>'
                f'&nbsp;<span style="font-size:11px;color:{c["subtext"]}">{label}</span>')

    # Stat cards
    stat_cards = ""
    stat_data = [
        (str(len(org_metrics)), "Bodies tracked"),
        (str(grade_counts.get("A", 0) + grade_counts.get("B", 0)), "A/B grade"),
        (str(grade_counts.get("F", 0)), "Grade F (critical)"),
        (str(total_open), "Open meetings"),
        (str(total_special), "Special meetings w/o minutes"),
    ]
    for val, label in stat_data:
        color = c["grade_f"] if "critical" in label.lower() or "Special" in label else c["accent"]
        stat_cards += f"""
<td style="padding:12px 20px;text-align:center;border-right:1px solid {c['border']}">
  <div style="font-size:28px;font-weight:bold;color:{color}">{val}</div>
  <div style="font-size:11px;color:{c['subtext']};margin-top:2px">{label}</div>
</td>"""

    # Main table rows — sorted by grade then coverage
    grade_order = {"F": 0, "D": 1, "C": 2, "B": 3, "A": 4, "?": 5}
    sorted_orgs = sorted(
        org_metrics.values(),
        key=lambda m: (grade_order.get(m["grade"], 9),
                       -(m.get("open_meetings_count") or 0))
    )

    table_rows = ""
    for m in sorted_orgs:
        cov = f"{m['coverage_pct']:.0f}%" if m["coverage_pct"] is not None else "—"
        cov_color = (
            c["grade_a"] if (m["coverage_pct"] or 0) >= 85 else
            c["grade_b"] if (m["coverage_pct"] or 0) >= 70 else
            c["grade_c"] if (m["coverage_pct"] or 0) >= 50 else
            c["grade_d"] if (m["coverage_pct"] or 0) >= 30 else
            c["grade_f"]
        )
        open_count = m["open_meetings_count"]
        open_cell = (
            f'<span style="color:{c["grade_f"]};font-weight:bold">{open_count}</span>'
            if open_count > 0 else
            f'<span style="color:{c["grade_a"]}">0</span>'
        )
        special_count = len(m.get("special_open", []))
        special_cell = (
            f'<span style="color:{c["grade_f"]};font-weight:bold">⚠ {special_count}</span>'
            if special_count > 0 else "—"
        )
        oldest = (
            f'<span style="color:{c["grade_f"]}">{_fmt_date(m["oldest_open_meeting"])}</span>'
            if m["oldest_open_meeting"] else "—"
        )
        last_min = _fmt_date(m["last_minutes_date"])

        bg = "#fff8f8" if m["grade"] in ("D", "F") else "#ffffff"
        table_rows += f"""
<tr style="border-bottom:1px solid {c['border']};background:{bg}">
  <td style="padding:8px 12px;font-weight:bold">{m['place']}</td>
  <td style="padding:8px 12px;font-size:11px;color:{c['subtext']}">{m['level']}</td>
  <td style="padding:8px 12px">{grade_badge(m['grade'])}</td>
  <td style="padding:8px 12px;font-weight:bold;color:{cov_color}">{cov}</td>
  <td style="padding:8px 12px;text-align:center">{open_cell}</td>
  <td style="padding:8px 12px;text-align:center">{special_cell}</td>
  <td style="padding:8px 12px;font-size:11px">{oldest}</td>
  <td style="padding:8px 12px;font-size:11px;color:{c['subtext']}">{last_min}</td>
</tr>"""

    # Special meetings section
    special_items = [
        s | {"place": m["place"], "level": m["level"]}
        for m in sorted_orgs
        for s in m.get("special_open", [])
    ]
    special_rows = ""
    if special_items:
        for s in sorted(special_items, key=lambda x: x["date"]):
            link = (f'<a href="{s["url"]}" style="color:{c["accent"]};font-size:11px">source</a>'
                    if s.get("url") else "")
            special_rows += f"""
<tr style="border-bottom:1px solid {c['border']}">
  <td style="padding:7px 12px;font-weight:bold">{s['place']}</td>
  <td style="padding:7px 12px">{_fmt_date(s['date'])}</td>
  <td style="padding:7px 12px;font-size:12px">{s['title'][:100]}</td>
  <td style="padding:7px 12px">{link}</td>
</tr>"""

    special_section = ""
    if special_rows:
        special_section = f"""
    <h3 style="color:{c['grade_f']};border-bottom:2px solid {c['border']};padding-bottom:6px;margin-top:28px">
      ⚠ Special Meetings Without Published Minutes — Story Leads
    </h3>
    <p style="font-size:12px;color:{c['subtext']}">
      Special meetings often cover controversial or time-sensitive decisions.
      These are the highest-priority transparency gaps to investigate or FOIA.
    </p>
    <table width="100%" style="border-collapse:collapse;font-size:13px">
      <tr style="background:{c['cat_bg']}">
        <th style="padding:7px 12px;text-align:left">Community</th>
        <th style="padding:7px 12px;text-align:left">Meeting Date</th>
        <th style="padding:7px 12px;text-align:left">Title</th>
        <th style="padding:7px 12px;text-align:left">Source</th>
      </tr>
      {special_rows}
    </table>"""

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
          font-size:26px;font-weight:bold">Transparency Scorecard</div>
      <div style="color:#a0b8d8;font-size:13px;margin-top:4px">
          West Michigan Open Meetings Watch &mdash; debatable</div>
    </td>
  </tr>

  <tr>
    <td style="background:{c['cat_bg']};padding:8px 32px;border-bottom:1px solid {c['border']}">
      <span style="font-size:13px;color:{c['subtext']}">{display_title}</span>
    </td>
  </tr>

  <tr>
    <td style="padding:0">
      <table width="100%" cellpadding="0" cellspacing="0"
          style="border-bottom:1px solid {c['border']}">
        <tr>{stat_cards}</tr>
      </table>
    </td>
  </tr>

  <tr><td style="padding:24px 32px">

    <p style="font-size:13px;color:{c['subtext']};margin-top:0">
      Michigan's Open Meetings Act requires minutes to be made available
      within 8 business days of approval. Grades reflect how consistently
      each body publishes minutes for meetings where an agenda was posted.
    </p>

    <h3 style="color:{c['accent']};border-bottom:2px solid {c['border']};padding-bottom:6px">
      Scorecard — All Bodies
    </h3>
    <table width="100%" style="border-collapse:collapse;font-size:13px">
      <tr style="background:{c['cat_bg']}">
        <th style="padding:8px 12px;text-align:left">Community</th>
        <th style="padding:8px 12px;text-align:left">Level</th>
        <th style="padding:8px 12px;text-align:left">Grade</th>
        <th style="padding:8px 12px;text-align:left">Coverage</th>
        <th style="padding:8px 12px;text-align:center">Open mtgs</th>
        <th style="padding:8px 12px;text-align:center">Special w/o min.</th>
        <th style="padding:8px 12px;text-align:left">Oldest gap</th>
        <th style="padding:8px 12px;text-align:left">Last minutes</th>
      </tr>
      {table_rows}
    </table>

    {special_section}

    <h3 style="color:{c['accent']};border-bottom:2px solid {c['border']};
        padding-bottom:6px;margin-top:28px">Grade Key</h3>
    <table style="font-size:13px;border-collapse:collapse">
      <tr><td style="padding:4px 12px">{grade_badge('A')}</td><td style="padding:4px 12px;color:{c['subtext']}">≥ 85% of old-enough meetings have published minutes</td></tr>
      <tr><td style="padding:4px 12px">{grade_badge('B')}</td><td style="padding:4px 12px;color:{c['subtext']}">≥ 70% coverage</td></tr>
      <tr><td style="padding:4px 12px">{grade_badge('C')}</td><td style="padding:4px 12px;color:{c['subtext']}">≥ 50% coverage — adequate but improvable</td></tr>
      <tr><td style="padding:4px 12px">{grade_badge('D')}</td><td style="padding:4px 12px;color:{c['subtext']}">≥ 30% coverage — concerning pattern</td></tr>
      <tr><td style="padding:4px 12px">{grade_badge('F')}</td><td style="padding:4px 12px;color:{c['subtext']}">Never published minutes OR &lt; 30% coverage — file a FOIA</td></tr>
    </table>

  </td></tr>

  <tr>
    <td style="background:{c['light_bg']};padding:16px 32px;
        border-top:1px solid {c['border']}">
      <p style="margin:0;font-size:11px;color:{c['subtext']};
          font-family:Helvetica,Arial,sans-serif">
        Generated by OpenCommunity &mdash; {footer_date}<br>
        Coverage = percentage of meetings (with published agendas, ≥{DEFAULT_MIN_AGE} days ago)
        that also have published minutes. "Open meetings" = meetings where agenda was
        published but minutes have not appeared. Data sourced from public government websites.
      </p>
    </td>
  </tr>

</table>
</td></tr>
</table>
</body>
</html>"""


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    parser = argparse.ArgumentParser(
        description="Government transparency accountability report",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --segment-dir output/mi
  %(prog)s --segment-dir output/mi --format html --output reports/transparency.html
  %(prog)s --segment-dir output/mi --level school
  %(prog)s --segment-dir output/mi --min-age 90 --since 2025-09-01
        """,
    )
    parser.add_argument("--segment-dir", dest="segment_dir", required=True,
                        help="Segment directory (e.g. output/mi)")
    parser.add_argument("--since", default=None,
                        help="Only include meetings on/after YYYY-MM-DD")
    parser.add_argument("--level", default=None,
                        choices=["county", "city", "township", "school"],
                        help="Filter to one government level")
    parser.add_argument("--min-age", dest="min_age", type=int, default=DEFAULT_MIN_AGE,
                        help=f"Days after meeting before flagging missing minutes "
                             f"(default: {DEFAULT_MIN_AGE})")
    parser.add_argument("--format", choices=["text", "html"], default="text",
                        help="Output format")
    parser.add_argument("--output", "-o", default=None,
                        help="Output file (default: stdout)")
    parser.add_argument("--title", default=None,
                        help="Custom report title")
    args = parser.parse_args()

    records = _load_records(
        Path(args.segment_dir),
        since=args.since,
        level_filter=args.level,
    )
    if not records:
        print("No records found. Run scrapers first.", file=sys.stderr)
        return 0

    org_metrics = compute_org_metrics(records, min_age_days=args.min_age)

    if args.format == "html":
        content = format_html(org_metrics, title=args.title)
    else:
        content = format_text(org_metrics, title=args.title)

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
