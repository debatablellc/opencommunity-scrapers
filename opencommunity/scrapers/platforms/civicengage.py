"""
scrapers/platforms/civicengage.py
----------------------------------
Platform scraper for CivicEngage (CivicPlus) AgendaCenter.

Works with the server-side-rendered version of CivicEngage where the initial
HTML page contains all meeting/document links.  Tested against:
  - Caledonia Charter Township  (caledoniatownship.org/AgendaCenter)
  - East Grand Rapids            (eastgrmi.gov/AgendaCenter)

NOT compatible with fully JS-rendered CivicEngage sites (e.g. walker.city).

HTML structure:
  <h2>Body Name</h2>
  <h3>Mar16, 2026— Posted …</h3>
  <tr class="catAgendaRow">
    <a href="/AgendaCenter/ViewFile/Agenda/_03162026-539">…</a>
    <a href="/AgendaCenter/ViewFile/Minutes/_03162026-539">…</a>
  </tr>
  <h2>Next Body Name</h2>
  …

Document URL patterns:
  /AgendaCenter/ViewFile/Agenda/_MMDDYYYY-{id}   → agenda
  /AgendaCenter/ViewFile/Minutes/_MMDDYYYY-{id}  → minutes

Registry entry example:
  platform: civicengage
  platform_url: https://www.caledoniatownship.org/AgendaCenter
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

# Primary: /AgendaCenter/ViewFile/Agenda/_03162026-539  (date embedded in URL)
_VIEWFILE_RE = re.compile(
    r"/AgendaCenter/ViewFile/(Agenda|Minutes)/_(\d{1,2})(\d{1,2})(\d{4})-(\d+)",
    re.IGNORECASE,
)

# Fallback: /AgendaCenter/ViewFile/Agenda/?fileID=123  (no date in URL)
# Used by older CivicEngage installations and some small municipalities.
_VIEWFILE_FILEID_RE = re.compile(
    r"/AgendaCenter/ViewFile/(Agenda|Minutes)/\?fileID=(\d+)",
    re.IGNORECASE,
)

# Some CivicEngage sites link to category sub-pages via ?CivicEngage= params
# e.g. /AgendaCenter?CivicEngage=archive_all&AMID=5&Type=Recent&SubType=1&All=1
_CATEGORY_RE = re.compile(
    r"/AgendaCenter[?][^\"']*(?:AMID|catID|CategoryID)=\d+",
    re.IGNORECASE,
)

# h3 date headings like "Oct7, 2024" or "Mar16, 2026— Posted" — not body names
_DATE_HEADING_RE = re.compile(
    r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s*\d{1,2}",
    re.IGNORECASE,
)

HEADERS = {"User-Agent": "debatable-data/0.1 (civic data project)"}


class CivicEngageScraper:
    """
    Generic scraper for CivicEngage AgendaCenter HTML pages.
    One instance per org; configured via registry fields.
    """

    def __init__(
        self,
        org_slug: str,
        body_name: str,
        place: str,
        platform_url: str,
        state: str = "mi",
        timeout: int = 30,
    ):
        self.org_slug = org_slug
        self.default_body = body_name  # fallback if page has no h2 headings
        self.place = place
        self.platform_url = platform_url.rstrip("/")
        self.state = state
        # derive base URL (scheme + host) from platform_url
        from urllib.parse import urlparse
        p = urlparse(platform_url)
        self._base = f"{p.scheme}://{p.netloc}"
        self._client = httpx.Client(
            timeout=timeout, follow_redirects=True, headers=HEADERS
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        soup = self._get(self.platform_url)
        if soup is None:
            return []

        assets = self._parse(soup)

        # If the main page yielded nothing, try following category sub-pages.
        # Some CivicEngage sites hide documents behind category navigation.
        if not assets:
            assets = self._follow_categories(soup)

        start = _parse_date(start_date) if start_date else None
        end = _parse_date(end_date) if end_date else None
        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end or a.meeting_date <= end)
            ]

        log.info("CivicEngage [%s] found %d assets", self.org_slug, len(assets))
        return assets

    # ------------------------------------------------------------------

    def _parse(self, soup: BeautifulSoup) -> list[MeetingAsset]:
        content = (
            soup.find(id="AgendaCenterContent")
            or soup.find(class_="agendaCenterContent")
            or soup
        )

        assets: list[MeetingAsset] = []
        seen: set[str] = set()
        current_body = self.default_body

        for elem in content.find_all(["h2", "h3", "a"]):
            if elem.name in ("h2", "h3"):
                text = elem.get_text(strip=True)
                if text and len(text) > 3 and "agenda center" not in text.lower():
                    # Some sites use h2 or h3 as date headings ("Oct7, 2024", "Mar16, 2026—")
                    # rather than body names — detect and skip so we keep self.default_body.
                    if _DATE_HEADING_RE.match(text):
                        pass
                    else:
                        current_body = text
                continue

            href = elem.get("href", "")
            if not href:
                continue

            # Primary pattern: date embedded in URL
            m = _VIEWFILE_RE.search(href)
            if m:
                href_clean = href.split("?")[0]
                if href_clean in seen:
                    continue
                seen.add(href_clean)

                doc_type_raw, mm, dd, yyyy, _doc_id = (
                    m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
                )
                asset_type = "minutes" if "minute" in doc_type_raw.lower() else "agenda"
                try:
                    meeting_date = date(int(yyyy), int(mm), int(dd))
                except ValueError:
                    meeting_date = None

                date_str = meeting_date.isoformat() if meeting_date else ""
                title = f"{current_body} {asset_type.title()} {date_str}".strip()
                abs_url = urljoin(self._base, href_clean)
                assets.append(MeetingAsset(
                    org_slug=self.org_slug,
                    body_name=current_body,
                    place=self.place,
                    state=self.state,
                    asset_type=asset_type,
                    meeting_date=meeting_date,
                    title=title,
                    url=abs_url,
                    source_url=self.platform_url,
                ))
                continue

            # Fallback pattern: ?fileID=NNN (older CivicEngage installations)
            m2 = _VIEWFILE_FILEID_RE.search(href)
            if m2:
                abs_url = urljoin(self._base, href)
                if abs_url in seen:
                    continue
                seen.add(abs_url)

                doc_type_raw = m2.group(1)
                asset_type = "minutes" if "minute" in doc_type_raw.lower() else "agenda"
                # Try to extract date from surrounding link text or row context
                link_text = elem.get_text(strip=True)
                meeting_date = _date_from_text(link_text)
                date_str = meeting_date.isoformat() if meeting_date else ""
                title = f"{current_body} {asset_type.title()} {date_str}".strip()
                assets.append(MeetingAsset(
                    org_slug=self.org_slug,
                    body_name=current_body,
                    place=self.place,
                    state=self.state,
                    asset_type=asset_type,
                    meeting_date=meeting_date,
                    title=title,
                    url=abs_url,
                    source_url=self.platform_url,
                ))

        return assets

    def _follow_categories(self, soup: BeautifulSoup) -> list[MeetingAsset]:
        """
        If the main AgendaCenter page has no documents, look for category sub-page
        links and follow up to 5 of them.  Some CivicEngage installs show only
        category navigation on the landing page.
        """
        from urllib.parse import urlparse as _up
        assets: list[MeetingAsset] = []
        seen_urls: set[str] = set()

        for a in soup.find_all("a", href=True):
            href = a["href"]
            if not _CATEGORY_RE.search(href):
                continue
            cat_url = urljoin(self._base, href)
            if cat_url in seen_urls or len(seen_urls) >= 5:
                continue
            seen_urls.add(cat_url)
            cat_soup = self._get(cat_url)
            if cat_soup:
                assets.extend(self._parse(cat_soup))

        if seen_urls:
            log.info(
                "CivicEngage [%s]: followed %d category page(s), found %d assets",
                self.org_slug, len(seen_urls), len(assets),
            )
        return assets

    # ------------------------------------------------------------------

    def _get(self, url: str) -> Optional[BeautifulSoup]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except Exception as exc:
            log.warning("CivicEngage [%s] failed %s: %s", self.org_slug, url, exc)
            return None

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


# ------------------------------------------------------------------

def _parse_date(raw: str) -> Optional[date]:
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except (ValueError, TypeError):
            continue
    return None


_MONTHS_CE = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "october": 10, "oct": 10,
    "november": 11, "nov": 11, "december": 12, "dec": 12,
}


def _date_from_text(text: str) -> Optional[date]:
    """Extract a meeting date from link text or nearby HTML text."""
    if not text:
        return None
    # ISO format
    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    # M/D/YYYY or MM/DD/YYYY
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass
    # "January 14, 2026" or "Jan. 14, 2026"
    months_pat = "|".join(_MONTHS_CE.keys())
    m = re.search(
        rf"\b({months_pat})\.?\s+(\d{{1,2}}),?\s+(20\d{{2}})\b",
        text, re.IGNORECASE,
    )
    if m:
        month = _MONTHS_CE.get(m.group(1).lower())
        if month:
            try:
                return date(int(m.group(3)), month, int(m.group(2)))
            except ValueError:
                pass
    return None


if __name__ == "__main__":
    import json
    logging.basicConfig(level=logging.INFO)
    for slug, place, url in [
        ("caledonia-township-mi", "Caledonia Township",
         "https://www.caledoniatownship.org/AgendaCenter"),
        ("east-grand-rapids-mi", "East Grand Rapids",
         "https://www.eastgrmi.gov/AgendaCenter"),
    ]:
        with CivicEngageScraper(
            org_slug=slug, body_name=place, place=place, platform_url=url
        ) as s:
            assets = s.scrape()
            print(f"\n{slug}: {len(assets)} assets")
            for a in assets[:3]:
                print(" ", json.dumps(a.to_dict(), default=str))
