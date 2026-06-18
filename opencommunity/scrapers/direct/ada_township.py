"""
scrapers/direct/ada_township.py
---------------------------------
Direct scraper for Ada Township, Michigan.

Uses the Ameriscan Documents-On-Demand platform
(adatwpmi.documents-on-demand.com).

Filename prefixes observed in the system:
  tb-    → Township Board of Trustees
  pc-    → Planning Commission
  dda-   → Downtown Development Authority
  zba-   → Zoning Board of Appeals
  prlp-  → Parks, Recreation & Land Preservation Committee
  dbor-  → District Board of Review
"""
from __future__ import annotations

import logging
from typing import Optional

from opencommunity.schema import MeetingAsset
from opencommunity.scrapers.platforms.documents_on_demand import DocumentsOnDemandScraper

log = logging.getLogger(__name__)

ORG_SLUG = "ada-township-mi"
PLACE    = "Ada Township"
STATE    = "mi"

# Filename prefix → body name
_BODY_MAP = {
    "tb":    "Ada Township Board of Trustees",
    "pc":    "Ada Township Planning Commission",
    "dda":   "Ada Township Downtown Development Authority",
    "zba":   "Ada Township Zoning Board of Appeals",
    "prlp":  "Ada Township Parks Recreation & Land Preservation Committee",
    "dbor":  "Ada Township District Board of Review",
}


class AdaTownshipScraper:
    def __init__(self, timeout: int = 30):
        self._inner = DocumentsOnDemandScraper(
            org_slug=ORG_SLUG,
            body_name="Ada Township Board of Trustees",
            place=PLACE,
            subdomain="adatwpmi",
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
    with AdaTownshipScraper() as s:
        assets = s.scrape()
        print(f"\nTotal: {len(assets)}")
        from collections import Counter
        for body, count in Counter(a.body_name for a in assets).most_common():
            dated = sum(1 for a in assets if a.body_name == body and a.meeting_date)
            print(f"  {count:3d} ({dated} dated)  {body}")
