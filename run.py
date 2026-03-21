"""
run.py
------
Top-level runner for debatable-data scrapers.
Reads the michigan.yaml registry, instantiates the right scraper for each
body, runs them, and writes normalized output to JSON (or pipes to your DB).

Usage:
    # Run all bodies in the registry
    python run.py

    # Run a single body by org_slug
    python run.py --slug hastings-city-mi

    # Run all bodies in a county
    python run.py --place "Barry County"

    # Limit date range
    python run.py --start 2026-01-01 --end 2026-03-31

    # Write JSON output (default: stdout summary, --out writes a file)
    python run.py --out output.json

    # Write segmented output (one file per org, organized by state/level/org_slug)
    python run.py --segment-dir /output/mi
    # → /output/mi/county/kent-county-mi/meetings.json
    # → /output/mi/city/hastings-city-mi/meetings.json
    # → /output/mi/township/hastings-township-mi/meetings.json

Dependencies:
    pip install httpx beautifulsoup4 pyyaml
"""
from __future__ import annotations

import argparse
import importlib
import json
import logging
import sys
from pathlib import Path
from typing import Optional

import yaml

log = logging.getLogger(__name__)

# Locate the registry relative to this file
REGISTRY_PATH    = Path(__file__).parent / "registry" / "michigan.yaml"
OFFICIALS_DIR    = Path(__file__).parent / "officials" / "mi"

# Map platform names to their scraper module + class
PLATFORM_SCRAPERS = {
    "primegov": ("scrapers.platforms.primegov", "PrimeGovScraper"),
    # Add more platform scrapers here as you build them:
    # "legistar":   ("scrapers.platforms.legistar",  "LegistarScraper"),
    # "boarddocs":  ("scrapers.platforms.boarddocs",  "BoardDocsScraper"),
    # "civicplus":  ("scrapers.platforms.civicplus",  "CivicPlusScraper"),
}

# Map direct scraper names to their module + class
DIRECT_SCRAPERS = {
    "barry_county":        ("scrapers.direct.barry_county",       "BarryCountyScraper"),
    "hastings_city":       ("scrapers.direct.hastings_city",       "HastingsCityScraper"),
    "hastings_township":   ("scrapers.direct.hastings_township",   "HastingsTownshipScraper"),
    "kent_county":         ("scrapers.direct.kent_county",         "KentCountyScraper"),
}


def load_registry(path: Path = REGISTRY_PATH) -> list[dict]:
    with open(path) as f:
        return yaml.safe_load(f) or []


def build_scraper(entry: dict):
    """
    Instantiate the right scraper for a registry entry.
    Returns a scraper instance with a .scrape() method, or None if unknown.
    """
    platform = entry.get("platform", "").lower()
    scraper_name = entry.get("scraper", "")

    if platform == "direct":
        mapping = DIRECT_SCRAPERS.get(scraper_name)
        if not mapping:
            log.warning("No direct scraper registered for '%s' (org_slug: %s)",
                        scraper_name, entry.get("org_slug"))
            return None
        module_path, class_name = mapping
        mod = importlib.import_module(module_path)
        cls = getattr(mod, class_name)
        return cls()

    elif platform in PLATFORM_SCRAPERS:
        module_path, class_name = PLATFORM_SCRAPERS[platform]
        mod = importlib.import_module(module_path)
        cls = getattr(mod, class_name)

        # PrimeGov needs constructor arguments from the registry entry
        if platform == "primegov":
            return cls(
                org_slug=entry["org_slug"],
                body_name=entry["name"],
                place=entry.get("place", ""),
                platform_id=entry["platform_id"],
                state=entry.get("state", "mi"),
            )
        # Add constructor logic for other platforms as needed
        return cls()

    else:
        log.warning("Unknown platform '%s' for %s — skipping", platform, entry.get("org_slug"))
        return None


def run_registry(
    entries: list[dict],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    slug_filter: Optional[str] = None,
    place_filter: Optional[str] = None,
) -> list[dict]:
    """Run scrapers for registry entries matching the filters. Returns list of asset dicts."""
    results = []

    for entry in entries:
        # Apply filters
        if slug_filter and entry.get("org_slug") != slug_filter:
            continue
        if place_filter and entry.get("place", "").lower() != place_filter.lower():
            continue

        log.info("Scraping: %s (%s)", entry["name"], entry["org_slug"])
        scraper = build_scraper(entry)
        if scraper is None:
            continue

        try:
            kwargs = {}
            if start_date:
                kwargs["start_date"] = start_date
            if end_date:
                kwargs["end_date"] = end_date
            assets = scraper.scrape(**kwargs)
            for asset in assets:
                results.append(asset.to_dict())
            log.info("  → %d assets", len(assets))
        except Exception as exc:
            log.error("Error scraping %s: %s", entry["org_slug"], exc)
        finally:
            if hasattr(scraper, "close"):
                scraper.close()

    return results


def write_segmented(
    results: list[dict],
    registry: list[dict],
    segment_dir: Path,
    officials_dir: Optional[Path] = None,
) -> None:
    """
    Write results to a segmented directory tree organized by level of government:

        {segment_dir}/{level}/{org_slug}/meetings.json
        {segment_dir}/{level}/{org_slug}/officials.json  (if officials_dir provided)

    e.g.
        mi/county/kent-county-mi/meetings.json
        mi/county/kent-county-mi/officials.json
        mi/city/hastings-city-mi/meetings.json
        mi/township/hastings-township-mi/meetings.json

    Only orgs present in the registry get a directory; any asset whose org_slug
    isn't in the registry is collected into an 'unknown' level bucket.
    """
    # Build a slug → level map from the registry
    level_map: dict[str, str] = {
        e["org_slug"]: e.get("level", "unknown")
        for e in registry
        if "org_slug" in e
    }

    # Group assets by org_slug
    by_org: dict[str, list[dict]] = {}
    for asset in results:
        slug = asset.get("org_slug", "unknown")
        by_org.setdefault(slug, []).append(asset)

    for slug, assets in by_org.items():
        level = level_map.get(slug, "unknown")
        org_dir = segment_dir / level / slug
        org_dir.mkdir(parents=True, exist_ok=True)
        out_file = org_dir / "meetings.json"
        out_file.write_text(json.dumps(assets, indent=2, default=str))
        log.info("  %s/%s/meetings.json  (%d assets)", level, slug, len(assets))

    # Write officials alongside meetings if a seed directory was given
    if officials_dir and officials_dir.exists():
        from officials.loader import load_officials
        all_officials = load_officials(officials_dir)

        by_org_officials: dict[str, list[dict]] = {}
        for official in all_officials:
            by_org_officials.setdefault(official.org_slug, []).append(official.to_dict())

        for slug, officials_list in by_org_officials.items():
            level = level_map.get(slug, "unknown")
            org_dir = segment_dir / level / slug
            org_dir.mkdir(parents=True, exist_ok=True)
            out_file = org_dir / "officials.json"
            out_file.write_text(json.dumps(officials_list, indent=2, default=str))
            log.info("  %s/%s/officials.json  (%d officials)", level, slug, len(officials_list))


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    parser = argparse.ArgumentParser(description="debatable-data scraper runner")
    parser.add_argument("--slug",  help="Run only this org_slug")
    parser.add_argument("--place", help="Run only bodies in this place (e.g. 'Barry County')")
    parser.add_argument("--start", help="Start date YYYY-MM-DD")
    parser.add_argument("--end",   help="End date YYYY-MM-DD")
    parser.add_argument("--out",   help="Write all results to a single JSON file")
    parser.add_argument("--segment-dir", dest="segment_dir",
                        help="Write segmented output: {dir}/{level}/{org_slug}/meetings.json")
    parser.add_argument("--officials-dir", dest="officials_dir",
                        default=str(OFFICIALS_DIR),
                        help="Path to officials YAML seed files (written alongside meetings.json)")
    parser.add_argument("--registry", default=str(REGISTRY_PATH), help="Path to YAML registry")
    args = parser.parse_args()

    entries = load_registry(Path(args.registry))
    log.info("Registry loaded: %d entries", len(entries))

    results = run_registry(
        entries,
        start_date=args.start,
        end_date=args.end,
        slug_filter=args.slug,
        place_filter=args.place,
    )

    log.info("Total assets collected: %d", len(results))

    if args.segment_dir:
        officials_dir = Path(args.officials_dir) if args.officials_dir else None
        write_segmented(results, entries, Path(args.segment_dir), officials_dir)
        log.info("Segmented output written to %s", args.segment_dir)

    if args.out:
        out_path = Path(args.out)
        out_path.write_text(json.dumps(results, indent=2, default=str))
        log.info("Written to %s", out_path)

    if not args.out and not args.segment_dir:
        # Pretty-print summary to stdout
        print(json.dumps(results, indent=2, default=str))

    return 0


if __name__ == "__main__":
    sys.exit(main())
