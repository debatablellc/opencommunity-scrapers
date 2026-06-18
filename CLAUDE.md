# OpenCommunity Scrapers — Claude Constitution

## Project in one sentence
Multi-state civic data pipeline: scrape government meeting records across the US, extract NLP
signals from PDFs, and publish structured data for accountability journalism and civic tech.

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

### Registry (`registry/mi.yaml`)
- Slug format: `{city-or-county-name}-{state-abbrev}` e.g. `ottawa-county-mi`
- Platform scrapers: `boarddocs`, `boardbook`, `civicengage`, `civicweb`, `civicclerk`,
  `thrillshare`, `revize`, `primegov`, `foxbright`, `html_board`, `granicus`
- Direct scrapers listed in `run.py:DIRECT_SCRAPERS` dict
- If platform_url is a best-guess (unverified), annotate with `# TODO verify`
- No `platform: unsupported` entries should exist — always find the real platform
- All registry files use state abbreviations: `mi.yaml`, `oh.yaml`, `in.yaml`, etc.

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
| Registry | `registry/mi.yaml` (and `oh.yaml`, `in.yaml`, etc.) |
| Schema | `opencommunity/schema.py` |
| Tagger | `opencommunity/tagger.py` |
| Platform scrapers | `opencommunity/scrapers/platforms/` |
| Direct scrapers | `opencommunity/scrapers/direct/` |
| PDF extraction | `opencommunity/extract/pdf_extract.py` |
| Extractors | `opencommunity/extract/extractors/` |
| CLI + tools | `other/bin/` |
| Scrape output | `output/mi/{level}/{slug}/meetings.json` |
| Reports | `reports/*.html` (gitignored, CI artifact) |
| Workflow | `.github/workflows/scrape.yml` |
| Webhook | `secrets.DEBATABLE_WEBHOOK_URL` in GitHub repo settings |

---

## Downstream: Debatable Platform Integration

This repo is the **retrieval half of RAG** for the Debatable civic AI platform at
`debatable.world`. After scraping, the pipeline flows to:

```
opencommunity-scrapers/output/mi/{level}/{slug}/meetings.json
        ↓
~/debatable-rag-pipeline/oc-ai-tag.py     ← AI tag + alert each PDF via ai.sh (Ollama/LMStudio)
        ↓
~/debatable-rag-pipeline/oc-ingest.py     ← upsert gov_meeting + gov_feed_item in dev_dbt
        ↓
~/debatable-rag-pipeline/oc-pipeline.sh   ← full per-org pipeline (scrape → extract → tag → ingest → sync)
        ↓
~/debatable-rag-pipeline/multi-org-runner.sh  ← cron loop over all active orgs
        ↓
~/debatable-rag-pipeline/cascade-sync.sh  ← push to prod (debatable.world)
```

### AI analysis scripts

```bash
# Per-org generalized pipeline (scrape + extract + AI tag + ingest + sync)
~/debatable-rag-pipeline/oc-pipeline.sh --org kent-county-mi

# YouTube transcript analysis for any org (gov-citizen + gov-transcript-map)
~/debatable-rag-pipeline/oc-youtube-analyze.py --org cascade-township-mi

# Ingest only (no scraping, no AI)
~/debatable-rag-pipeline/oc-ingest.py --org grand-rapids-mi --since-days 30

# Run all active orgs
~/debatable-rag-pipeline/multi-org-runner.sh
```

### AI backend

Local AI runs on an internal box at `192.168.8.30`:
- **Ollama** at `:11434` (primary) — `gemma3:4b` default, also `qwen2.5:7b`, `qwen3:32b`
- **LMStudio** at `:1234` (fallback) — OpenAI-compatible API, supports vision

`ai.sh` in `debatable-rag-pipeline` auto-detects which backend is available and falls through
from Ollama → LMStudio → error. No flags needed.

### AI task reference (used by oc-ai-tag.py + oc-pipeline.sh)

| Task | Output | Description |
|------|--------|-------------|
| `gov-tag` | JSON | Document type, topics, priority, summary |
| `gov-alert` | Markdown | TIER 1 (resident impact) and TIER 2 (industry intel) story leads |
| `gov-citizen` | JSON | Citizen-facing findings: what happened, why it matters |
| `gov-transcript-map` | JSON | Voice map: who said what, per topic, with stances |
| `gov-meeting-summary` | JSON | Full structured extract: attendance, motions, votes |
| `gov-extract` | JSON | Motions, dollar amounts, individuals, case numbers |

### Adding a new jurisdiction to the full pipeline

1. **Add to registry** (`registry/mi.yaml` or appropriate state file) — no code required:
   ```yaml
   - name: "Example City Commission"
     org_slug: "example-city-mi"
     place: "Example City"
     level: city
     platform: civicengage
     platform_url: "https://examplecity.gov/AgendaCenter"
     priority: 2
   ```

2. **Add to `gov_org` DB** (via migration in `~/debatable-pl/db/migrations/dbt/`):
   ```sql
   INSERT IGNORE INTO gov_org (org_slug, org_name, org_lvl_id, org_website, org_coverage_status)
   VALUES ('example-city-mi', 'Example City Commission', 6, 'https://examplecity.gov', 'partial');
   ```

3. **Run the pipeline**:
   ```bash
   ~/debatable-rag-pipeline/oc-pipeline.sh --org example-city-mi
   ```

4. **Verify in dev app**: `curl http://localhost:5002/meetings` or check the GOV portal at
   `http://localhost:5002/mi/example-city`

### YouTube video analysis

If the org has public YouTube recordings, add a channel mapping in
`~/debatable-rag-pipeline/org-config.yaml` and run:
```bash
python3 ~/debatable-rag-pipeline/oc-youtube-analyze.py --org example-city-mi
```

This fetches captions via `youtube-transcript-api` (no audio download), runs
`gov-citizen` and `gov-transcript-map` on each transcript, and writes a synthesis
report to `~/org-analysis/example-city-mi-analysis.md`.
