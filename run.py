#!/usr/bin/env python3
"""
run.py — OpenCommunity scraper runner.

Reads a registry YAML, instantiates the correct platform scraper for each body,
calls .scrape(start_date, end_date), tags results, and writes JSON output files.

Output layout:  output/{state}/{level}/{org_slug}/meetings.json

Usage:
    # All bodies in default registry (registry/mi.yaml), last 30 days
    python3 run.py

    # Single body
    python3 run.py --slug cascade-township-mi

    # Custom registry (Ohio)
    python3 run.py --registry registry/ohio.yaml --segment-dir output/oh

    # Custom date window
    python3 run.py --start 2026-01-01 --end 2026-05-07

    # Dry run — list bodies that would be scraped
    python3 run.py --dry-run

    # Verbose logging
    python3 run.py --slug cascade-township-mi --verbose
"""
from __future__ import annotations

import argparse
import importlib
import json
import logging
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import yaml

# ── project root on path ──────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from opencommunity.schema import MeetingAsset
from opencommunity.tagger import tag_asset

log = logging.getLogger("run")

DEFAULT_REGISTRY = ROOT / "registry" / "mi.yaml"
DEFAULT_SEGMENT_DIR = ROOT / "output" / "mi"
DEFAULT_LOOKBACK_DAYS = 365 * 2  # 2 years — match existing data window


# ─── Registry loader ──────────────────────────────────────────────────────────

def load_registry(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        entries = yaml.safe_load(f)
    return [e for e in entries if isinstance(e, dict)]


# ─── Platform scraper factory ─────────────────────────────────────────────────

def _extract_board_code(platform_url: str) -> str:
    """Extract board_code from a BoardDocs URL like go.boarddocs.com/mi/thor/Board.nsf"""
    m = re.search(r"go\.boarddocs\.com/([^/]+/[^/]+)/Board\.nsf", platform_url, re.IGNORECASE)
    if m:
        return m.group(1)
    raise ValueError(f"Cannot extract board_code from BoardDocs URL: {platform_url}")


def _extract_boardbook_org_id(platform_url: str) -> int:
    """Extract org_id from a BoardBook URL like meetings.boardbook.org/public/Organization/691"""
    m = re.search(r"/Organization/(\d+)", platform_url, re.IGNORECASE)
    if m:
        return int(m.group(1))
    raise ValueError(f"Cannot extract org_id from BoardBook URL: {platform_url}")


def _extract_civicclerk_tenant(platform_url: str) -> str:
    """Extract tenant from a CivicClerk URL like plainfieldchartertwpmi.portal.civicclerk.com"""
    parsed = urlparse(platform_url if "://" in platform_url else "https://" + platform_url)
    host = parsed.hostname or ""
    parts = host.split(".")
    if len(parts) >= 1:
        return parts[0]
    raise ValueError(f"Cannot extract tenant from CivicClerk URL: {platform_url}")


def _extract_thrillshare_site_id(platform_url: str) -> int:
    """Extract site_id from a Thrillshare API URL like .../s/465756/documents"""
    m = re.search(r"/s/(\d+)/", platform_url)
    if m:
        return int(m.group(1))
    raise ValueError(f"Cannot extract site_id from Thrillshare URL: {platform_url}")


def _extract_granicus_params(platform_url: str) -> tuple[int, str]:
    """Extract (view_id, subdomain) from a Granicus URL."""
    m_vid = re.search(r"view_id=(\d+)", platform_url)
    if not m_vid:
        raise ValueError(f"Cannot extract view_id from Granicus URL: {platform_url}")
    view_id = int(m_vid.group(1))
    parsed = urlparse(platform_url if "://" in platform_url else "https://" + platform_url)
    host = parsed.hostname or ""
    subdomain = host.split(".")[0] if "." in host else host
    return view_id, subdomain


def build_scraper(entry: dict):
    """
    Instantiate the correct scraper for a registry entry.
    Returns (scraper_instance, state, level, county) or raises.
    """
    platform = entry.get("platform", "")
    org_slug = entry["org_slug"]
    body_name = entry.get("name", org_slug)
    place = entry.get("place", "")
    state = entry.get("state", _infer_state(org_slug))
    level = entry.get("level", "city")
    county = entry.get("county", "")
    platform_url = entry.get("platform_url", "")
    scrape_start = entry.get("scrape_start")  # per-entry override

    common = dict(org_slug=org_slug, body_name=body_name, place=place, state=state)

    if platform == "direct":
        module_name = entry.get("scraper", "")
        if not module_name:
            raise ValueError(f"{org_slug}: 'platform: direct' requires a 'scraper:' field")
        mod = importlib.import_module(f"opencommunity.scrapers.direct.{module_name}")
        # Direct scrapers expose a class named after the module (snake_case → CamelCase)
        # or the first class that has a .scrape() method
        cls = _find_scraper_class(mod, module_name)
        instance = cls()
        return instance, state, level, county, scrape_start

    if platform == "civicengage":
        from opencommunity.scrapers.platforms.civicengage import CivicEngageScraper
        return CivicEngageScraper(**common, platform_url=platform_url), state, level, county, scrape_start

    if platform == "boarddocs":
        from opencommunity.scrapers.platforms.boarddocs import BoardDocsScraper
        board_code = _extract_board_code(platform_url)
        return BoardDocsScraper(**common, board_code=board_code), state, level, county, scrape_start

    if platform == "boardbook":
        from opencommunity.scrapers.platforms.boardbook import BoardBookScraper
        org_id = _extract_boardbook_org_id(platform_url)
        return BoardBookScraper(**common, org_id=org_id), state, level, county, scrape_start

    if platform == "civicclerk":
        from opencommunity.scrapers.platforms.civicclerk import CivicClerkScraper
        tenant = _extract_civicclerk_tenant(platform_url)
        return CivicClerkScraper(**common, tenant=tenant), state, level, county, scrape_start

    if platform == "legistar":
        from opencommunity.scrapers.platforms.legistar import LegistarScraper
        client = entry.get("legistar_client") or _extract_legistar_client(platform_url)
        return LegistarScraper(**common, client=client), state, level, county, scrape_start

    if platform == "html_board":
        from opencommunity.scrapers.platforms.html_board import HtmlBoardScraper
        return HtmlBoardScraper(**common, platform_url=platform_url), state, level, county, scrape_start

    if platform == "foxbright":
        from opencommunity.scrapers.platforms.foxbright import FoxbrightScraper
        return FoxbrightScraper(**common, platform_url=platform_url), state, level, county, scrape_start

    if platform == "thrillshare":
        from opencommunity.scrapers.platforms.thrillshare import ThrillShareScraper
        site_id = _extract_thrillshare_site_id(platform_url)
        return ThrillShareScraper(**common, site_id=site_id), state, level, county, scrape_start

    if platform == "primegov":
        from opencommunity.scrapers.platforms.primegov import PrimeGovScraper
        platform_id = entry.get("platform_id", "")
        return PrimeGovScraper(**common, platform_id=platform_id), state, level, county, scrape_start

    if platform == "civicweb":
        from opencommunity.scrapers.platforms.civicweb import CivicWebScraper
        return CivicWebScraper(**common, platform_url=platform_url), state, level, county, scrape_start

    if platform == "granicus":
        from opencommunity.scrapers.platforms.granicus import GranicusScraper
        view_id, subdomain = _extract_granicus_params(platform_url)
        return GranicusScraper(**common, view_id=view_id, subdomain=subdomain), state, level, county, scrape_start

    raise ValueError(f"{org_slug}: unknown platform '{platform}'")


def _find_scraper_class(mod, module_name: str):
    """Find the scraper class in a direct scraper module."""
    # Try CamelCase of the module name (snake_case → CamelCase)
    class_name = "".join(w.title() for w in module_name.split("_")) + "Scraper"
    if hasattr(mod, class_name):
        return getattr(mod, class_name)
    # Fall back: find first class with a .scrape method
    import inspect
    for name, obj in inspect.getmembers(mod, inspect.isclass):
        if hasattr(obj, "scrape") and obj.__module__ == mod.__name__:
            return obj
    raise AttributeError(f"No scraper class found in {mod.__name__} (tried {class_name})")


def _infer_state(org_slug: str) -> str:
    """Infer state from org slug like 'cascade-township-mi' → 'mi'."""
    parts = org_slug.rsplit("-", 1)
    return parts[-1] if len(parts) == 2 and len(parts[-1]) == 2 else "mi"


def _extract_legistar_client(platform_url: str) -> str:
    """Extract Legistar client from URL like https://detroitmi.legistar.com/"""
    m = re.search(r"//([^.]+)\.legistar\.com", platform_url, re.IGNORECASE)
    if m:
        return m.group(1)
    raise ValueError(f"Cannot extract legistar client from: {platform_url}")


# ─── Output helpers ───────────────────────────────────────────────────────────

def _output_path(segment_dir: Path, state: str, level: str, org_slug: str) -> Path:
    return segment_dir / level / org_slug / "meetings.json"


def _read_existing(path: Path) -> list[dict]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []
    return []


def _merge_records(existing: list[dict], new_records: list[dict]) -> list[dict]:
    """Merge new records into existing, deduplicating by URL."""
    seen_urls = {r["url"] for r in existing if r.get("url")}
    merged = list(existing)
    added = 0
    for rec in new_records:
        url = rec.get("url", "")
        if url and url not in seen_urls:
            merged.append(rec)
            seen_urls.add(url)
            added += 1
        elif not url:
            # Records without URLs: deduplicate by title+date
            key = (rec.get("title", ""), rec.get("meeting_date", ""))
            existing_keys = {(r.get("title", ""), r.get("meeting_date", "")) for r in existing}
            if key not in existing_keys:
                merged.append(rec)
                added += 1
    return merged, added


def _write_output(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, indent=2, default=str), encoding="utf-8")


# ─── Main runner ──────────────────────────────────────────────────────────────

def run(
    registry_path: Path,
    segment_dir: Path,
    slug_filter: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    segment_dir = segment_dir.resolve()
    entries = load_registry(registry_path)

    if slug_filter:
        entries = [e for e in entries if e.get("org_slug") == slug_filter]
        if not entries:
            log.error("No registry entry found for slug: %s", slug_filter)
            sys.exit(1)

    default_start = (datetime.utcnow() - timedelta(days=DEFAULT_LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    start = start_date or default_start
    end = end_date or datetime.utcnow().strftime("%Y-%m-%d")

    log.info("Registry: %s (%d bodies)", registry_path.name, len(entries))
    log.info("Date window: %s → %s", start, end)
    if dry_run:
        log.info("[DRY RUN] Listing bodies only — no network requests")
        for e in entries:
            print(f"  {e.get('org_slug','?'):<40} platform={e.get('platform','?')}")
        print(f"\n{len(entries)} bodies would be scraped.")
        return

    total_new = 0
    errors = 0

    for entry in entries:
        org_slug = entry.get("org_slug", "?")
        try:
            scraper, state, level, county, per_entry_start = build_scraper(entry)
        except Exception as exc:
            log.warning("SKIP %s — could not build scraper: %s", org_slug, exc)
            errors += 1
            continue

        effective_start = str(per_entry_start) if per_entry_start else start
        out_path = _output_path(segment_dir, state, level, org_slug)
        existing = _read_existing(out_path)

        if verbose:
            log.info("Scraping %s (%s) from %s…", org_slug, entry.get("platform"), effective_start)

        try:
            assets: list[MeetingAsset] = scraper.scrape(
                start_date=effective_start,
                end_date=end,
            )
        except TypeError:
            # Some direct scrapers don't accept keyword args
            try:
                assets = scraper.scrape(effective_start, end)
            except Exception as exc:
                log.warning("ERROR %s — scrape() failed: %s", org_slug, exc)
                errors += 1
                continue
        except Exception as exc:
            log.warning("ERROR %s — scrape() failed: %s", org_slug, exc)
            errors += 1
            continue

        # Stamp state/level/county from registry (schema says "set by run.py")
        for asset in assets:
            if not asset.state:
                asset.state = state
            if not asset.level:
                asset.level = level
            if not asset.county:
                asset.county = county
            # Always merge tagger output so topic tags from title are added
            # even when the scraper already set body/document-type tags
            asset.tags = sorted(set(asset.tags) | set(tag_asset(asset)))

        new_dicts = [a.to_dict() for a in assets]
        merged, added = _merge_records(existing, new_dicts)
        _write_output(out_path, merged)
        total_new += added
        log.info("%-40s %4d scraped, %4d new → %s", org_slug, len(assets), added, out_path.relative_to(ROOT))

    print(f"\nDone. {len(entries) - errors} bodies scraped, {errors} errors, {total_new} new records.")


# ─── CLI ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="OpenCommunity scraper runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY),
                        help=f"Path to registry YAML (default: {DEFAULT_REGISTRY})")
    parser.add_argument("--segment-dir", default=str(DEFAULT_SEGMENT_DIR),
                        help=f"Output directory (default: {DEFAULT_SEGMENT_DIR})")
    parser.add_argument("--slug", default=None,
                        help="Run only this org_slug")
    parser.add_argument("--start", default=None,
                        help="Start date YYYY-MM-DD (default: 2 years ago)")
    parser.add_argument("--end", default=None,
                        help="End date YYYY-MM-DD (default: today)")
    parser.add_argument("--dry-run", action="store_true",
                        help="List bodies without making network requests")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Verbose per-body logging")
    args = parser.parse_args()

    level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(format="%(levelname)s %(message)s", level=level)

    run(
        registry_path=Path(args.registry),
        segment_dir=Path(args.segment_dir),
        slug_filter=args.slug,
        start_date=args.start,
        end_date=args.end,
        dry_run=args.dry_run,
        verbose=args.verbose,
    )


if __name__ == "__main__":
    main()
