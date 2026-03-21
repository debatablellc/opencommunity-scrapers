"""
scrapers/direct/kent_county.py
-------------------------------
Direct scraper for Kent County Board of Commissioners (OnBase/AgendaOnline).
Kent County uses Hyland OnBase at:
    https://forms.kentcountymi.gov/AgendaOnline

OnBase does not have a public JSON API, so we scrape the HTML agenda listing
page and extract document links.

Usage:
    from scrapers.direct.kent_county import KentCountyScraper
    assets = KentCountyScraper().scrape()
"""
from __future__ import annotations
import logging
import re
from datetime import date, datetime
from typing import Optional
import httpx
from bs4 import BeautifulSoup
from normalize.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL = "https://forms.kentcountymi.gov"
AGENDA_LISTING = f"{BASE_URL}/AgendaOnline"

ORG_SLUG = "kent-county-mi"
PLACE = "Kent County"
BODY_NAME = "Kent County Board of Commissioners"


class KentCountyScraper:
    """
    Scrapes Kent County OnBase AgendaOnline for agenda/minutes documents.
    Technique: fetch the listing page, parse <a> tags whose hrefs point to
    documents, classify them as agenda vs minutes by link text.
    """

    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "debatable-data/0.1 (civic data project)"},
        )

    def scrape(self, start_date: Optional[str] = None, end_date: Optional[str] = None) -> list:
        """
        Returns list of MeetingAssets found on the listing page.
        start_date / end_date filtering is done client-side since OnBase
        doesn't expose a date-range query parameter on this endpoint.
        """
        start = _parse_date(start_date) if start_date else None
        end = _parse_date(end_date) if end_date else None

        try:
            resp = self._client.get(AGENDA_LISTING)
            resp.raise_for_status()
        except Exception as exc:
            log.error("Failed to fetch Kent County agenda listing: %s", exc)
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        assets = self._parse_listing(soup, resp.url)

        # Filter by date range if requested
        if start or end:
            filtered = []
            for a in assets:
                d = a.meeting_date
                if d is None:
                    filtered.append(a)  # keep undated items
                    continue
                if start and d < start:
                    continue
                if end and d > end:
                    continue
                filtered.append(a)
            assets = filtered

        log.info("KentCounty found %d assets", len(assets))
        return assets

    def _parse_listing(self, soup: BeautifulSoup, page_url) -> list:
        assets = []
        # OnBase AgendaOnline renders meeting rows.  We look for <a> tags
        # linking to documents and infer type from surrounding text.
        for link in soup.find_all("a", href=True):
            href = link["href"]
            if not href:
                continue
            # Only document links (PDF, Word, or OnBase viewer URLs)
            if not any(x in href.lower() for x in [".pdf", ".doc", "document", "file", "agenda", "minutes"]):
                continue

            text = link.get_text(strip=True)
            asset_type = _classify(text, href)
            meeting_date = _extract_date_from_text(text)

            # Resolve relative URLs
            if href.startswith("/"):
                href = BASE_URL + href
            elif not href.startswith("http"):
                href = BASE_URL + "/" + href.lstrip("/")

            assets.append(MeetingAsset(
                org_slug=ORG_SLUG,
                body_name=_infer_body(text),
                place=PLACE,
                state="mi",
                asset_type=asset_type,
                meeting_date=meeting_date,
                title=text or f"Kent County {asset_type.title()}",
                url=href,
                source_url=str(page_url),
            ))
        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _classify(text: str, href: str) -> str:
    combined = (text + " " + href).lower()
    if "minute" in combined:
        return "minutes"
    if "agenda" in combined:
        return "agenda"
    if "packet" in combined or "packet" in combined:
        return "packet"
    if "notice" in combined:
        return "notice"
    return "document"


def _infer_body(text: str) -> str:
    text_lower = text.lower()
    if "planning" in text_lower:
        return "Kent County Planning Commission"
    if "road" in text_lower:
        return "Kent County Road Commission"
    if "health" in text_lower:
        return "Kent County Health Department"
    return BODY_NAME


def _extract_date_from_text(text: str) -> Optional[date]:
    """Try common date patterns in meeting title text."""
    patterns = [
        r"(\d{1,2}/\d{1,2}/\d{4})",
        r"(\d{4}-\d{2}-\d{2})",
        r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}",
    ]
    for pattern in patterns:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return _parse_date(m.group(0))
    return None


def _parse_date(raw: str) -> Optional[date]:
    if not raw:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%B %d %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except (ValueError, TypeError):
            continue
    return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with KentCountyScraper() as s:
        assets = s.scrape()
        for a in assets[:10]:
            print(a.to_dict())
        print(f"\nTotal: {len(assets)}")
