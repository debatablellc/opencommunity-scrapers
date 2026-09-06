"""
tools/alert.py
--------------
New-item detector and upcoming meeting reminder for continuous monitoring
and social media alerting.

Compares the current segment data against a saved checkpoint (a set of
previously-seen URLs) and emits only the records that are NEW since the
last run. Designed to be consumed by debatable-pl for AI enrichment and
social media draft generation.

Checkpoint file: {checkpoint_path}  (default: output/alert_state.json)
  Format: {"seen_urls": ["https://...", ...], "last_run": "2026-03-21T18:00:00"}

Output (--format json):
  [
    {
      "org_slug":     "grandville-mi",
      "body_name":    "Grandville Planning Commission",
      "place":        "Grandville",
      "level":        "city",
      "asset_type":   "agenda",
      "meeting_date": "2026-03-04",
      "title":        "Planning Commission Agenda — 2026-03-04",
      "url":          "https://...",
      "tags":         ["agenda", "data-center", "planning-commission", "zoning"],
      "is_notable":   true,
      "notable_tags": ["data-center"],
      "alert_score":  10
    },
    ...
  ]

Usage
-----
  # Check for new items (default: data-center, ai, moratorium, etc.)
  python -m tools.alert --segment-dir output/mi

  # Check and save checkpoint (marks items as seen)
  python -m tools.alert --segment-dir output/mi --save

  # Upcoming meeting reminders (meetings within next 2 days that have agendas)
  python -m tools.alert --segment-dir output/mi --mode upcoming --within-days 2

  # Upcoming reminders for next 7 days, all bodies
  python -m tools.alert --segment-dir output/mi --mode upcoming --within-days 7 --all-tags

  # Output JSON for debatable-pl
  python -m tools.alert --segment-dir output/mi --save --format json

  # Combined: new items + upcoming reminders in one JSON payload
  python -m tools.alert --segment-dir output/mi --mode both --save --format json

Dependencies: none (stdlib only)
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

# Tags that make an item "notable" for social media alerting
NOTABLE_TAGS = {
    "data-center":   10,
    "ai":            9,
    "moratorium":    8,
    "brownfield":    7,   # incentive-vote countdown clock (LBRA -> hearing -> vote)
    "lbra":          7,
    "bra":           6,   # tagger's body-type tag for brownfield redevelopment authorities
    "tax-abatement": 6,
    "notice":        5,   # a formal public-hearing / legal notice just posted
    "energy":        4,
    "broadband":     3,
    "zoning":        2,
    "development":   1,
    "public-hearing": 1,
}

# Default interest filter — items must match at least one of these to be alerted
DEFAULT_INTERESTS = {
    "data-center", "ai", "broadband", "moratorium", "tax-abatement", "energy",
    "brownfield", "lbra", "bra", "notice", "public-hearing",
    "planning-commission", "county-board", "school-board",
}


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


def _load_checkpoint(checkpoint_path: Path) -> dict:
    if checkpoint_path.exists():
        try:
            return json.loads(checkpoint_path.read_text())
        except Exception:
            pass
    return {"seen_urls": [], "last_run": None}


def _save_checkpoint(checkpoint_path: Path, seen_urls: set[str]) -> None:
    data = {
        "seen_urls": sorted(seen_urls),
        "last_run": datetime.now().isoformat(),
    }
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    checkpoint_path.write_text(json.dumps(data, indent=2))
    log.info("Checkpoint saved: %d seen URLs", len(seen_urls))


def _alert_score(tags: list[str]) -> int:
    return sum(NOTABLE_TAGS.get(t, 0) for t in tags)


def _find_new_items(
    records: list[dict],
    seen_urls: set[str],
    interests: set[str] | None,
    since: str | None,
) -> list[dict]:
    """Return records that are new (URL not in checkpoint) and match interests."""
    new_items = []
    for r in records:
        url = r.get("url", "")
        if not url or url in seen_urls:
            continue

        # Date filter
        if since:
            d = r.get("meeting_date") or ""
            if d and d < since:
                continue

        tags = set(r.get("tags", []))

        # Interest filter
        if interests and not any(t in tags for t in interests):
            continue

        score = _alert_score(list(tags))
        notable_tags = [t for t in r.get("tags", []) if t in NOTABLE_TAGS]

        extracted = r.get("extracted") or {}
        item: dict = {
            "org_slug":     r.get("org_slug"),
            "body_name":    r.get("body_name"),
            "place":        r.get("place"),
            "level":        r.get("level"),
            "asset_type":   r.get("asset_type"),
            "meeting_date": r.get("meeting_date"),
            "title":        r.get("title"),
            "url":          url,
            "tags":         r.get("tags", []),
            "is_notable":   score > 0,
            "notable_tags": notable_tags,
            "alert_score":  score,
        }
        # Surface NLP-enriched fields when available
        if extracted.get("summary"):
            item["summary"] = extracted["summary"]
        if extracted.get("comment_summary"):
            item["comment_summary"] = extracted["comment_summary"]
        if extracted.get("known_actors"):
            # Only include recognized actors (those with a label)
            item["known_actors"] = [a for a in extracted["known_actors"] if a.get("label")]
        if extracted.get("dollar_amounts"):
            item["dollar_amounts"] = extracted["dollar_amounts"][:5]
        if extracted.get("action_items"):
            item["action_items"] = extracted["action_items"][:5]
        new_items.append(item)

    # Sort by alert_score descending, then date descending
    new_items.sort(
        key=lambda x: (x["alert_score"], x.get("meeting_date") or ""),
        reverse=True,
    )
    return new_items


def _find_upcoming(
    records: list[dict],
    within_days: int,
    interests: set[str] | None,
    today: str | None = None,
) -> list[dict]:
    """Return agendas/packets for meetings happening within the next N days."""
    from datetime import date, timedelta
    today_date = date.fromisoformat(today) if today else date.today()
    window_end = (today_date + timedelta(days=within_days)).isoformat()
    today_str = today_date.isoformat()

    upcoming = []
    # Deduplicate by (body_name, meeting_date) — keep packet over agenda
    best: dict[tuple, dict] = {}
    for r in records:
        md = (r.get("meeting_date") or "")[:10]
        if not md or md < today_str or md > window_end:
            continue
        if r.get("asset_type") not in ("agenda", "packet"):
            continue

        tags = set(r.get("tags", []))
        if interests and not any(t in tags for t in interests):
            continue

        key = (r.get("body_name", ""), md)
        existing = best.get(key)
        # Prefer packets over agendas
        if existing is None or (r.get("asset_type") == "packet" and existing.get("asset_type") == "agenda"):
            days_away = (date.fromisoformat(md) - today_date).days
            score = _alert_score(list(tags))
            extracted = r.get("extracted") or {}
            entry: dict = {
                "org_slug":      r.get("org_slug"),
                "body_name":     r.get("body_name"),
                "place":         r.get("place"),
                "level":         r.get("level"),
                "asset_type":    r.get("asset_type"),
                "meeting_date":  md,
                "days_until":    days_away,
                "title":         r.get("title"),
                "url":           r.get("url"),
                "tags":          r.get("tags", []),
                "notable_tags":  [t for t in r.get("tags", []) if t in NOTABLE_TAGS],
                "alert_score":   score,
                "reminder_type": "upcoming",
            }
            if extracted.get("summary"):
                entry["summary"] = extracted["summary"]
            if extracted.get("known_actors"):
                entry["known_actors"] = [a for a in extracted["known_actors"] if a.get("label")]
            if extracted.get("action_items"):
                entry["action_items"] = extracted["action_items"][:3]
            best[key] = entry

    return sorted(best.values(), key=lambda x: (x["meeting_date"], -x["alert_score"]))


def format_upcoming_text(items: list[dict], within_days: int) -> str:
    from datetime import date
    today = date.today().isoformat()
    lines = ["=" * 72, f"OPENCOMMUNITY UPCOMING MEETINGS — Next {within_days} days"]
    lines.append(f"Today: {today}  |  Meetings with published agendas")
    lines.append(f"Found: {len(items)} meetings")
    lines.append("=" * 72)

    if not items:
        lines.append("\nNo upcoming meetings with published agendas in this window.")
        return "\n".join(lines)

    for item in items:
        days = item["days_until"]
        when = "TODAY" if days == 0 else ("TOMORROW" if days == 1 else f"In {days} days")
        notable_str = ""
        if item["notable_tags"]:
            notable_str = "  [" + ", ".join(item["notable_tags"]) + "]"
        lines.append(f"\n  {when} ({item['meeting_date']}) — {item['org_slug']}")
        lines.append(f"  {item['body_name']}{notable_str}")
        lines.append(f"  {item['asset_type'].title()}: {item['url'][:70]}")
    return "\n".join(lines)


def format_text(items: list[dict]) -> str:
    lines = ["=" * 72, "OPENCOMMUNITY ALERT — NEW ITEMS"]
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"New items: {len(items)}")
    lines.append("=" * 72)

    if not items:
        lines.append("\nNo new items matching your interests.")
        return "\n".join(lines)

    notable = [x for x in items if x["is_notable"]]
    regular = [x for x in items if not x["is_notable"]]

    if notable:
        lines.append(f"\n{'━'*72}")
        lines.append(f"  NOTABLE ({len(notable)} items)")
        lines.append(f"{'━'*72}")
        for item in notable:
            lines.extend(_format_item(item))

    if regular:
        lines.append(f"\n{'─'*72}")
        lines.append(f"  Other new items ({len(regular)})")
        lines.append(f"{'─'*72}")
        for item in regular[:20]:  # cap at 20 for text output
            lines.extend(_format_item(item))
        if len(regular) > 20:
            lines.append(f"  ... and {len(regular) - 20} more")

    return "\n".join(lines)


def _format_item(item: dict) -> list[str]:
    notable_str = ""
    if item["notable_tags"]:
        notable_str = "  [" + ", ".join(item["notable_tags"]) + "]"
    date_str = (item.get("meeting_date") or "")[:10]
    lines = [
        f"\n  {item['org_slug']:<30} {date_str}",
        f"  {item['body_name']}",
        f"  {item['title'][:70]}{notable_str}",
        f"  {item['url'][:72]}",
    ]

    # Summary
    if item.get("summary"):
        lines.append(f"  ↳ {item['summary'][:160]}")

    # Community voice — public comment sentiment
    cs = item.get("comment_summary") or {}
    if cs.get("count"):
        parts = [f"{cs['count']} residents spoke"]
        sentiment_parts = []
        if cs.get("opposed"):
            sentiment_parts.append(f"{cs['opposed']} opposed")
        if cs.get("in_favor"):
            sentiment_parts.append(f"{cs['in_favor']} in favor")
        if cs.get("neutral"):
            sentiment_parts.append(f"{cs['neutral']} neutral")
        if sentiment_parts:
            parts.append("(" + ", ".join(sentiment_parts) + ")")
        lines.append("  👥 " + " ".join(parts))
        for h in (cs.get("highlights") or [])[:2]:
            sentiment_label = {"opposed": "✗", "support": "✓"}.get(h["sentiment"], "·")
            lines.append(f"     {sentiment_label} {h['name']}: {h['topic'][:80]}")

    # Notable known actors
    actors = item.get("known_actors") or []
    if actors:
        actor_strs = [f"{a['name']} ({a['label']})" for a in actors[:3]]
        lines.append("  🏢 " + " | ".join(actor_strs))

    # Dollar amounts
    dollars = item.get("dollar_amounts") or []
    if dollars:
        amt_strs = [f"{d['amount']}" for d in dollars[:3]]
        lines.append("  💰 " + ", ".join(amt_strs))

    return lines


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    parser = argparse.ArgumentParser(
        description="OpenCommunity alert — find new items since last run",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --segment-dir output/mi
  %(prog)s --segment-dir output/mi --save --format json
  %(prog)s --segment-dir output/mi --interests data-center ai moratorium --save
  %(prog)s --segment-dir output/mi --all-tags --save --format json
  %(prog)s --segment-dir output/mi --since 2026-01-01
        """,
    )
    parser.add_argument("--segment-dir", dest="segment_dir", required=True,
                        help="Path to segmented output directory (mi/)")
    parser.add_argument("--checkpoint", default="output/alert_state.json",
                        help="Checkpoint file path (default: output/alert_state.json)")
    parser.add_argument("--save", action="store_true",
                        help="Save checkpoint after reporting (mark items as seen)")
    parser.add_argument("--mode", choices=["new", "upcoming", "both"], default="new",
                        help="Alert mode: new items, upcoming meetings, or both (default: new)")
    parser.add_argument("--within-days", dest="within_days", type=int, default=2,
                        help="For upcoming mode: meetings within N days (default: 2)")
    parser.add_argument("--interests", "-i", nargs="+",
                        help="Interest tags to filter (default: data-center ai moratorium etc.)")
    parser.add_argument("--all-tags", dest="all_tags", action="store_true",
                        help="Report ALL new items regardless of tags")
    parser.add_argument("--since",
                        help="Only consider items with meeting_date >= this date (YYYY-MM-DD)")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--output", "-o", help="Write to file instead of stdout")
    parser.add_argument("--min-score", dest="min_score", type=int, default=0,
                        help="Minimum alert score to include in output (default: 0)")
    args = parser.parse_args()

    segment_dir     = Path(args.segment_dir)
    checkpoint_path = Path(args.checkpoint)

    records    = _load_records(segment_dir)
    checkpoint = _load_checkpoint(checkpoint_path)
    seen_urls  = set(checkpoint.get("seen_urls", []))

    # Determine interest filter
    if args.all_tags:
        interests = None
    elif args.interests:
        interests = set(args.interests)
    else:
        interests = DEFAULT_INTERESTS

    result: dict = {}

    if args.mode in ("new", "both"):
        new_items = _find_new_items(
            records, seen_urls, interests=interests, since=args.since,
        )
        if args.min_score > 0:
            new_items = [x for x in new_items if x["alert_score"] >= args.min_score]
        result["new_items"] = new_items

    if args.mode in ("upcoming", "both"):
        upcoming = _find_upcoming(
            records, within_days=args.within_days, interests=interests,
        )
        result["upcoming"] = upcoming

    # Format output
    if args.format == "json":
        if args.mode == "new":
            output = json.dumps(result["new_items"], indent=2, default=str)
        elif args.mode == "upcoming":
            output = json.dumps(result["upcoming"], indent=2, default=str)
        else:
            output = json.dumps(result, indent=2, default=str)
    else:
        parts = []
        if "new_items" in result:
            parts.append(format_text(result["new_items"]))
        if "upcoming" in result:
            parts.append(format_upcoming_text(result["upcoming"], args.within_days))
        output = "\n\n".join(parts)

    if args.output:
        Path(args.output).write_text(output)
        print(f"Written to {args.output}", file=sys.stderr)
    else:
        print(output)

    # Save checkpoint (mark all seen records, not just filtered ones)
    if args.save:
        all_urls = {r.get("url", "") for r in records if r.get("url")}
        seen_urls.update(all_urls)
        _save_checkpoint(checkpoint_path, seen_urls)

    return 0


if __name__ == "__main__":
    sys.exit(main())
