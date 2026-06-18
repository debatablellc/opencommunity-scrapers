"""
scrapers/direct/kentwood.py
-----------------------------
Direct scraper for the City of Kentwood, Michigan.

Uses Revize CMS — same platform as Barry County but with a
document_center/ URL structure instead of .php pages.

The agendas & minutes page lists all PDFs for all boards:
  https://www.kentwood.us/city_services/committees_and_boards/agendas_and_minutes/index.php

Documents are at relative paths like:
  document_center/Committees_Boards/City Commission/CC Agenda 2026-03-10.pdf?t=...

Date extraction from filename:
  Tries YYYY-MM-DD, MMDDYYYY, M/D/YYYY, YYYYMMDD, M-DD-YYYY patterns.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin, urlparse, quote

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL = "https://www.kentwood.us"
AGENDA_URL = f"{BASE_URL}/city_services/committees_and_boards/agendas_and_minutes/index.php"
ORG_SLUG = "kentwood-mi"
PLACE = "Kentwood"
STATE = "mi"
HEADERS = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# Map fragments of directory path → body name
_BODY_MAP: dict[str, str] = {
    "city commission":         "Kentwood City Commission",
    "planning commission":     "Kentwood Planning Commission",
    "zoning":                  "Kentwood Zoning Board of Appeals",
    "board of review":         "Kentwood Board of Review",
    "parks":                   "Kentwood Parks & Recreation Commission",
    "historic preservation":   "Kentwood Historic Preservation Commission",
    "arts commission":         "Kentwood Arts Commission",
    "brownfield":              "Kentwood Brownfield Redevelopment Authority",
    "downtown":                "Kentwood Downtown Development Authority",
    "economic development":    "Kentwood Economic Development Corporation",
    "civil service":           "Kentwood Civil Service Commission",
    "sustainability":          "Kentwood Sustainability Commission",
    "election commission":     "Kentwood Election Commission",
    "adminreview":             "Kentwood Administrative Review",
    "meeting schedules":       "Kentwood Meeting Schedules",
}


class KentwoodScraper:
    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(
            timeout=timeout, follow_redirects=True, headers=HEADERS
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        soup = self._get(AGENDA_URL)
        if soup is None:
            return []

        assets: list[MeetingAsset] = []
        seen: set[str] = set()

        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            # strip ?t= cache buster
            path = href.split("?")[0]
            if not path.lower().endswith(".pdf"):
                continue
            if not path.startswith("document_center"):
                continue

            abs_url = urljoin(BASE_URL + "/", _safe_path(path))
            if abs_url in seen:
                continue
            seen.add(abs_url)

            link_text = link.get_text(strip=True)
            body_name = _body_from_path(path)
            asset_type = _classify(link_text)
            meeting_date = _extract_date(link_text) or _extract_date(path)

            date_str = meeting_date.isoformat() if meeting_date else ""
            title = f"{body_name} {asset_type.title()} {date_str}".strip()
            if not title.strip():
                title = link_text or path.split("/")[-1]

            assets.append(MeetingAsset(
                org_slug=ORG_SLUG,
                body_name=body_name,
                place=PLACE,
                state=STATE,
                asset_type=asset_type,
                meeting_date=meeting_date,
                title=title,
                url=abs_url,
                source_url=AGENDA_URL,
            ))

        start = _parse_date(start_date) if start_date else None
        end = _parse_date(end_date) if end_date else None
        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end or a.meeting_date <= end)
            ]

        log.info("Kentwood found %d assets", len(assets))
        return assets

    # ------------------------------------------------------------------

    def _get(self, url: str) -> Optional[BeautifulSoup]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except Exception as exc:
            log.warning("Kentwood: failed %s: %s", url, exc)
            return None

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _safe_path(path: str) -> str:
    """Encode spaces in path component while preserving slashes."""
    return quote(path, safe="/:@!()*+,;=.-_~%")


def _body_from_path(path: str) -> str:
    """Derive body name from document_center subdirectory."""
    lower = path.lower()
    for key, name in _BODY_MAP.items():
        if key in lower:
            return name
    # Fallback: use second path component after document_center/Committees_Boards/
    parts = path.replace("\\", "/").split("/")
    for i, p in enumerate(parts):
        if p.lower() in ("committees_boards", "committees", "boards") and i + 1 < len(parts):
            return f"Kentwood {parts[i+1].replace('_', ' ').strip()}"
    return "Kentwood City Government"


def _classify(text: str) -> str:
    t = text.lower()
    if "minute" in t:
        return "minutes"
    if "packet" in t:
        return "packet"
    return "agenda"


def _extract_date(text: str) -> Optional[date]:
    """Try multiple date patterns from filename/link text."""
    from urllib.parse import unquote
    if not text:
        return None
    text = unquote(text)   # decode %20, etc.
    # YYYY-MMDD (e.g. "2025-0115") — must come before YYYY-MM-DD to avoid partial match
    m = re.search(r"\b(20\d{2})-(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    # YY-MMDD (e.g. "26-0216")
    m = re.search(r"(?<!\d)(\d{2})-(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)", text)
    if m:
        yy, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yr = 2000 + yy
        if 2015 <= yr <= 2035:
            try:
                return date(yr, mm, dd)
            except ValueError:
                pass
    # Month name DD, YYYY (e.g. "March 24, 2026")
    _MONTHS = {"january":1,"february":2,"march":3,"april":4,"may":5,"june":6,
               "july":7,"august":8,"september":9,"october":10,"november":11,"december":12}
    m = re.search(
        r"(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{1,2})[,.]?\s+(20\d{2})", text, re.IGNORECASE)
    if m:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2)))
        except (ValueError, KeyError):
            pass
    # M-D-YY or M-DD-YY (e.g. "3-16-26", "12-9-25")
    m = re.search(r"(?<!\d)(0?[1-9]|1[0-2])-(\d{1,2})-(\d{2})(?!\d)", text)
    if m:
        mm, dd, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yr = 2000 + yy
        if 2015 <= yr <= 2035:
            try:
                return date(yr, mm, dd)
            except ValueError:
                pass
    # YYYY-MM-DD
    m = re.search(r"\b(20\d{2})[.\-](0?[1-9]|1[0-2])[.\-](0?[1-9]|[12]\d|3[01])\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    # MMDDYYYY (8 digits, 4-digit year)
    m = re.search(r"(?<!\d)(\d{2})(\d{2})(20\d{2})(?!\d)", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass
    # MMDDYY (6 digits, 2-digit year) e.g. 031726 → Mar 17 2026
    m = re.search(r"(?<!\d)(\d{2})(\d{2})(\d{2})(?!\d)", text)
    if m:
        mm, dd, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yr = 2000 + yy
        if 1 <= mm <= 12 and 1 <= dd <= 31 and 2020 <= yr <= 2035:
            try:
                return date(yr, mm, dd)
            except ValueError:
                pass
    # M/D/YYYY or M-D-YYYY
    m = re.search(r"\b(0?[1-9]|1[0-2])[/\-](0?[1-9]|[12]\d|3[01])[/\-](20\d{2})\b", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass
    # YYYYMMDD
    m = re.search(r"\b(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    return None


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
    with KentwoodScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for body, count in Counter(a.body_name for a in assets).most_common():
            dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {body}")
