"""
scrapers/direct/wyoming.py
--------------------------
Direct scraper for the City of Wyoming, Michigan.

Uses DNN (DotNetNuke) COWEventEntry module.

Two endpoints:
1. CategoryListing — returns HTML <select> with category IDs and names
   GET https://www.wyomingmi.gov/DesktopModules/MVC/COWEventEntry/Calendar/CategoryListing?showAll=false
   Headers: ModuleId: 1131, TabId: 555, X-Requested-With: XMLHttpRequest

2. MeetingsAndAgendasListing — returns HTML table for one category+year
   GET https://www.wyomingmi.gov/DesktopModules/MVC/COWEventEntry/Calendar/MeetingsAndAgendasListing?year={year}&categoryID={cat}
   Headers: same as above

Download URLs:
   https://ww2.wyomingmi.gov/EventDocs/Attachment/AttachmentDownload/{eventId}/{attachId}

Years available: 2002-present (discovered from main page year selector).
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

BASE_URL       = "https://www.wyomingmi.gov"
LISTING_URL    = f"{BASE_URL}/DesktopModules/MVC/COWEventEntry/Calendar/MeetingsAndAgendasListing"
CATEGORY_URL   = f"{BASE_URL}/DesktopModules/MVC/COWEventEntry/Calendar/CategoryListing"
SOURCE_URL     = f"{BASE_URL}/About-Wyoming/Events/Minutes-Agendas"

ORG_SLUG  = "wyoming-mi"
PLACE     = "Wyoming"
STATE     = "mi"

# DNN module headers required for the AJAX endpoints
DNN_HEADERS = {
    "User-Agent":       "debatable-data/0.1 (civic data project)",
    "ModuleId":         "1131",
    "TabId":            "555",
    "X-Requested-With": "XMLHttpRequest",
    "Referer":          SOURCE_URL,
}

# Doc type button text → asset_type
_TYPE_MAP = {
    "agenda":      "agenda",
    "full agenda": "agenda",
    "minutes":     "minutes",
    "packet":      "packet",
    "other":       "document",
}

# Start year for historical scraping
_FIRST_YEAR = 2002


class WyomingScraper:
    """
    Scrapes City of Wyoming agendas and minutes via DNN COWEventEntry API.

    Iterates all categories and all years (2002-present), parses the
    HTML table returned per category/year, and emits one MeetingAsset
    per document link.
    """

    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers=DNN_HEADERS,
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None

        categories = self._fetch_categories()
        log.info("Wyoming: %d categories", len(categories))

        current_year = datetime.today().year
        assets: list[MeetingAsset] = []
        seen: set[str] = set()

        for cat_id, cat_name in categories.items():
            body_name = f"Wyoming {cat_name}".replace("  ", " ").strip()
            for year in range(_FIRST_YEAR, current_year + 1):
                try:
                    year_assets = self._fetch_year(cat_id, cat_name, body_name, year)
                    for a in year_assets:
                        if a.url not in seen:
                            seen.add(a.url)
                            assets.append(a)
                except Exception as exc:
                    log.warning("Wyoming %s %d: %s", cat_name, year, exc)

        if start or end:
            assets = [
                a for a in assets
                if a.meeting_date is None
                or (not start or a.meeting_date >= start)
                and (not end   or a.meeting_date <= end)
            ]

        log.info("Wyoming: %d unique assets", len(assets))
        return assets

    def _fetch_categories(self) -> dict[str, str]:
        """Returns {cat_id: cat_name} from the CategoryListing endpoint."""
        try:
            resp = self._client.get(CATEGORY_URL, params={"showAll": "false"})
            resp.raise_for_status()
        except Exception as exc:
            log.error("Wyoming: failed to fetch categories: %s", exc)
            return {}

        soup = BeautifulSoup(resp.text, "html.parser")
        cats = {}
        for opt in soup.find_all("option"):
            val = opt.get("value", "").strip()
            name = opt.get_text(strip=True)
            if val and name:
                cats[val] = name
        return cats

    def _fetch_year(
        self,
        cat_id: str,
        cat_name: str,
        body_name: str,
        year: int,
    ) -> list[MeetingAsset]:
        resp = self._client.get(
            LISTING_URL,
            params={"year": str(year), "categoryID": cat_id},
        )
        resp.raise_for_status()

        # Empty response or "no records" page
        if not resp.text.strip() or "no records" in resp.text.lower():
            return []

        soup  = BeautifulSoup(resp.text, "html.parser")
        rows  = soup.find_all("tr")
        assets: list[MeetingAsset] = []

        for row in rows:
            # Date is in the first <td>
            tds = row.find_all("td")
            if len(tds) < 2:
                continue

            date_text  = tds[0].get_text(" ", strip=True)
            meeting_date = _parse_date(date_text)

            # Meeting title is in the third <td> (index 2), sometimes second
            title_td = tds[2] if len(tds) > 2 else tds[1]
            meeting_title = title_td.get_text(strip=True)

            # Documents are btn links in the last <td>
            doc_td = tds[-1]
            for a_tag in doc_td.find_all("a", href=True):
                href     = a_tag["href"].strip()
                btn_text = a_tag.get_text(strip=True).lower()

                # Only capture direct download URLs
                if "AttachmentDownload" not in href:
                    continue

                asset_type = _TYPE_MAP.get(btn_text, "document")
                date_str   = meeting_date.isoformat() if meeting_date else ""
                title      = f"{body_name} {asset_type.title()}"
                if meeting_title and meeting_title.lower() not in body_name.lower():
                    title = f"{meeting_title} {asset_type.title()}"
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
                    url=href,
                    source_url=SOURCE_URL,
                ))

        return assets

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


def _parse_date(raw: str) -> Optional[date]:
    if not raw:
        return None
    s = str(raw).strip()
    # Strip any "CANCELED" or other suffix after the date
    s = re.split(r"\s+(CANCELED|CANCELLED|RESCHEDULED)", s, flags=re.IGNORECASE)[0].strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y", "%B %d, %Y", "%B %d %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except (ValueError, TypeError):
            continue
    return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with WyomingScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for body, count in Counter(a.body_name for a in assets).most_common():
            dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {body}")
