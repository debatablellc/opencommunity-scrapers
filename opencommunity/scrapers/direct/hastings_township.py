"""
scrapers/direct/hastings_township.py
--------------------------------------
Direct scraper for Hastings Charter Township, Michigan.

This is the simplest site in the set: a small static HTML site where
meeting minutes are listed as PDF links grouped by year on /minutes.html
and notices on /notices.html.

Board meets the second Tuesday of each month at 6:30 pm.

URLs:
    https://www.hastingstownship.com/minutes.html  — annual PDF lists
    https://www.hastingstownship.com/notices.html  — public notices

Usage:
    from opencommunity.scrapers.direct.hastings_township import HastingsTownshipScraper
    assets = HastingsTownshipScraper().scrape()
"""
from __future__ import annotations
import logging
import re
from datetime import date, datetime
from typing import Optional
import httpx
from bs4 import BeautifulSoup
from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL = "https://www.hastingstownship.com"
MINUTES_URL = f"{BASE_URL}/minutes.html"
NOTICES_URL = f"{BASE_URL}/notices.html"

ORG_SLUG = "hastings-township-mi"
PLACE = "Hastings Township"
BODY_NAME = "Hastings Charter Township Board"
STATE = "mi"
HEADERS = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# Month name → number, used when parsing "January 13th" style anchors
MONTH_MAP = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}

# Pattern that appears in href like "minutes-1-13-26.pdf"
HREF_DATE_RE = re.compile(r"minutes-(\d{1,2})-(\d{1,2})-(\d{2,4})\.pdf", re.IGNORECASE)


class HastingsTownshipScraper:
    """
    Scrapes the Hastings Charter Township static site for meeting minutes
    and public notices.
    """

    def __init__(self, timeout: int = 20):
        self._client = httpx.Client(timeout=timeout, follow_redirects=True, headers=HEADERS)

    def scrape(self, start_date: Optional[str] = None, end_date: Optional[str] = None) -> list:
        assets = []
        assets.extend(self._scrape_minutes())
        assets.extend(self._scrape_notices())

        start = _parse_date(start_date) if start_date else None
        end = _parse_date(end_date) if end_date else None
        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end or a.meeting_date <= end)
            ]

        log.info("Hastings Township found %d assets", len(assets))
        return assets

    # ------------------------------------------------------------------

    def _scrape_minutes(self) -> list:
        """Parse /minutes.html — PDF links grouped under year headings."""
        soup = self._get(MINUTES_URL)
        if soup is None:
            return []

        assets = []
        current_year = None

        for tag in soup.find_all(["h5", "h6", "h4", "strong", "a"]):
            # Year headings like "2026 Board Meeting Minutes"
            text = tag.get_text(strip=True)
            year_match = re.search(r"\b(20\d{2})\b", text)
            if year_match and tag.name in ("h4", "h5", "h6"):
                current_year = int(year_match.group(1))
                continue

            # <a> tags with href pointing to a minutes PDF
            if tag.name == "a" and tag.get("href"):
                href = tag["href"].strip()
                if not href.lower().endswith(".pdf"):
                    continue
                link_text = tag.get_text(strip=True)
                meeting_date = (
                    _date_from_href(href, current_year)
                    or _date_from_link_text(link_text, current_year)
                )
                abs_url = _abs(href)
                assets.append(MeetingAsset(
                    org_slug=ORG_SLUG, body_name=BODY_NAME, place=PLACE, state=STATE,
                    asset_type="minutes", meeting_date=meeting_date,
                    title=f"{BODY_NAME} Minutes {link_text}".strip(),
                    url=abs_url, source_url=MINUTES_URL,
                ))
        return assets

    def _scrape_notices(self) -> list:
        """Parse /notices.html for public notice PDF links."""
        soup = self._get(NOTICES_URL)
        if soup is None:
            return []
        assets = []
        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            if not href.lower().endswith(".pdf"):
                continue
            text = link.get_text(strip=True)
            meeting_date = _extract_date(text) or _extract_date(href)
            assets.append(MeetingAsset(
                org_slug=ORG_SLUG, body_name=BODY_NAME, place=PLACE, state=STATE,
                asset_type="notice", meeting_date=meeting_date,
                title=text or "Hastings Township Notice",
                url=_abs(href), source_url=NOTICES_URL,
            ))
        return assets

    # ------------------------------------------------------------------

    def _get(self, url: str) -> Optional[BeautifulSoup]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except Exception as exc:
            log.warning("Hastings Township: failed %s: %s", url, exc)
            return None

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Date parsing helpers
# ------------------------------------------------------------------

def _date_from_href(href: str, year_hint: Optional[int] = None) -> Optional[date]:
    """
    Parse date from href patterns like:
        minutes-1-13-26.pdf   → Jan 13, 2026
        minutes-2-10-26.pdf   → Feb 10, 2026
        jan-minutes-2024.pdf  → Jan 2024 (no day)
    """
    m = HREF_DATE_RE.search(href)
    if m:
        month, day, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if yr < 100:
            yr += 2000
        try:
            return date(yr, month, day)
        except ValueError:
            pass
    # Fallback: parse month name + year from filename
    for month_name, month_num in MONTH_MAP.items():
        if month_name[:3] in href.lower():
            yr_m = re.search(r"(20\d{2})", href)
            yr = int(yr_m.group(1)) if yr_m else year_hint
            if yr:
                try:
                    return date(yr, month_num, 1)
                except ValueError:
                    pass
    return None


def _date_from_link_text(text: str, year_hint: Optional[int] = None) -> Optional[date]:
    """
    Parse date from anchor text like:
        "January 13th"   → Jan 13 of year_hint
        "February 10th"  → Feb 10 of year_hint
    """
    if not text:
        return None
    m = re.match(
        r"(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{1,2})(?:st|nd|rd|th)?",
        text, re.IGNORECASE,
    )
    if m and year_hint:
        month_num = MONTH_MAP[m.group(1).lower()]
        day = int(m.group(2))
        try:
            return date(year_hint, month_num, day)
        except ValueError:
            pass
    return None


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None
    m = re.search(r"(\d{4}-\d{2}-\d{2})", text)
    if m:
        return _parse_date(m.group(1))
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


def _abs(href: str) -> str:
    if href.startswith("http"):
        return href
    if href.startswith("/"):
        return BASE_URL + href
    return BASE_URL + "/" + href.lstrip("/")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with HastingsTownshipScraper() as s:
        assets = s.scrape()
        for a in assets:
            print(a.to_dict())
        print(f"\nTotal: {len(assets)}")
