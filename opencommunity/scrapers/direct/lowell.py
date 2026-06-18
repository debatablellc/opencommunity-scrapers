"""
scrapers/direct/lowell.py
--------------------------
Direct scraper for the City of Lowell, Michigan.

Uses Revize CMS document_center/ URL structure, same pattern as Kentwood.

The agendas & minutes page lists all PDFs:
  https://www.lowellmi.gov/government/city_council/council_agendas_and_minutes.php

PDF paths are relative and resolve to:
  https://cms7files.revize.com/lowellminew/{path}
(Confirmed via 302 redirect from www.lowellmi.gov)

Directory → body mapping:
  document_center/Agendas & Minutes - CC/      → Lowell City Council
  document_center/Agendas & Minutes - Arbor/   → Lowell City Council (older archive)
  document_center/Agendas & Minutes - DDA/     → Lowell Downtown Development Authority
  document_center/2024/ or document_center/    → Lowell City Council (misc)

Asset type inferred from link text ("Agenda", "Packet", "Minutes", etc.)
Date extracted from link text or filename.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import quote, unquote, urljoin

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL   = "https://www.lowellmi.gov"
AGENDA_URL = f"{BASE_URL}/government/city_council/council_agendas_and_minutes.php"
# Revize CDN for this site
REVIZE_BASE = "https://cms7files.revize.com/lowellminew/"

ORG_SLUG = "lowell-mi"
PLACE    = "Lowell"
STATE    = "mi"
HEADERS  = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# Path fragment (lowercase) → body name
_BODY_MAP: dict[str, str] = {
    "agendas & minutes - cc":    "Lowell City Council",
    "agendas & minutes - arbor": "Lowell City Council",
    "agendas & minutes - dda":   "Lowell Downtown Development Authority",
    "city council":              "Lowell City Council",
}


class LowellScraper:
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
            log.error("Lowell: failed to fetch listing: %s", exc)
            return []

        soup   = BeautifulSoup(resp.text, "html.parser")
        assets = []
        seen:  set[str] = set()

        for link in soup.find_all("a", href=True):
            href = link["href"].strip()
            path = href.split("?")[0]

            if not path.lower().endswith(".pdf"):
                continue
            if "document_center" not in path.lower():
                continue

            abs_url = REVIZE_BASE + quote(path, safe="/:@!()*+,;=.-_~%")
            if abs_url in seen:
                continue
            seen.add(abs_url)

            link_text    = link.get_text(strip=True)
            body_name    = _body_from_path(path)
            asset_type   = _classify(link_text)
            meeting_date = _extract_date(link_text) or _extract_date(path)

            # Skip non-meeting documents (rules, policies, etc.)
            if asset_type == "document" and not meeting_date:
                continue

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

        log.info("Lowell: %d unique assets", len(assets))
        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _body_from_path(path: str) -> str:
    lower = path.lower()
    for key, name in _BODY_MAP.items():
        if key in lower:
            return name
    return "Lowell City Council"


def _classify(text: str) -> str:
    t = text.lower()
    if "minute" in t:
        return "minutes"
    if "packet" in t:
        return "packet"
    if "agenda" in t:
        return "agenda"
    return "document"


_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}


def _extract_date(text: str) -> Optional[date]:
    """Try multiple date patterns from link text or filename."""
    if not text:
        return None
    text = unquote(text)

    # MM-DD-YYYY or M-D-YYYY  (e.g. "03-16-2026", "1-02-2023")
    m = re.search(r"\b(0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])[-/](20\d{2})\b", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # YYYY-MM-DD
    m = re.search(r"\b(20\d{2})[.\-](0?[1-9]|1[0-2])[.\-](0?[1-9]|[12]\d|3[01])\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    # Month name D, YYYY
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

    # CC MINUTES 3-2-26 or CC AGENDA 05-07-2012
    m = re.search(r"\b(\d{1,2})-(\d{1,2})-(20\d{2}|\d{2})\b", text)
    if m:
        mm, dd, yy_raw = int(m.group(1)), int(m.group(2)), m.group(3)
        yr = int(yy_raw) if len(yy_raw) == 4 else 2000 + int(yy_raw)
        if 1 <= mm <= 12 and 1 <= dd <= 31 and 2000 <= yr <= 2035:
            try:
                return date(yr, mm, dd)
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
    with LowellScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for body, count in Counter(a.body_name for a in assets).most_common():
            dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {body}")
