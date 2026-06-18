"""
tools/report_money.py
---------------------
Dollar amount tracker for OpenCommunity meeting data.

Aggregates all dollar amounts extracted from government meeting documents and
surfaces the biggest financial decisions being made locally. Answers the
core local journalism question: "How is public money being spent or approved?"

Works best after PDF extraction (extract/pdf_extract.py), which populates
the `extracted.dollar_amounts` field. Also picks up amounts from record titles
using a lightweight regex pass.

Key story angles this surfaces:
  - Largest single-item approvals by org
  - Budget totals vs. individual contracts/abatements
  - Tax abatements and their dollar value
  - Infrastructure spending (roads, broadband, utilities)
  - Comparing financial activity across communities

Usage
-----
  # All dollar amounts to terminal (last 90 days)
  python -m tools.report_money --segment-dir output/mi

  # HTML report
  python -m tools.report_money --segment-dir output/mi --format html --output reports/money.html

  # Focused on a specific topic
  python -m tools.report_money --segment-dir output/mi --tag tax-abatement

  # Since a date
  python -m tools.report_money --segment-dir output/mi --since 2026-01-01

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

# Regex to parse dollar strings like "$1.2M", "$450,000", "$3.5 million", "$1B"
# Note: single-letter suffixes (M/B/K) are only trusted when the number is "short"
# (no internal commas, i.e. not already in full numeric form) to avoid false
# positives from PDF table artifacts like "$47,600\nB" where B is a column header.
# Requires word boundary after suffix to avoid matching "$500.00 Board" as $500B
# or "$6000 model" as $6M.
_AMOUNT_RE = re.compile(
    r"\$\s*([\d,]+(?:\.\d+)?)\s*(million|billion|thousand|M(?=\b)|B(?=\b)|K(?=\b))?",
    re.IGNORECASE,
)


def _parse_dollar_value(amount_str: str) -> Optional[float]:
    """Parse a dollar string to a float (in dollars). Returns None on failure.

    Multiplier rules:
    - Spelled-out multipliers ("million", "billion", "thousand") are always trusted.
    - Single-letter M/B/K are only trusted when the numeric part is "short":
      no commas AND no decimal point AND ≤ 4 digits.  This handles "$2.3M" and
      "$500M" but rejects "$500.00 B" and "$47,600\\nB" (PDF table artifacts).
    """
    # Normalise whitespace including newlines
    s = re.sub(r"\s+", " ", amount_str.strip())
    m = _AMOUNT_RE.search(s)
    if not m:
        return None
    try:
        raw_num = m.group(1)          # e.g. "2,763,935" or "500.00" or "2.3"
        num = float(raw_num.replace(",", ""))
        raw_suffix = (m.group(2) or "").strip().lower()

        # Spelled-out multipliers — always unambiguous
        if raw_suffix == "billion":
            num *= 1_000_000_000
        elif raw_suffix == "million":
            num *= 1_000_000
        elif raw_suffix == "thousand":
            num *= 1_000
        elif raw_suffix in ("b", "m", "k"):
            # Single-letter suffix: trust only for genuine shorthand notation.
            # Rules:
            #   - No commas (already-full amounts like "$47,600" are not shorthand)
            #   - At most 1 decimal digit (currency ".00" format is not shorthand)
            #   - Integer part is ≤ 3 digits, i.e. ≤ 999 (rules out "$6000 m" where
            #     "m" is a truncated word like "model", not a multiplier)
            decimal_digits = len(raw_num.split(".")[1]) if "." in raw_num else 0
            int_digits = len(raw_num.split(".")[0])
            if "," not in raw_num and decimal_digits <= 1 and int_digits <= 3:
                if raw_suffix == "b":
                    num *= 1_000_000_000
                elif raw_suffix == "m":
                    num *= 1_000_000
                elif raw_suffix == "k":
                    num *= 1_000
            # else: treat as full dollar amount, ignore the trailing letter
        return num
    except (ValueError, TypeError):
        return None


def _fmt_dollar(val: float) -> str:
    """Human-readable dollar string."""
    if val >= 1_000_000_000:
        return f"${val/1_000_000_000:.2f}B"
    elif val >= 1_000_000:
        return f"${val/1_000_000:.2f}M"
    elif val >= 1_000:
        return f"${val/1_000:.1f}K"
    else:
        return f"${val:,.0f}"


# ── Data loading ──────────────────────────────────────────────────────────────

def _load_records(segment_dir: Path, since: Optional[str] = None,
                  tag_filter: Optional[str] = None) -> list[dict]:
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
            if tag_filter and tag_filter not in (r.get("tags") or []):
                continue
            records.append(r)
    return records


# ── Amount extraction ─────────────────────────────────────────────────────────

def extract_amounts(records: list[dict]) -> list[dict]:
    """
    Extract all dollar mentions from extracted PDF data and record titles.
    Returns a flat list of amount events, each with full meeting context.
    """
    items = []
    for r in records:
        ex = r.get("extracted") or {}
        amounts_raw = ex.get("dollar_amounts") or []

        # Also scan title for dollar mentions if no extracted amounts
        if not amounts_raw:
            title = r.get("title", "")
            for m in _AMOUNT_RE.finditer(title):
                amounts_raw.append({"amount": m.group(0), "context": title[:120]})

        for a in amounts_raw:
            amount_str = a.get("amount", "")
            parsed = _parse_dollar_value(amount_str)
            if parsed is None or parsed < 1000:  # Skip trivial amounts
                continue

            items.append({
                "org_slug":     r.get("org_slug", ""),
                "place":        r.get("place", ""),
                "body_name":    r.get("body_name", ""),
                "meeting_date": (r.get("meeting_date") or "")[:10],
                "asset_type":   r.get("asset_type", ""),
                "doc_title":    r.get("title", ""),
                "doc_url":      r.get("url", ""),
                "tags":         r.get("tags") or [],
                "amount_str":   amount_str.strip(),
                "amount_val":   parsed,
                "context":      (a.get("context") or a.get("description") or "")[:200],
            })

    items.sort(key=lambda x: x["amount_val"], reverse=True)
    return items


# ── Text formatting ────────────────────────────────────────────────────────────

def _fmt_date(d: str) -> str:
    if not d:
        return ""
    try:
        return datetime.strptime(d, "%Y-%m-%d").strftime("%B %-d, %Y")
    except (ValueError, TypeError):
        return d


def _org_summary(items: list[dict]) -> dict[str, dict]:
    """Roll up total and max amount by org."""
    by_org: dict[str, dict] = {}
    for item in items:
        slug = item["org_slug"]
        if slug not in by_org:
            by_org[slug] = {
                "place": item["place"],
                "total": 0.0,
                "max": 0.0,
                "count": 0,
                "items": [],
            }
        by_org[slug]["total"] += item["amount_val"]
        by_org[slug]["max"] = max(by_org[slug]["max"], item["amount_val"])
        by_org[slug]["count"] += 1
        by_org[slug]["items"].append(item)
    return by_org


def format_text(items: list[dict], title: str = None) -> str:
    today = date.today().strftime("%B %-d, %Y")
    total_val = sum(i["amount_val"] for i in items)

    lines = [
        "═" * 72,
        f"  DOLLAR TRACKER  —  {title or today}",
        f"  West Michigan Civic Watch  |  {len(items)} amount(s) found",
        f"  Total value tracked: {_fmt_dollar(total_val)}",
        "═" * 72,
    ]

    if not items:
        lines.append("\n  No dollar amounts found.")
        lines.append("  Run PDF extraction first: python -m extract.pdf_extract --segment-dir output/mi")
        return "\n".join(lines)

    # Top 15 individual amounts
    lines.append(f"\n▶ LARGEST INDIVIDUAL AMOUNTS")
    lines.append("─" * 72)
    for item in items[:15]:
        lines.append(f"\n  {_fmt_dollar(item['amount_val']):<12}  {item['place'].upper()}  —  {item['body_name']}")
        lines.append(f"                {_fmt_date(item['meeting_date'])}")
        lines.append(f"                {item['doc_title'][:70]}")
        if item["context"] and item["context"] != item["doc_title"]:
            lines.append(f"                \"{item['context'][:100]}\"")
        tags = ", ".join(item["tags"][:4])
        if tags:
            lines.append(f"                [{tags}]")
        if item["doc_url"]:
            lines.append(f"                🔗 {item['doc_url'][:70]}")

    # By-org summary (sorted by total)
    by_org = _org_summary(items)
    lines.append(f"\n▶ BY ORGANIZATION (total tracked)")
    lines.append("─" * 72)
    for slug, data in sorted(by_org.items(), key=lambda x: -x[1]["total"]):
        lines.append(
            f"  {data['place']:<30}  total: {_fmt_dollar(data['total']):<12}  "
            f"max: {_fmt_dollar(data['max']):<12}  ({data['count']} amounts)"
        )

    # By tag (what topics have the most money)
    tag_totals: dict[str, float] = defaultdict(float)
    tag_counts: dict[str, int] = defaultdict(int)
    for item in items:
        for tag in item["tags"]:
            tag_totals[tag] += item["amount_val"]
            tag_counts[tag] += 1
    if tag_totals:
        lines.append(f"\n▶ BY TOPIC TAG")
        lines.append("─" * 72)
        for tag, total in sorted(tag_totals.items(), key=lambda x: -x[1])[:12]:
            lines.append(f"  {tag:<30}  {_fmt_dollar(total):<12}  ({tag_counts[tag]} amounts)")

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
}


def format_html(items: list[dict], title: str = None) -> str:
    c = _HTML_COLORS
    today = date.today().strftime("%B %-d, %Y")
    display_title = title or f"Dollar Tracker — {today}"
    total_val = sum(i["amount_val"] for i in items)

    # Top amounts table
    top_rows = ""
    for item in items[:30]:
        tag_pills = " ".join(
            f'<span style="background:#dde8f5;color:#1e3a5f;padding:1px 5px;border-radius:8px;'
            f'font-size:10px;font-family:monospace">{t}</span>'
            for t in item["tags"][:4]
        )
        context_html = f'<br><em style="color:{c["subtext"]};font-size:11px">{item["context"][:150]}</em>' if item["context"] and item["context"] != item["doc_title"] else ""
        link_html = f'<a href="{item["doc_url"]}" style="color:{c["accent"]};font-size:11px">source</a>' if item["doc_url"] else ""
        top_rows += f"""
<tr style="border-bottom:1px solid {c['border']}">
  <td style="padding:8px 12px;font-size:18px;font-weight:bold;color:{c['accent']};
      white-space:nowrap">{_fmt_dollar(item['amount_val'])}</td>
  <td style="padding:8px 12px">
    <div style="font-weight:bold;color:{c['text']}">{item['place']}</div>
    <div style="font-size:12px;color:{c['subtext']}">{item['body_name']} &middot; {_fmt_date(item['meeting_date'])}</div>
    <div style="font-size:12px;margin-top:3px">{item['doc_title'][:100]}{context_html}</div>
    <div style="margin-top:4px">{tag_pills} {link_html}</div>
  </td>
</tr>"""

    # By-org summary
    by_org = _org_summary(items)
    org_rows = ""
    for slug, data in sorted(by_org.items(), key=lambda x: -x[1]["total"]):
        org_rows += f"""
<tr style="border-bottom:1px solid {c['border']}">
  <td style="padding:6px 12px;font-weight:bold">{data['place']}</td>
  <td style="padding:6px 12px;color:{c['accent']};font-weight:bold">{_fmt_dollar(data['total'])}</td>
  <td style="padding:6px 12px;color:{c['subtext']}">{_fmt_dollar(data['max'])}</td>
  <td style="padding:6px 12px;color:{c['subtext']}">{data['count']}</td>
</tr>"""

    # By-tag summary
    tag_totals: dict[str, float] = defaultdict(float)
    tag_counts: dict[str, int] = defaultdict(int)
    for item in items:
        for tag in item["tags"]:
            tag_totals[tag] += item["amount_val"]
            tag_counts[tag] += 1
    tag_rows = ""
    for tag, total in sorted(tag_totals.items(), key=lambda x: -x[1])[:15]:
        tag_rows += f"""
<tr style="border-bottom:1px solid {c['border']}">
  <td style="padding:6px 12px;font-family:monospace;font-size:12px">{tag}</td>
  <td style="padding:6px 12px;color:{c['accent']};font-weight:bold">{_fmt_dollar(total)}</td>
  <td style="padding:6px 12px;color:{c['subtext']}">{tag_counts[tag]}</td>
</tr>"""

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
<table width="720" cellpadding="0" cellspacing="0" style="background:#ffffff;
    border-radius:8px;overflow:hidden;max-width:720px;width:100%">

  <tr>
    <td style="background:{c['header_bg']};padding:28px 32px">
      <div style="font-family:Helvetica,Arial,sans-serif;color:{c['header_text']};
          font-size:26px;font-weight:bold">Dollar Tracker</div>
      <div style="color:#a0b8d8;font-size:13px;margin-top:4px">
          West Michigan Public Finance Watch &mdash; debatable</div>
    </td>
  </tr>

  <tr>
    <td style="background:{c['cat_bg']};padding:10px 32px;
        border-bottom:1px solid {c['border']}">
      <span style="font-size:13px;color:{c['subtext']}">{display_title}</span>
      &nbsp;&nbsp;
      <span style="font-size:12px;color:{c['subtext']}">
          {len(items)} amounts &mdash; total: <strong>{_fmt_dollar(total_val)}</strong>
      </span>
    </td>
  </tr>

  <tr><td style="padding:24px 32px">

    <h3 style="color:{c['accent']};border-bottom:2px solid {c['border']};
        padding-bottom:6px">Largest Amounts</h3>
    <table width="100%" style="border-collapse:collapse;font-size:13px">
      <tr style="background:{c['cat_bg']}">
        <th style="padding:8px 12px;text-align:left">Amount</th>
        <th style="padding:8px 12px;text-align:left">Source</th>
      </tr>
      {top_rows}
    </table>

    <h3 style="color:{c['accent']};border-bottom:2px solid {c['border']};
        padding-bottom:6px;margin-top:28px">By Organization</h3>
    <table width="100%" style="border-collapse:collapse;font-size:13px">
      <tr style="background:{c['cat_bg']}">
        <th style="padding:6px 12px;text-align:left">Community</th>
        <th style="padding:6px 12px;text-align:left">Total tracked</th>
        <th style="padding:6px 12px;text-align:left">Largest single item</th>
        <th style="padding:6px 12px;text-align:left">Count</th>
      </tr>
      {org_rows}
    </table>

    <h3 style="color:{c['accent']};border-bottom:2px solid {c['border']};
        padding-bottom:6px;margin-top:28px">By Topic</h3>
    <table width="100%" style="border-collapse:collapse;font-size:13px">
      <tr style="background:{c['cat_bg']}">
        <th style="padding:6px 12px;text-align:left">Tag</th>
        <th style="padding:6px 12px;text-align:left">Total</th>
        <th style="padding:6px 12px;text-align:left">Mentions</th>
      </tr>
      {tag_rows}
    </table>

  </td></tr>

  <tr>
    <td style="background:{c['light_bg']};padding:16px 32px;
        border-top:1px solid {c['border']}">
      <p style="margin:0;font-size:11px;color:{c['subtext']};
          font-family:Helvetica,Arial,sans-serif">
        Generated by OpenCommunity &mdash; {footer_date}<br>
        Dollar amounts sourced from public government meeting documents.
        Totals are additive across documents and may include duplicates.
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
        description="OpenCommunity dollar amount tracker",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --segment-dir output/mi
  %(prog)s --segment-dir output/mi --since 2026-01-01
  %(prog)s --segment-dir output/mi --tag tax-abatement
  %(prog)s --segment-dir output/mi --format html --output reports/money.html
        """,
    )
    parser.add_argument("--segment-dir", dest="segment_dir", required=True,
                        help="Segment directory (e.g. output/mi)")
    parser.add_argument("--since", default=None,
                        help="Only include records from meetings on/after YYYY-MM-DD (default: last 90 days)")
    parser.add_argument("--tag", default=None,
                        help="Filter to records with this tag (e.g. tax-abatement, budget)")
    parser.add_argument("--min-amount", dest="min_amount", type=float, default=1000,
                        help="Minimum dollar value to include (default: 1000)")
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

    records = _load_records(Path(args.segment_dir), since=since, tag_filter=args.tag)
    if not records:
        print("No records found.", file=sys.stderr)
        return 0

    items = extract_amounts(records)
    items = [i for i in items if i["amount_val"] >= args.min_amount]

    if not items:
        print(
            f"No dollar amounts found in {len(records)} records for the specified window.\n"
            "Try --since 180 or run PDF extraction first:\n"
            "  python -m extract.pdf_extract --segment-dir output/mi",
            file=sys.stderr,
        )
        return 0

    if args.format == "html":
        content = format_html(items, title=args.title)
    else:
        content = format_text(items, title=args.title)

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
