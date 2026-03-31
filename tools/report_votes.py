"""
tools/report_votes.py
---------------------
Roll call and split-vote tracker for OpenCommunity meeting data.

Surfaces every recorded vote from extracted PDF content, with a focus on:
  - Split votes (the core accountability story — who dissented?)
  - Unanimous votes (useful as context or for pattern analysis)
  - Voting patterns by official and by body
  - Motions that failed

Works best after running PDF extraction (extract/pdf_extract.py), which
populates the `extracted.vote_records` field on each meeting record.

Usage
-----
  # All split votes to terminal (last 90 days)
  python -m tools.report_votes --segment-dir output/mi

  # HTML output with all votes
  python -m tools.report_votes --segment-dir output/mi --format html --output reports/votes.html

  # Only show genuinely contested votes
  python -m tools.report_votes --segment-dir output/mi --split-only

  # Since a specific date
  python -m tools.report_votes --segment-dir output/mi --since 2026-01-01

  # Focus on a single org
  python -m tools.report_votes --segment-dir output/mi --org cascade-township-mi

Outputs
-------
  Terminal text briefing, or HTML report if --output given.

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


# ── Data loading ──────────────────────────────────────────────────────────────

def _load_records(segment_dir: Path, since: Optional[str] = None,
                  org_filter: Optional[str] = None) -> list[dict]:
    records = []
    for f in sorted(segment_dir.glob("*/*/meetings.json")):
        level = f.parts[-3]
        try:
            recs = json.loads(f.read_text())
        except Exception:
            continue
        for r in recs:
            r.setdefault("level", level)
            if org_filter and r.get("org_slug", "") != org_filter:
                continue
            if since:
                d = (r.get("meeting_date") or "")[:10]
                if d and d < since:
                    continue
            records.append(r)
    return records


# ── Vote extraction ───────────────────────────────────────────────────────────

def extract_votes(records: list[dict]) -> list[dict]:
    """Pull every vote record out of extracted PDF data, enriched with meeting context."""
    votes = []
    for r in records:
        ex = r.get("extracted") or {}
        vote_records = ex.get("vote_records") or []
        if not vote_records:
            continue
        for v in vote_records:
            yeas = v.get("yeas")
            nays = v.get("nays")
            abstains = v.get("abstains", 0) or 0
            result = (v.get("result") or "").strip()

            # Determine split status
            is_split = False
            if yeas is not None and nays is not None:
                is_split = nays > 0 or abstains > 0
            elif result.lower() in ("failed", "denied", "rejected"):
                is_split = True

            votes.append({
                # Meeting context
                "org_slug":     r.get("org_slug", ""),
                "place":        r.get("place", ""),
                "body_name":    r.get("body_name", ""),
                "meeting_date": (r.get("meeting_date") or "")[:10],
                "asset_type":   r.get("asset_type", ""),
                "doc_title":    r.get("title", ""),
                "doc_url":      r.get("url", ""),
                "tags":         r.get("tags") or [],
                # Vote details
                "motion":       v.get("motion", ""),
                "result":       result,
                "yeas":         yeas,
                "nays":         nays,
                "abstains":     abstains if abstains else None,
                "mover":        v.get("mover", ""),
                "seconder":     v.get("seconder", ""),
                "yea_names":    v.get("yea_names") or [],
                "nay_names":    v.get("nay_names") or [],
                "abstain_names": v.get("abstain_names") or [],
                "is_split":     is_split,
                "failed":       result.lower() in ("failed", "denied", "rejected", "tabled"),
            })

    # Sort: split votes first, then by date descending
    votes.sort(key=lambda v: (not v["is_split"], v["meeting_date"]), reverse=False)
    votes.sort(key=lambda v: (not v["is_split"]))
    return votes


# ── Text formatting ────────────────────────────────────────────────────────────

def _fmt_date(d: str) -> str:
    if not d:
        return ""
    try:
        return datetime.strptime(d, "%Y-%m-%d").strftime("%B %-d, %Y")
    except (ValueError, TypeError):
        return d


def _vote_score_line(v: dict) -> str:
    parts = []
    if v["yeas"] is not None and v["nays"] is not None:
        parts.append(f"{v['yeas']}–{v['nays']}")
        if v["abstains"]:
            parts.append(f"{v['abstains']} abstain")
    if v["result"]:
        parts.append(v["result"].upper())
    return "  ".join(parts) if parts else "(no tally)"


def _names_line(label: str, names: list) -> str:
    if not names:
        return ""
    return f"    {label}: {', '.join(names)}"


def format_text(votes: list[dict], title: str = None, split_only: bool = False) -> str:
    today = date.today().strftime("%B %-d, %Y")
    shown = [v for v in votes if v["is_split"]] if split_only else votes
    split_count = sum(1 for v in votes if v["is_split"])
    failed_count = sum(1 for v in votes if v["failed"])

    lines = [
        "═" * 72,
        f"  ROLL CALL REPORT  —  {title or today}",
        f"  West Michigan Civic Watch  |  {len(votes)} vote(s) found",
        f"  Split: {split_count}  |  Failed/Denied: {failed_count}",
        "═" * 72,
    ]

    if not shown:
        lines.append("\n  No votes found in the specified window.")
        if split_only:
            lines.append("  Try removing --split-only to see all recorded votes.")
        return "\n".join(lines)

    # Split votes section
    split_votes = [v for v in shown if v["is_split"]]
    if split_votes:
        lines.append(f"\n▶ SPLIT VOTES  ({len(split_votes)} contested decisions)")
        lines.append("─" * 72)
        for v in split_votes:
            lines.append(f"\n  {v['place'].upper()}  —  {v['body_name']}")
            lines.append(f"  {_fmt_date(v['meeting_date'])}  |  {v['doc_title'][:70]}")
            if v["motion"]:
                lines.append(f"  Motion: {v['motion'][:100]}")
            lines.append(f"  {_vote_score_line(v)}")
            if v["mover"]:
                lines.append(f"    Moved by: {v['mover']}" + (f"  |  Seconded: {v['seconder']}" if v["seconder"] else ""))
            nay_line = _names_line("Nay", v["nay_names"])
            if nay_line:
                lines.append(nay_line)
            abstain_line = _names_line("Abstain", v["abstain_names"])
            if abstain_line:
                lines.append(abstain_line)
            yea_line = _names_line("Yea", v["yea_names"])
            if yea_line:
                lines.append(yea_line)
            if v["doc_url"]:
                lines.append(f"  🔗 {v['doc_url'][:80]}")

    # Failed votes
    failed_votes = [v for v in shown if v["failed"] and not v["is_split"]]
    if failed_votes:
        lines.append(f"\n▶ FAILED / DENIED  ({len(failed_votes)} motion(s))")
        lines.append("─" * 72)
        for v in failed_votes:
            lines.append(f"\n  {v['place'].upper()}  —  {v['body_name']}  |  {_fmt_date(v['meeting_date'])}")
            if v["motion"]:
                lines.append(f"  Motion: {v['motion'][:100]}")
            lines.append(f"  {_vote_score_line(v)}")

    if not split_only:
        unanimous = [v for v in shown if not v["is_split"] and not v["failed"]]
        if unanimous:
            lines.append(f"\n▶ UNANIMOUS  ({len(unanimous)} vote(s))")
            lines.append("─" * 72)

            # Group by body
            by_body: dict[str, list] = defaultdict(list)
            for v in unanimous:
                key = f"{v['place']} — {v['body_name']}"
                by_body[key].append(v)

            for body_key, body_votes in sorted(by_body.items()):
                lines.append(f"\n  {body_key}")
                for v in body_votes:
                    motion_snippet = v["motion"][:80] if v["motion"] else v["doc_title"][:80]
                    lines.append(f"    {_fmt_date(v['meeting_date'])}  |  {motion_snippet}")
                    lines.append(f"    {_vote_score_line(v)}")

    # Who voted nay? Cross-body tally
    all_nay_names: dict[str, int] = defaultdict(int)
    for v in votes:
        for name in v["nay_names"]:
            if name:
                all_nay_names[name.strip()] += 1
    if all_nay_names:
        lines.append(f"\n▶ DISSENTING VOTES BY OFFICIAL")
        lines.append("─" * 72)
        for name, count in sorted(all_nay_names.items(), key=lambda x: -x[1]):
            lines.append(f"  {name:<35}  {count} nay vote(s)")

    lines += ["", "═" * 72]
    return "\n".join(lines)


# ── HTML formatting ────────────────────────────────────────────────────────────

_HTML_COLORS = {
    "header_bg":   "#1e3a5f",
    "header_text": "#ffffff",
    "accent":      "#1e50a0",
    "light_bg":    "#f4f7fb",
    "border":      "#d0dce8",
    "cat_bg":      "#eef3fa",
    "text":        "#222222",
    "subtext":     "#555555",
    "split_bg":    "#fff4f2",
    "split_border":"#c04030",
    "fail_bg":     "#fffbe6",
    "fail_border": "#c0a020",
    "pass_bg":     "#f2fff4",
    "pass_border": "#30a050",
}


def _html_vote_card(v: dict) -> str:
    c = _HTML_COLORS
    is_split = v["is_split"]
    failed = v["failed"]

    if failed:
        bg, border = c["fail_bg"], c["fail_border"]
        badge = f'<span style="background:#c0a020;color:#fff;padding:2px 8px;border-radius:3px;font-size:11px;font-family:monospace">FAILED</span>'
    elif is_split:
        bg, border = c["split_bg"], c["split_border"]
        badge = f'<span style="background:#c04030;color:#fff;padding:2px 8px;border-radius:3px;font-size:11px;font-family:monospace">SPLIT</span>'
    else:
        bg, border = c["pass_bg"], c["pass_border"]
        badge = f'<span style="background:#30a050;color:#fff;padding:2px 8px;border-radius:3px;font-size:11px;font-family:monospace">UNANIMOUS</span>'

    score = _vote_score_line(v)
    motion_html = f'<div style="margin:6px 0;font-size:13px"><strong>Motion:</strong> {v["motion"][:200]}</div>' if v["motion"] else ""

    names_html = ""
    if v["nay_names"]:
        names_html += f'<div style="margin:4px 0;font-size:12px;color:#c04030"><strong>Nay:</strong> {", ".join(v["nay_names"])}</div>'
    if v["abstain_names"]:
        names_html += f'<div style="margin:4px 0;font-size:12px;color:#888"><strong>Abstain:</strong> {", ".join(v["abstain_names"])}</div>'
    if v["yea_names"] and (is_split or failed):
        names_html += f'<div style="margin:4px 0;font-size:12px;color:#30a050"><strong>Yea:</strong> {", ".join(v["yea_names"])}</div>'

    mover_html = ""
    if v["mover"]:
        mover_html = f'<span style="color:{c["subtext"]}">Moved by {v["mover"]}'
        if v["seconder"]:
            mover_html += f', seconded by {v["seconder"]}'
        mover_html += '</span>'

    link_html = ""
    if v["doc_url"]:
        link_html = f'<a href="{v["doc_url"]}" style="color:{c["accent"]};font-size:12px">🔗 Source document</a>'

    tags_html = ""
    if v["tags"]:
        tags_html = " ".join(
            f'<span style="background:#dde8f5;color:#1e3a5f;padding:1px 6px;border-radius:8px;font-size:11px;font-family:monospace">{t}</span>'
            for t in v["tags"][:5]
        )

    return f"""
<div style="margin:10px 0;padding:14px 18px;background:{bg};border:1px solid {border};
    border-radius:6px;border-left:4px solid {border}">
  <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:6px">
    <div>
      <span style="font-weight:bold;color:{c['accent']};font-size:15px">{v['place']}</span>
      <span style="color:{c['subtext']};font-size:13px"> &mdash; {v['body_name']}</span>
    </div>
    <div>{badge}</div>
  </div>
  <div style="font-size:12px;color:{c['subtext']};margin-bottom:4px">
    {_fmt_date(v['meeting_date'])} &middot; {v['doc_title'][:80]}
  </div>
  {tags_html}
  {motion_html}
  <div style="font-size:14px;font-weight:bold;margin:6px 0">{score}</div>
  {names_html}
  <div style="margin-top:6px;font-size:12px">{mover_html}</div>
  <div style="margin-top:8px">{link_html}</div>
</div>"""


def format_html(votes: list[dict], title: str = None) -> str:
    c = _HTML_COLORS
    today = date.today().strftime("%B %-d, %Y")
    display_title = title or f"Roll Call Report — {today}"
    split_count = sum(1 for v in votes if v["is_split"])
    failed_count = sum(1 for v in votes if v["failed"])

    split_votes  = [v for v in votes if v["is_split"]]
    failed_votes = [v for v in votes if v["failed"] and not v["is_split"]]
    pass_votes   = [v for v in votes if not v["is_split"] and not v["failed"]]

    # Dissent tally
    all_nay: dict[str, int] = defaultdict(int)
    for v in votes:
        for name in v["nay_names"]:
            if name:
                all_nay[name.strip()] += 1

    dissent_rows = "".join(
        f'<tr><td style="padding:4px 10px">{name}</td>'
        f'<td style="padding:4px 10px;color:#c04030;font-weight:bold">{cnt}</td></tr>'
        for name, cnt in sorted(all_nay.items(), key=lambda x: -x[1])
    )
    dissent_section = ""
    if all_nay:
        dissent_section = f"""
<h3 style="color:{c['accent']};border-bottom:2px solid {c['border']};padding-bottom:6px;margin-top:28px">
    Dissenting Votes by Official</h3>
<table style="border-collapse:collapse;font-size:13px;width:auto">
  <tr style="background:{c['cat_bg']}">
    <th style="padding:4px 10px;text-align:left">Official</th>
    <th style="padding:4px 10px;text-align:left">Nay votes</th>
  </tr>
  {dissent_rows}
</table>"""

    def _section(heading: str, vlist: list, color: str) -> str:
        if not vlist:
            return ""
        cards = "".join(_html_vote_card(v) for v in vlist)
        return f"""
<h3 style="color:{color};border-bottom:2px solid {c['border']};
    padding-bottom:6px;margin-top:28px">{heading} ({len(vlist)})</h3>
{cards}"""

    split_section  = _section("Split Votes", split_votes, "#c04030")
    failed_section = _section("Failed / Denied", failed_votes, "#c0a020")
    pass_section   = _section("Unanimous Votes", pass_votes, "#30a050")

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
<table width="680" cellpadding="0" cellspacing="0" style="background:#ffffff;
    border-radius:8px;overflow:hidden;max-width:680px;width:100%">

  <tr>
    <td style="background:{c['header_bg']};padding:28px 32px">
      <div style="font-family:Helvetica,Arial,sans-serif;color:{c['header_text']};
          font-size:26px;font-weight:bold">Roll Call Report</div>
      <div style="color:#a0b8d8;font-size:13px;margin-top:4px">
          West Michigan Civic Watch &mdash; debatable</div>
    </td>
  </tr>

  <tr>
    <td style="background:{c['cat_bg']};padding:10px 32px;
        border-bottom:1px solid {c['border']}">
      <span style="font-size:13px;color:{c['subtext']}">{display_title}</span>
      &nbsp;&nbsp;
      <span style="font-size:12px;color:{c['subtext']}">
          {len(votes)} vote(s) &mdash; {split_count} split &mdash; {failed_count} failed
      </span>
    </td>
  </tr>

  <tr>
    <td style="padding:24px 32px">
      {split_section}
      {failed_section}
      {dissent_section}
      {pass_section}
    </td>
  </tr>

  <tr>
    <td style="background:{c['light_bg']};padding:16px 32px;
        border-top:1px solid {c['border']}">
      <p style="margin:0;font-size:11px;color:{c['subtext']};
          font-family:Helvetica,Arial,sans-serif">
        Generated by OpenCommunity &mdash; {footer_date}<br>
        Votes sourced from public government meeting minutes.
      </p>
    </td>
  </tr>

</table>
</td></tr>
</table>
</body>
</html>"""


# ── CLI ────────────────────────────────────────────────────────────────────────

def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    parser = argparse.ArgumentParser(
        description="OpenCommunity roll call / split-vote tracker",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --segment-dir output/mi
  %(prog)s --segment-dir output/mi --split-only
  %(prog)s --segment-dir output/mi --since 2026-01-01 --format html --output reports/votes.html
  %(prog)s --segment-dir output/mi --org cascade-township-mi
        """,
    )
    parser.add_argument("--segment-dir", dest="segment_dir", required=True,
                        help="Segment directory (e.g. output/mi)")
    parser.add_argument("--since", default=None,
                        help="Only include votes from meetings on/after YYYY-MM-DD (default: last 90 days)")
    parser.add_argument("--org", default=None,
                        help="Filter to a specific org_slug")
    parser.add_argument("--split-only", dest="split_only", action="store_true",
                        help="Only show contested (non-unanimous) votes")
    parser.add_argument("--format", choices=["text", "html"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--output", "-o", default=None,
                        help="Output file path (default: stdout)")
    parser.add_argument("--title", default=None,
                        help="Custom report title")
    args = parser.parse_args()

    since = args.since
    if not since:
        since = (date.today() - timedelta(days=90)).isoformat()

    records = _load_records(Path(args.segment_dir), since=since, org_filter=args.org)
    if not records:
        print("No records found.", file=sys.stderr)
        return 0

    votes = extract_votes(records)
    if not votes:
        print(
            f"No vote records found in {len(records)} meeting documents.\n"
            "Run PDF extraction first: python -m extract.pdf_extract --segment-dir output/mi",
            file=sys.stderr,
        )
        return 0

    log.info("%d vote records extracted from %d meeting documents", len(votes), len(records))

    if args.format == "html":
        content = format_html(votes, title=args.title)
    else:
        content = format_text(votes, title=args.title, split_only=args.split_only)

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
