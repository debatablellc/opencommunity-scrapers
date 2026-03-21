"""
scrapers/direct/kent_county.py
-------------------------------
Direct scraper for Kent County Board of Commissioners (OnBase/AgendaOnline).
Kent County uses Hyland OnBase at:
    https://forms.kentcountymi.gov/AgendaOnline

The listing page renders meeting rows server-side.  Each row contains one or
two <a> links pointing to /AgendaOnline/Documents/DownloadFile/<filename>.pdf.
The filename encodes the body name, meeting ID, document type, and date:

    Board_of_Commissioners_219_Agenda_Packet_1_22_2026_8_30_00_AM.pdf
    Finance_and_Infrastructure_Committee_246_Minutes_1_20_2026_8_30_00_AM.pdf
    Community%2c_Health%2c_and_Safety_Committee_168_Agenda_Packet_4_22_2025_…

We derive body_name, asset_type, and meeting_date entirely from the filename —
no dependency on link text (which is always just "Agenda Packet" or empty).

Usage:
    from scrapers.direct.kent_county import KentCountyScraper
    assets = KentCountyScraper().scrape()
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import unquote

import httpx
from bs4 import BeautifulSoup

from normalize.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL    = "https://forms.kentcountymi.gov"
AGENDA_URL  = f"{BASE_URL}/AgendaOnline"

ORG_SLUG   = "kent-county-mi"
PLACE      = "Kent County"
BODY_NAME  = "Kent County Board of Commissioners"

# Filename pattern:
#   {Body_Name}_{meeting_id}_{DocType}_{month}_{day}_{year}_{h}_{min}_{s}_{AMPM}.pdf
# DocType values seen: Agenda_Packet, Agenda, Minutes, Packet
_FNAME_RE = re.compile(
    r"^(.+?)_(\d+)_(Agenda_Packet|Meeting_Packet|Agenda|Minutes|Packet)"
    r"_(\d{1,2})_(\d{1,2})_(\d{4})_\d+_\d+_\d+_(AM|PM)\.pdf$",
    re.IGNORECASE,
)


class KentCountyScraper:
    """
    Scrapes Kent County OnBase AgendaOnline for agenda/minutes documents.
    All metadata is derived from the PDF filename — no text scraping needed.
    """

    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "debatable-data/0.1 (civic data project)"},
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None

        try:
            resp = self._client.get(AGENDA_URL)
            resp.raise_for_status()
        except Exception as exc:
            log.error("Kent County: failed to fetch listing: %s", exc)
            return []

        soup   = BeautifulSoup(resp.text, "html.parser")
        assets = self._parse_listing(soup, str(resp.url))

        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end   or a.meeting_date <= end)
            ]

        log.info("Kent County: %d assets", len(assets))
        return assets

    # ------------------------------------------------------------------

    def _parse_listing(self, soup: BeautifulSoup, page_url: str) -> list[MeetingAsset]:
        assets: list[MeetingAsset] = []
        seen:   set[str]           = set()

        for link in soup.find_all("a", href=True):
            href: str = link["href"]

            # Only direct PDF download links — skip nav and HTML viewer links
            if "/DownloadFile/" not in href:
                continue
            if not href.lower().split("?")[0].endswith(".pdf"):
                continue

            # Deduplicate (each document appears twice in the page HTML)
            if href in seen:
                continue
            seen.add(href)

            abs_url = BASE_URL + href if href.startswith("/") else href

            # Parse all metadata from the filename
            fname  = href.split("/")[-1].split("?")[0]
            parsed = _parse_kent_filename(fname)

            if parsed:
                body_name, asset_type, meeting_date = parsed
                date_str = meeting_date.isoformat() if meeting_date else ""
                title    = f"{body_name} {asset_type.title()}"
                if date_str:
                    title += f" — {date_str}"
            else:
                body_name    = BODY_NAME
                asset_type   = "document"
                meeting_date = None
                title        = unquote(fname.rsplit(".pdf", 1)[0]).replace("_", " ")

            assets.append(MeetingAsset(
                org_slug     = ORG_SLUG,
                body_name    = body_name,
                place        = PLACE,
                state        = "mi",
                asset_type   = asset_type,
                meeting_date = meeting_date,
                title        = title,
                url          = abs_url,
                source_url   = page_url,
            ))

        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Filename parser
# ------------------------------------------------------------------

def _parse_kent_filename(filename: str) -> Optional[tuple[str, str, Optional[date]]]:
    """
    Parse body_name, asset_type, and meeting_date from a Kent County OnBase
    PDF filename.

    Examples:
        Board_of_Commissioners_219_Agenda_Packet_1_22_2026_8_30_00_AM.pdf
        Board_of_Commissioners_-_Work_Session_294_Agenda_Packet_3_26_2026_10_00_00_AM.pdf
        Community%2c_Health%2c_and_Safety_Committee_168_Agenda_Packet_4_22_2025_8_30_00_AM.pdf
        Finance_and_Infrastructure_Committee_246_Minutes_1_20_2026_8_30_00_AM.pdf
    """
    # URL-decode (%2c → ,) before matching
    decoded = unquote(filename)
    m = _FNAME_RE.match(decoded)
    if not m:
        return None

    raw_body   = m.group(1)
    doc_raw    = m.group(3).lower()
    month      = int(m.group(4))
    day        = int(m.group(5))
    year       = int(m.group(6))

    # Convert underscores to spaces; _-_ becomes " - "
    body_name = raw_body.replace("_", " ").strip()
    # Prefix with org name if not already present
    if not body_name.lower().startswith("kent"):
        body_name = f"Kent County {body_name}"

    asset_type = "minutes" if "minute" in doc_raw else "agenda"

    try:
        meeting_date: Optional[date] = date(year, month, day)
    except ValueError:
        meeting_date = None

    return body_name, asset_type, meeting_date


# ------------------------------------------------------------------
# Date helpers
# ------------------------------------------------------------------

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
