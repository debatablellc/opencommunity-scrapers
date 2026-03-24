"""
tools/digest.py
---------------
News briefing generator for the debatable local news workflow.

Transforms OpenCommunity civic data into publishable copy:
  - Terminal briefing      (internal review / daily rundown)
  - Social media posts     (ready-to-paste Facebook/NextDoor copy, one per story)
  - HTML email newsletter  (table-based, works in all email clients)

Pulls from meetings.json (tags + extracted PDF content: cases, dollar amounts,
vote records, public comments). Use --checkpoint to restrict to genuinely new
items since the last alert run.

Story types auto-detected from tags:
  data-center / moratorium / ai   → Tech & Data Policy
  tax-abatement / development     → Development & Economic
  budget / ordinance              → Budget & Finance
  broadband / energy              → Infrastructure
  public-safety / environment     → Public Safety & Environment
  planning-commission + cases     → Planning Actions
  school-board                    → Schools

Usage
-----
  # Full briefing to terminal (last 14 days)
  python -m tools.digest --segment-dir output/mi --since 14

  # Social posts only (this week's new items)
  python -m tools.digest --segment-dir output/mi --format social --since 7

  # HTML newsletter
  python -m tools.digest --segment-dir output/mi --format html --output output/newsletter.html

  # New items only (uses alert checkpoint)
  python -m tools.digest --segment-dir output/mi --checkpoint output/alert_state.json --new-only

  # From a pre-generated alert JSON file
  python -m tools.digest --alert-file output/alert_new_items.json --format social

  # All formats at once
  python -m tools.digest --segment-dir output/mi --format all --output output/digest

Dependencies: stdlib only
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

# ── Scoring ───────────────────────────────────────────────────────────────────

_TAG_SCORES: dict[str, int] = {
    "data-center":  12,
    "moratorium":   10,
    "ai":            9,
    "tax-abatement": 7,
    "ordinance":     6,
    "energy":        5,
    "broadband":     5,
    "environment":   4,
    "budget":        4,
    "housing":       3,
    "development":   3,
    "public-hearing": 2,
    "zoning":        2,
    "special-use":   2,
    "public-safety": 2,
}

_STORY_CATEGORIES: list[tuple[str, list[str]]] = [
    ("Tech & Data Policy",          ["data-center", "moratorium", "ai"]),
    ("Development & Economic",      ["tax-abatement", "development", "dda", "bra"]),
    ("Infrastructure",              ["broadband", "energy", "roads", "environment"]),
    ("Budget & Finance",            ["budget", "ordinance"]),
    ("Planning Actions",            ["planning-commission", "zba", "special-use", "zoning"]),
    ("Public Safety",               ["public-safety"]),
    ("Schools",                     ["school-board"]),
    ("Housing",                     ["housing"]),
]

_HASHTAG_MAP: dict[str, str] = {
    "data-center":          "#DataCenter",
    "moratorium":           "#Moratorium",
    "broadband":            "#Broadband",
    "zoning":               "#Zoning",
    "energy":               "#Energy",
    "ai":                   "#AI",
    "tax-abatement":        "#TaxAbatement",
    "planning-commission":  "#Planning",
    "ordinance":            "#Ordinance",
    "budget":               "#Budget",
    "housing":              "#Housing",
    "environment":          "#Environment",
    "public-safety":        "#PublicSafety",
    "development":          "#Development",
    "broadband":            "#Broadband",
}


def _score_record(r: dict) -> int:
    score = 0
    tags = set(r.get("tags", []))
    ex = r.get("extracted") or {}

    for t, pts in _TAG_SCORES.items():
        if t in tags:
            score += pts

    if ex.get("cases"):
        score += 5
    if ex.get("vote_records"):
        score += 3
    if ex.get("dollar_amounts"):
        score += 2
    if ex.get("public_comments"):
        score += min(len(ex.get("public_comments", [])), 4)

    return score


def _primary_tag(tags: list[str]) -> str:
    for t in ["data-center", "moratorium", "ai", "tax-abatement", "ordinance",
              "broadband", "energy", "budget", "housing", "development",
              "public-safety", "zoning"]:
        if t in tags:
            return t
    return tags[0] if tags else ""


def _category(tags: list[str]) -> str:
    tag_set = set(tags)
    for cat, cat_tags in _STORY_CATEGORIES:
        if any(t in tag_set for t in cat_tags):
            return cat
    return "General"


# ── Data loading ──────────────────────────────────────────────────────────────

def _load_records(segment_dir: Path) -> list[dict]:
    records = []
    for f in sorted(segment_dir.glob("*/*/meetings.json")):
        level = f.parts[-3]
        try:
            recs = json.loads(f.read_text())
        except Exception:
            continue
        for r in recs:
            r.setdefault("level", level)
            records.append(r)
    return records


def _filter_records(
    records: list[dict],
    since_days: Optional[int],
    since_date: Optional[str],
    checkpoint_urls: Optional[set[str]],
    new_only: bool,
) -> list[dict]:
    cutoff = None
    if since_date:
        cutoff = since_date
    elif since_days:
        cutoff = (date.today() - timedelta(days=since_days)).isoformat()

    out = []
    for r in records:
        d = (r.get("meeting_date") or "")[:10]
        if cutoff and d and d < cutoff:
            continue
        if new_only and checkpoint_urls is not None:
            if r.get("url", "") in checkpoint_urls:
                continue
        out.append(r)
    return out


# ── Story building ─────────────────────────────────────────────────────────────

def build_stories(records: list[dict], min_score: int = 2) -> list[dict]:
    """Score, filter, and package records into story dicts."""
    stories = []
    for r in records:
        score = _score_record(r)
        if score < min_score:
            continue
        tags = r.get("tags", [])
        stories.append({
            "record":      r,
            "score":       score,
            "primary_tag": _primary_tag(tags),
            "category":    _category(tags),
        })

    stories.sort(key=lambda s: s["score"], reverse=True)
    return stories


# ── Formatters ────────────────────────────────────────────────────────────────

def _fmt_date(d: Optional[str]) -> str:
    if not d:
        return ""
    try:
        return datetime.strptime(d[:10], "%Y-%m-%d").strftime("%B %-d, %Y")
    except (ValueError, TypeError):
        return d[:10]


def _fmt_dollars(amounts: list[dict], max_n: int = 4) -> str:
    return "  |  ".join(a.get("amount", "") for a in amounts[:max_n] if a.get("amount"))


def _fmt_vote(vote: dict) -> str:
    parts = []
    if vote.get("result"):
        parts.append(vote["result"])
    yeas = vote.get("yeas")
    nays = vote.get("nays")
    if yeas is not None and nays is not None:
        parts.append(f"{yeas}–{nays}")
    if vote.get("mover"):
        parts.append(f"moved by {vote['mover']}")
    return "  ".join(parts)


def _story_body_text(r: dict, indent: str = "    ") -> list[str]:
    """Lines of substance from extracted data (indent-prefixed)."""
    ex = r.get("extracted") or {}
    lines = []

    cases = ex.get("cases", [])
    for case in cases[:3]:
        parts = []
        if case.get("case_number"):
            parts.append(f"[{case['case_number']}]")
        if case.get("applicant"):
            parts.append(case["applicant"])
        if case.get("address"):
            parts.append(f"@ {case['address']}")
        if case.get("requested_action"):
            parts.append(f"— {case['requested_action'][:120]}")
        if parts:
            lines.append(indent + " ".join(parts))

    dollars = ex.get("dollar_amounts", [])
    if dollars:
        lines.append(indent + "💰 " + _fmt_dollars(dollars))

    votes = ex.get("vote_records", [])
    for v in votes[:2]:
        vstr = _fmt_vote(v)
        if vstr:
            lines.append(indent + "🗳  " + vstr)

    comments = ex.get("public_comments", [])
    if comments:
        opp = sum(1 for c in comments if c.get("sentiment") == "opposed")
        sup = sum(1 for c in comments if c.get("sentiment") == "support")
        line = f"👥 {len(comments)} residents commented"
        if opp or sup:
            parts = []
            if sup:
                parts.append(f"{sup} in favor")
            if opp:
                parts.append(f"{opp} opposed")
            line += " (" + ", ".join(parts) + ")"
        lines.append(indent + line)

    return lines


# ── Text (terminal) ────────────────────────────────────────────────────────────

def format_text(stories: list[dict], title: str = None) -> str:
    today = date.today().strftime("%B %-d, %Y")
    lines = [
        "═" * 72,
        f"  DEBATABLE BRIEFING  —  {title or today}",
        f"  West Michigan Civic Watch  |  {len(stories)} story item(s)",
        "═" * 72,
    ]

    # Group by category
    by_cat: dict[str, list[dict]] = {}
    for s in stories:
        by_cat.setdefault(s["category"], []).append(s)

    for cat, cat_stories in sorted(by_cat.items(), key=lambda x: -max(s["score"] for s in x[1])):
        lines.append(f"\n▶ {cat.upper()}")
        lines.append("─" * 72)
        for story in cat_stories:
            r = story["record"]
            place = r.get("place", "")
            body = r.get("body_name", "")
            d = _fmt_date(r.get("meeting_date"))
            atype = (r.get("asset_type") or "").upper()
            notable = ", ".join(story.get("record", {}).get("tags", [])[:5])

            lines.append(f"\n  {place.upper()}  —  {body}")
            lines.append(f"  {atype}  |  {d}  |  [{notable}]")
            lines.append(f"  {r.get('title', '')[:90]}")

            substance = _story_body_text(r, indent="  ")
            lines.extend(substance)

            lines.append(f"  🔗 {r.get('url', '')[:80]}")

    lines += ["", "═" * 72]
    return "\n".join(lines)


# ── Social posts ───────────────────────────────────────────────────────────────

_LEAD_TEMPLATES: dict[str, str] = {
    "moratorium":    "{place} just voted to halt new {what} development.",
    "data-center":   "Data center activity in {place}: {what}",
    "ai":            "AI infrastructure on the agenda in {place}.",
    "tax-abatement": "{place} is considering a tax abatement for a new development.",
    "ordinance":     "{place} adopted a new ordinance.",
    "broadband":     "Broadband expansion update from {place}.",
    "energy":        "Energy and infrastructure item in {place}.",
    "budget":        "Budget action from {place}.",
    "development":   "New development proposal in {place}.",
    "housing":       "Housing matter in {place}.",
    "public-safety": "Public safety item from {place}.",
    "zoning":        "Zoning decision in {place}.",
}


def _social_lead(r: dict, primary_tag: str) -> str:
    place = r.get("place", "your community")
    ex = r.get("extracted") or {}
    cases = ex.get("cases", [])
    what = ""
    if cases and cases[0].get("requested_action"):
        what = cases[0]["requested_action"][:80]
    elif "data-center" in (r.get("tags") or []):
        what = "data center"
    elif "moratorium" in (r.get("tags") or []):
        what = "new construction"

    tpl = _LEAD_TEMPLATES.get(primary_tag, "From {place}:")
    return tpl.format(place=place, what=what).rstrip(".")


def format_social(stories: list[dict], max_posts: int = 8) -> str:
    posts = []
    for i, story in enumerate(stories[:max_posts], 1):
        r = story["record"]
        ex = r.get("extracted") or {}
        place = r.get("place", "")
        body = r.get("body_name", "")
        d = _fmt_date(r.get("meeting_date"))
        tags = r.get("tags", [])
        primary = story["primary_tag"]

        lead = _social_lead(r, primary)
        post_lines = [lead, ""]

        # Substance paragraphs
        cases = ex.get("cases", [])
        if cases:
            for case in cases[:2]:
                parts = []
                if case.get("applicant"):
                    parts.append(f"Applicant: {case['applicant']}.")
                if case.get("address"):
                    parts.append(f"Location: {case['address']}.")
                if case.get("requested_action"):
                    parts.append(case["requested_action"][:160] + ".")
                if case.get("case_number"):
                    parts.append(f"Case #{case['case_number']}.")
                if parts:
                    post_lines.append(" ".join(parts))
            post_lines.append("")

        dollars = ex.get("dollar_amounts", [])
        if dollars:
            amt_strs = [a["amount"] for a in dollars[:3] if a.get("amount")]
            if amt_strs:
                post_lines.append("Key figures: " + "  |  ".join(amt_strs))
                post_lines.append("")

        votes = ex.get("vote_records", [])
        if votes:
            vstr = _fmt_vote(votes[0])
            if vstr:
                post_lines.append(f"Vote: {vstr}")
                post_lines.append("")

        comments = ex.get("public_comments", [])
        if comments:
            opp = sum(1 for c in comments if c.get("sentiment") == "opposed")
            sup = sum(1 for c in comments if c.get("sentiment") == "support")
            cline = f"{len(comments)} residents spoke at the meeting."
            if opp or sup:
                sentiment_parts = []
                if sup:
                    sentiment_parts.append(f"{sup} in favor")
                if opp:
                    sentiment_parts.append(f"{opp} opposed")
                cline += " " + ", ".join(sentiment_parts) + "."
            post_lines.append(cline)
            # Notable voices
            for c in comments[:2]:
                if c.get("name") and c.get("topic"):
                    post_lines.append(f'  "{c["name"]}" — {c["topic"][:100]}')
            post_lines.append("")

        # Source line
        post_lines.append(f"Source: {body}, {d}.")
        url = r.get("url", "")
        if url:
            post_lines.append(url)

        # Hashtags
        hashtags = []
        if place:
            hashtags.append("#" + place.replace(" ", "").replace(",", ""))
        hashtags += [_HASHTAG_MAP[t] for t in tags if t in _HASHTAG_MAP]
        hashtags += ["#debatable", "#WestMichigan"]
        hashtags = list(dict.fromkeys(hashtags))[:8]  # dedup, cap at 8
        post_lines.append("")
        post_lines.append(" ".join(hashtags))

        header = f"{'─'*60}\n  POST {i} of {min(len(stories), max_posts)}  |  {story['category']}"
        posts.append(header + "\n\n" + "\n".join(post_lines))

    return "\n\n".join(posts)


# ── HTML newsletter ────────────────────────────────────────────────────────────

_HTML_COLORS = {
    "header_bg":   "#1e3a5f",
    "header_text": "#ffffff",
    "accent":      "#1e50a0",
    "light_bg":    "#f4f7fb",
    "border":      "#d0dce8",
    "cat_bg":      "#eef3fa",
    "text":        "#222222",
    "subtext":     "#555555",
    "tag_bg":      "#dde8f5",
    "tag_text":    "#1e3a5f",
}


def _html_tag_pill(tag: str) -> str:
    c = _HTML_COLORS
    return (
        f'<span style="display:inline-block;margin:1px 3px;padding:2px 7px;'
        f'background:{c["tag_bg"]};color:{c["tag_text"]};border-radius:10px;'
        f'font-size:11px;font-family:monospace">{tag}</span>'
    )


def _html_story_card(story: dict) -> str:
    c = _HTML_COLORS
    r = story["record"]
    ex = r.get("extracted") or {}
    place = r.get("place", "")
    body = r.get("body_name", "")
    d = _fmt_date(r.get("meeting_date"))
    tags = r.get("tags", [])
    url = r.get("url", "")
    atype = (r.get("asset_type") or "").capitalize()

    tag_pills = "".join(_html_tag_pill(t) for t in tags[:6])

    # Build substance block
    substance_rows = []

    cases = ex.get("cases", [])
    for case in cases[:2]:
        parts = []
        if case.get("applicant"):
            parts.append(f"<strong>{case['applicant']}</strong>")
        if case.get("address"):
            parts.append(case["address"])
        if case.get("requested_action"):
            parts.append(case["requested_action"][:180])
        if case.get("case_number"):
            parts.append(f"<em>Case #{case['case_number']}</em>")
        if parts:
            substance_rows.append(
                f'<tr><td style="padding:3px 0;color:{c["subtext"]}">📋</td>'
                f'<td style="padding:3px 8px">' + " &mdash; ".join(parts) + "</td></tr>"
            )

    dollars = ex.get("dollar_amounts", [])
    if dollars:
        amt_strs = [a["amount"] for a in dollars[:4] if a.get("amount")]
        if amt_strs:
            substance_rows.append(
                f'<tr><td style="padding:3px 0;color:{c["subtext"]}">💰</td>'
                f'<td style="padding:3px 8px"><strong>'
                + " &nbsp;|&nbsp; ".join(amt_strs) + "</strong></td></tr>"
            )

    votes = ex.get("vote_records", [])
    for v in votes[:1]:
        vstr = _fmt_vote(v)
        if vstr:
            substance_rows.append(
                f'<tr><td style="padding:3px 0;color:{c["subtext"]}">🗳</td>'
                f'<td style="padding:3px 8px">{vstr}</td></tr>'
            )

    comments = ex.get("public_comments", [])
    if comments:
        opp = sum(1 for c in comments if c.get("sentiment") == "opposed")
        sup = sum(1 for c in comments if c.get("sentiment") == "support")
        cline = f"{len(comments)} residents commented"
        if sup or opp:
            parts = []
            if sup:
                parts.append(f"{sup} in favor")
            if opp:
                parts.append(f"{opp} opposed")
            cline += " (" + ", ".join(parts) + ")"
        substance_rows.append(
            f'<tr><td style="padding:3px 0;color:{c["subtext"]}">👥</td>'
            f'<td style="padding:3px 8px">{cline}</td></tr>'
        )

    substance_html = ""
    if substance_rows:
        substance_html = (
            f'<table style="margin:8px 0;width:100%;border-collapse:collapse">'
            + "".join(substance_rows) + "</table>"
        )

    source_link = ""
    if url:
        source_link = (
            f'<a href="{url}" style="color:{c["accent"]};font-size:12px;'
            f'text-decoration:none">🔗 View {atype}</a>'
        )

    return f"""
<table width="100%" cellpadding="0" cellspacing="0" style="
    margin:12px 0;border:1px solid {c['border']};border-radius:6px;
    background:#ffffff;border-collapse:collapse">
  <tr>
    <td style="padding:14px 18px">
      <div style="font-size:11px;color:{c['subtext']};text-transform:uppercase;
          letter-spacing:0.5px;margin-bottom:4px">{story['category']}</div>
      <div style="font-size:17px;font-weight:bold;color:{c['accent']};
          margin-bottom:2px">{place}</div>
      <div style="font-size:13px;color:{c['text']};margin-bottom:6px">
          {body} &middot; <em>{d}</em></div>
      {tag_pills}
      {substance_html}
      <div style="margin-top:8px">{source_link}</div>
    </td>
  </tr>
</table>"""


def _html_transparency_section(records: list[dict]) -> str:
    """Bodies with agendas but zero minutes in the last 90 days."""
    c = _HTML_COLORS
    agenda_orgs: set[str] = set()
    minutes_orgs: set[str] = set()
    cutoff = (date.today() - timedelta(days=90)).isoformat()

    for r in records:
        d = (r.get("meeting_date") or "")[:10]
        if d < cutoff:
            continue
        slug = r.get("org_slug", "")
        atype = r.get("asset_type", "")
        if atype == "agenda":
            agenda_orgs.add(slug)
        elif atype == "minutes":
            minutes_orgs.add(slug)

    gaps = sorted(agenda_orgs - minutes_orgs)
    if not gaps:
        return ""

    rows = "".join(
        f'<tr><td style="padding:4px 8px;font-family:monospace;font-size:12px">'
        f'{slug}</td><td style="padding:4px 8px;color:#e05030">No minutes (90 days)</td></tr>'
        for slug in gaps[:10]
    )

    return f"""
<h3 style="color:{c['accent']};border-bottom:2px solid {c['border']};
    padding-bottom:6px;margin-top:28px">Transparency Watch</h3>
<p style="color:{c['subtext']};font-size:13px">
    Bodies publishing agendas but no minutes in the last 90 days:
</p>
<table width="100%" style="border-collapse:collapse;font-size:13px">
  <tr style="background:{c['cat_bg']}">
    <th style="padding:4px 8px;text-align:left">Organization</th>
    <th style="padding:4px 8px;text-align:left">Status</th>
  </tr>
  {rows}
</table>"""


def format_html(stories: list[dict], all_records: list[dict], title: str = None) -> str:
    c = _HTML_COLORS
    today = date.today().strftime("%B %-d, %Y")
    display_title = title or f"West Michigan Civic Briefing — {today}"

    # Group stories by category
    by_cat: dict[str, list[dict]] = {}
    for s in stories:
        by_cat.setdefault(s["category"], []).append(s)

    sections_html = ""
    for cat, cat_stories in sorted(by_cat.items(), key=lambda x: -max(s["score"] for s in x[1])):
        card_html = "".join(_html_story_card(s) for s in cat_stories[:6])
        sections_html += f"""
<h3 style="color:{c['accent']};border-bottom:2px solid {c['border']};
    padding-bottom:6px;margin-top:28px">{cat}</h3>
{card_html}"""

    transparency = _html_transparency_section(all_records)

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

<!-- Container -->
<table width="640" cellpadding="0" cellspacing="0" style="background:#ffffff;
    border-radius:8px;overflow:hidden;max-width:640px;width:100%">

  <!-- Header -->
  <tr>
    <td style="background:{c['header_bg']};padding:28px 32px">
      <div style="font-family:Helvetica,Arial,sans-serif;color:{c['header_text']};
          font-size:28px;font-weight:bold;letter-spacing:-0.5px">debatable</div>
      <div style="color:#a0b8d8;font-size:13px;margin-top:4px">
          West Michigan Civic Intelligence</div>
    </td>
  </tr>

  <!-- Issue line -->
  <tr>
    <td style="background:{c['cat_bg']};padding:10px 32px;border-bottom:1px solid {c['border']}">
      <span style="font-family:Helvetica,Arial,sans-serif;font-size:13px;
          color:{c['subtext']}">{display_title}</span>
      &nbsp;&nbsp;
      <span style="font-family:monospace;font-size:11px;color:{c['subtext']}">
          {len(stories)} item(s) flagged</span>
    </td>
  </tr>

  <!-- Body -->
  <tr>
    <td style="padding:24px 32px">
      {sections_html}
      {transparency}
    </td>
  </tr>

  <!-- Footer -->
  <tr>
    <td style="background:{c['light_bg']};padding:16px 32px;
        border-top:1px solid {c['border']}">
      <p style="margin:0;font-size:11px;color:{c['subtext']};
          font-family:Helvetica,Arial,sans-serif">
        Generated by OpenCommunity &mdash; {footer_date}<br>
        Data sourced from public government records.
        <a href="https://opencommunityproject.org"
            style="color:{c['accent']}">opencommunityproject.org</a>
      </p>
    </td>
  </tr>

</table>
<!-- /Container -->

</td></tr>
</table>
</body>
</html>"""


# ── CLI ────────────────────────────────────────────────────────────────────────

def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    parser = argparse.ArgumentParser(
        description="OpenCommunity news digest — social posts, newsletter, briefing",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --segment-dir output/mi --since 7
  %(prog)s --segment-dir output/mi --format social --since 7
  %(prog)s --segment-dir output/mi --format html --output output/newsletter.html
  %(prog)s --segment-dir output/mi --format all --output output/digest
  %(prog)s --alert-file output/alert_new_items.json --format social
  %(prog)s --segment-dir output/mi --checkpoint output/alert_state.json --new-only
        """,
    )
    parser.add_argument("--segment-dir", dest="segment_dir",
                        help="Segment directory (output/mi)")
    parser.add_argument("--alert-file", dest="alert_file",
                        help="Pre-generated alert JSON (from tools.alert --format json)")
    parser.add_argument("--checkpoint", default=None,
                        help="Alert checkpoint file (output/alert_state.json)")
    parser.add_argument("--new-only", dest="new_only", action="store_true",
                        help="Only include items not in checkpoint")
    parser.add_argument("--since", type=int, default=14, metavar="DAYS",
                        help="Look back N days (default: 14)")
    parser.add_argument("--since-date", dest="since_date",
                        help="Look back to this date YYYY-MM-DD (overrides --since)")
    parser.add_argument("--min-score", dest="min_score", type=int, default=2,
                        help="Minimum story score to include (default: 2)")
    parser.add_argument("--max-posts", dest="max_posts", type=int, default=8,
                        help="Max social posts to generate (default: 8)")
    parser.add_argument("--format", choices=["text", "social", "html", "all"],
                        default="text",
                        help="Output format (default: text)")
    parser.add_argument("--output", "-o",
                        help="Output file (or base path for --format all)")
    parser.add_argument("--title", help="Custom title for the digest")
    args = parser.parse_args()

    # Load records
    records: list[dict] = []
    if args.alert_file:
        try:
            records = json.loads(Path(args.alert_file).read_text())
            log.info("Loaded %d records from %s", len(records), args.alert_file)
        except Exception as e:
            print(f"Error reading alert file: {e}", file=sys.stderr)
            return 1
    elif args.segment_dir:
        records = _load_records(Path(args.segment_dir))
        log.info("Loaded %d records from %s", len(records), args.segment_dir)
    else:
        parser.error("--segment-dir or --alert-file required")

    # Load checkpoint if filtering new-only
    checkpoint_urls: Optional[set[str]] = None
    if args.new_only or args.checkpoint:
        if args.checkpoint and Path(args.checkpoint).exists():
            try:
                data = json.loads(Path(args.checkpoint).read_text())
                checkpoint_urls = set(data.get("seen_urls", []))
            except Exception:
                checkpoint_urls = set()

    all_records = records  # keep for transparency section
    records = _filter_records(
        records,
        since_days=args.since,
        since_date=args.since_date,
        checkpoint_urls=checkpoint_urls,
        new_only=args.new_only,
    )

    stories = build_stories(records, min_score=args.min_score)
    log.info("%d stories scored, %d above threshold", len(records), len(stories))

    if not stories:
        print("No notable items found in the specified window.", file=sys.stderr)
        print("Try --since 30 or --min-score 1 to broaden the search.", file=sys.stderr)
        return 0

    def _write(content: str, path: Optional[str], suffix: str = "") -> None:
        if path:
            p = Path(path)
            if suffix:
                p = p.with_suffix(suffix)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
            print(f"Written → {p}", file=sys.stderr)
        else:
            print(content)

    fmt = args.format

    if fmt in ("text", "all"):
        content = format_text(stories, title=args.title)
        _write(content, args.output if fmt == "text" else (args.output + "_brief.txt") if args.output else None, "")

    if fmt in ("social", "all"):
        content = format_social(stories, max_posts=args.max_posts)
        _write(content, args.output if fmt == "social" else (args.output + "_social.txt") if args.output else None, "")

    if fmt in ("html", "all"):
        content = format_html(stories, all_records, title=args.title)
        out = args.output if fmt == "html" else (args.output + "_newsletter.html") if args.output else None
        if out and not out.endswith(".html"):
            out += ".html"
        _write(content, out, "")

    if fmt == "text" and not args.output:
        # Print story count summary at end
        print(f"\n{len(stories)} story item(s) in digest.", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
