"""
scrapers/direct/barry_county_road_commission.py
-------------------------------------------------
Direct scraper for Barry County Road Commission, Michigan.

WordPress site at barrycrc.org. Meeting minutes are published as WordPress
posts in the "board-meetings-minutes" category. The full archive (2001–present,
570+ posts) is listed on a single category page. The minutes text is embedded
in each post body — there are no separate PDF attachments.

Each post URL is: https://www.barrycrc.org/{YYYY}/{MM}/{slug}/
Date is extracted from the post URL path and/or the post title.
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

ORG_SLUG     = "barry-county-road-commission-mi"
BODY_NAME    = "Barry County Road Commission Board"
PLACE        = "Barry County"
STATE        = "mi"
CATEGORY_URL = "https://www.barrycrc.org/category/board-meetings-minutes/"
HEADERS      = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# Month name → number for title-based date parsing
_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}


class BarryCountyRoadCommissionScraper:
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
        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None

        try:
            resp = self._client.get(CATEGORY_URL)
            resp.raise_for_status()
        except Exception as exc:
            log.error("BarryCountyRoadCommission: fetch failed: %s", exc)
            return []

        soup  = BeautifulSoup(resp.text, "html.parser")
        seen: set[str] = set()
        assets: list[MeetingAsset] = []

        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"]
            if "barrycrc.org/20" not in href:
                continue
            if href in seen:
                continue
            seen.add(href)

            title_text = a_tag.get_text(strip=True)
            # Try specific URL pattern first (month+day in slug), then title, then year/month fallback
            meeting_date = (
                _extract_date_from_url_full(href)
                or _extract_date_from_title(title_text)
                or _extract_date_from_url_fallback(href)
            )

            if start and meeting_date and meeting_date < start:
                continue
            if end and meeting_date and meeting_date > end:
                continue

            date_str = meeting_date.isoformat() if meeting_date else ""
            if title_text:
                title = f"{BODY_NAME} — {title_text}"
            elif date_str:
                title = f"{BODY_NAME} Minutes — {date_str}"
            else:
                title = f"{BODY_NAME} Minutes"

            assets.append(MeetingAsset(
                org_slug=ORG_SLUG,
                body_name=BODY_NAME,
                place=PLACE,
                state=STATE,
                asset_type="minutes",
                meeting_date=meeting_date,
                title=title,
                url=href,
                source_url=CATEGORY_URL,
            ))

        log.info("BarryCountyRoadCommission: %d meeting posts", len(assets))
        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _extract_date_from_url_full(url: str) -> Optional[date]:
    """Extract date from URL slug like /2026/02/february-17-2026/."""
    m = re.search(
        r"/(\d{4})/(\d{2})/"
        r"(january|february|march|april|may|june|july|august|september|october|november|december)"
        r"-(\d{1,2})-(\d{4})/",
        url, re.IGNORECASE,
    )
    if m:
        try:
            return date(int(m.group(5)), _MONTHS[m.group(3).lower()], int(m.group(4)))
        except (ValueError, KeyError):
            pass
    return None


def _extract_date_from_url_fallback(url: str) -> Optional[date]:
    """Fallback: extract year/month from URL, set day=1."""
    m = re.search(r"/(\d{4})/(\d{2})/", url)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), 1)
        except ValueError:
            pass
    return None


def _extract_date_from_title(text: str) -> Optional[date]:
    """Parse dates like 'February 17, 2026' or 'January 6, 2026' from post titles."""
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
    with BarryCountyRoadCommissionScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        dated = sum(1 for a in assets if a.meeting_date)
        print(f"  {dated} dated, {len(assets) - dated} undated")
        for a in assets[:5]:
            print(f"  {a.meeting_date}  {a.title[:70]}")
