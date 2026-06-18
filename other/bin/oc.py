"""
oc — OpenCommunity data explorer CLI
=====================================
Explore scraped meeting data without writing any code.

Commands
--------
  search    Search meeting records by keyword
  bodies    List registered government bodies
  stats     Show data overview statistics
  meetings  Browse meeting records
  tags      List available topic tags

Examples
--------
  oc search "data center"
  oc search "housing" --tag zoning --since 30
  oc bodies --state ca --level city
  oc bodies --registry registry/new_york.yaml
  oc stats --segment-dir output/ca
  oc meetings --slug los-angeles-ca --limit 20
  oc meetings --tag police-accountability --state mn
  oc tags

Set OC_SEGMENT_DIR in your shell to avoid repeating --segment-dir:
  export OC_SEGMENT_DIR=output/ca
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Allow running as `python other/bin/oc.py` from the project root
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
from collections import Counter
from datetime import date, timedelta
from typing import Optional

# ─── terminal output ─────────────────────────────────────────────────────────

_COLOR = sys.stdout.isatty()


def _bold(s: str) -> str:  return f"\033[1m{s}\033[0m" if _COLOR else s
def _dim(s: str) -> str:   return f"\033[2m{s}\033[0m" if _COLOR else s
def _cyan(s: str) -> str:  return f"\033[36m{s}\033[0m" if _COLOR else s
def _green(s: str) -> str: return f"\033[32m{s}\033[0m" if _COLOR else s
def _rule(char: str = "─", width: int = 60) -> str: return _dim(char * width)


# ─── data helpers ─────────────────────────────────────────────────────────────

def _resolve_segment_dir(cli_arg: Optional[str]) -> Optional[Path]:
    """Resolve segment dir: CLI arg > OC_SEGMENT_DIR env > common defaults."""
    if cli_arg:
        return Path(cli_arg)
    env = os.environ.get("OC_SEGMENT_DIR")
    if env:
        return Path(env)
    for candidate in ["output/mi", "output/ca", "output/ny", "output/mn", "output"]:
        p = Path(candidate)
        if p.exists() and any(p.rglob("meetings.json")):
            return p
    return None


def _load_meetings(
    segment_dir: Path,
    since_days: Optional[int] = None,
    slug: Optional[str] = None,
) -> list[dict]:
    cutoff = (date.today() - timedelta(days=since_days)).isoformat() if since_days else None
    records: list[dict] = []
    pattern = f"**/{slug}/meetings.json" if slug else "**/meetings.json"
    for f in segment_dir.glob(pattern):
        try:
            data = json.loads(f.read_text())
            for r in data:
                if cutoff:
                    md = r.get("meeting_date") or ""
                    if md and md < cutoff:
                        continue
                records.append(r)
        except Exception:
            pass
    return records


def _require_segment(args) -> Path:
    seg = _resolve_segment_dir(getattr(args, "segment_dir", None))
    if not seg or not seg.exists():
        print("Error: no output data found. Run 'python run.py' first, or set --segment-dir.",
              file=sys.stderr)
        sys.exit(1)
    return seg


# ─── commands ─────────────────────────────────────────────────────────────────

def cmd_search(args):
    seg = _require_segment(args)
    query = args.query.lower()
    records = _load_meetings(seg, args.since)

    results: list[dict] = []
    for r in records:
        haystack = " ".join([
            r.get("title", ""), r.get("body_name", ""),
            r.get("place", ""), " ".join(r.get("tags", [])),
        ]).lower()
        if query not in haystack:
            continue
        if args.tag and args.tag not in r.get("tags", []):
            continue
        if args.state and r.get("state") != args.state:
            continue
        results.append(r)

    results.sort(key=lambda r: r.get("meeting_date") or "", reverse=True)

    if args.json:
        print(json.dumps(results[:args.limit], indent=2))
        return

    print(f"\n{_bold(str(len(results)))} results for {_cyan(repr(query))}\n{_rule()}\n")
    for r in results[:args.limit]:
        d     = r.get("meeting_date", "?")
        slug  = r.get("org_slug", "")
        atype = r.get("asset_type", "")
        title = (r.get("title") or "(no title)")[:80]
        tags  = ", ".join(r.get("tags", [])[:6])
        url   = (r.get("url") or "")[:90]
        print(f"  {_dim(d)}  {_bold(slug)}  [{atype}]")
        print(f"  {r.get('body_name', '')}")
        print(f"  {title}")
        if tags:
            print(f"  {_cyan('tags:')} {tags}")
        if url:
            print(f"  {_dim(url)}")
        print()
    if len(results) > args.limit:
        print(_dim(f"  … {len(results) - args.limit} more — use --limit N to see more"))


def cmd_stats(args):
    seg = _require_segment(args)
    records = _load_meetings(seg)

    tag_counts:   Counter = Counter()
    org_counts:   Counter = Counter()
    state_counts: Counter = Counter()
    level_counts: Counter = Counter()
    type_counts:  Counter = Counter()

    for r in records:
        for t in r.get("tags", []):
            tag_counts[t] += 1
        org_counts[r.get("org_slug", "")] += 1
        state_counts[r.get("state", "")] += 1
        level_counts[r.get("level", "")] += 1
        type_counts[r.get("asset_type", "")] += 1

    print(f"\n{_bold('OpenCommunity Data Overview')}")
    print(f"  Segment dir: {seg}\n{_rule()}")
    print(f"  Bodies (orgs):   {_bold(str(len(org_counts)))}")
    print(f"  Total records:   {_bold(str(len(records)))}\n")

    if state_counts:
        print("  By state:  " + "  ".join(f"{s}:{c}" for s, c in state_counts.most_common()))
    if level_counts:
        print("  By level:  " + "  ".join(f"{l}:{c}" for l, c in level_counts.most_common()))
    if type_counts:
        print("  By type:   " + "  ".join(f"{t}:{c}" for t, c in type_counts.most_common()))

    if tag_counts:
        total = len(records)
        print(f"\n{_bold('Top topic tags:')}")
        for tag, count in tag_counts.most_common(20):
            pct = count * 100 // max(total, 1)
            bar = "█" * min(pct // 2, 25)
            print(f"  {tag:<28} {count:>5}  {_dim(bar)}")
    print()


def cmd_bodies(args):
    try:
        import yaml
    except ImportError:
        print("Error: pyyaml not installed. Run: pip install pyyaml", file=sys.stderr)
        sys.exit(1)

    if args.registry:
        reg_path = Path(args.registry)
    elif args.state:
        reg_path = Path("registry") / f"{args.state}.yaml"
    else:
        reg_path = Path("registry/mi.yaml")

    if not reg_path.exists():
        print(f"Error: registry file not found: {reg_path}", file=sys.stderr)
        print("Available: registry/*.yaml  (use --state ca, --state ny, etc.)", file=sys.stderr)
        sys.exit(1)

    entries = yaml.safe_load(reg_path.read_text()) or []
    if args.state:
        entries = [e for e in entries if e.get("state", "mi") == args.state]
    if args.level:
        entries = [e for e in entries if e.get("level") == args.level]
    if args.platform:
        entries = [e for e in entries if e.get("platform") == args.platform]

    entries_sorted = sorted(entries, key=lambda e: (e.get("level", ""), e.get("org_slug", "")))

    print(f"\n{_bold(f'Bodies in {reg_path}')}\n{_rule()}\n")
    for e in entries_sorted:
        slug     = e.get("org_slug", "")
        name     = (e.get("name", "") or "")[:52]
        level    = e.get("level", "")
        platform = e.get("platform", "")
        p        = e.get("priority", "")
        pstr     = f"p{p}" if p else ""
        print(f"  {slug:<38}  {name:<52}  {level:<10}  {_dim(platform):<14}  {_dim(pstr)}")
    print(f"\n{_dim(f'Total: {len(entries)} bodies')}\n")


def cmd_meetings(args):
    seg = _require_segment(args)
    records = _load_meetings(seg, args.since, args.slug)

    if args.tag:
        records = [r for r in records if args.tag in r.get("tags", [])]
    if args.state:
        records = [r for r in records if r.get("state") == args.state]
    if args.level:
        records = [r for r in records if r.get("level") == args.level]

    records.sort(key=lambda r: r.get("meeting_date") or "", reverse=True)

    if args.json:
        print(json.dumps(records[:args.limit], indent=2))
        return

    print(f"\n{_bold(str(len(records)))} meetings\n{_rule()}\n")
    for r in records[:args.limit]:
        d     = r.get("meeting_date", "?")
        slug  = r.get("org_slug", "")
        atype = r.get("asset_type", "")
        title = (r.get("title") or "")[:80]
        tags  = r.get("tags", [])
        print(f"  {_dim(d)}  {_bold(slug)}  [{atype}]")
        print(f"  {r.get('body_name', '')}")
        if title:
            print(f"  {title}")
        if tags:
            print(f"  {_dim(', '.join(tags[:8]))}")
        url = (r.get("url") or "")[:90]
        if url:
            print(f"  {_dim(url)}")
        print()
    if len(records) > args.limit:
        print(_dim(f"  … {len(records) - args.limit} more — use --limit N"))
    print()


def cmd_tags(_args):
    """Print all available topic and body-type tags."""
    try:
        from opencommunity.tagger import _BODY_TAGS, _TOPIC_TAGS
        print(f"\n{_bold('Body-type tags')}\n{_rule()}")
        for tag, _ in _BODY_TAGS:
            print(f"  {tag}")
        print(f"\n{_bold('Topic tags')}\n{_rule()}")
        for tag, _ in _TOPIC_TAGS:
            print(f"  {tag}")
        print()
    except ImportError:
        print("Error: could not import opencommunity.tagger. Run from project root.", file=sys.stderr)
        sys.exit(1)


# ─── main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog="oc",
        description="OpenCommunity data explorer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True

    _seg_arg = dict(help="Path to scrape output (e.g. output/ca). Overrides OC_SEGMENT_DIR.")

    # search
    p = sub.add_parser("search", help="Search meeting records by keyword")
    p.add_argument("query", help="Search term")
    p.add_argument("--tag",          help="Require this tag")
    p.add_argument("--state",        help="Filter by state (ca, mn, ny, mi, …)")
    p.add_argument("--since",        type=int, metavar="DAYS",
                   help="Only records from the last N days")
    p.add_argument("--limit",        type=int, default=20, help="Max results (default: 20)")
    p.add_argument("--json",         action="store_true", help="Output JSON")
    p.add_argument("--segment-dir",  **_seg_arg)
    p.set_defaults(func=cmd_search)

    # bodies
    p = sub.add_parser("bodies", help="List registered government bodies")
    p.add_argument("--registry",     help="Path to registry YAML (default: auto-detect)")
    p.add_argument("--state",        help="Filter by state abbrev")
    p.add_argument("--level",        help="Filter by level (city, county, township, school)")
    p.add_argument("--platform",     help="Filter by platform (legistar, civicengage, …)")
    p.add_argument("--segment-dir",  **_seg_arg)
    p.set_defaults(func=cmd_bodies)

    # stats
    p = sub.add_parser("stats", help="Show data overview statistics")
    p.add_argument("--segment-dir",  **_seg_arg)
    p.set_defaults(func=cmd_stats)

    # meetings
    p = sub.add_parser("meetings", help="Browse meeting records")
    p.add_argument("--slug",         help="Filter by org_slug")
    p.add_argument("--tag",          help="Filter by tag")
    p.add_argument("--state",        help="Filter by state")
    p.add_argument("--level",        help="Filter by level")
    p.add_argument("--since",        type=int, metavar="DAYS", help="Only last N days")
    p.add_argument("--limit",        type=int, default=25, help="Max results (default: 25)")
    p.add_argument("--json",         action="store_true", help="Output JSON")
    p.add_argument("--segment-dir",  **_seg_arg)
    p.set_defaults(func=cmd_meetings)

    # tags
    p = sub.add_parser("tags", help="List all available topic tags")
    p.set_defaults(func=cmd_tags)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
