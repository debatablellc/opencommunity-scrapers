# Contributing to OpenCommunity

**Website:** [opencommunityproject.org](https://opencommunityproject.org)
**GitHub:** [github.com/debatablellc/opencommunity-scrapers](https://github.com/debatablellc/opencommunity-scrapers)

The fastest way to grow this dataset is to add a government body that uses a platform we already support. That requires only a 6-line YAML entry — no code. Writing a new scraper is only needed for one-off custom sites.

---

## Setup

```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install -r requirements.txt

# Smoke test: run one org and see what comes back
python run.py --slug ada-township-mi
```

---

## Path A — Add a body on a supported platform (YAML only)

This covers most Michigan municipalities. You need three things: the government's meeting records URL, its name and county, and two minutes.

### Step 1 — Find the meeting records page

Look for "Agendas & Minutes", "Meeting Records", or "Board Documents" on the government's website. You want the page that lists PDFs, not the meeting calendar.

### Step 2 — Identify the platform

| What you see in the URL or page source | Platform | Registry value |
|---|---|---|
| `/AgendaCenter` in URL | CivicEngage | `civicengage` |
| `*.portal.civicclerk.com` | CivicClerk (Granicus) | `civicclerk` |
| `*.civicweb.net/Portal/` | CivicWeb (iCompass) | `civicweb` |
| `primegov.com` in URL | PrimeGov | `primegov` |
| `go.boarddocs.com` in URL | BoardDocs | `boarddocs` |
| `meetings.boardbook.org` in URL | BoardBook | `boardbook` |
| `documents-on-demand.com` in URL | Ameriscan DoD | *(direct scraper — see Path B)* |
| `cms[N].revize.com` or `/document_center/` | Revize CMS | *(direct scraper — see Path B)* |

> **BoardDocs warning:** BoardDocs has two products. **BoardDocs PL** (Policy Library) publishes policy documents only — it returns no meeting agendas or minutes and will show 0 records. You can tell which one a site uses by checking if the URL path includes `/Board.nsf/` — both use this path, but PL sites return an empty list from the API. Run a test (Step 3) before committing to the entry.

### Step 3 — Quick verification

Run a one-liner to confirm the platform serves data before writing the registry entry:

**CivicEngage:**
```bash
python3 -c "
import httpx
from bs4 import BeautifulSoup
r = httpx.get('https://REPLACE.gov/AgendaCenter', follow_redirects=True)
soup = BeautifulSoup(r.text, 'html.parser')
links = soup.find_all('a', href=lambda h: h and 'ViewFile' in (h or ''))
print(f'{len(links)} document links found')
"
```

**CivicClerk:**
```bash
python3 -c "
import httpx
# Replace TENANT with the subdomain from the portal URL
r = httpx.get('https://TENANT.api.civicclerk.com/v1/Events',
              headers={'Accept': 'application/json'})
data = r.json()
print(f'{len(data[\"value\"])} events, nextLink={\"@odata.nextLink\" in data}')
"
```

**BoardDocs:**
```bash
python3 -c "
import httpx
# Replace BOARD_CODE with the path segment from the URL, e.g. 'mi/grand'
r = httpx.post('https://go.boarddocs.com/BOARD_CODE/Board.nsf/BD-GETMeetingsListForSEO')
import json; meetings = json.loads(r.text)
print(f'{len(meetings)} meetings')
# If 0, this is a PL site — no meeting data available
"
```

**BoardBook:**
```bash
python3 -c "
import httpx
from bs4 import BeautifulSoup
# Replace ORG_ID with the number from the URL
r = httpx.get('https://meetings.boardbook.org/Public/Organization/ORG_ID')
soup = BeautifulSoup(r.text, 'html.parser')
rows = soup.select('table tr')
print(f'{len(rows)} table rows (meetings)')
"
```

### Step 4 — Write the registry entry

Add to `registry/michigan.yaml` under the appropriate county section:

```yaml
- name: "Vergennes Charter Township Board of Trustees"
  org_slug: "vergennes-township-mi"        # kebab-case, unique, ends in state code
  place: "Vergennes Township"              # display name, no "Charter" unless official
  level: township                          # county | city | township | school
  platform: civicengage                   # from the table above
  platform_url: "https://www.vergennestownship.org/AgendaCenter"
  priority: 2                              # 1=high traffic, 2=medium, 3=rural/low volume
  notes: >
    CivicEngage AgendaCenter. Bodies: Township Board of Trustees, Planning Commission.
    Kent County, eastern corridor.
```

**Platform-specific `platform_url` format:**

| Platform | What goes in `platform_url` |
|---|---|
| `civicengage` | Full URL to the `/AgendaCenter` page |
| `civicclerk` | Full URL to the `*.portal.civicclerk.com/` portal |
| `civicweb` | Full URL to the `*.civicweb.net/Portal/` portal |
| `primegov` | Not needed — use `platform_id: SUBDOMAIN` instead |
| `boarddocs` | Full URL to `go.boarddocs.com/STATE/CODE/Board.nsf/Public` |
| `boardbook` | Full URL to `meetings.boardbook.org/Public/Organization/ID` |

### Step 5 — Test

```bash
python run.py --slug vergennes-township-mi
```

Expected output: a JSON array of assets. Spot-check that dates look right and URLs resolve to actual PDFs. If you get 0 assets, re-run with more debug output:

```bash
LOG_LEVEL=DEBUG python run.py --slug vergennes-township-mi 2>&1 | head -40
```

### Step 6 — Open a PR

Title: `registry: add Vergennes Charter Township`

Use the PR template — fill in the asset count and the command you used to test.

---

## Path B — Write a direct scraper

Use this when the government site has a custom CMS not covered by any platform scraper. This requires Python.

### When you need Path B

- The URL doesn't match any platform in the table above
- The platform scraper returns 0 for a known reason (e.g., Revize, static HTML, WordPress, Google Drive embeds)

### The interface

Every scraper must return `list[MeetingAsset]` from a `.scrape()` method. `MeetingAsset` is defined in `normalize/schema.py`:

```python
@dataclass
class MeetingAsset:
    org_slug: str          # matches registry entry
    body_name: str         # e.g. "Ada Township Planning Commission"
    place: str             # e.g. "Ada Township"
    state: str             # "mi"
    asset_type: str        # "agenda" | "minutes" | "packet" | "notice" | "document"
    meeting_date: Optional[date]
    title: str             # human-readable, e.g. "Ada Twp Planning Commission Agenda — 2026-03-17"
    url: str               # direct link to the document (PDF or page)
    source_url: str        # page the document was found on
    tags: List[str]        # leave empty — tagger.py fills this in
```

### Minimal scraper template

```python
# scrapers/direct/my_town.py
import logging
import httpx
from bs4 import BeautifulSoup
from datetime import date
from typing import Optional
from normalize.schema import MeetingAsset

log = logging.getLogger(__name__)

SOURCE_URL = "https://www.example.gov/meetings"

class MyTownScraper:

    ORG_SLUG  = "my-town-mi"
    BODY_NAME = "My Town Board of Trustees"
    PLACE     = "My Town"
    STATE     = "mi"

    def scrape(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[MeetingAsset]:
        resp = httpx.get(SOURCE_URL, timeout=20, follow_redirects=True)
        soup = BeautifulSoup(resp.text, "html.parser")
        assets = []

        for a in soup.find_all("a", href=True):
            href = a["href"]
            if not href.endswith(".pdf"):
                continue

            title    = a.get_text(strip=True)
            url      = href if href.startswith("http") else f"https://www.example.gov{href}"
            # Parse date from title or surrounding context
            meeting_date = None  # implement _parse_date(title)

            assets.append(MeetingAsset(
                org_slug=self.ORG_SLUG,
                body_name=self.BODY_NAME,
                place=self.PLACE,
                state=self.STATE,
                asset_type="minutes" if "minute" in title.lower() else "agenda",
                meeting_date=meeting_date,
                title=title or f"{self.BODY_NAME} Document",
                url=url,
                source_url=SOURCE_URL,
            ))

        log.info("%s: %d assets", self.ORG_SLUG, len(assets))
        return assets
```

### Register it

In `run.py`, add to `DIRECT_SCRAPERS`:

```python
"my_town": ("scrapers.direct.my_town", "MyTownScraper"),
```

And in `registry/michigan.yaml`:

```yaml
- name: "My Town Board of Trustees"
  org_slug: "my-town-mi"
  place: "My Town"
  level: township
  platform: direct
  scraper: my_town
  platform_url: "https://www.example.gov/meetings"
  priority: 2
  notes: >
    Custom CMS. Single listing page with direct PDF links.
```

### Reference implementations by complexity

| Scraper | Pattern | Use as template when... |
|---|---|---|
| `scrapers/direct/hastings_township.py` | Static HTML, direct PDF links | Simple site, PDFs listed on one page |
| `scrapers/direct/east_grand_rapids_public_schools.py` | Date strings + embedded Drive links | Documents linked from a formatted text list |
| `scrapers/direct/nelson_township.py` | Weebly static, year-grouped links | Simple archive page with year sections |
| `scrapers/direct/alpine_township.py` | Revize CMS, multi-page | Revize `/document_center/` sites |
| `scrapers/direct/ada_township.py` | Ameriscan DoD POST API | Any `documents-on-demand.com` site — copy and update subdomain + body map |
| `scrapers/direct/wyoming.py` | DNN AJAX, multi-category | Multi-body sites with a JS-driven category selector |

### Tips

- **Date parsing:** Government sites use inconsistent date formats. Write a small `_parse_date` helper that tries multiple formats. See any existing scraper for examples.
- **Multiple bodies:** If the page covers multiple boards (Planning Commission, ZBA, etc.), emit one `MeetingAsset` per document with the correct `body_name` for each. Infer body from filename prefix, heading, or section label.
- **Deduplication:** Use a `seen: set[str]` on URLs to avoid emitting the same document twice.
- **Pagination:** If the site has multiple pages or year tabs, loop until you've fetched all. Use `start_date`/`end_date` to skip records outside the requested range early.
- **Respect rate limits:** Add a small sleep between requests if fetching many individual document pages. The existing scrapers mostly avoid this by scraping listing pages rather than individual document pages.

---

## Platform-specific notes

### CivicEngage

The standard `civicengage` scraper handles server-side rendered AgendaCenter pages. Some municipalities use a JS-rendered SPA variant — if `python run.py` returns 0 for a known-active site, the site may be the SPA version (currently unsupported; see Walker city in the registry).

### CivicClerk (Granicus)

Tenant is extracted from the portal URL subdomain automatically. The API uses OData cursor pagination via `@odata.nextLink` — no configuration needed beyond the `platform_url`.

### CivicWeb (iCompass)

The scraper uses a walk-ID strategy starting from the most recent meeting and walking backwards. Works for all four current Kent County CivicWeb portals. Body name is inferred from PDF filenames.

### BoardDocs

Two products share the same domain:
- **BoardDocs Pro/LT** — returns meeting list from `BD-GETMeetingsListForSEO`; scraper works
- **BoardDocs PL** (Policy Library) — returns `[]` from `BD-GETMeetingsListForSEO`; no meeting data available via API

Run the verification query (Step 3) to determine which one a site uses before adding it.

### Ameriscan Documents-on-Demand

Sites use a POST search API with a body map keyed on filename prefixes (e.g. `tb-` = Township Board, `pc-` = Planning Commission). Copy `scrapers/direct/ada_township.py`, update the subdomain, and update the body map to match the target site's filename conventions.

---

## Testing checklist

Before opening a PR, confirm:

- [ ] `python run.py --slug your-org-slug` returns > 0 assets
- [ ] Assets have `meeting_date` set (not `null`) for at least 90% of records
- [ ] URLs in the output resolve to actual documents (spot-check 2–3)
- [ ] `body_name` values reflect the actual board names (not just the org name)
- [ ] No duplicate URLs in the output

```bash
# Check date coverage and sample output
python run.py --slug your-org-slug | python3 -c "
import json, sys
data = json.load(sys.stdin)
dated = [r for r in data if r.get('meeting_date')]
urls  = [r['url'] for r in data]
print(f'Total: {len(data)}, dated: {len(dated)} ({100*len(dated)//max(len(data),1)}%)')
print(f'Unique URLs: {len(set(urls))} / {len(urls)}')
print('Sample dates:', sorted(set(r[\"meeting_date\"] for r in dated))[-5:])
"
```

---

## Code conventions

- Scrapers return `list[MeetingAsset]` from a `.scrape(start_date=None, end_date=None)` method
- All dates are `datetime.date` objects internally, ISO strings in JSON output
- Do not set `tags` in scrapers — `tagger.py` handles this automatically after `.scrape()` returns
- Log at `INFO` level with asset count: `log.info("%s: %d assets", self.ORG_SLUG, len(assets))`
- Use `httpx` for HTTP (not `requests`); use `follow_redirects=True` by default
- Use `BeautifulSoup` with `"html.parser"` for HTML, `"xml"` for RSS/XML
- `org_slug` must be globally unique and end with the state code: `vergennes-township-mi`

---

## What's currently broken / needs help

See [ROADMAP.md](ROADMAP.md) for the full list of known gaps and next priorities.

Short version of things where a PR would be immediately merged:
- **Thrillshare folder traversal** (`scrapers/platforms/thrillshare.py`) — root cause is documented, fix is a known API change
- **Any of the 7 BoardDocs PL school districts** — each one publishes minutes on its own district website in an unstandardized format; each needs a direct scraper
- **Registry entries for unregistered Kent County townships** — Vergennes, Solon, Oakfield, Algoma Twp (already on CivicWeb), Paris, Courtland (CivicPlus/CivicEngage)

---

## Data license

All data produced by these scrapers is sourced from public government records. The scraper code is MIT licensed. The data itself is public government information and carries no additional license restriction.

When using this data, please credit the originating government body and link to the `source_url` included in each record.
