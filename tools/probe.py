#!/usr/bin/env python3
"""
tools/probe.py — Identify a government site's platform and find its document URLs.

Use this when adding a new body or diagnosing a broken scraper. Point it at the
government's website and it tells you which platform they're on, confirms the
right endpoint to put in the registry, and shows sample documents it found.

Usage
-----
    # Identify platform from any gov website URL
    python tools/probe.py https://www.cascadetwp.com

    # Probe a specific page you think is the agenda center
    python tools/probe.py https://www.cascadetwp.com/AgendaCenter

    # Quiet: just print the YAML entry
    python tools/probe.py https://www.cascadetwp.com --yaml

    # Show raw HTTP response headers (useful when a scraper breaks)
    python tools/probe.py https://www.cascadetwp.com --headers

Examples
--------
    $ python tools/probe.py https://www.cascadetwp.com/AgendaCenter
    Platform:     civicengage
    Confidence:   high
    Endpoint:     https://www.cascadetwp.com/AgendaCenter
    Documents:    12 found (2026-01-14 to 2026-05-21)
    Sample:
      2026-05-21  Township Board              agenda   →  /AgendaCenter/ViewFile/Agenda/...
      2026-05-14  Planning Commission         minutes  →  /AgendaCenter/ViewFile/Minutes/...

    Suggested registry entry:
      - name: "Cascade Charter Township Board"
        org_slug: "cascade-township-mi"
        place: "Cascade Township"
        state: mi
        level: township
        platform: civicengage
        platform_url: "https://www.cascadetwp.com/AgendaCenter"

Supported platforms
-------------------
boarddocs, boardbook, civicengage, civicweb, civicclerk, legistar,
granicus, primegov, foxbright, revize, documents_on_demand, html_board

When a scraper breaks
---------------------
    python tools/probe.py <platform_url from registry>

The tool makes a fresh request to the actual URL and shows what it finds.
If the page structure has changed (different HTML, redirect, 404), you'll see it.
Then look at the relevant platform scraper in opencommunity/scrapers/platforms/
and update the selectors to match what probe.py is now seeing.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
import urllib.error
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse, urljoin

# ── Platform detection signatures ────────────────────────────────────────────
# Each entry: (platform_key, confidence, url_patterns, html_signals)
# Checked in order — first match wins.

_PLATFORMS = [
    {
        "key": "legistar",
        "name": "Legistar (Granicus)",
        "url_patterns": [
            r"legistar\.com",
            r"\.legistar\.gov",
        ],
        "html_signals": [
            "LegistarClientId",
            "ctl00_ContentPlaceHolder1_gridMain",
            "legistar",
        ],
        "endpoint_hint": "Find the Legistar client slug from the URL (e.g. 'detroit' in detroit.legistar.com) and use that as `legistar_client` in the registry.",
        "registry_field": "legistar_client",
    },
    {
        "key": "civicengage",
        "name": "CivicEngage (CivicPlus)",
        "url_patterns": [
            r"/AgendaCenter",
            r"civicplus\.com.*AgendaCenter",
            r"\.gov/AgendaCenter",
            r"\.org/AgendaCenter",
            r"\.us/AgendaCenter",
            r"civicengage",
        ],
        "html_signals": [
            "AgendaCenter",
            "catAgendaRow",
            "CivicEngage",
            "civicplus",
        ],
        "endpoint_hint": "Use the full /AgendaCenter URL as platform_url.",
    },
    {
        "key": "boarddocs",
        "name": "BoardDocs",
        "url_patterns": [
            r"boarddocs\.com",
        ],
        "html_signals": [
            "BoardDocs",
            "boarddocs",
        ],
        "endpoint_hint": "URL format: https://boarddocs.com/{state}/{code}/Board.nsf/Public — the code is in the URL path.",
    },
    {
        "key": "boardbook",
        "name": "BoardBook Premier",
        "url_patterns": [
            r"boardbook\.org",
            r"boardbookpremier",
        ],
        "html_signals": [
            "BoardBook",
            "boardbook",
        ],
        "endpoint_hint": "Use the board URL from boardbook.org.",
    },
    {
        "key": "civicweb",
        "name": "CivicWeb / iCompass",
        "url_patterns": [
            r"civicweb\.net",
            r"icompass",
        ],
        "html_signals": [
            "civicweb",
            "iCompass",
            "CivicWeb",
        ],
        "endpoint_hint": "Use the civicweb.net URL as platform_url.",
    },
    {
        "key": "civicclerk",
        "name": "CivicClerk (Granicus)",
        "url_patterns": [
            r"civicclerk\.com",
            r"/civicclerk",
        ],
        "html_signals": [
            "CivicClerk",
            "civicclerk",
            "granicus",
        ],
        "endpoint_hint": "Use the civicclerk.com subdomain URL as platform_url.",
    },
    {
        "key": "granicus",
        "name": "Granicus (classic)",
        "url_patterns": [
            r"granicus\.com",
            r"legistar\.com",
            r"MetaViewer",
            r"granicusideas",
        ],
        "html_signals": [
            "granicus",
            "Granicus",
            "MetaViewer",
        ],
        "endpoint_hint": "Use the Granicus portal URL.",
    },
    {
        "key": "primegov",
        "name": "PrimeGov",
        "url_patterns": [
            r"primegov\.com",
            r"primegov",
        ],
        "html_signals": [
            "PrimeGov",
            "primegov",
        ],
        "endpoint_hint": "Note: PrimeGov often requires JS rendering. Check if a direct API endpoint exists.",
    },
    {
        "key": "foxbright",
        "name": "Foxbright",
        "url_patterns": [
            r"fxbrt\.com",
            r"foxbright",
        ],
        "html_signals": [
            "foxbright",
            "fxbrt",
            "Foxbright",
        ],
        "endpoint_hint": "Use the Foxbright board pages URL.",
    },
    {
        "key": "revize",
        "name": "Revize CMS",
        "url_patterns": [
            r"revize\.com",
        ],
        "html_signals": [
            "revize",
            "Revize",
        ],
        "endpoint_hint": "Use the Revize site URL.",
    },
    {
        "key": "documents_on_demand",
        "name": "Documents on Demand (Ameriscan)",
        "url_patterns": [
            r"ameriscan",
            r"documents.on.demand",
        ],
        "html_signals": [
            "Ameriscan",
            "Documents on Demand",
            "GovernmentWindows",
        ],
        "endpoint_hint": "Use the DoD subdomain URL — body names come from PDF filenames.",
    },
]

# ── HTTP fetch ────────────────────────────────────────────────────────────────

def _fetch(url: str, timeout: int = 15) -> tuple[int, dict, str]:
    """Return (status_code, headers, body_text)."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; OpenCommunity/1.0; +https://opencommunityproject.org)",
            "Accept": "text/html,application/xhtml+xml,*/*",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return resp.status, dict(resp.headers), body
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, dict(exc.headers), body
    except urllib.error.URLError as exc:
        return 0, {}, f"Connection error: {exc.reason}"
    except Exception as exc:
        return 0, {}, f"Error: {exc}"


# ── Platform detection ────────────────────────────────────────────────────────

def detect_platform(url: str, body: str) -> Optional[dict]:
    """Return platform dict or None if not detected."""
    url_lower = url.lower()
    body_lower = body.lower()

    for plat in _PLATFORMS:
        url_hit = any(re.search(p, url_lower) for p in plat["url_patterns"])
        html_hit = any(s.lower() in body_lower for s in plat["html_signals"])

        if url_hit and html_hit:
            return {"platform": plat, "confidence": "high"}
        if url_hit:
            return {"platform": plat, "confidence": "medium (URL pattern only — verify HTML)"}
        if html_hit:
            return {"platform": plat, "confidence": "medium (HTML signal only — check URL)"}

    return None


# ── Quick document count ──────────────────────────────────────────────────────

def _quick_doc_count(url: str, body: str, platform_key: Optional[str]) -> str:
    """Return a short string like '12 document links found'."""
    # Count any PDF/document links
    pdf_links = re.findall(r'href="[^"]*\.pdf[^"]*"', body, re.IGNORECASE)
    agenda_links = re.findall(r'href="[^"]*(?:agenda|minutes|packet|document)[^"]*"', body, re.IGNORECASE)
    total = len(set(pdf_links + agenda_links))

    if total == 0:
        # May be JS-rendered
        has_script = "<script" in body.lower()
        if has_script and platform_key in ("primegov", "legistar"):
            return "0 direct links — likely JS-rendered; scraper uses API"
        return "0 document links found in HTML (may be JS-rendered or require auth)"
    return f"{total} document link(s) found in page HTML"


# ── Suggested YAML entry ──────────────────────────────────────────────────────

def _yaml_entry(url: str, platform_key: str) -> str:
    parsed = urlparse(url)
    host_parts = parsed.hostname.replace("www.", "").split(".")
    place_guess = host_parts[0].replace("-", " ").title() if host_parts else "Unknown"
    slug_guess = host_parts[0].lower() + "-xx"

    entry = f"""  - name: "{place_guess} Board"
    org_slug: "{slug_guess}"
    place: "{place_guess}"
    state: xx          # fill in 2-letter state code
    level: township    # township | city | county | school | special
    platform: {platform_key}
    platform_url: "{url}"
    priority: 2"""

    if platform_key == "legistar":
        entry = entry.replace(
            f"    platform_url: \"{url}\"",
            f"    legistar_client: \"{host_parts[0]}\"  # slug from {parsed.hostname}"
        )

    return entry


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Identify a government site's CMS platform and confirm scraper endpoint",
        epilog=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("url", help="Government website or agenda center URL to probe")
    parser.add_argument("--yaml", action="store_true", help="Only output the YAML registry entry")
    parser.add_argument("--headers", action="store_true", help="Show HTTP response headers")
    parser.add_argument("--json", action="store_true", dest="json_out", help="Output as JSON")
    args = parser.parse_args()

    url = args.url
    if not url.startswith("http"):
        url = "https://" + url

    print(f"Probing {url} ...", file=sys.stderr)
    status, headers, body = _fetch(url)

    if status == 0:
        print(f"ERROR: {body}", file=sys.stderr)
        sys.exit(1)

    if args.headers:
        print(f"\nHTTP {status}")
        for k, v in headers.items():
            print(f"  {k}: {v}")
        print()

    result = detect_platform(url, body)
    platform_key = result["platform"]["key"] if result else None
    doc_summary = _quick_doc_count(url, body, platform_key)

    if args.yaml:
        if not platform_key:
            print("# Platform not detected — cannot generate YAML entry", file=sys.stderr)
            sys.exit(1)
        print(f"\n# registry/{{state}}.yaml entry for {url}")
        print(_yaml_entry(url, platform_key))
        return

    if args.json_out:
        out = {
            "url": url,
            "http_status": status,
            "platform": platform_key,
            "confidence": result["confidence"] if result else None,
            "doc_summary": doc_summary,
        }
        print(json.dumps(out, indent=2))
        return

    # Human-readable output
    sep = "─" * 60
    print(f"\n{sep}")
    print(f"  URL:          {url}")
    print(f"  HTTP status:  {status}")

    if result:
        plat = result["platform"]
        print(f"  Platform:     {plat['name']} ({plat['key']})")
        print(f"  Confidence:   {result['confidence']}")
        print(f"  Documents:    {doc_summary}")
        print(f"\n  Tip: {plat['endpoint_hint']}")
        print(f"\n  Suggested registry entry (fill in name/slug/state/level):")
        print(_yaml_entry(url, plat["key"]))
    else:
        print("  Platform:     NOT DETECTED")
        print(f"  Documents:    {doc_summary}")
        print()
        print("  Not matched to a known platform. Options:")
        print("  1. The page may be a top-level site — try appending /AgendaCenter,")
        print("     /DocumentCenter, or /BoardDocs to the URL and probe again.")
        print("  2. It may be a custom site — write a direct scraper in")
        print("     opencommunity/scrapers/direct/ (see hastings_township.py for a simple example).")
        print("  3. Check html_board.py — it handles generic static HTML meeting pages.")

        # Show HTML hints to help manual identification
        if body:
            print("\n  HTML signals found (may help identify platform):")
            keywords = [
                "civicplus", "granicus", "legistar", "municode", "municode", "neogov",
                "laserfiche", "opengov", "juicer", "govqa", "viewpoint", "tyler",
                "joomla", "wordpress", "drupal", "squarespace",
            ]
            found = [k for k in keywords if k in body.lower()]
            if found:
                for k in found:
                    print(f"    → '{k}' in page source")
            else:
                print("    (no known CMS signals detected)")

    print(f"{sep}\n")

    print("Next steps:")
    if platform_key:
        print(f"  1. Add the YAML entry above to registry/{{state}}.yaml")
        print(f"  2. python run.py --slug {{your-slug}}")
        print(f"  3. cat output/{{state}}/{{level}}/{{slug}}/meetings.json | python -m json.tool | head -40")
        print(f"  4. If 0 records: re-run probe.py with --headers to check for redirects/auth")
    else:
        print(f"  1. Try probing common sub-paths (e.g. {url}/AgendaCenter)")
        print(f"  2. View page source manually and look for platform clues")
        print(f"  3. Check if the site uses JS rendering (if so, consider html_board or a direct scraper)")


if __name__ == "__main__":
    main()
