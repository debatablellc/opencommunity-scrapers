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

## Current coverage (2026-03-31 end of session)

- **88 registered bodies, 0 unsupported** — all have active scrapers (4 new Ottawa County
  townships added this session with `# TODO verify` on platform_url)
- Kent County: fully covered (40 bodies). All 7 formerly-dead BoardDocs PL schools now have
  direct/foxbright scrapers. Walker city active on CivicWeb.
- Ottawa County: 12+ bodies confirmed working. Newly added (URL unverified):
  spring-lake-township-mi, jamestown-township-mi, hudsonville-mi, holland-charter-township-mi
- Barry County: fully covered including Hastings Area Schools (Thrillshare — folder fix applied)
- Officials data: 8 bodies have `officials/mi/*.yaml` — kent-county, barry-county, hastings-city,
  hastings-township, cascade-township, ada-township, wyoming, kentwood

### Verified working (run-confirmed this session)
- holland-mi, kalamazoo-county-mi — CivicEngage, URLs confirmed correct
- zeeland-mi — CivicEngage, domain fixed to cityofzeeland.com

### Registry corrected, need scraper work before producing records
- allegan-county-mi — switched to html_board (allegancounty.org custom CivicPlus CMS)
- ionia-county-mi — switched to html_board (ioniacounty.org WordPress)
- newaygo-county-mi — switched to html_board (newaygocountymi.gov WordPress)
- muskegon-city-mi — switched to html_board (muskegon-mi.gov custom doc library)

### Known 0-asset issue (URL correct, scraper debugging needed)
- ionia-mi — cityofionia.org/agendacenter confirmed live CivicEngage, scraper returns 0

### Never run / unverified statewide
- detroit-public-schools-mi, ann-arbor-public-schools-mi, byron-area-schools-mi,
  saginaw-public-schools-mi — in registry, never been run against live endpoints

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

1. **Write direct scrapers for 4 html_board bodies** — allegan-county-mi, ionia-county-mi,
   newaygo-county-mi, and muskegon-city-mi have correct registry entries but html_board configs
   need link/PDF patterns matched to each site. None will produce records until this is done.

2. **Verify 4 new Ottawa County URLs** — spring-lake-township-mi, jamestown-township-mi,
   hudsonville-mi, holland-charter-township-mi all have `# TODO verify` on platform_url.
   Run `python3 run.py --slug <slug>` for each; fix any that return 0.

3. **Debug ionia-mi 0-asset issue** — cityofionia.org/agendacenter is confirmed live CivicEngage
   (HTTP 200) but the scraper returns 0 records. Check date range filtering or category config.

4. **Run statewide unverified bodies** — detroit-public-schools-mi, ann-arbor-public-schools-mi,
   byron-area-schools-mi, saginaw-public-schools-mi have never been run. Quick `run.py --slug`.

5. **Webhook secret** — `secrets.DEBATABLE_WEBHOOK_URL` must be set in GitHub repo settings
   for the notify step to fire. The workflow step is live; just needs the secret added.

6. **Grand Rapids city** — PrimeGov with auth/JS. Lower priority (in registry, 0 records).
   Investigate the PrimeGov API version used vs grandrapidscity.gov endpoint.

7. **Zeeland Charter Township body map** — DoD subdomain confirmed working, but filename
   prefixes for Planning Commission / ZBA unknown. Run once and check body_name output.

8. **Muskegon/Grand Traverse/Kalamazoo city-level bodies** — counties are in registry but no
   city/township bodies yet. Use the same research-then-scrape pattern.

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
