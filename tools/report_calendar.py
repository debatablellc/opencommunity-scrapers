"""
tools/report_calendar.py
-------------------------
Upcoming meeting calendar and pre-meeting social post generator.

Scans all records for agenda/notice documents dated in the coming days and
formats them as ready-to-post "Meeting Alert" social media posts. These
pre-meeting posts are one of the highest-engagement formats for local news —
residents want to know BEFORE a meeting, not after.

What it produces
----------------
  text     : Terminal listing of upcoming meetings with agenda links
  social   : Ready-to-paste Facebook/NextDoor posts (one per meeting)
  html     : Branded weekly calendar HTML (can be emailed or embedded)
  ical     : .ics calendar file (importable into Google Calendar, Outlook)

Usage
-----
  # See what's coming up this week (default: next 7 days)
  python -m tools.report_calendar --segment-dir output/mi

  # Social posts for upcoming meetings
  python -m tools.report_calendar --segment-dir output/mi --format social

  # HTML weekly calendar
  python -m tools.report_calendar --segment-dir output/mi \\
      --format html --output reports/calendar.html

  # iCal file for Google Calendar import
  python -m tools.report_calendar --segment-dir output/mi \\
      --format ical --output reports/upcoming.ics

  # Extend the window (next 14 days)
  python -m tools.report_calendar --segment-dir output/mi --days 14

  # Only high-interest bodies (tagged with notable topics)
  python -m tools.report_calendar --segment-dir output/mi --notable-only

Story angles this enables
--------------------------
  "MEETING ALERT: Cascade Township Planning Commission meets Tuesday 7pm.
   Agenda includes data center moratorium discussion.  [link]"

  "Your school board meets TONIGHT at 7pm. Agenda:
   - Budget amendment ($450K)
   - New AI policy for student devices
   [link to agenda PDF]"

The most impactful social posts are the ones that go up 24-48 hours
BEFORE a meeting, giving residents time to actually attend.

Dependencies: stdlib only
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

_HTML_COLORS = {
    "header_bg":   "#1e3a5f",
    "header_text": "#ffffff",
    "accent":      "#1e50a0",
    "light_bg":    "#f4f7fb",
    "border":      "#d0dce8",
    "cat_bg":      "#eef3fa",
    "text":        "#222222",
    "subtext":     "#555555",
}

# Tags that make a meeting higher priority for social posting
_NOTABLE_TAGS = {
    "data-center", "moratorium", "ai", "tax-abatement", "broadband",
    "energy", "housing", "ordinance", "public-hearing", "special-use",
    "environment", "budget", "public-safety",
}

# Body type tags that indicate a meeting body (not just doc type)
_BODY_TAGS = {
    "planning-commission", "zba", "township-board", "city-council",
    "county-board", "school-board", "dda", "bra",
}

# Hashtag map for social posts
_TAG_HASHTAGS = {
    "data-center":       "#DataCenter",
    "moratorium":        "#Moratorium",
    "ai":                "#AI",
    "tax-abatement":     "#TaxAbatement",
    "broadband":         "#Broadband",
    "energy":            "#SolarEnergy",
    "housing":           "#AffordableHousing",
    "ordinance":         "#LocalLaw",
    "public-hearing":    "#PublicHearing",
    "environment":       "#Environment",
    "budget":            "#Budget",
    "public-safety":     "#PublicSafety",
    "school-board":      "#SchoolBoard",
    "planning-commission": "#PlanningCommission",
    "county-board":      "#CountyBoard",
    "city-council":      "#CityCouncil",
    "township-board":    "#Township",
}


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def _load_upcoming(
    segment_dir: Path,
    days_ahead: int = 7,
    since: Optional[str] = None,
    notable_only: bool = False,
) -> list[dict]:
    """
    Load records whose meeting_date falls within [today, today + days_ahead].
    Asset types: agenda, packet, notice (these are pre-meeting documents).
    """
    today = date.today()
    window_end = today + timedelta(days=days_ahead)
    today_str = today.isoformat()
    end_str = window_end.isoformat()

    records = []
    seen_keys: set[str] = set()  # deduplicate by (org_slug, body_name, meeting_date)

    for f in sorted(segment_dir.glob("*/*/meetings.json")):
        level = f.parts[-3]
        try:
            recs = json.loads(f.read_text())
        except Exception:
            continue
        for r in recs:
            atype = r.get("asset_type", "")
            if atype not in ("agenda", "packet", "notice"):
                continue
            mdate = (r.get("meeting_date") or "")[:10]
            if not mdate:
                continue
            # Within the window
            if mdate < today_str or mdate > end_str:
                continue
            if since and mdate < since:
                continue

            # Dedup: one entry per (org_slug, body_name, date)
            key = (r.get("org_slug", ""), r.get("body_name", ""), mdate)
            if key in seen_keys:
                # Keep the one with more tags or better URL
                continue
            seen_keys.add(key)

            if notable_only:
                tags = set(r.get("tags") or [])
                if not (tags & _NOTABLE_TAGS):
                    continue

            r = dict(r)
            r["level"] = level
            records.append(r)

    # Sort by date then by place
    records.sort(key=lambda r: (r.get("meeting_date", ""), r.get("place", "")))
    return records


# ---------------------------------------------------------------------------
# Grouping helpers
# ---------------------------------------------------------------------------

def _group_by_date(records: list[dict]) -> dict[str, list[dict]]:
    by_date: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        mdate = (r.get("meeting_date") or "")[:10]
        by_date[mdate].append(r)
    return dict(sorted(by_date.items()))


def _day_label(date_str: str) -> str:
    """Return 'Today', 'Tomorrow', 'Monday March 25', etc."""
    try:
        d = date.fromisoformat(date_str)
    except ValueError:
        return date_str
    today = date.today()
    delta = (d - today).days
    if delta == 0:
        return f"TODAY — {d.strftime('%A, %B %-d')}"
    if delta == 1:
        return f"TOMORROW — {d.strftime('%A, %B %-d')}"
    return d.strftime("%A, %B %-d")


def _extract_agenda_highlights(record: dict) -> list[str]:
    """Pull 1-3 agenda items from extracted content."""
    extracted = record.get("extracted") or {}
    items = extracted.get("agenda_items") or []
    highlights = []
    for item in items[:5]:
        text = item.get("item", "").strip()
        # Skip boilerplate
        if re.search(
            r"call to order|pledge|roll call|approval of (agenda|minutes)|adjourn",
            text, re.IGNORECASE,
        ):
            continue
        if len(text) > 15:
            highlights.append(text[:120])
        if len(highlights) >= 3:
            break
    return highlights


def _meeting_time_from_title(title: str) -> Optional[str]:
    """Try to extract a meeting time from the document title."""
    m = re.search(r"\b(\d{1,2}:\d{2}\s*(?:a\.?m\.?|p\.?m\.?)|\d{1,2}\s*(?:a\.?m\.?|p\.?m\.?))",
                  title, re.IGNORECASE)
    return m.group(0).strip() if m else None


# ---------------------------------------------------------------------------
# Text output
# ---------------------------------------------------------------------------

def format_text(records: list[dict], days: int = 7) -> str:
    today = date.today().strftime("%B %-d, %Y")
    lines = [
        "═" * 72,
        f"  UPCOMING MEETINGS  —  Next {days} Days  ({today})",
        f"  West Michigan Civic Watch  |  debatable",
        "═" * 72,
    ]

    if not records:
        lines.append(f"\n  No published agendas found for the next {days} days.")
        lines.append("  This is normal if scrapes haven't run recently,")
        lines.append("  or if bodies haven't posted their agendas yet.")
        return "\n".join(lines)

    lines.append(f"\n  {len(records)} upcoming meeting(s) with published agendas\n")

    by_date = _group_by_date(records)
    for dstr, recs in by_date.items():
        lines.append(f"\n  ── {_day_label(dstr)} ──")
        for r in recs:
            tags = r.get("tags") or []
            notable_tags = sorted(set(tags) & _NOTABLE_TAGS)
            tag_str = f"  [{', '.join(notable_tags[:4])}]" if notable_tags else ""
            lines.append(f"\n  {r.get('place', '').upper()}  |  {r.get('body_name', '')}")
            lines.append(f"  {r.get('title', '')[:70]}{tag_str}")
            if r.get("url"):
                lines.append(f"  🔗 {r['url'][:70]}")
            virtual_url = (r.get("extracted") or {}).get("virtual_url")
            if virtual_url:
                lines.append(f"  💻 Virtual: {virtual_url[:70]}")
            highlights = _extract_agenda_highlights(r)
            if highlights:
                lines.append("  Agenda items:")
                for h in highlights:
                    lines.append(f"    • {h}")

    lines += ["", "═" * 72]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Social posts output
# ---------------------------------------------------------------------------

def format_social(records: list[dict], days: int = 7) -> str:
    if not records:
        return (f"No published agendas found for the next {days} days.\n"
                "Check back after agendas are posted.")

    today = date.today()
    posts = []

    for r in records:
        mdate_str = (r.get("meeting_date") or "")[:10]
        try:
            mdate = date.fromisoformat(mdate_str)
        except ValueError:
            continue

        delta = (mdate - today).days
        urgency = "TONIGHT" if delta == 0 else ("TOMORROW" if delta == 1 else
                  mdate.strftime("%A").upper())

        place = r.get("place", "").title()
        body = r.get("body_name", "")
        url = r.get("url", "") or r.get("source_url", "")
        tags = r.get("tags") or []
        notable_tags = sorted(set(tags) & _NOTABLE_TAGS)

        # Build agenda summary
        highlights = _extract_agenda_highlights(r)
        agenda_section = ""
        if highlights:
            agenda_section = "\n\nOn the agenda:\n" + "\n".join(f"• {h}" for h in highlights)

        # Virtual join link
        virtual_url = (r.get("extracted") or {}).get("virtual_url")
        virtual_section = f"\n\n💻 Join online: {virtual_url}" if virtual_url else ""

        # Build hashtags
        place_hash = "#" + re.sub(r"[^A-Za-z0-9]", "", place)
        level = r.get("level", "")
        level_hash = {"county": "#CountyGov", "city": "#CityCouncil",
                      "township": "#Township", "school": "#SchoolBoard"}.get(level, "#LocalGov")
        topic_hashes = " ".join(_TAG_HASHTAGS.get(t, "") for t in notable_tags[:3] if t in _TAG_HASHTAGS)
        hashtag_line = f"\n\n{place_hash} {level_hash} #WestMichigan {topic_hashes}".strip()

        # Urgency line
        date_display = mdate.strftime("%A, %B %-d")
        time_hint = _meeting_time_from_title(r.get("title", ""))
        time_str = f" at {time_hint}" if time_hint else ""

        post = (
            f"📋 MEETING ALERT — {urgency}\n\n"
            f"{body} meets {date_display}{time_str}.\n"
            f"{place}, {r.get('state', 'MI').upper()}"
            f"{agenda_section}"
            f"{virtual_section}\n\n"
            f"Agenda: {url}"
            f"{hashtag_line}"
        )
        posts.append(post)

    separator = "\n\n" + "─" * 50 + "\n\n"
    header = (f"UPCOMING MEETINGS — Next {days} Days\n"
              f"Generated by OpenCommunity\n\n"
              + "═" * 50 + "\n\n")
    return header + separator.join(posts)


# ---------------------------------------------------------------------------
# HTML calendar output
# ---------------------------------------------------------------------------

def format_html(records: list[dict], days: int = 7, title: str = None) -> str:
    c = _HTML_COLORS
    today_dt = date.today()
    today_str = today_dt.strftime("%B %-d, %Y")
    display_title = title or f"Upcoming Meetings — Week of {today_str}"

    if not records:
        empty_msg = f"""
        <p style="color:{c['subtext']};font-size:14px">
          No published agendas found for the next {days} days.<br>
          Check back after government bodies post their weekly agendas
          (typically 48-72 hours before meetings).
        </p>"""
        by_date_html = empty_msg
    else:
        by_date = _group_by_date(records)
        by_date_html = ""

        for dstr, recs in by_date.items():
            try:
                day_dt = date.fromisoformat(dstr)
            except ValueError:
                continue
            delta = (day_dt - today_dt).days
            if delta == 0:
                day_bg = "#fff3cd"
                day_label = f"<strong>TODAY</strong> — {day_dt.strftime('%A, %B %-d')}"
            elif delta == 1:
                day_bg = "#e8f4fd"
                day_label = f"<strong>TOMORROW</strong> — {day_dt.strftime('%A, %B %-d')}"
            else:
                day_bg = c["cat_bg"]
                day_label = day_dt.strftime("%A, %B %-d")

            meeting_cards = ""
            for r in recs:
                tags = r.get("tags") or []
                notable_tags = sorted(set(tags) & _NOTABLE_TAGS)
                tag_pills = " ".join(
                    f'<span style="background:#dde8f5;color:#1e3a5f;padding:1px 6px;'
                    f'border-radius:8px;font-size:10px;font-family:monospace">{t}</span>'
                    for t in notable_tags[:4]
                )
                highlights = _extract_agenda_highlights(r)
                agenda_html = ""
                if highlights:
                    items_html = "".join(f"<li>{h}</li>" for h in highlights)
                    agenda_html = (f'<ul style="margin:6px 0 0 0;padding-left:18px;'
                                   f'font-size:12px;color:{c["subtext"]}">{items_html}</ul>')

                url = r.get("url", "") or r.get("source_url", "")
                link_html = (f'<a href="{url}" style="color:{c["accent"]};font-size:11px;'
                             f'text-decoration:none">View Agenda →</a>'
                             if url else "")
                virtual_url = (r.get("extracted") or {}).get("virtual_url")
                virtual_html = (
                    f'&nbsp;&nbsp;<a href="{virtual_url}" style="color:#2a7a40;font-size:11px;'
                    f'text-decoration:none">💻 Join Online →</a>'
                    if virtual_url else ""
                )

                meeting_cards += f"""
<div style="background:#ffffff;border:1px solid {c['border']};border-radius:6px;
    padding:12px 16px;margin-bottom:10px">
  <div style="font-weight:bold;color:{c['text']}">{r.get('body_name', '')}</div>
  <div style="font-size:12px;color:{c['subtext']};margin-top:2px">
      {r.get('place', '')} &middot; {r.get('level', '').title()}
  </div>
  <div style="margin-top:6px">{tag_pills}</div>
  {agenda_html}
  <div style="margin-top:8px">{link_html}{virtual_html}</div>
</div>"""

            by_date_html += f"""
<div style="margin-bottom:20px">
  <div style="background:{day_bg};padding:8px 16px;border-radius:4px;
      font-size:14px;margin-bottom:10px;font-family:Helvetica,Arial,sans-serif">
    {day_label}
  </div>
  {meeting_cards}
</div>"""

    footer_dt = datetime.now().strftime("%B %-d, %Y at %-I:%M %p")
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
<table width="680" cellpadding="0" cellspacing="0" style="background:#ffffff;
    border-radius:8px;overflow:hidden;max-width:680px;width:100%">

  <tr>
    <td style="background:{c['header_bg']};padding:28px 32px">
      <div style="font-family:Helvetica,Arial,sans-serif;color:{c['header_text']};
          font-size:26px;font-weight:bold">Upcoming Meetings</div>
      <div style="color:#a0b8d8;font-size:13px;margin-top:4px">
          West Michigan Civic Calendar &mdash; debatable &mdash; {today_str}</div>
    </td>
  </tr>

  <tr>
    <td style="background:{c['cat_bg']};padding:10px 32px;
        border-bottom:1px solid {c['border']}">
      <span style="font-size:13px;color:{c['subtext']}">
        {display_title} &nbsp;&bull;&nbsp;
        {len(records)} meeting(s) with published agendas
      </span>
    </td>
  </tr>

  <tr><td style="padding:24px 32px">
    {by_date_html}
  </td></tr>

  <tr>
    <td style="background:{c['light_bg']};padding:16px 32px;
        border-top:1px solid {c['border']}">
      <p style="margin:0;font-size:11px;color:{c['subtext']};
          font-family:Helvetica,Arial,sans-serif">
        Generated by OpenCommunity &mdash; {footer_dt}<br>
        Upcoming meetings sourced from published government agendas.
        Meeting times are approximate — check the agenda PDF for confirmed time and location.
      </p>
    </td>
  </tr>

</table>
</td></tr>
</table>
</body>
</html>"""


# ---------------------------------------------------------------------------
# iCal (.ics) output
# ---------------------------------------------------------------------------

def format_ical(records: list[dict]) -> str:
    """
    Generate an iCalendar (.ics) file for Google Calendar / Outlook import.
    Each upcoming meeting becomes a calendar event.
    """
    today = datetime.utcnow()
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//OpenCommunity//West Michigan Civic Calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:West Michigan Government Meetings",
        f"X-WR-CALDESC:Upcoming local government meetings from OpenCommunity",
    ]

    for r in records:
        mdate_str = (r.get("meeting_date") or "")[:10]
        try:
            mdate = date.fromisoformat(mdate_str)
        except ValueError:
            continue

        # Use DATE (all-day) since we rarely know exact meeting time
        dtstart = mdate.strftime("%Y%m%d")
        dtend = (mdate + timedelta(days=1)).strftime("%Y%m%d")

        summary = f"{r.get('body_name', '')} — {r.get('place', '')}"
        description = r.get("title", "")
        url = r.get("url", "") or r.get("source_url", "")
        if url:
            description += f"\\nAgenda: {url}"

        virtual_url = (r.get("extracted") or {}).get("virtual_url")
        if virtual_url:
            description += f"\\nJoin online: {virtual_url}"

        tags = r.get("tags") or []
        notable = sorted(set(tags) & _NOTABLE_TAGS)
        if notable:
            description += f"\\nTopics: {', '.join(notable)}"

        uid = str(uuid.uuid4())
        dtstamp = today.strftime("%Y%m%dT%H%M%SZ")

        # Use virtual URL as the calendar event URL if available, otherwise agenda link
        event_url = virtual_url or url

        vevent = [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{dtstamp}",
            f"DTSTART;VALUE=DATE:{dtstart}",
            f"DTEND;VALUE=DATE:{dtend}",
            f"SUMMARY:{_ical_escape(summary)}",
            f"DESCRIPTION:{_ical_escape(description)}",
        ]
        if event_url:
            vevent.append(f"URL:{event_url}")
        vevent.append("END:VEVENT")
        lines += vevent

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines)


def _ical_escape(s: str) -> str:
    """Escape special characters for iCal."""
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    parser = argparse.ArgumentParser(
        description="Upcoming meeting calendar and pre-meeting social post generator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --segment-dir output/mi
  %(prog)s --segment-dir output/mi --format social
  %(prog)s --segment-dir output/mi --format html --output reports/calendar.html
  %(prog)s --segment-dir output/mi --format ical --output reports/upcoming.ics
  %(prog)s --segment-dir output/mi --days 14 --notable-only
        """,
    )
    parser.add_argument("--segment-dir", dest="segment_dir", required=True)
    parser.add_argument("--days", type=int, default=7,
                        help="Days ahead to look for meetings (default: 7)")
    parser.add_argument("--since", default=None,
                        help="Only include records on/after YYYY-MM-DD")
    parser.add_argument("--notable-only", dest="notable_only",
                        action="store_true", default=False,
                        help="Only show meetings tagged with notable topics")
    parser.add_argument("--format", choices=["text", "social", "html", "ical"],
                        default="text", help="Output format (default: text)")
    parser.add_argument("--output", "-o", default=None,
                        help="Output file (default: stdout)")
    parser.add_argument("--title", default=None,
                        help="Custom title for HTML output")
    args = parser.parse_args()

    records = _load_upcoming(
        Path(args.segment_dir),
        days_ahead=args.days,
        since=args.since,
        notable_only=args.notable_only,
    )

    if args.format == "social":
        content = format_social(records, days=args.days)
    elif args.format == "html":
        content = format_html(records, days=args.days, title=args.title)
    elif args.format == "ical":
        content = format_ical(records)
    else:
        content = format_text(records, days=args.days)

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
