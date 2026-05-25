# Development Guide

Quick reference for working on the scrapers, tools, and registry.

---

## Adding a new government body

**Step 1 — Identify the platform**

```bash
python tools/probe.py https://www.vergennestownship.org
```

The probe tool fetches the site, identifies the CMS platform, confirms the
right endpoint URL, and prints a ready-to-paste YAML entry.

**Step 2 — Add to the registry**

Open `registry/{state}.yaml` and add the entry probe.py suggested. Fill in
name, org_slug, place, state, level:

```yaml
- name: "Vergennes Charter Township Board"
  org_slug: "vergennes-township-mi"
  place: "Vergennes Township"
  state: mi
  level: township
  platform: civicengage
  platform_url: "https://www.vergennestownship.org/AgendaCenter"
  priority: 2
```

Slug format: `{place-name}-{state}` — lowercase, hyphens, no spaces.

**Step 3 — Verify**

```bash
python run.py --slug vergennes-township-mi
cat output/mi/township/vergennes-township-mi/meetings.json | python -m json.tool | head -40
```

Non-zero record count = working. Open a PR.

---

## Fixing a broken scraper

A scraper returning 0 records usually means the site changed its HTML structure
or moved the agenda page. Probe it fresh:

```bash
python tools/probe.py <platform_url from registry>
```

This makes a live request and shows what the page returns now — HTTP status,
platform signals, whether documents are still linkable. If the structure changed,
look at the relevant `opencommunity/scrapers/platforms/{platform}.py` and update
the selectors to match what probe.py is seeing.

For a direct scraper (`opencommunity/scrapers/direct/{name}.py`), run it
directly to isolate the failure:

```bash
python -c "
from opencommunity.scrapers.direct.cascade_township import CascadeTownshipScraper
from datetime import date
s = CascadeTownshipScraper({'org_slug': 'cascade-township-mi', 'place': 'Cascade Township'})
records = s.scrape(date(2026, 1, 1), date.today())
print(len(records), 'records')
for r in records[:3]:
    print(r)
"
```

---

## Adding a new state

1. Create `registry/{state}.yaml` — copy the structure from `registry/mi.yaml`
2. Set `state: xx` on every entry
3. Run: `python run.py --registry registry/{state}.yaml --segment-dir output/{state}`
4. Most bodies will use existing platform scrapers — no new code needed

---

## Platform scrapers

| Key | File | Covers |
|-----|------|--------|
| `legistar` | `scrapers/platforms/legistar.py` | 500+ cities (Detroit, Ann Arbor, NYC, Chicago...) |
| `civicengage` | `scrapers/platforms/civicengage.py` | 3,000+ municipalities |
| `boarddocs` | `scrapers/platforms/boarddocs.py` | 10,000+ school boards |
| `boardbook` | `scrapers/platforms/boardbook.py` | School boards, regional agencies |
| `civicweb` | `scrapers/platforms/civicweb.py` | Townships, mid-size cities |
| `civicclerk` | `scrapers/platforms/civicclerk.py` | County commissions |
| `granicus` | `scrapers/platforms/granicus.py` | Legacy Granicus installs |
| `primegov` | `scrapers/platforms/primegov.py` | Grand Rapids and others |
| `foxbright` | `scrapers/platforms/foxbright.py` | West Michigan school districts |
| `revize` | `scrapers/platforms/revize.py` | Kent County municipalities |
| `documents_on_demand` | `scrapers/platforms/documents_on_demand.py` | Ameriscan townships |
| `html_board` | `scrapers/platforms/html_board.py` | Generic static HTML pages |

---

## Adding a new platform scraper

Every platform scraper is a class with one method:

```python
class MyScraper:
    def __init__(self, entry: dict): ...

    def scrape(self, start_date: date, end_date: date) -> list[MeetingAsset]:
        # Fetch the platform, return [] on failure (never raise)
        ...
```

Import `MeetingAsset` from `opencommunity.schema`. Register the new platform
key in `run.py:PLATFORM_SCRAPERS`. See `civicengage.py` for a well-commented
example.

---

## Adding a new extractor

Each extractor in `opencommunity/extract/extractors/` extracts one signal
type from PDF text:

```python
class MyExtractor:
    def extract(self, text: str) -> list[dict]:
        ...
```

Add it to `opencommunity/extract/extractors/__init__.py` and wire it into
`opencommunity/extract/pdf_extract.py`.

---

## Running the tests

```bash
python -m pytest t/ -v
# ~150 tests, ~2 seconds, no network calls
```

Tests cover schema, taggers, extractors, and platform scrapers using fixture
HTML. No live HTTP calls in tests.

---

## Tools reference

| Tool | What it does |
|------|-------------|
| `tools/probe.py` | Identify platform from URL, confirm endpoint, generate YAML entry |
| `tools/oc.py` | Interactive data explorer CLI (`oc search`, `oc stats`, `oc bodies`) |
| `tools/alert.py` | New-item detection against a checkpoint; upcoming meeting reminders |
| `tools/export.py` | Export to DuckDB + Parquet |
| `tools/dashboard.py` | Coverage and activity dashboard HTML |
| `tools/search.py` | Full-text search across all scraped records |
| `tools/report_transparency.py` | Transparency scorecard (who's publishing minutes on time) |
| `tools/report_anomaly.py` | Detect double meetings, silences, topic spikes |
| `tools/report_calendar.py` | Upcoming meetings calendar + iCal feed |
| `tools/report_votes.py` | Split votes and dissent tracker |
| `tools/report_money.py` | Dollar amounts approved per body |
| `tools/report_beat.py` | Reporter's beat sheet per topic |
| `tools/foia.py` | Generate FOIA letters for non-compliant bodies |
| `tools/feed.py` | Activity feed (RSS, JSON, text) with topic filtering |

---

## Schema

`MeetingAsset` is the core output type (defined in `opencommunity/schema.py`):

```
org_slug, body_name, place, state, county, level,
meeting_date, asset_type, title, url,
tags, scraped_at, source_platform
```

After PDF extraction, records gain: `vote_records`, `dollar_amounts`,
`case_numbers`, `public_comments`, `attendees`, `agenda_items`.

---

## Code style

- stdlib-first; `httpx` + `BeautifulSoup` for scraping; no `requests`
- Return `[]` on failure; log the error; never raise from `.scrape()`
- Tools in `tools/` use only packages already in `requirements.txt`
- Scrapers must work with no side effects — no writes, no state
