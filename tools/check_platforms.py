#!/usr/bin/env python3
"""Check registry platform endpoints without importing scraper code.

HEAD first; GET when platform signatures or HEAD support require it. Requests
(including redirects and GET fallbacks) are spaced by at least 0.5 seconds.
An OK result confirms an endpoint signature, not successful document extraction.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx
import yaml

DEFAULT_REGISTRY = Path(__file__).resolve().parents[1] / "registry" / "mi.yaml"
PROBLEMS = {"STALE", "TIMEOUT", "ERROR", "VERIFY"}


def detect_platform(url: str, html: str = "") -> str | None:
    """Recognize the final endpoint and embedded vendor signatures."""
    host = (urlparse(url).hostname or "").lower()
    text = html.lower()
    for domain, platform in (
        ("boarddocs.com", "boarddocs"), ("legistar.com", "legistar"),
        ("boardbook.org", "boardbook"), ("civicclerk.com", "civicclerk"),
        ("civicweb.net", "civicweb"), ("granicus.com", "granicus"),
        ("primegov.com", "primegov"),
    ):
        if host == domain or host.endswith("." + domain):
            return platform
    # Embedded alternative portals take precedence over a CivicPlus site footer.
    for signature, platform in (
        ("go.boarddocs.com/", "boarddocs"), (".legistar.com/", "legistar"),
        ("meetings.boardbook.org/", "boardbook"),
        (".portal.civicclerk.com", "civicclerk"),
        (".civicweb.net/", "civicweb"),
    ):
        if signature in text:
            return platform
    if "agendacenter" in url.lower() or any(
        signature in text for signature in
        ("agendacentercontent", "civicplus", "civicengage")
    ):
        return "civicengage"
    if "foxbright" in text or host.endswith(".fxbrt.com"):
        return "foxbright"
    return None


class RateLimiter:
    def __init__(self):
        self.last_request = None

    def __call__(self, request: httpx.Request) -> None:
        if self.last_request is not None:
            time.sleep(max(0, 0.5 - (time.monotonic() - self.last_request)))
        self.last_request = time.monotonic()


def check_entry(entry: dict, client: httpx.Client, dry_run: bool = False) -> dict:
    result = dict(org_slug=entry["org_slug"], platform=entry["platform"],
                  url=entry.get("platform_url", ""), status="", detail="")

    def finish(status, detail=""):
        result.update(status=status, detail=detail)
        return result

    if entry["platform"] == "direct":
        return finish("SKIP", "direct scraper — no URL to check")
    if entry["platform"] == "html_board":
        return finish("VERIFY", "manual check required")
    if dry_run:
        if entry.get("verified") is False:
            return finish("VERIFY", "verified: false in registry; dry run — no request made")
        return finish("SKIP", "dry run — no request made")
    if not result["url"]:
        return finish("ERROR", "missing platform_url")
    try:
        response = client.head(result["url"])
        detected = detect_platform(str(response.url))
        # A HEAD response cannot supply HTML evidence. Also retry servers that
        # refuse HEAD, and confirm hosted portals are not soft-404 pages.
        if response.status_code in (403, 405, 501) or (
            response.is_success and (
                detected != entry["platform"]
                or entry["platform"] in {"civicengage", "boarddocs", "legistar"}
            )
        ):
            response = client.get(result["url"])
            detected = detect_platform(str(response.url), response.text)
        if not response.is_success:
            return finish("STALE" if response.status_code in (404, 410) else "ERROR",
                          f"HTTP {response.status_code}")
        if entry["platform"] == "boarddocs":
            # The tenant code must survive redirects; a vendor home page is not
            # evidence that this particular board still exists.
            expected = re.search(r"/([^/]+/[^/]+)/board\.nsf", result["url"], re.I)
            actual = re.search(r"/([^/]+/[^/]+)/board\.nsf", str(response.url), re.I)
            if not expected or not actual or expected[1].lower() != actual[1].lower():
                return finish("STALE", "board_code missing or changed")
            if re.search(r"(database (?:does not exist|not found)|page not found|file does not exist)",
                         response.text, re.I):
                return finish("STALE", "BoardDocs board not found")
        if entry["platform"] == "legistar" and entry.get("legistar_client"):
            if (urlparse(str(response.url)).hostname or "").lower() != (
                entry["legistar_client"].lower() + ".legistar.com"
            ):
                return finish("STALE", "legistar_client changed")
        if detected == entry["platform"]:
            if entry.get("verified") is False:
                return finish("VERIFY", "verified: false in registry; endpoint signature matches")
            return finish("OK")
        return finish("STALE", f"got: {detected or 'unknown'}")
    except httpx.TimeoutException:
        return finish("TIMEOUT", "request exceeded 8s timeout")
    except httpx.HTTPError as exc:
        return finish("ERROR", str(exc))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--slug")
    parser.add_argument("--stale-only", action="store_true", help="Only print problems")
    parser.add_argument("--json", action="store_true", help="Print a JSON array")
    parser.add_argument("--dry-run", action="store_true", help="No network requests")
    args = parser.parse_args(argv)
    try:
        entries = yaml.safe_load(args.registry.read_text(encoding="utf-8"))
        if not isinstance(entries, list) or any(
            not isinstance(e, dict) or not e.get("org_slug") or not e.get("platform")
            for e in entries
        ):
            raise ValueError("registry must be a list of organizations with org_slug and platform")
    except (OSError, ValueError, yaml.YAMLError) as exc:
        parser.error(str(exc))
    if args.slug:
        entries = [e for e in entries if e["org_slug"] == args.slug]
        if not entries:
            parser.error(f"No registry entry found for slug: {args.slug}")
    results = []
    with httpx.Client(timeout=8, follow_redirects=True,
                      headers={"User-Agent": "OpenCommunity-platform-check/1.0"},
                      event_hooks={"request": [RateLimiter()]}) as client:
        for entry in entries:
            result = check_entry(entry, client, args.dry_run)
            if args.stale_only and result["status"] not in PROBLEMS:
                continue
            if args.json:
                results.append(result)
            else:
                detail = f"  ({result['detail']})" if result["detail"] else ""
                print(f"{result['status']:<8} {result['org_slug']:<40} "
                      f"{result['platform']:<12} {result['url']}{detail}", flush=True)
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
