# Changelog

All notable changes to OpenCommunity Scrapers are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased]

### Changed
- **Package consolidation** — all library code now lives under a single `opencommunity/` package.
  `normalize/`, `scrapers/`, `extract/`, and `officials/` are gone as top-level directories.
  Import paths: `from opencommunity.schema import MeetingAsset`, `from opencommunity.scrapers.platforms.legistar import LegistarScraper`, etc.
- **Registry files renamed** to state abbreviations: `michigan.yaml` → `mi.yaml`, `ohio.yaml` → `oh.yaml`, `indiana.yaml` → `in.yaml`, etc.
- **`MeetingAsset.state` default** changed from `"mi"` to `""` — state is now always set explicitly from the registry.
- **`pdf_extract.py` refactored** — extraction logic moved to `opencommunity/extract/extractors/` as 13 standalone classes; `pdf_extract.py` is now a slim orchestrator.
- **officials/mi YAML seed files removed** — unmanageable at scale; `Official` dataclass and loader remain in `opencommunity/officials.py`.

### Added
- **`oc` CLI** (`other/bin/oc.py`) — explore scraped data without writing code: `search`, `bodies`, `stats`, `meetings`, `tags` subcommands. Installable as `oc` via `pip install -e .`
- **Extraction layer** (`opencommunity/extract/extractors/`) — 13 extractors: `VoteExtractor` (4 formats), `PublicCommentExtractor`, `AgendaItemExtractor`, `CaseExtractor`, `DollarAmountExtractor`, `NamedOrgExtractor`, `AttendeeExtractor`, `ResolutionExtractor`, `VirtualURLExtractor`, `FullTextTagger`, `KeyPhraseExtractor`, `MeetingSummaryGenerator`, `CommentSentimentAnalyzer`
- **Cross-state topic tags** — `police-accountability`, `rent-control`, `homelessness`, `immigration`, `redistricting`, `recall`, `housing-mandate`, `book-ban`
- **State-layered org enrichment** — `known_orgs.py` now has national org dictionary + per-state YAML (`opencommunity/orgs/{state}.yaml`) for region-specific enrichment
- **`MeetingAsset.county` field** — propagated from registry through run.py → to_dict() → DuckDB/Parquet export

### Added (prior)
- **Legistar platform scraper** (`scrapers/platforms/legistar.py`) — Granicus Legistar is the
  most widely deployed civic meeting management system in the US, used by Detroit, Ann Arbor,
  Lansing, Flint (Michigan), Columbus (Ohio), Chicago, NYC, and hundreds more. The scraper
  consumes the public Legistar REST API (`webapi.legistar.com/v1/{client}/events`) and
  requires only a `platform_url` pointing to `{client}.legistar.com` — the client slug is
  extracted automatically. Agenda and minutes PDFs are emitted as separate `MeetingAsset`
  records. Events with no published documents emit a stub record so the meeting itself is
  indexed.
- **Michigan Legistar cities** — 4 new priority-1 bodies added to `registry/michigan.yaml`:
  `detroit-mi` (detroitmi.legistar.com), `ann-arbor-mi` (a2gov.legistar.com),
  `lansing-mi` (lansing.legistar.com), `flint-mi` (flint.legistar.com). Detroit and
  Ann Arbor are confirmed Legistar deployments; Lansing and Flint are marked TODO verify.
- **Ohio Legistar** — `columbus-oh` added to `registry/ohio.yaml` (columbus.legistar.com).
- `registry/ohio.yaml` — 17 Ohio government bodies across Franklin, Cuyahoga, Summit, Warren,
  and Montgomery counties. Proves that all platform scrapers (CivicEngage, BoardDocs) work
  verbatim against any U.S. state — only the registry changes.
- **Indiana registry** (`registry/indiana.yaml`) — 16 bodies across Indianapolis (Legistar),
  Fort Wayne (Legistar), South Bend (Legistar), Hamilton County suburbs (CivicEngage), Lake
  County NW Indiana corridor (CivicEngage), and school districts (BoardDocs). Third state
  proof-of-concept: `make scrape-in`.
- **Washtenaw County** — Ann Arbor metro: `washtenaw-county-mi`, `ypsilanti-mi`,
  `pittsfield-township-mi`, `superior-township-mi`, `saline-mi` added.
- **Oakland County** — Detroit northern suburbs: `oakland-county-mi` (Legistar),
  `pontiac-mi` (Legistar), `southfield-mi` (Legistar), `royal-oak-mi`, `troy-mi`,
  `farmington-hills-mi`, `auburn-hills-mi`, `novi-mi` (CivicEngage) added.
- **CivicEngage scraper improvements** — added `?fileID=NNN` fallback regex for older
  installations; `h3` heading support for body name detection; `_follow_categories()` for
  sites that show category navigation on the landing page (root cause of ionia-mi 0 assets);
  `_date_from_text()` helper for extracting dates from link text.
- `tests/test_civicengage.py` — 36 unit tests covering ViewFile regex, fileID fallback,
  category URL detection, date-from-text, and HTML parse logic with synthetic pages.
- `tests/test_legistar.py` — 18 unit tests covering date parsing, URL classification,
  client-slug extraction, and scraper constructor. No network calls.
- **`county` field** added to `MeetingAsset` schema, `to_dict()`, DuckDB `meetings` table,
  and Parquet schema. All 202 Michigan registry entries populated with correct county.
  Enables `SELECT * FROM meetings WHERE county = 'kent'` queries. 36 counties covered.
- Registry integrity tests — `test_direct_scrapers_have_registered_key` verifies every
  `platform:direct` entry has a valid `scraper:` key; `test_legistar_entries_have_parseable_client`
  verifies every Legistar entry has a parseable client slug.
- **West Michigan expansion** — 30+ bodies added across Muskegon County (Muskegon Heights,
  Whitehall, Montague, Muskegon Township, Egelston Township, 5 school districts), Allegan
  County (City of Allegan, Wayland, Otsego, Plainwell, Saugatuck Township, 2 school districts),
  Grand Traverse County (Traverse City via CivicClerk, Garfield Township, Peninsula Township,
  Blair Township, TCAPS), and additional Ottawa County townships.
- **Southeast Michigan expansion** — 20 bodies added: Macomb County (macomb-county-mi,
  sterling-heights-mi, warren-mi, clinton-township-mi, shelby-township-mi,
  chesterfield-township-mi, roseville-mi, utica-community-schools-mi,
  chippewa-valley-schools-mi), Wayne County suburbs (livonia-mi, dearborn-mi via Legistar,
  canton-township-mi, westland-mi, plymouth-township-mi, dearborn-heights-mi), and Livingston
  County (livingston-county-mi, brighton-mi, howell-mi, hamburg-township-mi,
  green-oak-township-mi).
- **Up North Michigan expansion** — 10 bodies added: leelanau-county-mi, benzie-county-mi,
  manistee-county-mi, manistee-mi, charlevoix-county-mi, emmet-county-mi, petoskey-mi,
  antrim-county-mi, elk-rapids-area-schools-mi, traverse-city-area-public-schools-mi.
- **Tagger improvements** — 6 new topic tags: `solar`, `wind-energy`, `short-term-rental`,
  `cannabis`, `harbor`, `tribal`. 2 new body-type tags: `utility-board`, `harbor-commission`.
  17 new tagger tests added.
- `tests/` — 171 tests total, all passing in ~1.6s. Covers schema, tagger, HTML board date
  parsing, CivicEngage patterns, Legistar patterns, registry validation (MI + OH + IN), and
  scraper wiring for all 12 platform scrapers and 25 direct scrapers.
- `pyproject.toml` — formal Python project metadata with pytest configuration.
- `Makefile` — developer shortcuts for scrape/extract/export/reports/test across Michigan,
  Ohio, and Indiana, including single-body and single-state filtering.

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
