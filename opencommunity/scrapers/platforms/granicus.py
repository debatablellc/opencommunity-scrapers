"""
scrapers/platforms/granicus.py
-------------------------------
Platform scraper for classic Granicus (government video/agenda portal).

Handles the legacy Granicus ViewPublisher platform (pre-2020 deployments).
The newer Granicus platform and CivicClerk (also Granicus) use different
APIs — see scrapers/platforms/civicclerk.py for CivicClerk support.

No active Michigan bodies have been found on this legacy platform as of
March 2026; most Michigan governments have migrated to the new Granicus
platform or CivicClerk. This scraper is available for other states/bodies
that still use ViewPublisher. Confirmed working against Loudoun County, VA.

Scraping strategy
-----------------
1. Fetch RSS feed: /ViewPublisherRSS.php?view_id={view_id}&mode=agendas
   Each <item> is one meeting: title, pubDate, link to viewer/AgendaViewer.

2. Parse each <item>:
   - clip_id extracted from link URL (?clip_id=N or &clip_id=N)
   - meeting_date from pubDate (RFC 2822) or title text
   - asset_type inferred from title ("Agenda", "Minutes", "Packet", etc.)

3. For each meeting, fetch the generated agenda viewer:
   /GeneratedAgendaViewer.php?view_id={view_id}&clip_id={clip_id}
   and extract MetaViewer links:
   /MetaViewer.php?view_id={view_id}&clip_id={clip_id}&meta_id={meta_id}
   These are direct PDF downloads (application/pdf confirmed).

4. If no MetaViewer links found, fall back to the AgendaViewer HTML page
   URL as the asset URL (still useful as a source link).

Registry entry
--------------
  platform: granicus
  platform_url: https://{subdomain}.granicus.com/ViewPublisher.php?view_id={id}
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from email.utils import parsedate
from typing import Optional
from urllib.parse import urljoin, urlparse, parse_qs

import httpx
from bs4 import BeautifulSoup

from opencommunity.schema import MeetingAsset

log = logging.getLogger(__name__)

HEADERS = {"User-Agent": "debatable-data/0.1 (civic data project)"}

_CLIP_ID_RE   = re.compile(r"[?&]clip_id=(\d+)", re.IGNORECASE)
_META_ID_RE   = re.compile(r"[?&]meta_id=(\d+)", re.IGNORECASE)
_VIEW_ID_RE   = re.compile(r"[?&]view_id=(\d+)", re.IGNORECASE)


class GranicusScraper:
    """
    Generic scraper for Granicus portals.
    One instance per org; configured via registry fields.
    """

    def __init__(
        self,
        org_slug: str,
        body_name: str,
        place: str,
        view_id: int,
        subdomain: str,
        state: str = "mi",
        timeout: int = 30,
    ):
        self.org_slug   = org_slug
        self.place      = place
        self.state      = state
        self._body_name = body_name
        self._view_id   = view_id
        self._base      = f"https://{subdomain}.granicus.com"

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

        rss_url = (
            f"{self._base}/ViewPublisherRSS.php"
            f"?view_id={self._view_id}&mode=agendas"
        )
        items = self._fetch_rss(rss_url)
        log.debug("Granicus [%s]: %d RSS items", self.org_slug, len(items))

        assets: list[MeetingAsset] = []
        seen_urls: set[str] = set()

        for title, pub_date_str, link in items:
            meeting_date = _parse_rss_date(pub_date_str) or _extract_date(title)

            if meeting_date:
                if start and meeting_date < start:
                    continue
                if end   and meeting_date > end:
                    continue

            clip_id = _clip_id_from_url(link)
            asset_type = _classify(title)

            if clip_id:
                docs = self._get_clip_docs(clip_id)
            else:
                docs = []

            if docs:
                for meta_url, meta_type in docs:
                    if meta_url in seen_urls:
                        continue
                    seen_urls.add(meta_url)
                    # Prefer RSS-title type over generic "document" fallback
                    doc_type  = meta_type if meta_type != "document" else asset_type
                    date_str  = meeting_date.isoformat() if meeting_date else ""
                    doc_title = f"{self._body_name} {doc_type.title()}"
                    if date_str:
                        doc_title += f" — {date_str}"
                    assets.append(MeetingAsset(
                        org_slug=self.org_slug,
                        body_name=self._body_name,
                        place=self.place,
                        state=self.state,
                        asset_type=doc_type,
                        meeting_date=meeting_date,
                        title=doc_title,
                        url=meta_url,
                        source_url=link or rss_url,
                    ))
            else:
                # Fallback: use the agenda viewer page itself as asset URL
                fallback_url = (
                    f"{self._base}/GeneratedAgendaViewer.php"
                    f"?view_id={self._view_id}&clip_id={clip_id}"
                ) if clip_id else link

                if fallback_url and fallback_url not in seen_urls:
                    seen_urls.add(fallback_url)
                    date_str  = meeting_date.isoformat() if meeting_date else ""
                    doc_title = f"{self._body_name} {asset_type.title()}"
                    if date_str:
                        doc_title += f" — {date_str}"
                    assets.append(MeetingAsset(
                        org_slug=self.org_slug,
                        body_name=self._body_name,
                        place=self.place,
                        state=self.state,
                        asset_type=asset_type,
                        meeting_date=meeting_date,
                        title=doc_title,
                        url=fallback_url,
                        source_url=link or rss_url,
                    ))

        log.info("Granicus [%s]: %d assets", self.org_slug, len(assets))
        return assets

    # ------------------------------------------------------------------

    def _fetch_rss(self, url: str) -> list[tuple[str, str, str]]:
        """Return [(title, pubDate, link), ...] from the RSS feed."""
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
        except Exception as exc:
            log.warning("Granicus [%s]: RSS fetch failed: %s", self.org_slug, exc)
            return []

        soup = BeautifulSoup(resp.content, "xml")
        items = []
        for item in soup.find_all("item"):
            title    = (item.find("title")   or _empty()).get_text(strip=True)
            pub_date = (item.find("pubDate") or _empty()).get_text(strip=True)
            link     = (item.find("link")    or _empty()).get_text(strip=True)
            if title:
                items.append((title, pub_date, link))
        return items

    def _get_clip_docs(self, clip_id: int) -> list[tuple[str, str]]:
        """
        Fetch GeneratedAgendaViewer for this clip and extract MetaViewer PDF links.
        Returns [(absolute_url, inferred_type), ...].
        """
        viewer_url = (
            f"{self._base}/GeneratedAgendaViewer.php"
            f"?view_id={self._view_id}&clip_id={clip_id}"
        )
        try:
            resp = self._client.get(viewer_url)
            if resp.status_code in (404, 403):
                return []
            resp.raise_for_status()
        except Exception as exc:
            log.debug("Granicus [%s]: clip %d viewer failed: %s",
                      self.org_slug, clip_id, exc)
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        docs: list[tuple[str, str]] = []
        seen: set[str] = set()

        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if "MetaViewer.php" not in href:
                continue
            abs_url = urljoin(self._base, href)
            if abs_url in seen:
                continue
            seen.add(abs_url)
            label     = a.get_text(strip=True)
            doc_type  = _classify_label(label)
            docs.append((abs_url, doc_type))

        return docs

    # ------------------------------------------------------------------

    def close(self): self._client.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _empty():
    """Return a minimal BS4-like object with get_text()."""
    class _E:
        def get_text(self, **_): return ""
    return _E()


def _clip_id_from_url(url: str) -> Optional[int]:
    m = _CLIP_ID_RE.search(url or "")
    return int(m.group(1)) if m else None


def _classify(title: str) -> str:
    t = title.lower()
    if "minute" in t:
        return "minutes"
    if "packet" in t or "board packet" in t:
        return "packet"
    if "notice" in t:
        return "notice"
    return "agenda"


def _classify_label(label: str) -> str:
    t = label.lower()
    if "minute" in t:
        return "minutes"
    if "packet" in t:
        return "packet"
    if "notice" in t:
        return "notice"
    if "agenda" in t:
        return "agenda"
    return "document"


_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2,
    "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


def _parse_rss_date(raw: str) -> Optional[date]:
    """Parse RFC 2822 pubDate from Granicus RSS (e.g. 'Mon, 10 Mar 2026 00:00:00 -0500')."""
    if not raw:
        return None
    try:
        t = parsedate(raw)
        if t:
            return date(t[0], t[1], t[2])
    except Exception:
        pass
    return _extract_date(raw)


def _extract_date(text: str) -> Optional[date]:
    if not text:
        return None

    # "March 10, 2026" or "March 10 2026"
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

    # "10 Mar 2026"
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

    # YYYY-MM-DD
    m = re.search(r"\b(20\d{2})[-/](\d{1,2})[-/](\d{1,2})\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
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
    # Test with a known public Granicus instance (Loudoun County, VA)
    with GranicusScraper(
        org_slug="loudoun-county-va",
        body_name="Loudoun County Board of Supervisors",
        place="Loudoun County",
        view_id=63,
        subdomain="loudoun",
        state="va",
    ) as s:
        assets = s.scrape(start_date="2026-01-01")
        print(f"\nTotal: {len(assets)}")
        for a in assets[:5]:
            print(f"  {a.meeting_date}  {a.asset_type:8s}  {a.title[:70]}")
            print(f"    {a.url[:80]}")
