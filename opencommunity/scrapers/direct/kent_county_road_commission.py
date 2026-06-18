"""
scrapers/direct/kent_county_road_commission.py
-----------------------------------------------
Direct scraper for Kent County Road Commission, Michigan.

Uses Revize CMS (cms3.revize.com/revize/kentcountyroads).
Listing page: https://www.kentcountyroads.net/about/our_board/agendas_minutes.php

Document URL pattern (relative to domain):
  Documents/About/Our Board/Agendas and Minutes/{YEAR}/{TYPE}/{FILENAME}.pdf?t={TIMESTAMP}

The Road Commission covers: Board of County Road Commissioners.
Meets 2nd and 4th Tuesday at 8 a.m. at 1900 4 Mile Road NW, Walker MI.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import quote, unquote, urljoin

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL = "https://www.kentcountyroads.net"
SOURCE_URL = f"{BASE_URL}/about/our_board/agendas_minutes.php"
ORG_SLUG = "kent-county-road-commission-mi"
PLACE    = "Kent County"
STATE    = "mi"
HEADERS  = {"User-Agent": "opencommunity/0.1 (civic data project)"}


class KentCountyRoadCommissionScraper:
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
        try:
            resp = self._client.get(SOURCE_URL)
            resp.raise_for_status()
        except Exception as exc:
            log.error("KCRC: failed to fetch listing: %s", exc)
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        assets = self._parse(soup)

        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None
        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end or a.meeting_date <= end)
            ]

        log.info("KCRC: %d assets", len(assets))
        return assets

    def _parse(self, soup: BeautifulSoup) -> list[MeetingAsset]:
        assets: list[MeetingAsset] = []
        seen: set[str] = set()

        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            path = href.split("?")[0]
            if not path.lower().endswith(".pdf"):
                continue

            abs_url = urljoin(BASE_URL, href)
            clean_url = urljoin(BASE_URL, path)
            if clean_url in seen:
                continue
            seen.add(clean_url)

            link_text = link.get_text(strip=True)
            asset_type = _classify(link_text + " " + path)
            meeting_date = _extract_date(link_text) or _extract_date(path)

            date_str = meeting_date.isoformat() if meeting_date else ""
            title = "Kent County Road Commission " + asset_type.title()
            if date_str:
                title += f" — {date_str}"
            if link_text and len(link_text) > 5:
                title = link_text

            assets.append(MeetingAsset(
                org_slug=ORG_SLUG,
                body_name="Kent County Board of County Road Commissioners",
                place=PLACE,
                state=STATE,
                asset_type=asset_type,
                meeting_date=meeting_date,
                title=title,
                url=abs_url,
                source_url=SOURCE_URL,
            ))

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

    # "March 16, 2026" or "March 16 2026"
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

    # "25 December 9a" style filenames — extract month+year, use 1 as day
    m = re.search(
        r"\b(\d{2})\s+(January|February|March|April|May|June|July|August|"
        r"September|October|November|December)",
        text, re.IGNORECASE,
    )
    if m:
        yy = int(m.group(1))
        yr = 2000 + yy
        mo = _MONTHS.get(m.group(2).lower(), 0)
        if mo and 2010 <= yr <= 2035:
            return date(yr, mo, 1)

    # MM-DD-YYYY or M-D-YYYY
    m = re.search(r"\b(0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])[-/](20\d{2})\b", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # YYYY alone — use Jan 1 of that year
    m = re.search(r"\b(20\d{2})\b", text)
    if m:
        return date(int(m.group(1)), 1, 1)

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
    with KentCountyRoadCommissionScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in assets[:5]:
            print(f"  {a.meeting_date}  {a.asset_type:<8}  {a.title[:60]}")
