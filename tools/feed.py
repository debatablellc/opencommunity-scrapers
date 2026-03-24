"""
tools/feed.py
-------------
Activity feed — recent meeting records filtered by interest, formatted as
a readable digest for monitoring what's happening across all covered bodies.

Modes
-----
  recent   Most recent N records across all orgs, optional interest filter
  digest   Weekly/monthly digest grouped by org, highlighting notable items
  watch    Continuous tail-style output (polls for new records)

Formats
-------
  text     Human-readable terminal output (default)
  json     Machine-readable JSON array
  rss      RSS 2.0 XML

Usage
-----
  # Latest 30 records across all bodies
  python -m tools.feed --segment-dir output/mi

  # Filter to planning commission and zoning records
  python -m tools.feed --segment-dir output/mi --interests planning-commission zoning

  # Data center watch feed
  python -m tools.feed --segment-dir output/mi --interests data-center moratorium tax-abatement --limit 50

  # Weekly digest
  python -m tools.feed --segment-dir output/mi --mode digest --period week

  # Monthly digest for a single county
  python -m tools.feed --segment-dir output/mi --mode digest --period month --slug barry-county-mi

  # JSON output for API/integration
  python -m tools.feed --segment-dir output/mi --interests data-center --format json

  # RSS feed file
  python -m tools.feed --segment-dir output/mi --interests planning-commission --format rss --output feed.rss

Dependencies: pandas
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

log = logging.getLogger(__name__)


def _load_records(segment_dir: Path) -> list[dict]:
    records = []
    for f in sorted(segment_dir.glob("*/*/meetings.json")):
        parts = f.parts
        level = parts[-3]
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
    interests: list[str] | None,
    slug: str | None,
    level: str | None,
    since: str | None,
    until: str | None,
    asset_types: list[str] | None,
    any_tag: bool = True,
) -> list[dict]:
    """Filter records by interest tags and other criteria."""
    results = []
    for r in records:
        if slug and r.get("org_slug") != slug:
            continue
        if level and r.get("level") != level:
            continue

        d = r.get("meeting_date") or ""
        if since and d < since:
            continue
        if until and d > until:
            continue

        if asset_types:
            if r.get("asset_type") not in asset_types:
                continue

        if interests:
            record_tags = set(r.get("tags", []))
            if any_tag:
                if not any(i in record_tags for i in interests):
                    continue
            else:
                if not all(i in record_tags for i in interests):
                    continue

        results.append(r)
    return results


def _notable_score(r: dict) -> int:
    """Score a record's notability for digest summaries."""
    score = 0
    tags = set(r.get("tags", []))
    if "data-center" in tags: score += 10
    if "ai" in tags: score += 9
    if "moratorium" in tags: score += 8
    if "tax-abatement" in tags: score += 6
    if "energy" in tags: score += 4
    if "broadband" in tags: score += 3
    if "packet" in r.get("asset_type", ""): score += 2
    if r.get("extracted"): score += 3
    return score


# ── Output formatters ─────────────────────────────────────────────────────────

def format_text_recent(records: list[dict], interests: list[str] | None = None) -> str:
    """Format records as a readable activity feed."""
    lines = []
    lines.append("=" * 72)
    lines.append("OPENCOMMUNITY ACTIVITY FEED")
    if interests:
        lines.append(f"Interest filter: {', '.join(interests)}")
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append("=" * 72)
    lines.append("")

    current_date = None
    for r in records:
        date = (r.get("meeting_date") or "")[:10]
        if date != current_date:
            if current_date is not None:
                lines.append("")
            lines.append(f"  ── {date or 'Undated'} " + "─" * max(0, 58 - len(date)))
            current_date = date

        slug = r.get("org_slug", "")
        body = r.get("body_name", "")
        atype = r.get("asset_type", "")
        title = r.get("title", "")
        url = r.get("url", "")
        tags = r.get("tags", [])

        # Interest tags that match (highlighted)
        matching = [t for t in tags if interests and t in interests]
        tag_str = "  [" + ", ".join(matching[:3]) + "]" if matching else ""

        lines.append(f"  {slug:<28} {atype:<8}  {body}")
        lines.append(f"  {title[:65]}{tag_str}")
        if url:
            lines.append(f"  {url[:72]}")
        lines.append("")

    lines.append(f"{len(records)} record(s)")
    return "\n".join(lines)


def format_text_digest(records: list[dict], period: str, interests: list[str] | None) -> str:
    """Format records as a digest grouped by week or month."""
    from itertools import groupby
    from collections import defaultdict

    # Group by period
    def period_key(r):
        d = r.get("meeting_date", "")[:10]
        if not d:
            return "unknown"
        try:
            dt = datetime.strptime(d, "%Y-%m-%d")
            if period == "week":
                # ISO week
                iso = dt.isocalendar()
                return f"{iso[0]}-W{iso[1]:02d}"
            elif period == "month":
                return d[:7]
            else:
                return d[:4]
        except ValueError:
            return "unknown"

    # Group by org within period
    periods_dict: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for r in records:
        pk = period_key(r)
        slug = r.get("org_slug", "unknown")
        periods_dict[pk][slug].append(r)

    lines = []
    lines.append("=" * 72)
    lines.append("OPENCOMMUNITY DIGEST")
    lines.append(f"Period: {period.upper()}")
    if interests:
        lines.append(f"Interests: {', '.join(interests)}")
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append("=" * 72)

    for pk in sorted(periods_dict.keys(), reverse=True):
        lines.append(f"\n{'='*72}")
        lines.append(f"  {pk}")
        lines.append(f"{'='*72}")

        orgs_in_period = periods_dict[pk]
        for slug, org_records in sorted(orgs_in_period.items()):
            # Sort by notability
            org_records.sort(key=_notable_score, reverse=True)
            bodies = set(r.get("body_name") for r in org_records)
            lines.append(f"\n  {slug}  ({len(org_records)} records, {len(bodies)} bod{'y' if len(bodies)==1 else 'ies'})")
            for r in org_records[:5]:  # top 5 per org per period
                date = (r.get("meeting_date") or "")[:10]
                atype = r.get("asset_type", "")
                title = r.get("title", "")[:60]
                tags = r.get("tags", [])
                notable_tags = [t for t in tags if t in {"data-center","ai","broadband","moratorium","tax-abatement","energy","zoning","development"}]
                tag_str = " [" + ",".join(notable_tags) + "]" if notable_tags else ""
                lines.append(f"    {date}  {atype:<8}  {title}{tag_str}")
            if len(org_records) > 5:
                lines.append(f"    ... and {len(org_records)-5} more")

    return "\n".join(lines)


def format_json(records: list[dict]) -> str:
    """Clean JSON output for API/integration use."""
    clean = []
    for r in records:
        clean.append({
            "org_slug":     r.get("org_slug"),
            "body_name":    r.get("body_name"),
            "place":        r.get("place"),
            "level":        r.get("level"),
            "asset_type":   r.get("asset_type"),
            "meeting_date": r.get("meeting_date"),
            "title":        r.get("title"),
            "url":          r.get("url"),
            "tags":         r.get("tags", []),
        })
    return json.dumps(clean, indent=2, default=str)


def format_rss(records: list[dict], title: str = "OpenCommunity Feed",
               link: str = "https://opencommunityproject.org") -> str:
    """RSS 2.0 XML feed."""
    now = datetime.now().strftime("%a, %d %b %Y %H:%M:%S +0000")
    items = []
    for r in records[:100]:  # RSS cap
        item_title = xml_escape(r.get("title") or "Meeting Document")
        item_link = xml_escape(r.get("url") or link)
        item_desc = xml_escape(
            f"{r.get('body_name', '')} — {r.get('asset_type', '')} — "
            f"Tags: {', '.join(r.get('tags', []))}"
        )
        item_date = r.get("meeting_date", "")
        items.append(f"""  <item>
    <title>{item_title}</title>
    <link>{item_link}</link>
    <description>{item_desc}</description>
    <pubDate>{item_date}</pubDate>
    <guid>{item_link}</guid>
  </item>""")

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>{xml_escape(title)}</title>
    <link>{xml_escape(link)}</link>
    <description>OpenCommunity local government meeting records</description>
    <lastBuildDate>{now}</lastBuildDate>
{''.join(items)}
  </channel>
</rss>"""


# ── CLI ───────────────────────────────────────────────────────────────────────

def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    parser = argparse.ArgumentParser(
        description="OpenCommunity activity feed",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --segment-dir output/mi
  %(prog)s --segment-dir output/mi --interests data-center moratorium
  %(prog)s --segment-dir output/mi --mode digest --period week
  %(prog)s --segment-dir output/mi --interests planning-commission --format json
  %(prog)s --segment-dir output/mi --interests data-center --format rss --output dc-feed.rss
  %(prog)s --segment-dir output/mi --since 2025-01-01 --interests planning-commission zba
        """,
    )

    parser.add_argument("--segment-dir", dest="segment_dir", required=True)
    parser.add_argument("--interests", "-i", nargs="+",
                        help="Interest tags to filter (OR logic)")
    parser.add_argument("--mode", choices=["recent", "digest"], default="recent",
                        help="Feed mode: recent (newest first) or digest (grouped by period)")
    parser.add_argument("--period", choices=["week", "month", "year"], default="week",
                        help="Digest period (default: week)")
    parser.add_argument("--slug", help="Filter to a single org_slug")
    parser.add_argument("--level", choices=["county", "city", "township", "school"])
    parser.add_argument("--since", help="Start date YYYY-MM-DD")
    parser.add_argument("--until", help="End date YYYY-MM-DD")
    parser.add_argument("--asset-types", dest="asset_types", nargs="+",
                        help="Filter to specific asset types")
    parser.add_argument("--limit", "-n", type=int, default=30,
                        help="Max records to show (default: 30)")
    parser.add_argument("--format", choices=["text", "json", "rss"], default="text")
    parser.add_argument("--output", "-o", help="Write to file instead of stdout")
    parser.add_argument("--feed-title", dest="feed_title",
                        default="OpenCommunity Feed",
                        help="RSS feed title")
    args = parser.parse_args()

    segment_dir = Path(args.segment_dir)
    records = _load_records(segment_dir)

    filtered = _filter_records(
        records,
        interests=args.interests,
        slug=args.slug,
        level=args.level,
        since=args.since,
        until=args.until,
        asset_types=args.asset_types,
    )

    # Sort newest first
    filtered.sort(key=lambda r: r.get("meeting_date") or "", reverse=True)

    if args.mode == "recent":
        filtered = filtered[:args.limit]

    # Format
    if args.format == "json":
        output = format_json(filtered)
    elif args.format == "rss":
        output = format_rss(filtered, title=args.feed_title)
    else:
        if args.mode == "digest":
            output = format_text_digest(filtered, args.period, args.interests)
        else:
            output = format_text_recent(filtered, args.interests)

    if args.output:
        Path(args.output).write_text(output)
        print(f"Written to {args.output}", file=sys.stderr)
    else:
        print(output)

    return 0


if __name__ == "__main__":
    sys.exit(main())
