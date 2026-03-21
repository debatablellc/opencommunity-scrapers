"""
scrapers/direct/grandville.py
-------------------------------
Direct scraper for the City of Grandville, Michigan.

Uses the Ameriscan Documents-On-Demand platform
(grandvillecitymi.documents-on-demand.com).

The city website is https://www.cityofgrandville.com
(grandville.org is a parked/GoDaddy domain — ignore it).

Bodies expected (common City structure):
  cc-   → City Commission
  pc-   → Planning Commission
  zba-  → Zoning Board of Appeals
  dda-  → Downtown Development Authority

Filename prefixes are inferred; any unmatched documents fall back
to the default body name (City Commission).

Usage:
    from scrapers.direct.grandville import GrandvilleScraper
    assets = GrandvilleScraper().scrape()
"""
from __future__ import annotations

import logging
from typing import Optional

from normalize.schema import MeetingAsset
from scrapers.platforms.documents_on_demand import DocumentsOnDemandScraper

log = logging.getLogger(__name__)

ORG_SLUG = "grandville-mi"
PLACE    = "Grandville"
STATE    = "mi"

# Filename prefix → body name (best-effort; may need tuning after first run)
_BODY_MAP = {
    "cc":   "Grandville City Commission",
    "pc":   "Grandville Planning Commission",
    "zba":  "Grandville Zoning Board of Appeals",
    "dda":  "Grandville Downtown Development Authority",
    "bra":  "Grandville Brownfield Redevelopment Authority",
}


class GrandvilleScraper:
    def __init__(self, timeout: int = 30):
        self._inner = DocumentsOnDemandScraper(
            org_slug=ORG_SLUG,
            body_name="Grandville City Commission",
            place=PLACE,
            subdomain="grandvillecitymi",
            state=STATE,
            timeout=timeout,
            body_name_map=_BODY_MAP,
        )

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        return self._inner.scrape(start_date=start_date, end_date=end_date)

    def close(self): self._inner.close()
    def __enter__(self): return self
    def __exit__(self, *_): self.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with GrandvilleScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for body, count in Counter(a.body_name for a in assets).most_common():
            dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {body}")
