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

from normalize.schema import MeetingAsset

log = logging.getLogger(__name__)

# /AgendaCenter/ViewFile/Agenda/_03162026-539
_VIEWFILE_RE = re.compile(
    r"/AgendaCenter/ViewFile/(Agenda|Minutes)/_(\d{2})(\d{2})(\d{4})-(\d+)",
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

        for elem in content.find_all(["h2", "a"]):
            if elem.name == "h2":
                text = elem.get_text(strip=True)
                if text and len(text) > 3 and "agenda center" not in text.lower():
                    current_body = text
                continue

            # <a href="/AgendaCenter/ViewFile/...">
            href = elem.get("href", "")
            m = _VIEWFILE_RE.search(href)
            if not m:
                continue
            # Strip query string (html=true variants)
            href_clean = href.split("?")[0]
            if href_clean in seen:
                continue
            seen.add(href_clean)

            doc_type_raw, mm, dd, yyyy, doc_id = (
                m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
            )
            asset_type = "minutes" if "minute" in doc_type_raw.lower() else "agenda"
            try:
                meeting_date = date(int(yyyy), int(mm), int(dd))
            except ValueError:
                meeting_date = None

            # Build a meaningful title from link text (skip generic "PDF"/"HTML")
            link_text = elem.get_text(strip=True)
            if not link_text or link_text.upper() in ("PDF", "HTML", "AGENDA", "MINUTES", ""):
                link_text = asset_type.title()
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
