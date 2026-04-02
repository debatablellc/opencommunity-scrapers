# Contributing to OpenCommunity Scrapers

OpenCommunity tracks 88+ Michigan government bodies — county commissions, city councils, townships, school boards — and makes their meeting records searchable for civic accountability journalism. Every new entry makes the dataset more complete and helps voters stay informed heading into the 2026 midterm elections.

**The platform scrapers are state-agnostic.** `registry/ohio.yaml` is already in the repo. Adding Indiana, Illinois, or any other state requires only a new YAML file — all the scraper code reuses verbatim. See [Path C: Adding a new state](#path-c-adding-a-new-state) below.

You don't need to be an experienced developer to contribute. The most common contribution is a short YAML entry that takes about 10 minutes.

**Two ways to contribute, ordered by difficulty:**

1. **Easy — Add a locality to the registry.** If the government body uses a supported platform (CivicEngage, BoardDocs, BoardBook, CivicWeb, CivicClerk, PrimeGov), no code is required.
2. **Advanced — Write or fix a scraper.** If the community uses a custom CMS or a platform we don't yet support, you'll write a new Python scraper module.

---

## Table of Contents

1. [Quick start](#1-quick-start)
2. [Adding a locality (easy path)](#2-adding-a-locality-easy-path)
   - [Find the platform](#2a-find-the-platform)
   - [Write the YAML entry](#2b-write-the-yaml-entry)
   - [Test it](#2c-test-it)
   - [Submit a pull request](#2d-submit-a-pull-request)
3. [Registry fields reference](#3-registry-fields-reference)
4. [Naming conventions](#4-naming-conventions)
5. [High-priority localities still needed](#5-high-priority-localities-still-needed)
6. [Writing a new platform scraper (advanced)](#6-writing-a-new-platform-scraper-advanced)
7. [Code style and quality](#7-code-style-and-quality)
8. [PR checklist](#8-pr-checklist)
9. [Path C: Adding a new state](#path-c-adding-a-new-state)
10. [Getting help](#9-getting-help)

---

## 1. Quick start

```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install httpx beautifulsoup4 pyyaml

# Run all scrapers (last 30 days)
python3 run.py --segment-dir output/mi --start $(date -d '30 days ago' +%Y-%m-%d)

# Run a single body by slug
python3 run.py --slug kent-county-mi --segment-dir output/mi
```

---

## 2. Adding a locality (easy path)

### 2a. Find the platform

Go to the government body's website and find their meeting agendas or minutes page. Look at the URL and match it against the table below:

| URL pattern | Platform | Status |
|---|---|---|
| `yourtown.gov/AgendaCenter` | CivicEngage | Supported |
| `go.boarddocs.com/mi/XXXX/Board.nsf/Public` | BoardDocs | Supported |
| `meetings.boardbook.org/Public/Organization/NNNN` | BoardBook | Supported |
| `TENANT.portal.civicclerk.com` | CivicClerk / Granicus | Supported |
| `yourtown.civicweb.net/Portal/` | CivicWeb / iCompass | Supported |
| `{client}.legistar.com/Calendar.aspx` | Legistar / Granicus | Supported |
| `yourdistrict.primegov.com` | PrimeGov | Supported |
| `fxbrt.com` CDN links / Foxbright CMS district site | Foxbright | Supported |
| `subdomain.granicus.com/ViewPublisher.php?view_id=N` | Granicus (classic) | Supported |
| Custom CMS with static PDF links | Direct scraper | Needs custom code (see section 6) |
| JavaScript single-page app | SPA | Not yet supported |

If you're not sure which platform a site uses, open a GitHub issue (see [Getting help](#9-getting-help)) and someone can help identify it.

### 2b. Write the YAML entry

Open `registry/michigan.yaml` and add your entry in the appropriate section (entries are grouped by county). Here are complete examples for each supported platform.

**CivicEngage** (most common for cities and counties):

```yaml
- name: "City of Yourtown City Council"
  org_slug: "yourtown-mi"
  place: "Yourtown"
  level: city                        # county | city | township | school
  platform: civicengage
  platform_url: "https://www.yourtown.gov/AgendaCenter"
  priority: 2                        # 1=high traffic, 2=medium, 3=rural/low volume
  notes: >
    Brief description of the body and what's notable about it.
```

**BoardDocs** (common for school districts): find the board code in the URL — it's the `mi/XXXX` segment in `go.boarddocs.com/mi/XXXX/Board.nsf/...`:

```yaml
- name: "Yourtown School District Board of Education"
  org_slug: "yourtown-schools-mi"
  place: "Yourtown"
  level: school
  platform: boarddocs
  platform_url: "https://go.boarddocs.com/mi/yourtown/Board.nsf/Public"
  priority: 2
  notes: >
    BoardDocs. Board code: mi/yourtown.
```

**BoardBook** (school districts and some municipalities): the org ID is the number at the end of the URL — `meetings.boardbook.org/Public/Organization/NNNN`:

```yaml
- name: "Yourtown Community Schools Board of Education"
  org_slug: "yourtown-community-schools-mi"
  place: "Yourtown"
  level: school
  platform: boardbook
  platform_url: "https://meetings.boardbook.org/Public/Organization/1234"
  priority: 2
  notes: >
    BoardBook Premier. Organization ID: 1234.
```

**CivicWeb / iCompass** (townships and some cities): the `platform_url` is the portal base:

```yaml
- name: "Yourtown Township"
  org_slug: "yourtown-township-mi"
  place: "Yourtown Township"
  level: township
  platform: civicweb
  platform_url: "https://yourtown.civicweb.net/Portal/"
  priority: 2
  notes: >
    CivicWeb portal. Bodies: Township Board, Planning Commission, ZBA.
```

**Foxbright** (Kent County school districts and some municipalities): used by several West Michigan school districts that host documents on the Foxbright CDN (`fxbrt.com`). The `platform_url` is the board or minutes page on the district's own site:

```yaml
- name: "Yourtown Public Schools Board of Education"
  org_slug: "yourtown-public-schools-mi"
  place: "Yourtown"
  level: school
  platform: foxbright
  platform_url: "https://www.yourtownps.org/board/minutes"
  priority: 2
  notes: >
    Foxbright CMS. Board minutes and agendas linked from district site; PDFs hosted on fxbrt.com CDN.
```

**Legistar** (major cities using Granicus Legistar — Detroit, Ann Arbor, Lansing, Flint, Columbus, Chicago, and hundreds more): the client slug is the subdomain of `{client}.legistar.com`. Set `platform_url` to the city's Legistar calendar page:

```yaml
- name: "Yourtown City Council"
  org_slug: "yourtown-mi"
  place: "Yourtown"
  level: city
  platform: legistar
  platform_url: "https://yourtown.legistar.com/Calendar.aspx"
  priority: 1
  notes: >
    Legistar. Client slug: yourtown. Covers City Council, Planning Commission,
    ZBA, and any other body in the Legistar instance.
```

To find whether a city uses Legistar, visit `{cityname}.legistar.com` — if it resolves to a calendar page, it's Legistar.

**Granicus (classic)** (counties and cities using the older Granicus RSS/MetaViewer portal):

```yaml
- name: "Yourtown City Commission"
  org_slug: "yourtown-city-mi"
  place: "Yourtown"
  level: city
  platform: granicus
  platform_url: "https://yourtown.granicus.com/ViewPublisher.php?view_id=2"
  priority: 2
  notes: >
    Classic Granicus RSS feed. view_id=2.
```

### 2c. Test it

Run the scraper against your new entry and inspect the output:

```bash
python3 run.py --slug yourtown-mi --segment-dir output/test
cat output/test/{level}/yourtown-mi/meetings.json | python3 -m json.tool | head -40
```

Replace `{level}` with the actual level value (`city`, `township`, `county`, or `school`).

Before submitting, confirm:

- More than 0 records are returned.
- Dates look reasonable (not all `null`, not clustered in the distant past).
- At least one `url` value resolves to a real document when you open it in a browser.

### 2d. Submit a pull request

1. Fork the repository on GitHub.
2. Add your entry to `registry/michigan.yaml`.
3. Run the test command above and confirm it works.
4. Open a pull request with a descriptive title:
   - `Add Yourtown City (CivicEngage)`
   - `Add [County] County (BoardDocs)`
   - `Add Yourtown Township (CivicWeb)`

---

## 3. Registry fields reference

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | Yes | Full display name of the governing body, e.g. `"City of East Grand Rapids City Commission"` |
| `org_slug` | string | Yes | Unique kebab-case identifier used as the directory name and database key, e.g. `east-grand-rapids-mi` |
| `place` | string | Yes | City or county name as it appears in Michigan government records, e.g. `"East Grand Rapids"` |
| `level` | string | Yes | One of: `county`, `city`, `township`, `school` |
| `platform` | string | Yes | One of: `civicengage`, `boarddocs`, `boardbook`, `civicweb`, `civicclerk`, `legistar`, `primegov`, `direct` |
| `scraper` | string | Direct only | Module name under `scrapers/direct/`, e.g. `kent_county`. Required when `platform: direct`. |
| `platform_id` | string | PrimeGov only | Subdomain for PrimeGov, e.g. `grandrapidscity` for `grandrapidscity.primegov.com` |
| `platform_url` | string | Most platforms | Full URL to the agenda center or portal. Required for CivicEngage, BoardDocs, BoardBook, CivicWeb, and CivicClerk. |
| `priority` | integer | Yes | `1` = high-traffic or politically significant, `2` = medium, `3` = rural or low-volume |
| `notes` | string | No | Free-text context for future contributors: platform quirks, boards covered, what makes this community newsworthy |

---

## 4. Naming conventions

**`org_slug`**
- Lowercase kebab-case only — no underscores, no uppercase letters.
- Always end with the two-letter state abbreviation: `-mi` for Michigan, `-oh` for Ohio, `-in` for Indiana, etc.
- Must be unique across the entire registry — check existing entries before choosing one.
- For school districts: `rockford-public-schools-mi`.
- For road commissions: `kent-county-road-commission-mi`.

**`place`**
- Use the community name as it appears in official Michigan government records and census data.
- For townships, include "Township": `"Cascade Township"`, not `"Cascade"`.
- For counties, include "County": `"Kent County"`.

**`level`**
- `county` — county boards of commissioners and county-level agencies.
- `city` — incorporated cities and charter cities.
- `township` — charter and general law townships. Michigan has both cities and townships, and many communities are townships rather than cities. Getting this right matters.
- `school` — K–12 school districts and regional educational service agencies (RESAs).

The `level` value controls the output directory path (`output/mi/township/...` vs `output/mi/city/...`) and is used as a filter by journalists searching the data.

---

## 5. High-priority localities still needed

The following communities should be in the registry but aren't yet. If you can verify the platform URL and confirm the scraper returns records, a PR would be very welcome.

| Community | County | Suspected platform | Notes |
|---|---|---|---|
| City of Hudsonville | Ottawa | CivicEngage or BoardBook | Check `hudsonville.org` |
| Holland Charter Township | Ottawa | CivicEngage | Check `hollandtwp.org` |
| City of Holland | Ottawa | Unknown | High-value lakeshore city |
| City of Coopersville | Ottawa | Unknown | Check `cityofcoopersville.com` |
| City of Zeeland | Ottawa | Unknown | Growing Ottawa County suburb |
| City of Grand Haven | Ottawa | Unknown | Active waterfront and energy development |
| Spring Lake Township | Ottawa | CivicEngage or html_board | Next Ottawa County expansion priority |
| Georgetown Township | Ottawa | CivicEngage | ~35K population, high-growth corridor |
| Jamestown Township | Ottawa | CivicEngage | Ottawa County |
| Saugatuck Township | Allegan | Unknown | Coastal zoning; short-term rental and development disputes |
| City of Allegan | Allegan | Unknown | Check `cityofallegan.net` |
| City of Muskegon | Muskegon | Unknown | Regional hub; major waterfront redevelopment activity |
| Lakeshore School District | Ottawa / Muskegon | BoardDocs | Multiple districts; verify board code |
| City of Midland | Midland | Unknown | Dow Chemical adjacent; active environmental permitting |
| Traverse City Commission | Grand Traverse | Unknown | Northern Michigan hub; heavy housing and tourism pressure |
| Marquette City Commission | Marquette | Unknown | Upper Peninsula's largest city; broadband infrastructure |
| East Lansing City Council | Ingham | Unknown | University adjacent; housing and development policy |

---

## 6. Writing a new platform scraper (advanced)

This section is for contributors who want to add support for a government website that doesn't match any existing platform.

### 6a. File location

- **Reusable platform scrapers** (a CMS used by multiple communities across the state): `scrapers/platforms/yourplatform.py`
- **One-off scrapers** (a single community with a unique or uncommon site): `scrapers/direct/your_community.py`

When in doubt, start with `scrapers/direct/`. If you later find other communities use the same CMS, the logic can be promoted to `scrapers/platforms/`.

### 6b. The scraper interface

Every scraper must implement this interface:

```python
from __future__ import annotations
import logging
from normalize.schema import MeetingAsset

log = logging.getLogger(__name__)


class YourCommunityScraper:
    """
    Scraper for Yourtown's custom CMS.

    URL pattern: https://yourtown.gov/meetings/
    Quirks: PDFs are served from a separate CDN at cdn.yourtown.gov.
    """

    def scrape(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[MeetingAsset]:
        """Return all discoverable meeting assets within the optional date range."""
        ...

    def close(self) -> None:
        """Clean up any open HTTP sessions or resources."""
        ...
```

The `start_date` and `end_date` parameters are ISO-format strings (`"2026-01-01"`). Both are optional — scrapers should return all available records when neither is provided, and filter by date when they are.

### 6c. MeetingAsset schema

Every document you discover should be returned as a `MeetingAsset`. Import it from:

```python
from normalize.schema import MeetingAsset
```

| Field | Type | Description |
|---|---|---|
| `org_slug` | `str` | The registry `org_slug` for this community, e.g. `"cascade-township-mi"` |
| `body_name` | `str` | The name of the specific board or committee, e.g. `"Planning Commission"` |
| `place` | `str` | Community name, e.g. `"Cascade Township"` |
| `state` | `str` | Defaults to `"mi"` |
| `asset_type` | `str` | One of: `"agenda"`, `"minutes"`, `"notice"`, `"packet"`, `"unknown"` |
| `meeting_date` | `date \| None` | Date of the meeting as a `datetime.date` object |
| `title` | `str` | Human-readable title, e.g. `"Planning Commission Agenda 2026-02-10"` |
| `url` | `str` | Direct URL to the document (PDF or other file) |
| `source_url` | `str` | URL of the page the document was found on |
| `tags` | `list[str]` | Leave as `[]` — the tagger in `normalize/tagger.py` fills this in automatically |

A minimal example:

```python
from datetime import date
from normalize.schema import MeetingAsset

asset = MeetingAsset(
    org_slug="yourtown-mi",
    body_name="City Council",
    place="Yourtown",
    asset_type="agenda",
    meeting_date=date(2026, 2, 10),
    title="City Council Agenda 2026-02-10",
    url="https://yourtown.gov/docs/agenda-2026-02-10.pdf",
    source_url="https://yourtown.gov/meetings/",
)
```

### 6d. Register in run.py

After writing your scraper, add it to the appropriate dictionary near the top of `run.py`.

For a **direct (one-off) scraper**, add to `DIRECT_SCRAPERS`:

```python
DIRECT_SCRAPERS = {
    # ... existing entries ...
    "your_community": ("scrapers.direct.your_community", "YourCommunityScraper"),
}
```

For a **reusable platform scraper**, add to `PLATFORM_SCRAPERS`:

```python
PLATFORM_SCRAPERS = {
    # ... existing entries ...
    "yourplatform": ("scrapers.platforms.yourplatform", "YourPlatformScraper"),
}
```

Then add the corresponding entry in `registry/michigan.yaml`. For direct scrapers, set `platform: direct` and include a `scraper:` field whose value matches the key you added to `DIRECT_SCRAPERS`.

### 6e. Test it

```bash
# Run your new scraper
python3 run.py --slug yourtown-mi --segment-dir output/test

# Inspect the output
cat output/test/city/yourtown-mi/meetings.json | python3 -m json.tool | head -40
```

Good output looks like this:

```json
[
  {
    "org_slug": "yourtown-mi",
    "body_name": "City Council",
    "place": "Yourtown",
    "state": "mi",
    "asset_type": "agenda",
    "meeting_date": "2026-02-10",
    "title": "City Council Agenda 2026-02-10",
    "url": "https://yourtown.gov/docs/agenda-2026-02-10.pdf",
    "scraped_at": "2026-03-15T12:00:00",
    "source_url": "https://yourtown.gov/meetings/",
    "tags": []
  }
]
```

Check that `meeting_date` is not `null` for recent records, that `url` values open in a browser, and that `asset_type` is classified correctly.

---

## 7. Code style and quality

- **Python version:** 3.9+. Every file must start with `from __future__ import annotations`.
- **Type annotations:** Annotate all function signatures. The return type of `scrape()` is always `list[MeetingAsset]`.
- **HTTP:** Use `httpx` for all HTTP requests. Do not use `requests`, `urllib`, or browser automation tools.
- **HTML parsing:** Use `BeautifulSoup` (`bs4`). No scraper frameworks — no Scrapy, Selenium, or Playwright.
- **Logging:** Use `log = logging.getLogger(__name__)` at the top of each module. Use `log.info`, `log.warning`, and `log.debug`. Do not use `print()`.
- **Error handling:** Catch HTTP errors with a `log.warning(...)` call, then return `[]`. A network failure in one scraper should never crash the full run.
- **File docstring:** Every scraper file must start with a module-level docstring explaining the platform, the URL patterns it handles, and any notable quirks:

```python
"""
scrapers/direct/your_community.py
----------------------------------
Scraper for Yourtown's Revize CMS document center.

URL pattern: https://yourtown.gov/document_center/
Quirks: All PDFs are served from a CDN subdomain. The listing page is
paginated in groups of 50. Date format in the HTML is M/D/YYYY.
"""
from __future__ import annotations
...
```

---

## 8. PR checklist

Copy and paste this into your pull request description:

```
## Checklist

### Registry entry
- [ ] `platform_url` loads in a browser and shows meeting documents
- [ ] URL pattern matches a supported platform (or I've written a custom scraper)
- [ ] `org_slug` is unique — checked against existing entries in michigan.yaml
- [ ] `level` is correct (`county`, `city`, `township`, or `school`)
- [ ] `place` matches how the community appears in Michigan government records
- [ ] `priority` is set (1 / 2 / 3)
- [ ] `notes` field includes anything useful for future contributors

### Testing
- [ ] Ran `python3 run.py --slug <org_slug> --segment-dir output/test`
- [ ] Output contains > 0 records
- [ ] `meeting_date` values look reasonable (not all null, not all ancient)
- [ ] At least one `url` resolves to a real document in a browser

### New scrapers only
- [ ] File placed in `scrapers/platforms/` (reusable) or `scrapers/direct/` (one-off)
- [ ] File begins with `from __future__ import annotations`
- [ ] File has a module docstring describing the platform and URL patterns
- [ ] Scraper registered in `run.py` under `PLATFORM_SCRAPERS` or `DIRECT_SCRAPERS`
- [ ] `scrape()` returns `list[MeetingAsset]`
- [ ] HTTP errors are caught, logged with `log.warning`, and return `[]`
- [ ] No `print()` statements — uses `logging` throughout
- [ ] Uses `httpx` for HTTP and `BeautifulSoup` for HTML parsing
```

---

## Path C: Adding a new state

The platform scrapers are completely state-agnostic. All of the Michigan-specific knowledge
lives in `registry/michigan.yaml`. Adding Ohio, Indiana, or Illinois requires three steps:

### Step 1 — Create a state registry

Copy the structure from `registry/michigan.yaml` or `registry/ohio.yaml`. Each entry needs a
`state: oh` (or `in`, `il`, etc.) field so that `MeetingAsset` records are tagged correctly:

```yaml
- name: "Dublin City Council"
  org_slug: "dublin-oh"
  place: "Dublin"
  state: oh                        # ← required for non-Michigan states
  level: city
  platform: civicengage
  platform_url: "https://dublinohiousa.gov/AgendaCenter"  # TODO verify
  priority: 1
```

Slug format: `{city-name}-{state-abbrev}` — e.g. `dublin-oh`, `fort-wayne-in`.

### Step 2 — Run against the new registry

```bash
python3 run.py --registry registry/ohio.yaml --segment-dir output/oh --start 2025-01-01
# Or with make:
make scrape-oh
```

No changes to `run.py` or any scraper are required.

### Step 3 — Verify and fix URLs

Every entry added without verification should be annotated `# TODO verify`. After running,
check which entries returned 0 records and investigate:

```bash
# Run a single body and check record count
python3 run.py --registry registry/ohio.yaml --slug dublin-oh --segment-dir output/oh
cat output/oh/city/dublin-oh/meetings.json | python3 -m json.tool | head -20
```

---

## 9. Getting help

If you've found a community that should be covered but aren't sure how to add it, open a GitHub issue with the label **`locality request`**. Include the community name, county, and a link to their meetings or agendas page. Someone on the project will help identify the platform and figure out whether a new scraper is needed.

For questions about the codebase or how something works, open an issue with the label **`question`**.
