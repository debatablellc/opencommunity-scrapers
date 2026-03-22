"""
tools/search.py
---------------
Full-text search, tag filtering, and interest-based record discovery.

Searches across all meeting records with full Boolean tag logic,
text matching on title/body, date ranges, and relevance scoring.
Supports saved search profiles for recurring interests.

Usage
-----
  # Text search
  python -m tools.search --segment-dir output/mi --query "data center"

  # Tag filter + date
  python -m tools.search --segment-dir output/mi --tags planning-commission --since 2024-01-01

  # Combined: text + tags + org
  python -m tools.search --segment-dir output/mi --query moratorium --tags township-board --slug ada-township-mi

  # All-tags match (AND logic, default is OR)
  python -m tools.search --segment-dir output/mi --tags data-center planning-commission --all-tags

  # Sort by TF-IDF relevance
  python -m tools.search --segment-dir output/mi --query "special use permit" --sort relevance

  # Export results
  python -m tools.search --segment-dir output/mi --tags data-center --format json --output results.json
  python -m tools.search --segment-dir output/mi --tags data-center --format csv --output results.csv

  # Save a search profile
  python -m tools.search --segment-dir output/mi --tags data-center moratorium planning-commission --save-profile dc-watch

  # Load a saved profile
  python -m tools.search --segment-dir output/mi --load-profile dc-watch

  # List saved profiles
  python -m tools.search --list-profiles

Dependencies: pandas, numpy, scikit-learn
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)
PROFILES_FILE = Path.home() / ".opencommunity" / "search_profiles.json"


def _load_profiles() -> dict:
    if PROFILES_FILE.exists():
        try:
            return json.loads(PROFILES_FILE.read_text())
        except Exception:
            return {}
    return {}


def _save_profile(name: str, args_dict: dict) -> None:
    PROFILES_FILE.parent.mkdir(parents=True, exist_ok=True)
    profiles = _load_profiles()
    profiles[name] = args_dict
    PROFILES_FILE.write_text(json.dumps(profiles, indent=2))
    print(f"Profile '{name}' saved to {PROFILES_FILE}")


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


def _tfidf_score(records: list[dict], query: str) -> dict[int, float]:
    """Return index → TF-IDF relevance score for query."""
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        import numpy as np
    except ImportError:
        return {}

    titles = [f"{r.get('title', '')} {r.get('body_name', '')}" for r in records]
    try:
        vec = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
        matrix = vec.fit_transform(titles)
        q_vec = vec.transform([query])
        scores = (matrix @ q_vec.T).toarray().flatten()
        return {i: float(s) for i, s in enumerate(scores) if s > 0}
    except Exception:
        return {}


def search(
    records: list[dict],
    query: Optional[str] = None,
    tags: Optional[list[str]] = None,
    all_tags: bool = False,
    slug: Optional[str] = None,
    level: Optional[str] = None,
    place: Optional[str] = None,
    asset_type: Optional[str] = None,
    since: Optional[str] = None,
    until: Optional[str] = None,
    sort: str = "date",
    limit: int = 50,
) -> list[dict]:
    """Filter and rank records by search criteria."""

    tfidf_scores: dict[int, float] = {}
    if query and sort == "relevance":
        tfidf_scores = _tfidf_score(records, query)

    results = []
    query_re = re.compile(re.escape(query), re.IGNORECASE) if query else None

    for i, r in enumerate(records):
        # Text match
        if query_re:
            text = f"{r.get('title', '')} {r.get('body_name', '')} {r.get('place', '')}"
            if sort == "relevance":
                if tfidf_scores.get(i, 0) == 0:
                    continue
            else:
                if not query_re.search(text):
                    continue

        # Tag filter
        if tags:
            record_tags = set(r.get("tags", []))
            if all_tags:
                if not all(t in record_tags for t in tags):
                    continue
            else:
                if not any(t in record_tags for t in tags):
                    continue

        # Org/level/place filter
        if slug and r.get("org_slug") != slug:
            continue
        if level and r.get("level") != level:
            continue
        if place and place.lower() not in (r.get("place") or "").lower():
            continue
        if asset_type and r.get("asset_type") != asset_type:
            continue

        # Date range
        d = r.get("meeting_date")
        if d:
            if since and d < since:
                continue
            if until and d > until:
                continue

        result = dict(r)
        result["_score"] = tfidf_scores.get(i, 0.0)
        results.append(result)

    # Sort
    if sort == "relevance":
        results.sort(key=lambda r: r["_score"], reverse=True)
    else:  # date
        results.sort(key=lambda r: r.get("meeting_date") or "", reverse=True)

    return results[:limit]


def _print_table(results: list[dict], wide: bool = False) -> None:
    """Print results as a formatted table."""
    if not results:
        print("No results found.")
        return

    # Column widths
    w_date = 11
    w_slug = 28
    w_type = 8
    w_title = 55 if wide else 45

    header = f"{'Date':<{w_date}} {'Org':<{w_slug}} {'Type':<{w_type}} {'Title':<{w_title}}"
    print(header)
    print("-" * len(header))

    for r in results:
        date = (r.get("meeting_date") or "")[:10]
        slug = (r.get("org_slug") or "")[:w_slug]
        atype = (r.get("asset_type") or "")[:w_type]
        title = (r.get("title") or "")[:w_title]
        score = r.get("_score", 0)
        score_str = f" [{score:.3f}]" if score > 0 else ""
        print(f"{date:<{w_date}} {slug:<{w_slug}} {atype:<{w_type}} {title}{score_str}")

    print(f"\n{len(results)} result(s)")


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    parser = argparse.ArgumentParser(
        description="Search OpenCommunity meeting records",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --segment-dir output/mi --query "data center"
  %(prog)s --segment-dir output/mi --tags planning-commission --since 2024-01-01
  %(prog)s --segment-dir output/mi --tags data-center moratorium --all-tags
  %(prog)s --segment-dir output/mi --query moratorium --sort relevance --limit 20
  %(prog)s --segment-dir output/mi --tags data-center --format json --output hits.json
  %(prog)s --segment-dir output/mi --save-profile dc-watch --tags data-center moratorium planning-commission
  %(prog)s --segment-dir output/mi --load-profile dc-watch
        """,
    )

    parser.add_argument("--segment-dir", dest="segment_dir",
                        help="Segment directory (output/mi)")
    parser.add_argument("--query", "-q",
                        help="Text to search in title and body name")
    parser.add_argument("--tags", "-t", nargs="+",
                        help="Filter by tags (OR logic by default)")
    parser.add_argument("--all-tags", dest="all_tags", action="store_true",
                        help="Require ALL tags (AND logic)")
    parser.add_argument("--slug", help="Filter to a single org_slug")
    parser.add_argument("--level", choices=["county", "city", "township", "school"],
                        help="Filter by government level")
    parser.add_argument("--place", help="Filter by place name (partial match)")
    parser.add_argument("--asset-type", dest="asset_type",
                        choices=["agenda", "minutes", "packet", "notice", "document"],
                        help="Filter by asset type")
    parser.add_argument("--since", help="Start date YYYY-MM-DD")
    parser.add_argument("--until", help="End date YYYY-MM-DD")
    parser.add_argument("--sort", choices=["date", "relevance"], default="date",
                        help="Sort order (default: date)")
    parser.add_argument("--limit", "-n", type=int, default=50,
                        help="Maximum results (default: 50)")
    parser.add_argument("--format", choices=["table", "json", "csv"], default="table",
                        help="Output format (default: table)")
    parser.add_argument("--output", "-o", help="Write output to file instead of stdout")
    parser.add_argument("--wide", action="store_true",
                        help="Wider table output")
    parser.add_argument("--save-profile", dest="save_profile", metavar="NAME",
                        help="Save current search as a named profile")
    parser.add_argument("--load-profile", dest="load_profile", metavar="NAME",
                        help="Load a saved profile")
    parser.add_argument("--list-profiles", dest="list_profiles", action="store_true",
                        help="List saved profiles")

    args = parser.parse_args()

    # List profiles
    if args.list_profiles:
        profiles = _load_profiles()
        if not profiles:
            print("No saved profiles.")
        else:
            for name, opts in profiles.items():
                print(f"  {name}: {json.dumps(opts)}")
        return 0

    # Load profile (merge with CLI args)
    if args.load_profile:
        profiles = _load_profiles()
        if args.load_profile not in profiles:
            print(f"Profile '{args.load_profile}' not found. Available: {list(profiles)}")
            return 1
        profile = profiles[args.load_profile]
        # Profile values fill in missing CLI args
        for key, val in profile.items():
            if getattr(args, key, None) is None:
                setattr(args, key, val)

    if not args.segment_dir:
        parser.error("--segment-dir is required (or use --list-profiles)")

    segment_dir = Path(args.segment_dir)
    if not segment_dir.exists():
        print(f"Error: {segment_dir} does not exist")
        return 1

    # Save profile before running
    if args.save_profile:
        profile_data = {}
        for key in ["query", "tags", "all_tags", "slug", "level", "place",
                    "asset_type", "since", "until", "sort", "limit"]:
            val = getattr(args, key, None)
            if val is not None and val is not False:
                profile_data[key] = val
        _save_profile(args.save_profile, profile_data)

    print(f"Loading records from {segment_dir}...", file=sys.stderr)
    records = _load_records(segment_dir)
    print(f"Searching {len(records):,} records...", file=sys.stderr)

    results = search(
        records,
        query=args.query,
        tags=args.tags,
        all_tags=args.all_tags,
        slug=args.slug,
        level=args.level,
        place=args.place,
        asset_type=args.asset_type,
        since=args.since,
        until=args.until,
        sort=args.sort,
        limit=args.limit,
    )

    # Output
    out = open(args.output, "w") if args.output else sys.stdout
    try:
        if args.format == "json":
            # Remove internal _score for clean output
            clean = [{k: v for k, v in r.items() if k != "_score"} for r in results]
            json.dump(clean, out, indent=2, default=str)
            out.write("\n")
        elif args.format == "csv":
            if results:
                fields = ["meeting_date", "org_slug", "body_name", "asset_type",
                          "title", "url", "tags"]
                writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                for r in results:
                    row = dict(r)
                    row["tags"] = "|".join(row.get("tags", []))
                    writer.writerow(row)
        else:
            if args.output:
                # Writing to file — use table format
                out.write(f"OpenCommunity Search Results\n")
                out.write(f"Query: {args.query or '(all)'}  Tags: {args.tags or '(all)'}\n\n")
                for r in results:
                    out.write(f"{r.get('meeting_date','')[:10]}  {r.get('org_slug','')}  {r.get('title','')}\n")
                    out.write(f"  {r.get('url','')}\n\n")
            else:
                _print_table(results, wide=args.wide)
    finally:
        if args.output:
            out.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
