"""
scrapers/direct/rockford.py
----------------------------
Direct scraper for the City of Rockford, Michigan.

Uses Revize CMS document_center-style listing page.

The agendas & minutes page groups PDFs by body under h3 headers:
  https://www.rockford.mi.us/city_hall/government/agendas___minutes.php

PDF paths are relative to the Revize CDN:
  https://cms7files1.revize.com/rockford/city_hall/government/{filename}

Bodies: City Council, DDA, Planning Commission,
        Brownfield Redevelopment Authority.

Date extraction from link text (most links) or filename.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import quote, urljoin

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL   = "https://www.rockford.mi.us"
AGENDA_URL = f"{BASE_URL}/city_hall/government/agendas___minutes.php"
# Revize CDN base for relative PDF paths on this page
REVIZE_DIR = "https://cms7files1.revize.com/rockford/city_hall/government/"

ORG_SLUG = "rockford-mi"
PLACE    = "Rockford"
STATE    = "mi"
HEADERS  = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# h3 text (lowered, stripped of " N documents" suffix) → (body_name, asset_type)
_SECTION_MAP: dict[str, tuple[str, str]] = {
    "city council agendas":                           ("Rockford City Council", "agenda"),
    "city council minutes":                           ("Rockford City Council", "minutes"),
    "dda agendas":                                    ("Rockford Downtown Development Authority", "agenda"),
    "dda minutes":                                    ("Rockford Downtown Development Authority", "minutes"),
    "planning commission agendas":                    ("Rockford Planning Commission", "agenda"),
    "planning commission minutes":                    ("Rockford Planning Commission", "minutes"),
    "brownfield redevelopment authority agendas":     ("Rockford Brownfield Redevelopment Authority", "agenda"),
    "brownfield redevelopment authority minutes":     ("Rockford Brownfield Redevelopment Authority", "minutes"),
}


class RockfordScraper:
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
            resp = self._client.get(AGENDA_URL)
            resp.raise_for_status()
        except Exception as exc:
            log.error("Rockford: failed to fetch listing: %s", exc)
            return []

        soup   = BeautifulSoup(resp.text, "html.parser")
        assets = []
        seen:  set[str] = set()

        current_section: Optional[tuple[str, str]] = None

        # Walk all elements; h3 tags change the active section
        for elem in soup.find_all(["h3", "a"]):
            if elem.name == "h3":
                raw = elem.get_text(strip=True)
                key = re.sub(r"\s*\d+\s*documents?\s*$", "", raw, flags=re.IGNORECASE).strip().lower()
                current_section = _SECTION_MAP.get(key)
                continue

            if elem.name != "a" or current_section is None:
                continue

            href = elem.get("href", "").strip()
            if not href.lower().split("?")[0].endswith(".pdf"):
                continue

            # Build absolute URL
            if href.startswith("http"):
                abs_url = href.split("?")[0]
            else:
                path = href.split("?")[0]
                # Encode spaces
                abs_url = REVIZE_DIR + quote(path, safe="/")

            if abs_url in seen:
                continue
            seen.add(abs_url)

            body_name, asset_type = current_section
            link_text    = elem.get_text(strip=True)
            meeting_date = _extract_date(link_text) or _extract_date(href)

            date_str = meeting_date.isoformat() if meeting_date else ""
            title    = f"{body_name} {asset_type.title()}"
            if date_str:
                title += f" — {date_str}"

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
        end   = _parse_date(end_date)   if end_date   else None
        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end   or a.meeting_date <= end)
            ]

        log.info("Rockford: %d unique assets", len(assets))
        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Date parsing helpers
# ------------------------------------------------------------------

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}


def _extract_date(text: str) -> Optional[date]:
    """Try multiple date patterns from link text or filename."""
    from urllib.parse import unquote
    if not text:
        return None
    text = unquote(text)

    # Month name D, YYYY  (e.g. "March 9, 2026", "April 14, 2025")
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

    # MMDDYY (6 digits embedded in filename like "030926" → Mar 9 2026)
    m = re.search(r"(?<!\d)(\d{2})(\d{2})(\d{2})(?!\d)", text)
    if m:
        mm, dd, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yr = 2000 + yy
        if 1 <= mm <= 12 and 1 <= dd <= 31 and 2015 <= yr <= 2035:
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

    # M/D/YYYY
    m = re.search(r"\b(0?[1-9]|1[0-2])/(0?[1-9]|[12]\d|3[01])/(20\d{2})\b", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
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
    with RockfordScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for body, count in Counter(a.body_name for a in assets).most_common():
            dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {body}")
