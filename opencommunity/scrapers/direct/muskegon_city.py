"""
scrapers/direct/muskegon_city.py
----------------------------------
Direct scraper for the City of Muskegon City Commission, Michigan.

Muskegon uses a custom document library at muskegon-mi.gov. The agenda/
minutes landing page is:
  https://muskegon-mi.gov/city-services/elected-officials/agenda-minutes/

Individual document pages are at:
  https://muskegon-mi.gov/documents/view/{category}/{id}/

Strategy:
  1. Fetch the landing page.
  2. Collect any direct PDF links.
  3. Collect /documents/view/... links and follow each.
  4. On document view pages, find the actual download link (PDF or other).
  5. Also follow any year-section or category sub-links.

Muskegon waterfront redevelopment and Lakeshore area make this a
high-priority body for development, zoning, and infrastructure tracking.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL  = "https://muskegon-mi.gov"
START_URL = f"{BASE_URL}/city-services/elected-officials/agenda-minutes/"
ORG_SLUG  = "muskegon-city-mi"
BODY_NAME = "Muskegon City Commission"
PLACE     = "Muskegon"
STATE     = "mi"
HEADERS   = {"User-Agent": "opencommunity/0.1 (civic data project)"}

# Document view URL: /documents/view/{category}/{id}/
_DOC_VIEW_RE = re.compile(r"/documents/view/[^/]+/\d+", re.IGNORECASE)

_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2,
    "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


class MuskegonCityScraper:
    """Scrapes Muskegon City Commission documents from the city's document library."""

    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(
            timeout=timeout, follow_redirects=True, headers=HEADERS
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        pdf_links: dict[str, str] = {}
        doc_view_urls: set[str] = set()
        visited: set[str] = set()

        pages = [START_URL]
        for page_url in pages[:5]:
            if page_url in visited:
                continue
            visited.add(page_url)

            soup = self._fetch(page_url)
            if not soup:
                continue

            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                abs_url = urljoin(page_url, href)

                if abs_url.lower().endswith(".pdf"):
                    pdf_links[abs_url] = a.get_text(strip=True)
                elif _DOC_VIEW_RE.search(href):
                    doc_view_urls.add(urljoin(BASE_URL, href))

            # Follow sub-pages that look like agenda/minutes sections
            if page_url == START_URL:
                host = urlparse(BASE_URL).netloc
                for a in soup.find_all("a", href=True):
                    href = a["href"].strip()
                    sub = urljoin(page_url, href)
                    if urlparse(sub).netloc != host or sub in visited:
                        continue
                    text = a.get_text(strip=True).lower()
                    path = urlparse(sub).path.lower()
                    if any(kw in text or kw in path for kw in
                           ["agenda", "minute", "commission", "city-commission", "20"]):
                        pages.append(sub)

        # Follow document view pages to find download links
        for dv_url in list(doc_view_urls)[:60]:
            if dv_url in visited:
                continue
            visited.add(dv_url)
            soup = self._fetch(dv_url)
            if not soup:
                continue
            # Look for download link or direct PDF href
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                abs_url = urljoin(dv_url, href)
                if abs_url.lower().endswith(".pdf"):
                    text = a.get_text(strip=True)
                    # Also grab page title as context for this document
                    title_tag = soup.find("h1") or soup.find("h2")
                    ctx = (title_tag.get_text(strip=True) if title_tag else "") + " " + text
                    pdf_links[abs_url] = ctx.strip()
                elif "download" in href.lower() or "download" in a.get_text().lower():
                    # Document download link (might not end in .pdf)
                    title_tag = soup.find("h1") or soup.find("h2")
                    ctx = title_tag.get_text(strip=True) if title_tag else a.get_text(strip=True)
                    if abs_url not in pdf_links:
                        pdf_links[abs_url] = ctx.strip()

        assets = self._build_assets(pdf_links)

        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None
        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end   or a.meeting_date <= end)
            ]

        log.info("MuskegonCity: %d assets, %d doc views followed",
                 len(assets), len(doc_view_urls))
        return assets

    def _build_assets(self, pdf_links: dict[str, str]) -> list[MeetingAsset]:
        assets = []
        for url, context in pdf_links.items():
            fname        = url.rsplit("/", 1)[-1]
            asset_type   = _classify(fname, context)
            meeting_date = _extract_date(context) or _extract_date(fname)
            date_str     = meeting_date.isoformat() if meeting_date else ""
            title        = context.strip() or f"{BODY_NAME} {asset_type.title()}"
            if date_str and date_str not in title:
                title += f" — {date_str}"
            assets.append(MeetingAsset(
                org_slug=ORG_SLUG, body_name=BODY_NAME, place=PLACE, state=STATE,
                asset_type=asset_type, meeting_date=meeting_date,
                title=title[:120], url=url, source_url=START_URL,
            ))
        return assets

    def _fetch(self, url: str) -> Optional[BeautifulSoup]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except Exception as exc:
            log.error("MuskegonCity: %s — %s", url, exc)
            return None

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _classify(fname: str, context: str = "") -> str:
    text = (fname + " " + context).lower()
    if "packet" in text: return "packet"
    if "minute" in text or "mins" in text: return "minutes"
    if "notice" in text: return "notice"
    if "agenda" in text: return "agenda"
    return "document"


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None
    text = text.replace("_", " ").replace("%20", " ").replace(".", "-")

    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", text)
    if m:
        return _make_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    m = re.search(r"\b(\d{1,2})-(\d{1,2})-(20\d{2})\b", text)
    if m:
        return _make_date(int(m.group(3)), int(m.group(1)), int(m.group(2)))

    months_pat = "|".join(_MONTHS.keys())
    m = re.search(
        rf"\b({months_pat})[.\-\s]+(\d{{1,2}})[,.\-\s]+(20\d{{2}})\b",
        text, re.IGNORECASE,
    )
    if m:
        month = _MONTHS.get(m.group(1).lower())
        if month:
            return _make_date(int(m.group(3)), month, int(m.group(2)))

    m = re.search(rf"\b({months_pat})[.\-\s]+(20\d{{2}})\b", text, re.IGNORECASE)
    if m:
        month = _MONTHS.get(m.group(1).lower())
        if month:
            return _make_date(int(m.group(2)), month, 1)

    return None


def _make_date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _parse_date(raw: str) -> Optional[date]:
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except (ValueError, TypeError):
            continue
    return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with MuskegonCityScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)[:10]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.title[:80]}")
