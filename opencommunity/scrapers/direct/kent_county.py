"""
scrapers/direct/kent_county.py
-------------------------------
Direct scraper for Kent County Board of Commissioners (OnBase/AgendaOnline).

TWO DATA SOURCES:
1. AgendaOnline main page — current 2025-2026 documents with direct PDF download URLs
   https://forms.kentcountymi.gov/AgendaOnline
   Filename pattern: Body_meetingId_DocType_M_D_Y_H_Min_S_AMPM.pdf

2. OnBase Public Access (OBPA) archive — 2015-2024 historical data
   https://forms.kentcountymi.gov/PublicAccess/api/DocumentType/FullTextSearch
   Returns 840+ documents via full-text search API; document tokens serve as
   stable download URLs (GET returns PDF directly).
   Name format: "BOC-Minutes - Committee Type: Board of Commissioners - Meeting Date: 8/22/2024"

Combined total: ~1,000 unique documents (2015-2026).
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

BASE_URL      = "https://forms.kentcountymi.gov"
AGENDA_URL    = f"{BASE_URL}/AgendaOnline"
OBPA_BASE     = f"{BASE_URL}/PublicAccess"
OBPA_SEARCH   = f"{OBPA_BASE}/api/DocumentType/FullTextSearch"
OBPA_DOC_URL  = f"{OBPA_BASE}/api/Document/"

ORG_SLUG  = "kent-county-mi"
PLACE     = "Kent County"
BODY_NAME = "Kent County Board of Commissioners"
STATE     = "mi"

HEADERS = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# Filename pattern for AgendaOnline documents:
#   {Body_Name}_{meeting_id}_{DocType}_{month}_{day}_{year}_{h}_{min}_{s}_{AMPM}.pdf
_FNAME_RE = re.compile(
    r"^(.+?)_(\d+)_(Agenda_Packet|Meeting_Packet|Agenda|Minutes|Packet)"
    r"_(\d{1,2})_(\d{1,2})_(\d{4})_\d+_\d+_\d+_(AM|PM)\.pdf$",
    re.IGNORECASE,
)

# OBPA name format: "BOC-Minutes - Committee Type: Board of Commissioners - Meeting Date: 8/22/2024"
_OBPA_NAME_RE = re.compile(
    r"^BOC-(\w+)\s*-\s*Committee Type:\s*(.+?)\s*-\s*Meeting Date:\s*(.+)$",
    re.IGNORECASE,
)

# Committee type → body name
_COMMITTEE_MAP: dict[str, str] = {
    "board of commissioners":                                  "Kent County Board of Commissioners",
    "board of commissioners work session":                     "Kent County Board of Commissioners Work Session",
    "board of commissioners work sessions":                    "Kent County Board of Commissioners Work Session",
    "executive committee":                                     "Kent County Executive Committee",
    "finance and physical resources committee":                "Kent County Finance and Physical Resources Committee",
    "finance and physical resources committee work session":   "Kent County Finance and Physical Resources Committee",
    "finance and physical resources committee work sessions":  "Kent County Finance and Physical Resources Committee",
    "finance and infrastructure committee":                    "Kent County Finance and Infrastructure Committee",
    "legislative and human resources committee":               "Kent County Legislative and Human Resources Committee",
    "legislative and human resources committee work session":  "Kent County Legislative and Human Resources Committee",
    "legislative and human resources committee work sessions": "Kent County Legislative and Human Resources Committee",
    "policy and operations committee":                         "Kent County Policy and Operations Committee",
    "standing rules committee":                                "Kent County Standing Rules Committee",
    "zoo museum millage review committee":                     "Kent County Zoo Museum Millage Review Committee",
    "community, health, and safety committee":                 "Kent County Community, Health, and Safety Committee",
    "community  health  and safety committee":                 "Kent County Community, Health, and Safety Committee",
}


class KentCountyScraper:
    """
    Scrapes Kent County OnBase AgendaOnline for agenda/minutes documents.

    Combines two data sources:
    - The public AgendaOnline listing page (2025-2026 current data)
    - The OnBase Public Access archive API (2015-2024 historical data)
    """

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

        assets: list[MeetingAsset] = []

        # Source 1: AgendaOnline main listing page (has direct PDF URLs)
        assets.extend(self._scrape_agenda_online())

        # Source 2: OBPA archive (historical data 2015-2024)
        assets.extend(self._scrape_obpa_archive())

        # Deduplicate by URL
        seen: set[str] = set()
        deduped = []
        for a in assets:
            if a.url not in seen:
                seen.add(a.url)
                deduped.append(a)

        # Date filter
        if start or end:
            deduped = [
                a for a in deduped
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end   or a.meeting_date <= end)
            ]

        log.info("Kent County: %d unique assets", len(deduped))
        return deduped

    # ------------------------------------------------------------------
    # Source 1: AgendaOnline listing page
    # ------------------------------------------------------------------

    def _scrape_agenda_online(self) -> list[MeetingAsset]:
        try:
            resp = self._client.get(AGENDA_URL)
            resp.raise_for_status()
        except Exception as exc:
            log.error("Kent County AgendaOnline: failed to fetch listing: %s", exc)
            return []

        soup   = BeautifulSoup(resp.text, "html.parser")
        assets = []
        seen:  set[str] = set()

        for link in soup.find_all("a", href=True):
            href: str = link["href"]
            if "/DownloadFile/" not in href:
                continue
            if not href.lower().split("?")[0].endswith(".pdf"):
                continue
            if href in seen:
                continue
            seen.add(href)

            # AgendaOnline serves a JS redirect page at /DownloadFile/; the real
            # PDF endpoint is /DownloadFileBytes/ (same path, different segment).
            href = href.replace("/DownloadFile/", "/DownloadFileBytes/")
            abs_url = BASE_URL + href if href.startswith("/") else href
            fname   = href.split("/")[-1].split("?")[0]
            parsed  = _parse_kent_filename(fname)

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
                org_slug=ORG_SLUG, body_name=body_name, place=PLACE,
                state=STATE, asset_type=asset_type, meeting_date=meeting_date,
                title=title, url=abs_url, source_url=AGENDA_URL,
            ))

        log.info("Kent County AgendaOnline: %d assets", len(assets))
        return assets

    # ------------------------------------------------------------------
    # Source 2: OBPA archive
    # ------------------------------------------------------------------

    def _scrape_obpa_archive(self) -> list[MeetingAsset]:
        assets = []
        current_year = datetime.today().year

        for year in range(2015, current_year + 1):
            try:
                year_assets = self._obpa_search_year(year)
                assets.extend(year_assets)
                log.debug("Kent County OBPA %d: %d docs", year, len(year_assets))
            except Exception as exc:
                log.warning("Kent County OBPA %d: error %s", year, exc)

        log.info("Kent County OBPA archive: %d assets", len(assets))
        return assets

    def _obpa_search_year(self, year: int) -> list[MeetingAsset]:
        payload = {
            "SearchText": "agenda minutes",
            "FromDate":   f"{year}-01-01T05:00:00.000Z",
            "ToDate":     f"{year}-12-31T05:00:00.000Z",
            "QueryID":    307,
            "Keywords":   [{"ID": 490, "Value": "", "KeywordOperator": "="}],
            "QueryLimit": 0,
        }
        resp = self._client.post(OBPA_SEARCH, json=payload)
        resp.raise_for_status()
        data = resp.json().get("Data", [])

        assets = []
        for doc in data:
            doc_id   = doc.get("ID", "")
            doc_name = doc.get("Name", "")
            if not doc_id or not doc_name:
                continue

            body_name, asset_type, meeting_date = _parse_obpa_name(doc_name)
            # Use the stable document GET URL (returns PDF directly)
            doc_url = OBPA_DOC_URL + quote(doc_id, safe="") + "/"

            date_str = meeting_date.isoformat() if meeting_date else ""
            title = f"{body_name} {asset_type.title()}"
            if date_str:
                title += f" — {date_str}"

            assets.append(MeetingAsset(
                org_slug=ORG_SLUG, body_name=body_name, place=PLACE,
                state=STATE, asset_type=asset_type, meeting_date=meeting_date,
                title=title, url=doc_url,
                source_url=f"{OBPA_BASE}/Services/Document-Search/index.html",
            ))

        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Parsers
# ------------------------------------------------------------------

def _parse_kent_filename(filename: str) -> Optional[tuple[str, str, Optional[date]]]:
    """Parse body_name, asset_type, and meeting_date from AgendaOnline filename."""
    decoded = unquote(filename)
    m = _FNAME_RE.match(decoded)
    if not m:
        return None

    raw_body = m.group(1)
    doc_raw  = m.group(3).lower()
    month    = int(m.group(4))
    day      = int(m.group(5))
    year     = int(m.group(6))

    body_name = raw_body.replace("_", " ").strip()
    if not body_name.lower().startswith("kent"):
        body_name = f"Kent County {body_name}"

    asset_type = "minutes" if "minute" in doc_raw else "agenda"

    try:
        meeting_date: Optional[date] = date(year, month, day)
    except ValueError:
        meeting_date = None

    return body_name, asset_type, meeting_date


def _parse_obpa_name(name: str) -> tuple[str, str, Optional[date]]:
    """
    Parse OBPA document name.

    Example: "BOC-Minutes - Committee Type: Board of Commissioners - Meeting Date: 8/22/2024"
    Returns: (body_name, asset_type, meeting_date)
    """
    m = _OBPA_NAME_RE.match(name)
    if not m:
        return BODY_NAME, "agenda", None

    doc_type_raw  = m.group(1).lower()
    committee_raw = m.group(2).strip()
    date_raw      = m.group(3).strip()

    asset_type = "minutes" if "minute" in doc_type_raw else "agenda"

    key = committee_raw.lower().replace(",", "")
    body_name = None
    for k, v in _COMMITTEE_MAP.items():
        if k.replace(",", "") in key or key in k.replace(",", ""):
            body_name = v
            break
    if not body_name:
        body_name = f"Kent County {committee_raw}"

    meeting_date = None
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d"):
        try:
            meeting_date = datetime.strptime(date_raw, fmt).date()
            break
        except (ValueError, TypeError):
            continue

    return body_name, asset_type, meeting_date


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
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for body, count in Counter(a.body_name for a in assets).most_common():
            dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {body}")
