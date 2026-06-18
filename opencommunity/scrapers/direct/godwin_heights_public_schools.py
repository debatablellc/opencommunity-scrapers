"""
scrapers/direct/godwin_heights_public_schools.py
-------------------------------------------------
Direct scraper for Godwin Heights Public Schools Board of Education.

Website: https://www.godwinschools.org
Platform: Edlio CMS
PDFs: 4.files.edl.io (UUID-based, no date in path)

Pages scraped:
  Minutes: /apps/pages/index.jsp?uREC_ID=4388532&type=d&pREC_ID=2597718
  Agendas: /apps/pages/index.jsp?uREC_ID=4388532&type=d&pREC_ID=2597717

Link text encodes date + type: "3-23-26 Regular Board Meeting Agenda"
Date format in link text: M-DD-YY (2-digit year)
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL = "https://www.godwinschools.org"

PAGES = [
    (f"{BASE_URL}/apps/pages/index.jsp?uREC_ID=4388532&type=d&pREC_ID=2597718", "minutes"),
    (f"{BASE_URL}/apps/pages/index.jsp?uREC_ID=4388532&type=d&pREC_ID=2597717", "agenda"),
]

ORG_SLUG  = "godwin-heights-public-schools-mi"
PLACE     = "Godwin Heights"
BODY_NAME = "Godwin Heights Public Schools Board of Education"
STATE     = "mi"

HEADERS = {"User-Agent": "opencommunity/0.1 (civic data project)"}


class GodwinHeightsPublicSchoolsScraper:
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
        seen: set[str] = set()

        for page_url, default_type in PAGES:
            html = self._fetch(page_url)
            if not html:
                continue
            soup = BeautifulSoup(html, "html.parser")

            for a in soup.find_all("a", href=True):
                href: str = a["href"]
                if "4.files.edl.io" not in href:
                    continue
                abs_url = urljoin(BASE_URL, href)
                if abs_url in seen:
                    continue
                seen.add(abs_url)

                link_text = a.get_text(separator=" ", strip=True)
                context   = link_text or _parent_text(a)
                meeting_date = _date_from_text(context)
                asset_type   = _classify(context) or default_type

                if meeting_date:
                    if start and meeting_date < start:
                        continue
                    if end and meeting_date > end:
                        continue

                title = context.strip() or f"{BODY_NAME} {asset_type.title()}"
                if meeting_date and meeting_date.isoformat() not in title:
                    title += f" — {meeting_date.isoformat()}"

                assets.append(MeetingAsset(
                    org_slug=ORG_SLUG,
                    body_name=BODY_NAME,
                    place=PLACE,
                    state=STATE,
                    asset_type=asset_type,
                    meeting_date=meeting_date,
                    title=title[:120],
                    url=abs_url,
                    source_url=page_url,
                ))

        log.info("Godwin Heights: %d documents", len(assets))
        return assets

    def _fetch(self, url: str) -> Optional[str]:
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            return resp.text
        except Exception as exc:
            log.error("Godwin Heights fetch %s: %s", url, exc)
            return None

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _parent_text(a: Tag) -> str:
    for parent in a.parents:
        if parent.name in ("li", "td", "th", "p", "div", "span"):
            t = parent.get_text(separator=" ", strip=True)
            if len(t) > 4:
                return t[:200]
        if parent.name in ("table", "ul", "ol", "section"):
            break
    return ""


def _classify(text: str) -> Optional[str]:
    t = text.lower()
    if "packet" in t:
        return "packet"
    if "minute" in t:
        return "minutes"
    if "notice" in t:
        return "notice"
    if "agenda" in t:
        return "agenda"
    return None


def _date_from_text(text: str) -> Optional[date]:
    """
    Parse dates from Edlio link text like:
      "3-23-26 Regular Board Meeting Agenda"   → M-DD-YY
      "12-8-25 Regular Board Meeting Minutes"  → M-DD-YY
      "January 12, 2026 ..."                   → long form
    """
    if not text:
        return None

    # ISO: 2026-03-23
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if m:
        return _make_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    # Named month: "January 12, 2026"
    m = re.search(
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{1,2}),?\s+(\d{4})\b",
        text,
        re.IGNORECASE,
    )
    if m:
        months = {
            "january": 1, "february": 2, "march": 3, "april": 4,
            "may": 5, "june": 6, "july": 7, "august": 8,
            "september": 9, "october": 10, "november": 11, "december": 12,
        }
        month = months.get(m.group(1).lower())
        if month:
            return _make_date(int(m.group(3)), month, int(m.group(2)))

    # M-DD-YY or M-D-YY at start (Edlio convention)
    m = re.match(r"^(\d{1,2})-(\d{1,2})-(\d{2})\b", text.strip())
    if m:
        mo, day, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        year = 2000 + yr if yr < 50 else 1900 + yr
        return _make_date(year, mo, day)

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
    with GodwinHeightsPublicSchoolsScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        for a in sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)[:15]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.title[:80]}")
