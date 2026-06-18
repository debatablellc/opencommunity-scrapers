"""
scrapers/direct/alpine_township.py
-----------------------------------
Direct scraper for Alpine Charter Township, Michigan.

Uses Revize CMS. Two listing pages:
  1. Board of Trustees: https://alpinetwp.gov/government/board_of_trustees/agendas_minutes.php
  2. Planning Commission: https://alpinetwp.gov/departments/planning_zoning/planning_commission/agendas___minutes.php

PDF paths are relative to the page URL; they resolve via 302 to:
  https://cms5.revize.com/revize/alpinetownshipmi/{path}

Date extracted from link text or filename.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import quote, unquote

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL    = "https://alpinetwp.gov"
REVIZE_BASE = "https://cms5.revize.com/revize/alpinetownshipmi/"
ORG_SLUG    = "alpine-township-mi"
PLACE       = "Alpine Township"
STATE       = "mi"
HEADERS     = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# Listing pages: (url, body_name)
_PAGES = [
    (
        f"{BASE_URL}/government/board_of_trustees/agendas_minutes.php",
        "Alpine Township Board of Trustees",
    ),
    (
        f"{BASE_URL}/departments/planning_zoning/planning_commission/agendas___minutes.php",
        "Alpine Township Planning Commission",
    ),
]


class AlpineTownshipScraper:
    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers=HEADERS,
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        assets: list[MeetingAsset] = []
        seen:   set[str] = set()

        for page_url, body_name in _PAGES:
            try:
                resp = self._client.get(page_url)
                resp.raise_for_status()
            except Exception as exc:
                log.warning("Alpine Township: failed %s: %s", page_url, exc)
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            for link in soup.find_all("a", href=True):
                href = link["href"].strip()
                path = href.split("?")[0]
                if not path.lower().endswith(".pdf"):
                    continue

                abs_url = REVIZE_BASE + quote(path, safe="/:@!()*+,;=.-_~%")
                if abs_url in seen:
                    continue
                seen.add(abs_url)

                link_text    = link.get_text(strip=True)
                asset_type   = _classify(link_text)
                meeting_date = _extract_date(link_text) or _extract_date(path)

                date_str = meeting_date.isoformat() if meeting_date else ""
                title    = f"{body_name} {asset_type.title()}"
                if date_str:
                    title += f" — {date_str}"

                assets.append(MeetingAsset(
                    org_slug=ORG_SLUG,
                    body_name=body_name,
                    place=PLACE,
                    state=STATE,
                    asset_type=asset_type,
                    meeting_date=meeting_date,
                    title=title,
                    url=abs_url,
                    source_url=page_url,
                ))

        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None
        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end   or a.meeting_date <= end)
            ]

        log.info("Alpine Township: %d unique assets", len(assets))
        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _classify(text: str) -> str:
    t = text.lower()
    if "minute" in t:
        return "minutes"
    if "packet" in t:
        return "packet"
    return "agenda"


_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None
    text = unquote(text)

    # Month name D(D), YYYY  (e.g. "March 16, 2026", "Board of Trustees Agenda for 3-16-2026")
    m = re.search(
        r"(January|February|March|April|May|June|July|August|"
        r"September|October|November|December)\s+(\d{1,2})[,.]?\s+(20\d{2})",
        text, re.IGNORECASE,
    )
    if m:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2)))
        except (ValueError, KeyError):
            pass

    # M-DD-YYYY or MM-DD-YYYY  (e.g. "3-16-2026")
    m = re.search(r"\b(0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])[-/](20\d{2})\b", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # YYYY-MM-DD
    m = re.search(r"\b(20\d{2})[.\-](0?[1-9]|1[0-2])[.\-](0?[1-9]|[12]\d|3[01])\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    # PC AGENDA 3-19-26 style (M-DD-YY)
    m = re.search(r"\b(0?[1-9]|1[0-2])[-/](\d{1,2})[-/](\d{2})\b", text)
    if m:
        mm, dd, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yr = 2000 + yy
        if 1 <= mm <= 12 and 1 <= dd <= 31 and 2010 <= yr <= 2035:
            try:
                return date(yr, mm, dd)
            except ValueError:
                pass

    # Month YYYY (no day) — use day=1 as placeholder
    m = re.search(
        r"\b(January|February|March|April|May|June|July|August|"
        r"September|October|November|December)\s+(20\d{2})\b",
        text, re.IGNORECASE,
    )
    if m:
        try:
            return date(int(m.group(2)), _MONTHS[m.group(1).lower()], 1)
        except (ValueError, KeyError):
            pass

    return None


def _parse_date(raw: str) -> Optional[date]:
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except (ValueError, TypeError):
            continue
    return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with AlpineTownshipScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for body, count in Counter(a.body_name for a in assets).most_common():
            dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {body}")
