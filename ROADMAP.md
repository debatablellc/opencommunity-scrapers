# Roadmap

**Website:** [opencommunityproject.org](https://opencommunityproject.org)
**GitHub:** [github.com/debatablellc/opencommunity-scrapers](https://github.com/debatablellc/opencommunity-scrapers)

Current coverage: **67 registered bodies**, **~14,000 documents**, Kent County + Barry County (Michigan).

---

## Immediate (good first PRs)

These are well-defined tasks with clear acceptance criteria. A PR would be merged immediately.

### Fix Thrillshare folder traversal

**File:** `scrapers/platforms/thrillshare.py`
**Status:** Scraper exists, returns 0 assets
**Root cause:** The API `/api/v2/sites/{site_id}/folders` returns `items[]` — these are *folder* objects, not documents. Documents are fetched separately with `parent_id=<folder_id>`. The current scraper treats `items[]` as documents.

**Fix needed:**
1. In `_fetch_page`, iterate the `items[]` array to collect folder IDs
2. For each folder, make a second request: `GET /api/v2/sites/{site_id}/documents?parent_id={folder_id}`
3. Emit `MeetingAsset` from the documents response

**Affects:** Thornapple Kellogg School District (1 registered body, currently 0 assets)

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

### Add BoardDocs PL school district scrapers

Seven Kent County school districts use **BoardDocs PL** (Policy Library), which returns no meeting data via the API. Each publishes minutes on its own district website — each needs a custom direct scraper.

| Body | org_slug | District website |
|---|---|---|
| Rockford Public Schools | `rockford-public-schools-mi` | `rockfordschools.org` |
| Kenowa Hills Public Schools | `kenowa-hills-public-schools-mi` | `kenowahills.org` |
| Caledonia Community Schools | `caledonia-community-schools-mi` | `calschools.org` |
| Godwin Heights Public Schools | `godwin-heights-public-schools-mi` | `godwinschools.org` |
| Godfrey-Lee Public Schools | `godfrey-lee-public-schools-mi` | `godfreylee.org` |
| Lowell Area Schools | `lowell-area-schools-mi` | `lowellschools.com` |
| Sparta Area Schools | `sparta-area-schools-mi` | `spartaschools.org` |

Each district publishes agendas and minutes on its own website in an unstandardized format. Write a direct scraper targeting that site and register it per [CONTRIBUTING.md](CONTRIBUTING.md) Path B.

See `scrapers/direct/east_grand_rapids_public_schools.py` as a template for school district scrapers.

---

### Walker city (CivicEngage SPA)

**org_slug:** `walker-city-mi`
**Status:** `platform: unsupported`
**Reason:** Walker uses the JavaScript-rendered SPA variant of CivicEngage, not the server-rendered `/AgendaCenter` that the existing scraper handles.

**Fix options:**
1. Drive the SPA with Playwright/Selenium and extract document links
2. Find a non-JS API endpoint the SPA calls and hit it directly (inspect XHR traffic)

This is a medium-difficulty task. Option 2 is preferred — check the Network tab for API calls when the page loads.

---

### Grandville Public Schools (Edlio CMS)

**org_slug:** `grandville-public-schools-mi`
**Status:** `platform: unsupported`
**Platform:** Edlio CMS (`grandvilleps.net`)

No Edlio scraper exists. If the minutes page uses static links, a simple direct scraper works. If it requires JS rendering, same approach as Walker above.

---

## Near-term

### Statewide Michigan expansion

Current coverage is two counties (Kent + Barry). The platform scrapers already work for any Michigan municipality — adding bodies is YAML only for supported platforms.

Priority order for next counties:
1. **Ottawa County** — Grand Haven, Holland, Zeeland — many use CivicEngage or CivicClerk
2. **Washtenaw County** — Ann Arbor region, active civic infrastructure
3. **Oakland County** — suburban Detroit, high volume

Use `CONTRIBUTING.md` Path A. The limiting factor is identifying which platform each body uses.

---

### GitHub Actions: connect webhook push

**File:** `.github/workflows/scrape.yml`
**Status:** Workflow runs but webhook push is commented out

The final step (`curl -X POST $DEBATABLE_WEBHOOK_URL`) is disabled pending secret configuration. Once `DEBATABLE_WEBHOOK_URL` is set in the repository secrets, uncomment the step to enable downstream notification on each scrape run.

---

### Alert on scraper failures

**File:** `tools/alert.py` (exists, not yet wired into the workflow)

When a scraper that previously returned >0 assets starts returning 0, it should alert. This catches government sites that move their documents without notice.

Wire `tools/alert.py` into the GitHub Actions workflow or into `run.py` as a post-run check.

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

---

## Fixed (March 2026)

These were previously listed as inaccessible but direct PDF endpoints were found:

| Body | Fix |
|---|---|
| Grand Rapids (PrimeGov) | `/Public/CompiledDocument?meetingTemplateId=ID&compileOutputType=1` — no auth, redirects to Azure blob storage |
| Kent County (OnBase) | `/DownloadFileBytes/` endpoint — the portal JS redirects from `/DownloadFile/` to this; skip the redirect and hit it directly |
| Wyoming (DNN) | `AttachmentDownload` URLs return real PDFs; the extractor URL filter just needed to accept them |

---

## Known non-starters

| Body | Reason |
|---|---|
| Walker city | CivicEngage JS SPA — standard scraper won't work |
| Any BoardDocs PL site | Returns `[]` from meeting list API — no data available via the shared API |
| Sites behind login walls | Out of scope — public records only |
