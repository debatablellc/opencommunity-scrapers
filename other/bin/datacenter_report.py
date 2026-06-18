"""
tools/datacenter_report.py
---------------------------
Query tool for tracking data center activity across Kent & Barry County
government meeting records.

Reads meetings.json files from a segment directory and surfaces all records
tagged with data-center, moratorium, or related topics. Works on both raw
scrape output (title/body tags only) and enriched output (extracted case data).

This tool is designed to help West Michigan residents and journalists track:
  - Data center special use permit applications
  - Rezoning requests for computing facilities
  - Township moratorium discussions
  - Tax abatement negotiations
  - Energy/grid capacity discussions related to data centers
  - Vote records on these items

Usage
-----
    # After running scrapers (produces meetings.json per org)
    python run.py --segment-dir output/mi

    # After running PDF extraction (adds extracted.cases to each record)
    python -m extract.pdf_extract --segment-dir output/mi

    # Then query
    python -m tools.datacenter_report --segment-dir output/mi
    python -m tools.datacenter_report --segment-dir output/mi --format json
    python -m tools.datacenter_report --segment-dir output/mi --since 2024-01-01
    python -m tools.datacenter_report --segment-dir output/mi --tag moratorium
    python -m tools.datacenter_report --segment-dir output/mi --county kent
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Optional

# Related tags to surface alongside data-center
_DC_TAGS = {"data-center", "moratorium", "tax-abatement", "energy"}

# Tags that indicate what kind of body made the decision
_BODY_PRIORITY = ["planning-commission", "zba", "county-board", "township-board", "city-council"]


def _parse_date(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except (ValueError, TypeError):
        return None


def _is_dc_related(record: dict, tag_filter: Optional[str] = None) -> bool:
    """Return True if a record is relevant to the data center issue."""
    tags = set(record.get("tags", []))
    if tag_filter:
        return tag_filter in tags
    # Match if it has any DC-related tag, or if any extracted case has data-center topic
    if tags & _DC_TAGS:
        return True
    for case in record.get("extracted", {}).get("cases", []):
        if "data-center" in case.get("topics", []) or "moratorium" in case.get("topics", []):
            return True
    return False


def load_records(segment_dir: Path, since: Optional[date] = None, county: Optional[str] = None) -> list[dict]:
    """Load all meeting records from segment_dir, filtering by date and county."""
    records = []
    for meetings_file in sorted(segment_dir.rglob("meetings.json")):
        for record in json.loads(meetings_file.read_text()):
            if county:
                place = record.get("place", "").lower()
                slug = record.get("org_slug", "").lower()
                if county not in place and county not in slug:
                    continue
            if since:
                meeting_date = _parse_date(record.get("meeting_date"))
                if meeting_date and meeting_date < since:
                    continue
            records.append(record)
    return records


def _body_priority(tags: list[str]) -> int:
    for i, t in enumerate(_BODY_PRIORITY):
        if t in tags:
            return i
    return len(_BODY_PRIORITY)


def format_text(records: list[dict]) -> str:
    """Format matched records as a human-readable report."""
    lines = []
    lines.append("=" * 72)
    lines.append("WEST MICHIGAN DATA CENTER ACTIVITY REPORT")
    lines.append("Generated from opencommunity-scrapers (Kent & Barry County)")
    lines.append("=" * 72)
    lines.append("")

    by_tag: dict[str, list[dict]] = {}
    for r in records:
        for tag in _DC_TAGS:
            if tag in r.get("tags", []):
                by_tag.setdefault(tag, []).append(r)
                break
        else:
            # matched via extracted case
            by_tag.setdefault("data-center", []).append(r)

    tag_labels = {
        "data-center": "DATA CENTER APPLICATIONS & DISCUSSIONS",
        "moratorium":  "MORATORIUM DISCUSSIONS",
        "tax-abatement": "TAX ABATEMENT / INCENTIVE REQUESTS",
        "energy": "ENERGY / GRID CAPACITY DISCUSSIONS",
    }

    total = 0
    for tag in ["data-center", "moratorium", "tax-abatement", "energy"]:
        section = by_tag.get(tag, [])
        if not section:
            continue
        lines.append(f"  {tag_labels[tag]}  ({len(section)} records)")
        lines.append("-" * 72)
        # Sort by date descending, then by body priority
        sorted_section = sorted(
            section,
            key=lambda r: (
                _parse_date(r.get("meeting_date")) or date.min,
                _body_priority(r.get("tags", [])),
            ),
            reverse=True,
        )
        for r in sorted_section:
            date_str = r.get("meeting_date", "unknown date")
            body = r.get("body_name", r.get("org_slug", ""))
            place = r.get("place", "")
            title = r.get("title", "")
            url = r.get("url", r.get("source_url", ""))
            lines.append(f"\n  {date_str}  |  {place}")
            lines.append(f"  {body}")
            lines.append(f"  {title}")
            if url:
                lines.append(f"  {url}")
            # Surface extracted case data if available
            cases = r.get("extracted", {}).get("cases", [])
            dc_cases = [c for c in cases if "data-center" in c.get("topics", [])
                        or "moratorium" in c.get("topics", [])]
            for case in dc_cases:
                lines.append(f"    Case #{case.get('case_number', '?')}")
                if case.get("applicant"):
                    lines.append(f"    Applicant: {case['applicant']}")
                if case.get("address"):
                    lines.append(f"    Address:   {case['address']}")
                if case.get("requested_action"):
                    lines.append(f"    Request:   {case['requested_action'][:120]}")
                if case.get("topics"):
                    lines.append(f"    Topics:    {', '.join(case['topics'])}")
            # Surface vote records if available
            votes = r.get("extracted", {}).get("vote_records", [])
            for vote in votes[:3]:
                result = vote.get("result", "")
                mover = vote.get("mover", "")
                yeas = vote.get("yeas")
                nays = vote.get("nays")
                vote_str = f"    Vote: {mover} moved"
                if yeas is not None:
                    vote_str += f" | Yeas: {yeas} Nays: {nays}"
                if result:
                    vote_str += f" | {result}"
                lines.append(vote_str)
        lines.append("")
        total += len(section)

    lines.append("=" * 72)
    lines.append(f"Total records found: {total}")
    lines.append("")
    lines.append("Questions this data can help answer:")
    lines.append("  - Which Planning Commissions have received data center applications?")
    lines.append("  - What applicants/companies have filed?  What parcels are involved?")
    lines.append("  - Which townships passed or discussed moratoriums?")
    lines.append("  - What tax abatements have been requested or approved?")
    lines.append("  - How did elected officials vote?")
    lines.append("  - What did residents say at public hearings?")
    lines.append("")
    lines.append("For the full record, follow the URLs above or run:")
    lines.append("  python -m extract.pdf_extract --segment-dir <dir>")
    lines.append("  (extracts vote records, public comments, and case details from PDFs)")
    lines.append("=" * 72)
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Report on data center activity in Kent & Barry County meeting records"
    )
    parser.add_argument("--segment-dir", dest="segment_dir", required=True,
                        help="Segment directory written by run.py")
    parser.add_argument("--since",       help="Only include records on or after YYYY-MM-DD")
    parser.add_argument("--county",      help="Filter by county (e.g. 'kent', 'barry')")
    parser.add_argument("--tag",         help="Filter to a specific tag (e.g. 'moratorium')")
    parser.add_argument("--format",      choices=["text", "json"], default="text",
                        help="Output format (default: text)")
    args = parser.parse_args()

    segment_dir = Path(args.segment_dir)
    if not segment_dir.exists():
        print(f"Error: segment dir not found: {segment_dir}", file=sys.stderr)
        return 1

    since = _parse_date(args.since)
    all_records = load_records(segment_dir, since=since, county=args.county)
    matched = [r for r in all_records if _is_dc_related(r, tag_filter=args.tag)]

    if not matched:
        print("No data center related records found.")
        if not segment_dir.rglob("meetings.json"):
            print("(No meetings.json files found — did you run `python run.py --segment-dir` first?)")
        return 0

    if args.format == "json":
        print(json.dumps(matched, indent=2, default=str))
    else:
        print(format_text(matched))

    return 0


if __name__ == "__main__":
    sys.exit(main())
