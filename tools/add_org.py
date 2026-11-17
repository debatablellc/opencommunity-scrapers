#!/usr/bin/env python3
"""Detect a meeting site's platform and print an unverified YAML entry.

Uses only httpx, PyYAML and stdlib; no scraper or runner imports. Replace every
placeholder before adding the output to a registry, then run verify_entry.py.
"""
from __future__ import annotations

import argparse
import sys
from urllib.parse import urlparse

import httpx
import yaml

URL_PLATFORMS = (
    ("go.boarddocs.com", "boarddocs"),
    ("legistar.com", "legistar"),
    ("civicclerk.com", "civicclerk"),
    ("boardbook.org", "boardbook"),
    ("primegov.com", "primegov"),
    ("granicus.com", "granicus"),
    ("granicusideas.com", "granicus"),
)


def platform_from_url(url: str) -> str | None:
    host = (urlparse(url).hostname or "").lower()
    for domain, platform in URL_PLATFORMS:
        if host == domain or host.endswith("." + domain):
            return platform
    return None


def detect_platform(url: str, client: httpx.Client) -> str:
    """Known URL hosts first; otherwise fetch once and inspect HTML."""
    platform = platform_from_url(url)
    if platform:
        return platform
    response = client.get(url)
    response.raise_for_status()
    platform = platform_from_url(str(response.url))
    if platform:
        return platform
    html = response.text.lower()
    if "agendacenter" in html:
        return "civicengage"
    if "civicweb" in html:
        return "civicweb"
    return "html_board"


def scaffold(url: str, platform: str) -> str:
    entry = dict(name="BODY NAME HERE", org_slug="SLUG-HERE-XX", place="PLACE HERE",
                 state="xx", level="city", platform=platform, platform_url=url,
                 priority=2, verified=False,
                 notes=f"Detected: {platform}. Confirm URL serves meeting documents.")
    if platform == "primegov":
        # run.py dispatches PrimeGov by platform_id rather than platform_url.
        entry["platform_id"] = (urlparse(url).hostname or "").split(".")[0]
    output = yaml.safe_dump([entry], sort_keys=False, allow_unicode=True)
    return output.replace("  level: city\n", "  level: city   # city | county | township | school\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Government body's public meeting index URL")
    args = parser.parse_args(argv)
    parsed = urlparse(args.url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        parser.error("URL must be an absolute http:// or https:// URL")
    with httpx.Client(timeout=10, follow_redirects=True,
                      headers={"User-Agent": "OpenCommunity-org-scaffold/1.0"}) as client:
        try:
            platform = detect_platform(args.url, client)
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            # Still produce an explicitly unverified scaffold for offline research.
            print(f"Could not inspect URL ({exc}); using unverified html_board fallback.",
                  file=sys.stderr)
            platform = "html_board"
    print(scaffold(args.url, platform), end="")
    if platform == "granicus" and "view_id=" not in parsed.query:
        print("Granicus scraping requires an archive URL with view_id=N; "
              "GranicusIdeas alone is not a meeting archive.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
