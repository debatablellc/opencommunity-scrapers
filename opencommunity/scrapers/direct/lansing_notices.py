"""
scrapers/direct/lansing_notices.py
----------------------------------
Direct scraper for **City of Lansing legal / public-hearing notices**.

Lansing's incentive-vote process runs on a predictable clock:

    LBRA (Brownfield Authority) approves a plan
        -> City Clerk publishes a formal Notice of Public Hearing
        -> City Council holds the hearing
        -> City Council votes, usually 2-4 weeks later

The Council meetings + LBRA agendas themselves come through the CivicClerk
platform scraper (registry: ``lansing-mi``, ``platform: civicclerk``,
tenant ``lansingmi``).  What CivicClerk does *not* carry is the formal
**Notice of Public Hearing** text with the hearing date — that is published
as a legal notice in Lansing City Pulse.  This scraper captures those, so
``tools/alert.py`` can surface a new Brownfield / ordinance / OPRA hearing
notice as a countdown-clock event the moment it posts.

Source
------
Lansing City Pulse "Public Notices" category feed (WordPress RSS):
    https://www.lansingcitypulse.com/category/public-notices/feed

The feed also carries East Lansing / Meridian Township / Ingham County
notices — those are filtered out; only "City of Lansing" items are kept.

Emitted assets
--------------
One ``MeetingAsset`` per City-of-Lansing notice:
  * ``asset_type`` = ``"notice"``
  * ``meeting_date`` = the notice **publication** date (so alert.py's
    "new since last run" logic works on publication, not on the hearing)
  * ``title`` embeds the parsed **hearing date** when one can be found
  * ``tags`` seeded with ``notice`` / ``public-hearing`` plus
    ``brownfield`` / ``lbra`` / ``ordinance`` / ``tax-abatement`` when the
    text matches; ``tagger.py`` adds the rest from the title.

Registry entry
--------------
  - name: "City of Lansing - Public Notices"
    org_slug: "lansing-notices-mi"
    place: "Lansing"
    level: city
    county: ingham
    platform: direct
    scraper: lansing_notices
    priority: 1
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from typing import Optional

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

ORG_SLUG = "lansing-notices-mi"
BODY_NAME = "City of Lansing — Public Notices"
PLACE = "Lansing"
STATE = "mi"

FEED_URL = "https://www.lansingcitypulse.com/category/public-notices/feed"
MAX_PAGES = 4  # WordPress paginates ~10 items/page; 4 pages ~= a quarter of notices

HEADERS = {"User-Agent": "opencommunity/0.1 (civic data project)"}

# "City of Lansing" but not "East Lansing"
_IS_LANSING = re.compile(r"\bcity of lansing\b", re.I)
_IS_EAST_LANSING = re.compile(r"\beast lansing\b", re.I)

_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|"
    "november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)
# "Sept. 14, 2026"  /  "September 14, 2026"  /  "Monday, September 21, 2026"
_HEARING_DATE_RE = re.compile(
    rf"(?:{_MONTHS})\.?\s+\d{{1,2}},?\s+\d{{4}}", re.I
)
_HEARING_IN_BODY_RE = re.compile(
    rf"public hearing\s+on\s+(?:\w+day,?\s+)?((?:{_MONTHS})\.?\s+\d{{1,2}},?\s+\d{{4}})",
    re.I,
)

_TAG_RULES = [
    ("brownfield", re.compile(r"brownfield", re.I)),
    ("lbra", re.compile(r"\bLBRA\b|brownfield redevelopment authority", re.I)),
    ("ordinance", re.compile(r"\bordinance\b|codified ordinance", re.I)),
    ("tax-abatement", re.compile(r"obsolete property|\bOPRA\b|tax abatement|\bPA 210\b", re.I)),
    ("zoning", re.compile(r"\bzoning\b|special use permit|rezon", re.I)),
    ("housing", re.compile(r"\bCDBG\b|community development block grant|\bHOME\b program", re.I)),
]


class LansingNoticesScraper:
    def __init__(self, timeout: int = 30):
        self._client = httpx.Client(
            timeout=timeout, follow_redirects=True, headers=HEADERS
        )

    # ------------------------------------------------------------------

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        start = _parse_date(start_date)
        end = _parse_date(end_date)

        xml_pages: list[str] = []
        for page in range(1, MAX_PAGES + 1):
            url = FEED_URL if page == 1 else f"{FEED_URL}?paged={page}"
            try:
                resp = self._client.get(url)
                if resp.status_code == 404:
                    break  # ran past the last page
                resp.raise_for_status()
            except Exception as exc:
                log.warning("lansing_notices: fetch failed (%s): %s", url, exc)
                break
            xml_pages.append(resp.text)

        assets: list[MeetingAsset] = []
        seen: set[str] = set()
        for xml in xml_pages:
            for asset in self._parse_feed(xml):
                if asset.url in seen:
                    continue
                seen.add(asset.url)
                if asset.meeting_date:
                    if start and asset.meeting_date < start:
                        continue
                    if end and asset.meeting_date > end:
                        continue
                assets.append(asset)

        log.info("lansing_notices: %d City-of-Lansing notices", len(assets))
        return assets

    # ------------------------------------------------------------------

    def _parse_feed(self, xml: str) -> list[MeetingAsset]:
        """Parse one RSS page into MeetingAssets. No network — unit-testable."""
        soup = BeautifulSoup(xml, "xml")
        out: list[MeetingAsset] = []

        for item in soup.find_all("item"):
            title = (item.title.get_text() if item.title else "").strip()
            link = (item.link.get_text() if item.link else "").strip()
            if not title or not link:
                continue

            cats = " ".join(c.get_text() for c in item.find_all("category"))
            body = ""
            enc = item.find("encoded")  # content:encoded
            if enc:
                body = BeautifulSoup(enc.get_text(), "html.parser").get_text(" ", strip=True)
            haystack = f"{title}\n{cats}\n{body}"

            if not _IS_LANSING.search(haystack) or _IS_EAST_LANSING.search(title):
                continue

            pub = item.find("pubDate")
            pub_date = _parse_rfc822(pub.get_text() if pub else "")

            hearing = _extract_hearing_date(title, body)
            display = _clean_subject(title)
            if hearing and hearing.isoformat() not in display:
                display = f"{display} — hearing {hearing.isoformat()}"
            display = _truncate(display, 118)

            tags = ["notice"]
            if re.search(r"public hearing", haystack, re.I):
                tags.append("public-hearing")
            for tag, rx in _TAG_RULES:
                if rx.search(haystack):
                    tags.append(tag)

            out.append(MeetingAsset(
                org_slug=ORG_SLUG,
                body_name=BODY_NAME,
                place=PLACE,
                state=STATE,
                asset_type="notice",
                meeting_date=pub_date,
                title=display,
                url=link,
                source_url=FEED_URL,
                tags=sorted(set(tags)),
            ))
        return out

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

def _clean_subject(title: str) -> str:
    """Normalise a City Pulse notice headline into a stable asset title.

    'City of Lansing, Notice of Public Hearing, Sept. 14, 2026, Re: approval of
    Brownfield Plan #92 - 416 N. Cedar St. Redevelopment ...'
      -> 'Notice of Public Hearing — approval of Brownfield Plan #92 - 416 N.
          Cedar St. Redevelopment'
    """
    s = re.sub(r"^\s*city of lansing[,\s]*", "", title, flags=re.I).strip(" ,")
    kind = "Notice"
    m = re.match(r"\s*(notice of public hearing|notice of availability|"
                 r"notice of intent|public notice|legal notice)\s*[,:]?\s*",
                 s, flags=re.I)
    if m:
        kind = m.group(1).title().replace("Of", "of")
        s = s[m.end():]
    s = re.sub(rf"^\s*(?:{_MONTHS})\.?\s+\d{{1,2}},?\s+\d{{4}}\s*[,:.\-–—]*\s*", "", s, flags=re.I)
    s = re.sub(r"^\s*re:\s*", "", s, flags=re.I)
    s = s.strip(" ,.–—-……")
    s = re.sub(r"\s*(?:…|\.\.\.)$", "", s)
    return f"{kind} — {s}" if s else kind


def _truncate(s: str, limit: int) -> str:
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(" ", 1)[0].rstrip(" ,.–—-")
    return f"{cut}…"


def _extract_hearing_date(title: str, body: str) -> Optional[date]:
    m = _HEARING_IN_BODY_RE.search(body or "")
    if m:
        d = _parse_month_day_year(m.group(1))
        if d:
            return d
    m = _HEARING_DATE_RE.search(title or "")
    if m:
        return _parse_month_day_year(m.group(0))
    return None


_MONTH_NUM = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7,
    "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _parse_month_day_year(s: str) -> Optional[date]:
    m = re.match(r"([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})", s.strip())
    if not m:
        return None
    mon = _MONTH_NUM.get(m.group(1)[:4].lower()) or _MONTH_NUM.get(m.group(1)[:3].lower())
    if not mon:
        return None
    try:
        return date(int(m.group(3)), mon, int(m.group(2)))
    except ValueError:
        return None


def _parse_rfc822(raw: str) -> Optional[date]:
    if not raw:
        return None
    try:
        return parsedate_to_datetime(raw).date()
    except (TypeError, ValueError):
        return None


def _parse_date(raw: Optional[str]) -> Optional[date]:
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
    with LansingNoticesScraper() as s:
        rows = s.scrape()
        print(f"\nTotal: {len(rows)}")
        for a in rows:
            print(f"  {a.meeting_date}  {a.title}")
            print(f"     tags={a.tags}")
            print(f"     {a.url}")
