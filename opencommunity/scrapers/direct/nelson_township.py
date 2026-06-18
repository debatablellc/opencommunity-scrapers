"""
scrapers/direct/nelson_township.py
------------------------------------
Direct scraper for Nelson Township, Michigan.

Weebly-based static site. All minutes listed on a single page with
direct PDF links. One governing body (Township Board of Trustees).

Listing page: https://www.nelsontownship.org/township-meeting-minutes.html
PDF base:     https://www.nelsontownship.org/uploads/1/4/2/8/142816264/
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL   = "https://www.nelsontownship.org"
LIST_URL   = f"{BASE_URL}/township-meeting-minutes.html"
ORG_SLUG   = "nelson-township-mi"
BODY_NAME  = "Nelson Township Board of Trustees"
PLACE      = "Nelson Township"
STATE      = "mi"
HEADERS    = {"User-Agent": "debatable-data/0.1 (civic data project)"}


class NelsonTownshipScraper:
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
            resp = self._client.get(LIST_URL)
            resp.raise_for_status()
        except Exception as exc:
            log.error("Nelson Township: failed to fetch listing: %s", exc)
            return []

        soup   = BeautifulSoup(resp.text, "html.parser")
        assets = []
        seen:  set[str] = set()

        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            if "/uploads/" not in href or not href.lower().endswith(".pdf"):
                continue

            abs_url = urljoin(BASE_URL, href)
            if abs_url in seen:
                continue
            seen.add(abs_url)

            link_text    = link.get_text(strip=True)
            filename     = href.rsplit("/", 1)[-1]
            asset_type   = _classify(filename, link_text)
            meeting_date = _extract_date(link_text) or _extract_date(filename)

            date_str = meeting_date.isoformat() if meeting_date else ""
            title    = f"{BODY_NAME} {asset_type.title()}"
            if date_str:
                title += f" — {date_str}"

            assets.append(MeetingAsset(
                org_slug=ORG_SLUG,
                body_name=BODY_NAME,
                place=PLACE,
                state=STATE,
                asset_type=asset_type,
                meeting_date=meeting_date,
                title=title,
                url=abs_url,
                source_url=LIST_URL,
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

        log.info("Nelson Township: %d unique assets", len(assets))
        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _classify(filename: str, link_text: str) -> str:
    t = (filename + " " + link_text).lower()
    if "minute" in t:
        return "minutes"
    if "agenda" in t:
        return "agenda"
    # Budget workshops, special meetings with no other label are still minutes
    return "minutes"


_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None
    # Normalize underscores and URL encoding to spaces
    text = text.replace("_", " ").replace("%20", " ")

    # Month name D(D) YYYY  (e.g. "January 29 2025", "January 29, 2025")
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

    # M-DD-YYYY or MM-DD-YYYY  (e.g. "01-13-2026", "2-10-2026")
    m = re.search(r"\b(0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])[-/](20\d{2})\b", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # M-DD-YY  (e.g. "01-13-26", "1-18-26")
    m = re.search(r"\b(0?[1-9]|1[0-2])[-/](\d{1,2})[-/](\d{2})\b", text)
    if m:
        mm, dd, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yr = 2000 + yy
        if 1 <= mm <= 12 and 1 <= dd <= 31 and 2010 <= yr <= 2035:
            try:
                return date(yr, mm, dd)
            except ValueError:
                pass

    # M-DD YYYY  (e.g. "2-13 2024")
    m = re.search(r"\b(0?[1-9]|1[0-2])[-/](\d{1,2})\s+(20\d{2})\b", text)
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
    with NelsonTownshipScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)[:10]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.title}")
