# OpenCommunity Scrapers — Claude Constitution

## Project in one sentence
Civic data pipeline that scrapes Michigan government meeting records (agendas, minutes, packets),
extracts NLP signals from PDFs, and publishes structured data + editorial reports for the
**debatable** local news brand.

---

## Working rules

### Probing / verification
- **NEVER use `curl` for probing.** Use the platform scrapers and registry run commands:
  - `python3 run.py --slug <slug>` — runs one scraper, prints record count
  - `python3 run.py --slug <slug> --start 2025-01-01` — with date window
  - `python3 -c "from scrapers.platforms.X import XScraper; ..."` — direct unit test
  - `python -m tools.search --segment-dir output/mi --query "..."` — search existing output
  - `python -m tools.report_anomaly --segment-dir output/mi` — check patterns
- HTTP exploration is done inside the scraper class itself (httpx + BeautifulSoup / json parse).
  If you need to inspect a URL structure, write a minimal test method in the scraper, run it, read the output.

### Code style
- Stdlib-first. httpx + BeautifulSoup for scraping. No requests. No playwright unless truly unavoidable.
- All scrapers expose a class with `.scrape(start_date, end_date) -> list[MeetingAsset]`.
- Return `[]` on failure; log the error; never raise from `.scrape()`.
- `MeetingAsset` lives in `normalize/schema.py` — always import from there.
- Tools in `tools/` must have stdlib-only dependencies.
- Reports output valid standalone HTML with inline CSS (no external CDN links).

### Registry (`registry/michigan.yaml`)
- Slug format: `{city-or-county-name}-{state-abbrev}` e.g. `ottawa-county-mi`
- Platform scrapers: `boarddocs`, `boardbook`, `civicengage`, `civicweb`, `civicclerk`,
  `thrillshare`, `revize`, `primegov`, `foxbright`, `html_board`, `granicus`
- Direct scrapers listed in `run.py:DIRECT_SCRAPERS` dict
- If platform_url is a best-guess (unverified), annotate with `# TODO verify`
- No `platform: unsupported` entries should exist — always find the real platform

### Commits
- Commit in logical units: one scraper per commit, or all tools in one batch.
- Don't commit generated `reports/` or `output/` — those are CI artifacts.
- Do commit `registry/michigan.yaml`, scraper source, and tool source.

### What NOT to do
- Don't add external dependencies to tools/ — stdlib only.
- Don't write walker/retry loops around live HTTP in tests — run the scraper once, read output.
- Don't check if `output/` exists before reading — assume a prior `run.py` pass populated it.
- Don't mock network calls — just run against live endpoints (low volume, civic data).

---

## Pipeline cheat-sheet

```
# Full run (all bodies)
python3 run.py --start 2025-01-01

# Single org
python3 run.py --slug cascade-township-mi

# PDF extraction (incremental)
python -m extract.pdf_extract --segment-dir output/mi \
    --since-days 30 --skip-existing --delay 1.0 \
    --max-pages 40 --global-max 200 \
    --checkpoint output/extract_checkpoint.json

# Export
python -m tools.export --segment-dir output/mi --output output/opencommunity --format both

# Reports
python -m tools.dashboard --segment-dir output/mi --output reports/dashboard.html
python -m tools.report_transparency --segment-dir output/mi --format text
python -m tools.report_anomaly --segment-dir output/mi
python -m tools.foia --segment-dir output/mi --format html --output reports/foia.html
```

---

## Current coverage (2026-04-01 end of session)

- **202 registered MI bodies, 0 unsupported** — all have active scrapers
- **21 OH bodies** (registry/ohio.yaml), **15 IN bodies** (registry/indiana.yaml) — never run
- **36 Michigan counties** represented; all entries have `county:` field for DuckDB filtering
- **173 tests**, all passing in ~2s. No network calls.
- `MeetingAsset.county` field added — propagated from registry through run.py → to_dict() → DuckDB/Parquet export
- Kent County: fully covered (40+ bodies including Walker city CivicWeb, all 7 BoardDocs PL schools)
- Ottawa County: 12+ confirmed. 4 newly added (URL unverified): spring-lake-, jamestown-, hudsonville-, holland-charter-township-mi
- Barry County: fully covered including Hastings Area Schools (Thrillshare)
- West MI expansion: Muskegon, Allegan, Grand Traverse counties added
- SE Michigan: Macomb, Wayne suburbs, Oakland, Washtenaw, Livingston counties added
- Up North: Leelanau, Benzie, Manistee, Charlevoix, Emmet, Antrim counties added
- Officials data: 8 bodies have `officials/mi/*.yaml`
- Direct scrapers (29): allegan_county, ionia_county, newaygo_county, muskegon_city all wired

### Legistar cities (TODO verify client slugs)
- lansing-mi, flint-mi, kalamazoo-mi, saginaw-mi, bay-city-mi, dearborn-mi
- pontiac-mi, southfield-mi (Oakland County)
- Confirmed: detroit-mi (detroitmi), ann-arbor-mi (a2gov), columbus-oh (columbus)

### Known 0-asset issue
- ionia-mi — CivicEngage category-following fix applied; needs live test to confirm

### Never run
- All SE Michigan additions, Up North additions, OH + IN registries

---

## Platform scraper reference

| Platform key   | File                              | Used for |
|---|---|---|
| `boarddocs`    | scrapers/platforms/boarddocs.py   | BoardDocs LT school boards |
| `boardbook`    | scrapers/platforms/boardbook.py   | BoardBook Premier school boards |
| `civicengage`  | scrapers/platforms/civicengage.py | CivicEngage AgendaCenter (server-side) |
| `civicweb`     | scrapers/platforms/civicweb.py    | CivicWeb/iCompass portal |
| `civicclerk`   | scrapers/platforms/civicclerk.py  | Granicus CivicClerk OData API |
| `thrillshare`  | scrapers/platforms/thrillshare.py | Apptegy/Thrillshare school CMS |
| `foxbright`    | scrapers/platforms/foxbright.py   | Foxbright CMS (fxbrt.com CDN) |
| `html_board`   | scrapers/platforms/html_board.py  | Generic static HTML board pages |
| `primegov`     | scrapers/platforms/primegov.py    | PrimeGov (Grand Rapids, auth needed) |
| `granicus`     | scrapers/platforms/granicus.py    | Classic Granicus RSS/MetaViewer |
| `revize`       | scrapers/platforms/revize.py      | Revize CMS municipalities |
| `documents_on_demand` | scrapers/platforms/documents_on_demand.py | Ameriscan DoD (used via direct wrappers) |

---

## Open TODOs (priority order)

1. **Verify Legistar client slugs** — lansing-mi, flint-mi, kalamazoo-mi, saginaw-mi, bay-city-mi,
   dearborn-mi, pontiac-mi, southfield-mi are TODO verify. Run `python3 run.py --slug <slug>` to
   confirm the Legistar API responds. Client slug is extracted from platform_url automatically.

2. **Verify 4 new Ottawa County URLs** — spring-lake-township-mi, jamestown-township-mi,
   hudsonville-mi, holland-charter-township-mi all have `# TODO verify` on platform_url.
   Run `python3 run.py --slug <slug>` for each; fix any that return 0.

3. **Debug ionia-mi 0-asset issue** — cityofionia.org/agendacenter is confirmed live CivicEngage
   (HTTP 200) but the scraper returns 0 records. The `_follow_categories()` fix was added to the
   scraper; test it: `python3 run.py --slug ionia-mi`.

4. **Run Ohio + Indiana first time** — `make scrape-oh`, `make scrape-in` to confirm which of
   the 21 OH and 15 IN bodies return records.

5. **Webhook secret** — `secrets.DEBATABLE_WEBHOOK_URL` must be set in GitHub repo settings
   for the notify step to fire. The workflow step is live; just needs the secret added.

6. **Grand Rapids city** — PrimeGov with auth/JS. Lower priority (in registry, 0 records).
   Investigate the PrimeGov API version used vs grandrapidscity.gov endpoint.

7. **Zeeland Charter Township body map** — DoD subdomain confirmed working, but filename
   prefixes for Planning Commission / ZBA unknown. Run once and check body_name output.

8. **Vote attribution** — connect extracted vote records to named officials across time.
   Officials data exists for 8 bodies; needs a join on org_slug + body_name + date range.

---

## Key file locations

| Purpose | Path |
|---|---|
| Main runner | `run.py` |
| Registry | `registry/michigan.yaml` |
| Platform scrapers | `scrapers/platforms/` |
| Direct scrapers | `scrapers/direct/` |
| PDF extraction | `extract/pdf_extract.py` |
| Editorial tools | `tools/` |
| Scrape output | `output/mi/{level}/{slug}/meetings.json` |
| Reports | `reports/*.html` (gitignored, CI artifact) |
| Workflow | `.github/workflows/scrape.yml` |
| Webhook | `secrets.DEBATABLE_WEBHOOK_URL` in GitHub repo settings |
