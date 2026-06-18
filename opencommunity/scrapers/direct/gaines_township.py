"""
scrapers/direct/gaines_township.py
------------------------------------
Direct scraper for Gaines Charter Township, Michigan.

Uses Revize CMS. The document center page lists all documents in
labeled sections; we extract only the "Meeting Agendas and Minutes"
section, which has three h4 subsections:
  - Planning Commission
  - Township Board of Trustees
  - Zoning Board of Appeals

URL: https://www.gainestownship.org/document_center/index.php
CDN: https://cms2.revize.com/revize/gaines/{path}

Date extracted from descriptive link text
(e.g. "January 22, 2026 Planning Commission Meeting Packet").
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

BASE_URL    = "https://www.gainestownship.org"
DOC_CENTER  = f"{BASE_URL}/document_center/index.php"
REVIZE_BASE = "https://cms2.revize.com/revize/gaines/"
ORG_SLUG    = "gaines-township-mi"
PLACE       = "Gaines Township"
STATE       = "mi"
HEADERS     = {"User-Agent": "debatable-data/0.1 (civic data project)"}

# h4 text fragment (lowercase) → body name
_H4_BODY_MAP: dict[str, str] = {
    "planning commission":      "Gaines Township Planning Commission",
    "township board":           "Gaines Charter Township Board of Trustees",
    "zoning board of appeals":  "Gaines Township Zoning Board of Appeals",
}


class GainesTownshipScraper:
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
            resp = self._client.get(DOC_CENTER)
            resp.raise_for_status()
        except Exception as exc:
            log.error("Gaines Township: failed to fetch doc center: %s", exc)
            return []

        soup   = BeautifulSoup(resp.text, "html.parser")
        assets = []
        seen:  set[str] = set()

        in_meetings  = False
        current_body: Optional[str] = None

        for elem in soup.find_all(["h3", "h4", "a"]):
            if elem.name == "h3":
                in_meetings = "meeting agendas" in elem.get_text(strip=True).lower()
                current_body = None
                continue

            if elem.name == "h4":
                if not in_meetings:
                    continue
                h4_text = elem.get_text(strip=True).lower()
                current_body = None
                for key, name in _H4_BODY_MAP.items():
                    if key in h4_text:
                        current_body = name
                        break
                continue

            if elem.name != "a" or not in_meetings or current_body is None:
                continue

            href = elem.get("href", "").strip()
            path = href.split("?")[0]
            if not path.lower().endswith(".pdf"):
                continue

            # Build CDN URL
            if href.startswith("http"):
                abs_url = href.split("?")[0]
            else:
                abs_url = REVIZE_BASE + quote(path, safe="/:@!()*+,;=.-_~%")

            if abs_url in seen:
                continue
            seen.add(abs_url)

            link_text    = elem.get_text(strip=True)
            asset_type   = _classify(link_text)
            meeting_date = _extract_date(link_text) or _extract_date(path)

            date_str = meeting_date.isoformat() if meeting_date else ""
            title    = f"{current_body} {asset_type.title()}"
            if date_str:
                title += f" — {date_str}"

            assets.append(MeetingAsset(
                org_slug=ORG_SLUG,
                body_name=current_body,
                place=PLACE,
                state=STATE,
                asset_type=asset_type,
                meeting_date=meeting_date,
                title=title,
                url=abs_url,
                source_url=DOC_CENTER,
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

        log.info("Gaines Township: %d unique assets", len(assets))
        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _classify(text: str) -> str:
    t = text.lower()
    if "minute" in t:
        return "minutes"
    if "packet" in t:
        return "packet"
    return "agenda"


_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None
    text = unquote(text)

    # Month name D(D), YYYY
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

    # MM_DD_YYYY or MM_DD_YY style  (e.g. "03_09_2026", "02_09_26")
    m = re.search(r"\b(\d{1,2})_(\d{1,2})_(20\d{2}|\d{2})\b", text)
    if m:
        mm, dd, yy_raw = int(m.group(1)), int(m.group(2)), m.group(3)
        yr = int(yy_raw) if len(yy_raw) == 4 else 2000 + int(yy_raw)
        if 1 <= mm <= 12 and 1 <= dd <= 31 and 2000 <= yr <= 2035:
            try:
                return date(yr, mm, dd)
            except ValueError:
                pass

    # MM_DD style in filenames like "02_26" → Feb 26 (year from context)
    m = re.search(r"\b(\d{2})_(\d{2})\b", text)
    if m:
        mm, dd = int(m.group(1)), int(m.group(2))
        yr_m = re.search(r"\b(20\d{2})\b", text)
        yr = int(yr_m.group(1)) if yr_m else datetime.today().year
        if 1 <= mm <= 12 and 1 <= dd <= 31:
            try:
                return date(yr, mm, dd)
            except ValueError:
                pass

    # M-DD-YYYY or MM-DD-YYYY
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

    # Month YYYY (no day) — use day=1
    m = re.search(
        r"\b(January|February|March|April|May|June|July|August|"
        r"September|October|November|December)\s+(20\d{2})\b",
        text, re.IGNORECASE,
    )
    if m:
        try:
            return date(int(m.group(2)), _MONTHS[m.group(1).lower()], 1)
        except (ValueError, KeyError):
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
    with GainesTownshipScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for body, count in Counter(a.body_name for a in assets).most_common():
            dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {body}")
