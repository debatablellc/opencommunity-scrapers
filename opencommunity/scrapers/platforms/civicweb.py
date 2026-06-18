"""
scrapers/platforms/civicweb.py
-------------------------------
Platform scraper for CivicWeb (iCompass / Diligent) portals.

Used by Michigan townships: Algoma, Cannon, Grattan, Lowell.

The portal is ASP.NET server-rendered for individual meeting pages, but
meeting lists and calendars are JavaScript-driven and not statically scrapeable.

Scraping strategy
-----------------
1. Fetch /Portal/MeetingTypeList.aspx and follow each type-redirect (302)
   to discover the highest current meeting ID on this portal.

2. Walk meeting IDs backwards from max_id → 1, fetching each
   /Portal/MeetingInformation.aspx?Id={n} page.

3. Each meeting page with documents has PDF links in the initial HTML:
       /document/{doc_id}/{BodyName}%20-%20{DD}%20{Mon}%20{YYYY}.pdf
   Body name and date are embedded in the filename — no separate
   type-based navigation required.

4. Stop walking after max_empty_streak consecutive IDs with no documents
   (default 40) — this covers gaps from non-published drafts and deleted
   entries without walking all the way to ID=1.

Registry entry
--------------
  platform: civicweb
  platform_url: https://{slug}.civicweb.net/Portal/
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

HEADERS = {"User-Agent": "debatable-data/0.1 (civic data project)"}

_TYPE_HREF_RE    = re.compile(r"[?&]type=(\d+)", re.IGNORECASE)
_MEETING_HREF_RE = re.compile(r"[?&]Id=(\d+)", re.IGNORECASE)
_DOC_HREF_RE     = re.compile(r"^/document/\d+/", re.IGNORECASE)


class CivicWebScraper:
    """
    Generic scraper for CivicWeb (iCompass) portals.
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
        max_empty_streak: int = 40,
    ):
        self.org_slug         = org_slug
        self.place            = place
        self.state            = state
        self._default_body    = body_name  # fallback if filename has no body name
        self._max_empty       = max_empty_streak

        parsed = urlparse(platform_url.rstrip("/"))
        self._base   = f"{parsed.scheme}://{parsed.netloc}"
        self._portal = f"{self._base}/Portal"

        self._client = httpx.Client(
            timeout=timeout, follow_redirects=True, headers=HEADERS
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        start = _parse_date(start_date) if start_date else None
        end   = _parse_date(end_date)   if end_date   else None

        max_id = self._discover_max_id()
        if not max_id:
            log.warning("CivicWeb [%s]: could not discover max meeting ID", self.org_slug)
            return []

        log.debug("CivicWeb [%s]: walking from Id=%d", self.org_slug, max_id)
        assets = self._walk_ids(max_id, start, end)
        log.info("CivicWeb [%s]: %d assets from Id range 1–%d",
                 self.org_slug, len(assets), max_id)
        return assets

    # ------------------------------------------------------------------
    # Step 1: Discover the highest current meeting ID
    # ------------------------------------------------------------------

    def _discover_max_id(self) -> int:
        """
        Fetch MeetingTypeList and follow each type redirect (302).
        Each redirect lands on the most recent meeting for that type.
        Return the highest meeting ID found.
        """
        type_list_url = f"{self._portal}/MeetingTypeList.aspx"
        try:
            resp = self._client.get(type_list_url)
            resp.raise_for_status()
        except Exception as exc:
            log.warning("CivicWeb [%s]: can't fetch type list: %s", self.org_slug, exc)
            return 0

        soup     = BeautifulSoup(resp.text, "html.parser")
        max_id   = 0
        seen_types: set[str] = set()

        for a in soup.find_all("a", href=True):
            m = _TYPE_HREF_RE.search(a["href"])
            if not m:
                continue
            type_id = m.group(1)
            if type_id in seen_types:
                continue
            seen_types.add(type_id)

            # Follow redirect to get most recent meeting ID for this type
            type_url = f"{self._portal}/MeetingInformation.aspx?type={type_id}"
            try:
                r = self._client.get(
                    type_url,
                    follow_redirects=False,
                    headers=HEADERS,
                )
                location = r.headers.get("location", "")
                id_m = _MEETING_HREF_RE.search(location)
                if id_m:
                    max_id = max(max_id, int(id_m.group(1)))
            except Exception:
                pass

        return max_id

    # ------------------------------------------------------------------
    # Step 2: Walk meeting IDs backwards
    # ------------------------------------------------------------------

    def _walk_ids(
        self,
        max_id: int,
        start: Optional[date],
        end: Optional[date],
    ) -> list[MeetingAsset]:
        assets:    list[MeetingAsset] = []
        seen_urls: set[str]           = set()
        streak     = 0

        for meeting_id in range(max_id, 0, -1):
            docs = self._get_meeting_docs(meeting_id)

            if not docs:
                streak += 1
                if streak >= self._max_empty:
                    log.debug("CivicWeb [%s]: stopping at Id=%d after %d empty streak",
                              self.org_slug, meeting_id, streak)
                    break
                continue

            streak = 0

            for doc_url, raw_filename, inferred_type in docs:
                if doc_url in seen_urls:
                    continue
                seen_urls.add(doc_url)

                filename     = unquote(raw_filename).split("?")[0]  # strip ?handle=...
                raw_body     = _body_from_filename(filename)
                body_name    = _prefix_body(self.place, raw_body) if raw_body else self._default_body
                meeting_date = _extract_date(filename)
                asset_type   = inferred_type  # from filepro label; fallback "document"

                if meeting_date:
                    if start and meeting_date < start:
                        continue
                    if end   and meeting_date > end:
                        continue

                date_str = meeting_date.isoformat() if meeting_date else ""
                title    = f"{body_name} {asset_type.title()}"
                if date_str:
                    title += f" — {date_str}"

                assets.append(MeetingAsset(
                    org_slug=self.org_slug,
                    body_name=body_name,
                    place=self.place,
                    state=self.state,
                    asset_type=asset_type,
                    meeting_date=meeting_date,
                    title=title,
                    url=doc_url,
                    source_url=f"{self._portal}/MeetingInformation.aspx?Id={meeting_id}",
                ))

        return assets

    # ------------------------------------------------------------------
    # Fetch docs from a single meeting page
    # ------------------------------------------------------------------

    def _get_meeting_docs(self, meeting_id: int) -> list[tuple[str, str, str]]:
        """
        Return [(absolute_url, raw_filename, inferred_type), ...] for this meeting.

        CivicWeb structure: each document section has a filepro folder link
        labeled "AGENDA", "MINUTES", "DRAFT MINUTES", etc., immediately
        before the hidden PDF download link.  We capture that label to infer
        asset type rather than relying on the filename.
        """
        url = f"{self._portal}/MeetingInformation.aspx?Id={meeting_id}"
        try:
            resp = self._client.get(url)
            if resp.status_code in (404, 403):
                return []
            resp.raise_for_status()
        except Exception as exc:
            log.debug("CivicWeb [%s]: Id=%d failed: %s", self.org_slug, meeting_id, exc)
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        docs: list[tuple[str, str, str]] = []
        seen: set[str] = set()

        # Walk all <a> tags; track the most recent filepro label as a type hint
        pending_type = "document"
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()

            # filepro folder link → captures type label for the next PDF
            if "/filepro/documents/" in href:
                label = a.get_text(strip=True).lower()
                if "minute" in label:
                    pending_type = "minutes"
                elif "agenda" in label:
                    pending_type = "agenda"
                elif "packet" in label:
                    pending_type = "packet"
                elif "notice" in label:
                    pending_type = "notice"
                else:
                    pending_type = "document"
                continue

            if not _DOC_HREF_RE.match(href):
                continue

            abs_url      = urljoin(self._base, href)
            path_no_qs   = href.split("?")[0]
            raw_filename = path_no_qs.rsplit("/", 1)[-1]
            if not raw_filename.lower().endswith(".pdf"):
                continue
            if abs_url not in seen:
                seen.add(abs_url)
                docs.append((abs_url, raw_filename, pending_type))
                pending_type = "document"  # reset after use

        return docs

    # ------------------------------------------------------------------

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _body_from_filename(filename: str) -> Optional[str]:
    """
    Extract the body name from a CivicWeb PDF filename.
    Typical pattern: "Township Board - 10 Mar 2026.pdf"
                  or "Planning Commission - 10 Mar 2026 Agenda.pdf"
    Returns the part before the first " - " separator, or None.
    """
    name = filename.rsplit(".pdf", 1)[0].rsplit(".PDF", 1)[0]
    if " - " in name:
        part = name.split(" - ", 1)[0].strip()
        if 3 < len(part) < 80:
            return part
    return None


_PLACE_SUFFIXES = ("township", "charter township", "county", "city", "village")

def _prefix_body(place: str, body: str) -> str:
    """
    Build "Place Body" without doubling shared words.
    e.g. place="Algoma Township", body="Township Board"
         → strip leading "Township " from body → "Algoma Township Board"
    """
    body_lower  = body.lower()
    place_lower = place.lower()
    for suffix in _PLACE_SUFFIXES:
        if place_lower.endswith(suffix) and body_lower.startswith(suffix):
            body = body[len(suffix):].lstrip()
            break
    return f"{place} {body}".strip()


_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2,
    "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None
    text = unquote(text).replace("_", " ")

    # "10 Mar 2026" (CivicWeb standard filename format)
    m = re.search(
        r"(\d{1,2})\s+(January|February|March|April|May|June|July|August|"
        r"September|October|November|December|"
        r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
        r"\s+(20\d{2})",
        text, re.IGNORECASE,
    )
    if m:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1)))
        except (ValueError, KeyError):
            pass

    # "March 10, 2026"
    m = re.search(
        r"(January|February|March|April|May|June|July|August|"
        r"September|October|November|December|"
        r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
        r"\s+(\d{1,2})[,.]?\s+(20\d{2})",
        text, re.IGNORECASE,
    )
    if m:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2)))
        except (ValueError, KeyError):
            pass

    # YYYY-MM-DD
    m = re.search(r"\b(20\d{2})[-/](\d{1,2})[-/](\d{1,2})\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    # MM/DD/YYYY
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
    import json
    logging.basicConfig(level=logging.INFO)
    for slug, place, url in [
        ("algoma-township-mi", "Algoma Township",
         "https://algomatwporg.civicweb.net/Portal/"),
        ("cannon-township-mi", "Cannon Township",
         "https://cannontwp.civicweb.net/Portal/"),
    ]:
        with CivicWebScraper(
            org_slug=slug, body_name=place, place=place, platform_url=url
        ) as s:
            assets = s.scrape()
            print(f"\n{slug}: {len(assets)} assets")
            from collections import Counter
            for body, count in Counter(a.body_name for a in assets).most_common():
                dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
                print(f"  {count:3d} ({dated} dated)  {body}")
            if assets:
                sample = sorted(assets, key=lambda x: x.meeting_date or date.min, reverse=True)
                for a in sample[:3]:
                    print(f"    ↳ {a.meeting_date}  {a.asset_type}  {a.title[:70]}")
