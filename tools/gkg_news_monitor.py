#!/usr/bin/env python3
"""
tools/gkg_news_monitor.py
--------------------------
Monitor Google News RSS feeds for data center governance actions.
Surfaces new jurisdiction candidates for GKG intake.

Usage:
  python3 -m tools.gkg_news_monitor                  # print candidates to stdout
  python3 -m tools.gkg_news_monitor --format json     # JSON output
  python3 -m tools.gkg_news_monitor --since 7         # only items in last N days
  python3 -m tools.gkg_news_monitor --save            # append to candidates log
  python3 -m tools.gkg_news_monitor --known SLUGS     # skip known jurisdictions

Output per candidate:
  date, headline, source, url — ready to pipe into gkg-intake.py

Cron example (daily at 7am):
  0 7 * * * cd /home/trent/oc-scrapers && python3 -m tools.gkg_news_monitor \
    --since 1 --save >> logs/gkg_monitor.log 2>&1
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

CANDIDATES_LOG = Path(__file__).resolve().parent.parent / "logs" / "gkg_candidates.jsonl"

# Google News RSS feed builder
# Using site: restrictions to target quality governance news sources
FEED_QUERIES = [
    # Core governance actions
    "data center moratorium township county ordinance",
    "data center zoning ordinance moratorium vote",
    "data center ban moratorium local government",
    "data center overlay district zoning ordinance",
    # Specific mechanisms
    "data center conditional use permit township",
    "data center setback noise ordinance township county",
    "data center charter amendment ballot measure",
    # Denial / opposition
    "data center permit denied township county",
    "data center application denied council commission",
    # Key states not yet well-represented
    "data center moratorium Virginia county board supervisors",
    "data center moratorium Georgia county commission",
    "data center moratorium Massachusetts town meeting",
    "data center moratorium North Carolina county",
    "data center ordinance Arizona county zoning",
    "data center moratorium Colorado county zoning",
]

# Signals that a hit is about a *government action* (not just business news)
GOVERNANCE_SIGNALS = [
    "moratorium", "zoning", "ordinance", "setback", "noise standard",
    "board of supervisors", "county commission", "township board",
    "planning commission", "city council", "town council",
    "ballot measure", "charter amendment", "overlay district",
    "conditional use", "land use", "unanimously", "voted", "approved",
    "denied", "rejected", "banned", "prohibited",
]

# Signals that this is NOT a governance item (skip)
SKIP_SIGNALS = [
    "stock", "earnings", "quarterly", "ipo", "billion dollar deal",
    "hyperscaler", "colocation market", "market report", "invest",
    "construction begins", "opens new", "campus opens",
    "ai chip", "nvidia", "microsoft datacenter services",
    "cloud provider", "aws", "azure", "google cloud",
    "job openings", "hiring", "layoffs",
]

# Already-known jurisdictions (don't re-surface them)
KNOWN_JURISDICTIONS = {
    "cascade-township-mi", "gaines-township-mi", "shalersville-township-oh",
    "st-albans-township-oh", "jerome-township-oh", "luc-rpc-oh",
    "weathersfield-township-oh", "van-wert-oh", "pataskala-oh",
    "granville-oh", "boardman-township-oh", "plain-township-stark-oh",
    "canton-township-stark-oh", "lake-township-stark-oh", "perry-township-stark-oh",
    "boone-county-in", "indianapolis-marion-in", "zionsville-in",
    "hamilton-county-tn", "loudoun-county-va", "prince-william-county-va",
    "phoenix-maricopa-az", "columbus-franklin-oh",
}


def _build_rss_url(query: str) -> str:
    """Build a Google News RSS URL for a search query."""
    encoded = urllib.parse.quote(query)
    return f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"


def _fetch_rss(url: str, timeout: int = 15) -> str:
    """Fetch an RSS feed, return XML string."""
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; OpenCommunity/1.0 research bot)"
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError) as e:
        print(f"  Warning: could not fetch feed: {e}", file=sys.stderr)
        return ""


def _parse_rss(xml_text: str) -> list[dict]:
    """Parse RSS XML into a list of item dicts."""
    if not xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    items = []
    ns = {"content": "http://purl.org/rss/1.0/modules/content/"}
    for item in root.findall(".//item"):
        title = item.findtext("title", "").strip()
        link = item.findtext("link", "").strip()
        pub_date_str = item.findtext("pubDate", "").strip()
        source_el = item.find("source")
        source = source_el.text.strip() if source_el is not None and source_el.text else ""
        description = item.findtext("description", "").strip()

        # Parse pub_date
        pub_date = None
        if pub_date_str:
            # Try RFC 2822 format: "Wed, 24 Dec 2026 10:00:00 GMT"
            m = re.search(r"(\d{1,2} \w{3} \d{4})", pub_date_str)
            if m:
                try:
                    pub_date = datetime.datetime.strptime(m.group(1), "%d %b %Y").date()
                except ValueError:
                    pass

        items.append({
            "title": title,
            "url": link,
            "source": source,
            "pub_date": pub_date,
            "description": re.sub(r"<[^>]+>", " ", description)[:300],
        })
    return items


def _score_item(item: dict) -> int:
    """Score an item for governance relevance. Higher = more relevant."""
    text = (item["title"] + " " + item["description"]).lower()
    score = 0

    # Positive signals
    for sig in GOVERNANCE_SIGNALS:
        if sig in text:
            score += 2

    # Skip signals
    for sig in SKIP_SIGNALS:
        if sig in text:
            score -= 5

    # Bonus for local government body types in headline
    if re.search(r"\b(township|county commission|board of supervisors|town council|city council|planning commission)\b", text):
        score += 3

    # Bonus for specific action words
    if re.search(r"\b(moratorium|ordinance|setback|overlay)\b", text):
        score += 4

    # Penalty for vague / national scope
    if re.search(r"\b(national|federal|congress|senate bill|state law)\b", text):
        score -= 2

    return score


def _deduplicate(items: list[dict]) -> list[dict]:
    """Remove items with duplicate URLs or near-duplicate titles."""
    seen_urls: set[str] = set()
    seen_title_stems: set[str] = set()
    out = []
    for item in items:
        url = item["url"]
        # Google News wraps URLs; use the title as the dedup key instead
        title_stem = re.sub(r"\W+", " ", item["title"].lower())[:60].strip()
        if url in seen_urls or title_stem in seen_title_stems:
            continue
        seen_urls.add(url)
        seen_title_stems.add(title_stem)
        out.append(item)
    return out


def run_monitor(
    since_days: int = 30,
    min_score: int = 6,
    fmt: str = "text",
    save: bool = False,
    known: set[str] | None = None,
    verbose: bool = False,
) -> list[dict]:
    """Fetch all feeds, score, deduplicate, return candidates."""
    cutoff = datetime.date.today() - datetime.timedelta(days=since_days)
    all_items: list[dict] = []
    known_slugs = known or KNOWN_JURISDICTIONS

    total_feeds = len(FEED_QUERIES)
    for i, query in enumerate(FEED_QUERIES, 1):
        if verbose:
            print(f"  [{i}/{total_feeds}] {query[:60]}...", file=sys.stderr)
        url = _build_rss_url(query)
        xml = _fetch_rss(url)
        items = _parse_rss(xml)
        all_items.extend(items)

    all_items = _deduplicate(all_items)

    # Score and filter
    candidates = []
    for item in all_items:
        # Date filter
        if item["pub_date"] and item["pub_date"] < cutoff:
            continue
        score = _score_item(item)
        if score < min_score:
            continue
        item["score"] = score
        candidates.append(item)

    # Sort by score descending, then date descending
    candidates.sort(key=lambda x: (x["score"], x["pub_date"] or datetime.date.min), reverse=True)

    # Save to log if requested
    if save:
        CANDIDATES_LOG.parent.mkdir(exist_ok=True)
        with CANDIDATES_LOG.open("a") as f:
            for c in candidates:
                record = dict(c)
                if record["pub_date"]:
                    record["pub_date"] = record["pub_date"].isoformat()
                f.write(json.dumps(record) + "\n")

    return candidates


def main() -> None:
    parser = argparse.ArgumentParser(description="GKG news monitor — find new jurisdiction candidates")
    parser.add_argument("--since", type=int, default=30, metavar="DAYS",
                        help="Only include items from the last N days (default: 30)")
    parser.add_argument("--min-score", type=int, default=6,
                        help="Minimum governance relevance score (default: 6)")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--save", action="store_true",
                        help="Append candidates to logs/gkg_candidates.jsonl")
    parser.add_argument("--verbose", action="store_true",
                        help="Print feed-fetch progress")
    args = parser.parse_args()

    today = datetime.date.today().isoformat()
    if args.format == "text":
        print(f"\nGKG NEWS MONITOR — {today} (last {args.since}d, min-score {args.min_score})")
        print("=" * 70)
        print("Fetching feeds ...", file=sys.stderr)

    candidates = run_monitor(
        since_days=args.since,
        min_score=args.min_score,
        fmt=args.format,
        save=args.save,
        verbose=args.verbose,
    )

    if args.format == "json":
        output = []
        for c in candidates:
            output.append({
                "date": c["pub_date"].isoformat() if c["pub_date"] else None,
                "score": c["score"],
                "headline": c["title"],
                "source": c["source"],
                "url": c["url"],
                "summary": c["description"],
            })
        print(json.dumps(output, indent=2))
        return

    if not candidates:
        print(f"\n  No candidates found in the last {args.since} days above score {args.min_score}.")
        print(f"  Try --since 90 or --min-score 4 for a wider search.\n")
        return

    print(f"\n  Found {len(candidates)} candidate(s):\n")
    for c in candidates:
        date_str = c["pub_date"].isoformat() if c["pub_date"] else "unknown date"
        score_bar = "▮" * min(c["score"], 20)
        print(f"  [{date_str}] score={c['score']}  {score_bar}")
        print(f"  {c['title']}")
        print(f"  {c['source']}")
        print(f"  {c['url']}")
        if c["description"]:
            # Wrap description at 70 chars
            desc = c["description"].strip()
            if len(desc) > 140:
                desc = desc[:137] + "..."
            print(f"  → {desc}")
        print()

    print(f"  To intake a candidate:")
    print(f"    python3 ~/debatable-rag-pipeline/gkg-intake.py --url <URL> --jurisdiction-slug <SLUG> --state <XX> --source-date <YYYY-MM-DD> --dry-run")
    print(f"    python3 ~/debatable-rag-pipeline/gkg-intake.py --url <URL> --jurisdiction-slug <SLUG> --state <XX> --source-date <YYYY-MM-DD> --apply\n")

    if args.save:
        print(f"  Saved to: {CANDIDATES_LOG}")


if __name__ == "__main__":
    main()
