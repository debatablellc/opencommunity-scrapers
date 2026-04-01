# Roadmap

**Website:** [opencommunityproject.org](https://opencommunityproject.org)
**GitHub:** [github.com/debatablellc/opencommunity-scrapers](https://github.com/debatablellc/opencommunity-scrapers)

Current coverage: **88 registered bodies**, **~14,000 documents**, Kent County + Barry County + Ottawa County (Michigan).

**Scraper status as of 2026-04-01:**
- **110 registered bodies** (up from 88) — 22 new bodies added
- ~80 bodies confirmed producing records (run-confirmed through 2026-03-31)
- 4 formerly-broken html_board bodies now have direct scrapers: `allegan-county-mi` (CivicPlus calendar), `ionia-county-mi` (WordPress), `newaygo-county-mi` (WordPress), `muskegon-city-mi` (custom doc library) — **need first live run to confirm record counts**
- `ionia-mi` URL fixed (was lowercase `agendacenter`, now `AgendaCenter`) — **needs re-run**
- New bodies added (all need first live run/verification):
  - Kent County: solon-township-mi, courtland-township-mi, vergennes-township-mi, oakfield-township-mi, sparta-township-mi, paris-township-mi, spencer-township-mi
  - Ottawa County: coopersville-mi, robinson-township-mi, grand-haven-area-public-schools-mi, hudsonville-public-schools-mi, jenison-public-schools-mi, coopersville-area-public-schools-mi, spring-lake-public-schools-mi
  - Allegan County: allegan-area-schools-mi, otsego-public-schools-mi, wayland-union-schools-mi
  - Muskegon County: norton-shores-mi, fruitport-township-mi
  - Barry County: thornapple-township-mi, gun-plain-township-mi
  - Ionia County: ionia-public-schools-mi
- 4 Ottawa County bodies with unverified URLs (from previous session): `spring-lake-township-mi`, `jamestown-township-mi`, `hudsonville-mi`, `holland-charter-township-mi`
- 4 statewide bodies never run: `detroit-public-schools-mi`, `ann-arbor-public-schools-mi`, `byron-area-schools-mi`, `saginaw-public-schools-mi`

---

## Immediate (good first PRs)

These are well-defined tasks with clear acceptance criteria. A PR would be merged immediately.

### ✅ Fix 4 bodies that needed real scrapers — DONE (2026-04-01)

Direct scrapers written for all 4: `allegan_county.py`, `ionia_county.py`,
`newaygo_county.py`, `muskegon_city.py`. Registry updated. **Need first live run
to confirm record counts.** Run `python run.py --slug allegan-county-mi` etc.

### Verify new bodies (22 added 2026-04-01)

### Verify 4 new Ottawa County townships (added 2026-03)

These bodies were added with `# TODO verify` on `platform_url`. Run `python3 run.py --slug <slug>` and confirm record counts.

| Body | Slug | URL to verify |
|---|---|---|
| Spring Lake Township | `spring-lake-township-mi` | `springlaketownship.org/AgendaCenter` |
| Jamestown Township | `jamestown-township-mi` | `jamestowntwp.org/AgendaCenter` |
| Hudsonville | `hudsonville-mi` | `hudsonville.org/AgendaCenter` |
| Holland Charter Township | `holland-charter-township-mi` | `hollandtwp.org/AgendaCenter` |

---

### Add Kent County townships (YAML only)

These townships are on CivicWeb (already supported) or CivicEngage and need only a registry entry — no code.

| Body | Platform | Notes |
|---|---|---|
| Algoma Township | CivicWeb | `algoma.civicweb.net/Portal/` |
| Solon Township | CivicWeb | Verify URL |
| Oakfield Township | CivicWeb or CivicEngage | Verify URL |
| Vergennes Township | CivicEngage | `/AgendaCenter` |
| Paris Township | CivicEngage | Verify URL |
| Courtland Township | CivicEngage | Verify URL |

**Steps:** See [CONTRIBUTING.md](CONTRIBUTING.md) Path A.

---

### Grandville Public Schools (Edlio CMS)

**org_slug:** `grandville-public-schools-mi`
**Status:** `platform: unsupported`
**Platform:** Edlio CMS (`grandvilleps.net`)

No Edlio scraper exists. If the minutes page uses static links, a simple direct scraper works. If it requires JS rendering, same approach as inspecting XHR traffic for a non-JS API endpoint.

---

## Near-term

### Statewide Michigan expansion

Ottawa County is already in the registry: Board of Commissioners (direct scraper), 6 cities/townships (html_board/civicweb/civicengage), and 5 school districts (BoardDocs LT). Next priorities:

1. **Ottawa County expansion** — ~30 more municipalities remain. Highest priority: Spring Lake Township, Georgetown Township, Jamestown Township (likely CivicEngage or html_board)
2. **Washtenaw County** — Ann Arbor region, active civic infrastructure
3. **Oakland County** — suburban Detroit, high volume

Use `CONTRIBUTING.md` Path A. The limiting factor is identifying which platform each body uses.

---

### GitHub Actions: connect webhook push

**File:** `.github/workflows/scrape.yml`
**Status:** Workflow runs but webhook push step needs `DEBATABLE_WEBHOOK_URL` secret configured

The final notify step is live in the workflow. Once `DEBATABLE_WEBHOOK_URL` is set in the repository secrets, the downstream webhook fires automatically on each scrape run.

---

### Alert on scraper failures

**File:** `tools/alert.py` (exists, not yet wired into the workflow)

When a scraper that previously returned >0 assets starts returning 0, it should alert. This catches government sites that move their documents without notice.

Wire `tools/alert.py` into the GitHub Actions workflow or into `run.py` as a post-run check.

---

### Zeeland Charter Township body map

Documents-on-Demand subdomain confirmed working, but filename prefixes for Planning Commission and ZBA are unknown. Run `python3 run.py --slug zeeland-charter-township-mi` and check `body_name` output to confirm coverage.

---

## Longer-term

### Vote attribution

Meeting minutes often contain roll-call votes. Extracting vote records from PDFs (using the PDF text extraction pipeline already in `extract/pdf_extract.py`) would allow per-body, per-vote analysis — connecting to the `officials/` data to attribute votes to specific officials.

This requires:
1. A vote-detection heuristic in the PDF extractor
2. A structured vote schema alongside `MeetingAsset`
3. Matching extracted names against `officials.json` records

### Additional states

The platform scrapers (CivicEngage, CivicClerk, CivicWeb, BoardDocs, BoardBook, PrimeGov) work against any state — they're not Michigan-specific. Expanding to other states requires:
1. A new state registry YAML (`registry/ohio.yaml`, etc.)
2. A state-specific `run.py` invocation or a multi-state registry loader

The normalized `MeetingAsset` schema and tagger are already state-agnostic.

### Grand Rapids city (PrimeGov with auth)

Grand Rapids is in the registry but returns 0 records. PrimeGov's API version used by grandrapidscity.gov requires investigation — check the PrimeGov API endpoint and whether auth/JS is truly required or if a direct document endpoint exists (see the Grand Rapids entry in Fixed below for the compiled document pattern).

---

## Fixed (March 2026)

| Item | Resolution |
|---|---|
| **Thrillshare folder traversal** | Fixed in `scrapers/platforms/thrillshare.py` — scraper now fetches folder IDs from `/api/v2/sites/{site_id}/folders` then retrieves documents per folder with `parent_id=<folder_id>`. Affects Thornapple Kellogg and other Thrillshare bodies. |
| **BoardDocs PL school district scrapers** | All 7 formerly-dead Kent County BoardDocs PL schools (Rockford, Kenowa Hills, Caledonia, Godwin Heights, Godfrey-Lee, Lowell Area, Sparta Area) now have direct or Foxbright scrapers. |
| **Walker city (CivicEngage SPA)** | Walker city is active on CivicWeb — registered under `walker-city-mi` with `platform: civicweb`. |
| **Grand Rapids (PrimeGov)** | `/Public/CompiledDocument?meetingTemplateId=ID&compileOutputType=1` — no auth, redirects to Azure blob storage |
| **Kent County (OnBase)** | `/DownloadFileBytes/` endpoint — the portal JS redirects from `/DownloadFile/` to this; skip the redirect and hit it directly |
| **Wyoming (DNN)** | `AttachmentDownload` URLs return real PDFs; the extractor URL filter just needed to accept them |
| **5 dead/wrong registry URLs** | `zeeland-mi` domain updated to `cityofzeeland.com`; `allegan-county-mi`, `ionia-county-mi`, `newaygo-county-mi`, `muskegon-city-mi` switched from incorrect CivicEngage URLs to correct platforms (`html_board`) and new domains. |
| **`level` field in MeetingAsset** | Added `level` to `normalize/schema.py` and `run.py` — records are now self-describing; no longer rely solely on directory path for level inference. |
| **Virtual meeting URL extraction** | `extract/pdf_extract.py` now extracts Zoom/Teams/WebEx/Meet join URLs from PDF text into `virtual_url` field. Propagated through DuckDB/Parquet export and all four `report_calendar.py` output formats (text, social, HTML, iCal). |
| **Officials data** | `officials/mi/` now has 8 verified bodies: kent-county, barry-county, hastings-city, hastings-township, cascade-township, ada-township, wyoming, kentwood. |

---

## Known non-starters

| Body | Reason |
|---|---|
| Any BoardDocs PL site without a companion website | Returns `[]` from meeting list API — no data available via the shared API; requires a direct scraper targeting the district's own website |
| Sites behind login walls | Out of scope — public records only |
