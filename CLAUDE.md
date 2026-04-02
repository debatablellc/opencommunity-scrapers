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

## Current coverage (2026-04-02, updated session)

- **202 registered MI bodies, 0 unsupported** — all have active scrapers
- **22 OH bodies** (registry/ohio.yaml) — run complete: verified stow (212), centerville (42),
  beavercreek (37), dublin (157), hilliard (364), gahanna (500), strongsville (15), north-royalton (17)
- **15 IN bodies** (registry/indiana.yaml) — run complete: verified noblesville (54)
- **176 tests**, all passing in ~2s. No network calls.
- **OH TODO verify count: 2** (westerville bot-blocked; mason JS/WP File Base)
- **IN TODO verify count: ~12** (most CivicEngage 404s need correct paths; carmel JS-rendered)
- ionia-mi body_name bug **fixed** — h2 date headings now fall back to default_body (was returning "Oct7, 2024" as body name)
- docs/project-overview.tex updated: 239 bodies, OH+IN coverage, April 2026, county field added
- `MeetingAsset.county` field added — propagated from registry through run.py → to_dict() → DuckDB/Parquet export
- Kent County: fully covered (40+ bodies including Walker city CivicWeb, all 7 BoardDocs PL schools)
- Ottawa County: 16 confirmed. spring-lake- (47), jamestown- (1,271), hudsonville- (4), holland-charter-township-mi (21) — all verified and working
- Barry County: fully covered including Hastings Area Schools (Thrillshare)
- West MI expansion: Muskegon, Allegan, Grand Traverse counties added
- SE Michigan: Macomb, Wayne suburbs, Oakland, Washtenaw, Livingston counties added
- Up North: Leelanau, Benzie, Manistee, Charlevoix, Emmet, Antrim counties added
- Officials data: 8 bodies have `officials/mi/*.yaml`

### Legistar status
- **Confirmed working**: ann-arbor-mi (a2gov, 945 assets), detroit-mi (detroit, 466 historical 2013-2017), columbus-oh (columbus, 284 assets), gahanna-oh (gahanna, 500 assets)
- **API disabled** (portal live, LegistarConnectionString not configured): lansing, flint, kalamazoo, saginaw, bay-city, dearborn, pontiac, southfield, oakland-county, cleveland-oh, cincinnati-oh, akron-oh, indianapolis-in, south-bend-in, fort-wayne-in
- Legistar API returns 500 "LegistarConnectionString not set up" for disabled clients — not a slug issue

### run.py enhancements (2026-04-02)
- `scrape_start` per-registry-entry override: set in YAML to override default "last 2 years" window
- `legistar_client` per-registry-entry override: takes priority over URL-extracted slug
- `county` field propagated from registry to all assets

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

1. **Fix remaining IN body URLs** — Most IN CivicEngage bodies have wrong AgendaCenter paths.
   Known failures: marion-county-in (indy.gov 404), lake-county-in (lakecountyin.gov 404),
   hammond-in (gohammond.com 404), gary-in (DNS fail), st-joseph-county-in (403),
   fishers-in (custom WP site, html_board returning 0). Also: carmel-in is JS-rendered.
   BoardDocs codes for IN schools (ips, ccs, fwcs) all 404 — need correct codes.

2. **~~ionia-mi body_name cleanup~~** DONE — Fixed in CivicEngage scraper (2026-04-02).
   h2 date-heading guard now covers both h2 and h3 elements.

3. **Fix remaining ~93 TODO verify entries in michigan.yaml** (was 116; 10 OH/IN verified) —
   Most are SE Michigan, Up North,
   and statewide CivicEngage/BoardDocs bodies that haven't been live-tested yet.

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
