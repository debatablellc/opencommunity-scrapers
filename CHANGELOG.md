# Changelog

All notable changes to OpenCommunity Scrapers are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased]

### Added
- `registry/ohio.yaml` — 17 Ohio government bodies across Franklin, Cuyahoga, Summit, Warren,
  and Montgomery counties. Proves that all platform scrapers (CivicEngage, BoardDocs) work
  verbatim against any U.S. state — only the registry changes.
- `tests/` — first test suite (93 tests, 100% pass). Covers schema serialization, tagger
  keyword logic, HTML board date parsing, registry validation, and scraper wiring for all 11
  platform scrapers and 25 direct scrapers.
- `pyproject.toml` — formal Python project metadata with pytest configuration.
- `Makefile` — developer shortcuts for scrape/extract/export/reports/test across both
  Michigan and Ohio, including single-body and single-state filtering.

---

## [0.3.0] — 2026-03-31

### Added
- **Officials data** for 8 bodies: kent-county, barry-county, hastings-city, hastings-township,
  cascade-township, ada-township, wyoming, kentwood. Format: `officials/mi/{slug}.yaml`.
- **`level` field** added to `MeetingAsset` schema and propagated through all scrapers,
  exporter, and reports. Records are now self-describing (no longer rely on directory path
  for level inference).
- **Virtual meeting URL extraction** — `extract/pdf_extract.py` now extracts Zoom, Teams,
  WebEx, and Google Meet join URLs into a `virtual_url` field. Propagated through DuckDB/
  Parquet export and all four `report_calendar.py` output formats (text, social, HTML, iCal).
- **Walker City (CivicWeb)** — `walker-city-mi` added to registry under `platform: civicweb`.
- **Ottawa County townships** — 4 new CivicEngage bodies added: spring-lake-township-mi,
  jamestown-township-mi, hudsonville-mi, holland-charter-township-mi (URLs need verification).
- **`crontab.example`** and `docker-run-cron.sh` — local cron deployment alternative to
  GitHub Actions.

### Fixed
- **Thrillshare folder traversal** — Scraper now fetches folder IDs from
  `/api/v2/sites/{site_id}/folders` then retrieves documents per-folder with
  `parent_id=<folder_id>`. Fixes Thornapple Kellogg and similar bodies.
- **7 BoardDocs PL school districts** — Rockford, Kenowa Hills, Caledonia, Godwin Heights,
  Godfrey-Lee, Lowell Area, Sparta Area. All now have direct or Foxbright scrapers.
- **Grand Rapids (PrimeGov)** — `/Public/CompiledDocument?meetingTemplateId=ID` endpoint
  confirmed working without auth; redirects to Azure blob storage.
- **Kent County (OnBase)** — Switched to `/DownloadFileBytes/` endpoint (bypasses JS redirect).
- **Wyoming (DNN)** — `AttachmentDownload` URLs now accepted by the extractor URL filter.
- **Zeeland city domain** — Updated to `cityofzeeland.com`.
- **5 registry URL corrections** — allegan-county-mi, ionia-county-mi, newaygo-county-mi,
  muskegon-city-mi switched from incorrect CivicEngage URLs to correct platforms.

---

## [0.2.0] — 2026-02-28

### Added
- **Barry County coverage** — Barry County Board of Commissioners, Road Commission,
  Hastings City, Hastings Township (direct scrapers).
- **Ottawa County** — Ottawa County Board of Commissioners (direct scraper, WordPress-based).
- **6 Kent County cities** — Kentwood, Wyoming, Grandville, Lowell, Rockford,
  East Grand Rapids (direct scrapers).
- **`tools/report_anomaly.py`** — Detects double-meetings, posting silences, topic spikes.
- **`tools/report_votes.py`** — Roll-call extraction and per-body vote analysis.
- **`tools/report_money.py`** — Dollar amount tracking from extracted PDFs.
- **`tools/foia.py`** — Generates ready-to-file FOIA request letters for non-compliant bodies.
- **`tools/feed.py`** — RSS + JSON activity feeds with topic filtering (data-center, AI, etc.).
- **DuckDB/Parquet export** — `tools/export.py` produces fully queryable datasets on every run.
- **GitHub Actions** — Bi-daily pipeline (scrape → extract → export → reports → webhook).

### Fixed
- CivicClerk tenant extraction from subdomain.
- Granicus `view_id` parsing from query string.
- BoardBook org_id extraction from platform_url.

---

## [0.1.0] — 2026-01-31

### Added
- Initial release: Kent County coverage (40 bodies).
- Platform scrapers: CivicEngage, BoardDocs, BoardBook, CivicWeb, CivicClerk, PrimeGov,
  Foxbright, Granicus, HtmlBoard, Thrillshare, Documents-on-Demand.
- Direct scrapers: Kent County, Cascade Township, Ada Township, Alpine Township,
  Byron Township, Gaines Township, Grand Rapids Township, Nelson Township.
- `normalize/schema.py` — `MeetingAsset` and `Official` dataclasses.
- `normalize/tagger.py` — Keyword-based topic tagging (50+ tags).
- `extract/pdf_extract.py` — PDF text mining: cases, votes, dollar amounts,
  public comments, attendees, agenda items.
- `registry/michigan.yaml` — YAML-driven government body registry.
- `run.py` — Platform-routing orchestration with `--slug`, `--place`, `--start`, `--end` filters.
- `docs/` — User guide, contributor guide, technical reference (PDFs + Markdown).
