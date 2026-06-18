# Roadmap

**Website:** [opencommunityproject.org](https://opencommunityproject.org)
**GitHub:** [github.com/debatablellc/opencommunity-scrapers](https://github.com/debatablellc/opencommunity-scrapers)

Current coverage: **202 registered Michigan bodies** + **29 Ohio** + **15 Indiana**

**Scraper status as of 2026-04-04:**
- **202 Michigan bodies**, 0 unsupported — all have active scrapers
- **29 Ohio bodies** — Van Wert County cluster + rural data center debate jurisdictions added Apr 2026
- **15 Indiana bodies** — third state proof-of-concept
- ~80 Michigan bodies confirmed producing records
- All new bodies marked `# TODO verify` pending first live run

---

## National AI data center beat — geographic expansion

The current priority. OpenCommunity is monitoring the government meeting record behind the US AI data center siting crisis — the only project doing this at multi-state scale. Each phase adds a state registry and a corresponding social account. **Do not add a registry without also planning the social account.**

Full strategy, story frames, pipeline details, and editorial rationale: **[docs/dc-beat-strategy.md](docs/dc-beat-strategy.md)**

### Phase 1 — Ohio (in progress, Apr 2026)
Registry exists. Van Wert County cluster (Thor Equities $10B campus), Jerome Township (first OH moratorium), Allen County (Google), Perry Township (proactive zoning) all added. **What's left:** wire `registry/ohio.yaml` into CI, add alert merge step, create `@debatableoh`.

### Phase 2 — Virginia (next sprint)
Highest national editorial value. Loudoun County is already on Legistar — immediate coverage. Prince William County "Digital Gateway" is the paradigm case for democratic capture in data center siting.

Bodies: `loudoun-county-va` (Legistar), `prince-william-county-va` (CivicClerk), `fauquier-county-va`, `stafford-county-va`.

Create: `registry/virginia.yaml`, `@debatableva`.

### Phase 3 — Iowa
Structurally different story: a state that bought the industry with a 100% equipment tax exemption. Microsoft, Meta, Google all have major Iowa campuses. Farmland conversion + state subsidy ROI angle.

Bodies: `dallas-county-ia`, `linn-county-ia`.

Create: `registry/iowa.yaml`, `@debatableia`.

### Phase 4 — Arizona
Water angle. Phoenix metro is in a megadrought; several cities have quietly paused new data center water commitments. Mesa and Maricopa County are on Legistar.

Bodies: `mesa-az`, `goodyear-az`, `chandler-az`, `maricopa-county-az`.

Create: `registry/arizona.yaml`, `@debatableaz`.

### Phase 5 — Georgia, North Carolina, Pennsylvania
- **Georgia (Newton County):** Meta campus, rural Southern template, school tax windfall story
- **North Carolina (Catawba/Davidson):** Apple/Google/Meta, state incentive accountability
- **Pennsylvania (Lancaster/York):** PJM interconnection queue crisis, grid capacity story

---

## Immediate (good first PRs)

### Verify Legistar client slugs

The 4 Michigan Legistar cities added this sprint need client slug confirmation. `detroit-mi` (detroitmi) and `ann-arbor-mi` (a2gov) are confirmed deployments; the others are guesses:

```bash
python3 run.py --slug detroit-mi --segment-dir output/mi
python3 run.py --slug ann-arbor-mi --segment-dir output/mi
python3 run.py --slug lansing-mi --segment-dir output/mi
python3 run.py --slug flint-mi --segment-dir output/mi
```

If a run returns 0, check `{slug}.legistar.com` in a browser to confirm the client subdomain and update `platform_url`.

### Verify 22 new Michigan bodies (added 2026-04-01)

Run each slug, confirm > 0 records. Most BoardDocs board codes in the new batch are guesses:

```bash
# Kent County townships
for slug in solon-township-mi courtland-township-mi vergennes-township-mi oakfield-township-mi sparta-township-mi paris-township-mi spencer-township-mi; do
  python3 run.py --slug $slug --segment-dir output/mi
done

# Ottawa County additions
for slug in coopersville-mi robinson-township-mi grand-haven-area-public-schools-mi hudsonville-public-schools-mi jenison-public-schools-mi coopersville-area-public-schools-mi spring-lake-public-schools-mi; do
  python3 run.py --slug $slug --segment-dir output/mi
done
```

### Verify 4 Ottawa County townships (added 2026-03)

| Body | Slug | URL to verify |
|---|---|---|
| Spring Lake Township | `spring-lake-township-mi` | `springlaketownship.org/AgendaCenter` |
| Jamestown Township | `jamestown-township-mi` | `jamestowntwp.org/AgendaCenter` |
| Hudsonville | `hudsonville-mi` | `hudsonville.org/AgendaCenter` |
| Holland Charter Township | `holland-charter-township-mi` | `hollandtwp.org/AgendaCenter` |

### Fix 4 repaired scrapers (allegan, ionia county, newaygo, muskegon city)

Direct scrapers were written this sprint. Run each for the first time and confirm record counts:

```bash
python3 run.py --slug allegan-county-mi --segment-dir output/mi
python3 run.py --slug ionia-county-mi --segment-dir output/mi
python3 run.py --slug newaygo-county-mi --segment-dir output/mi
python3 run.py --slug muskegon-city-mi --segment-dir output/mi
```

### Debug ionia-mi 0-asset issue

`cityofionia.org/AgendaCenter` is a confirmed live CivicEngage site. The CivicEngage scraper was extended this sprint with category-page following (for sites that show navigation links rather than documents on the landing page). Run and check:

```bash
python3 run.py --slug ionia-mi --segment-dir output/mi
```

If still 0: the site may use the JS-rendered CivicEngage SPA. Inspect the page HTML source for `ViewFile` links. If none present, a direct scraper using the `?CivicEngage=archive_all&AMID=N` URL pattern may be needed.

---

## Near-term

### Washtenaw + Oakland County verification

All 17 new bodies added this sprint have `# TODO verify` on `platform_url`. Run each and fix any returning 0:

```bash
for slug in washtenaw-county-mi ypsilanti-mi pittsfield-township-mi superior-township-mi saline-mi; do
  python3 run.py --slug $slug --segment-dir output/mi
done
for slug in oakland-county-mi pontiac-mi royal-oak-mi troy-mi farmington-hills-mi auburn-hills-mi southfield-mi novi-mi; do
  python3 run.py --slug $slug --segment-dir output/mi
done
```

### Ohio + Indiana first runs

```bash
# Ohio (21 bodies)
make scrape-oh

# Indiana (16 bodies)
make scrape-in
```

Fix any that return 0. Legistar bodies are most likely to work out-of-the-box.

### GitHub Actions: connect webhook push

**File:** `.github/workflows/scrape.yml`
**Status:** Workflow runs, webhook step needs `DEBATABLE_WEBHOOK_URL` secret

Once `DEBATABLE_WEBHOOK_URL` is set in repository secrets, the downstream webhook fires on every scrape run.

### Alert on scraper failures

**File:** `tools/alert.py` (exists, not wired into workflow)

Wire into GitHub Actions: when a scraper that previously returned >0 assets returns 0, fire an alert. Catches government sites that silently move their documents.

---

## Longer-term

### Vote attribution

Connect extracted roll-call votes (already in `extract/pdf_extract.py`) to named officials in `officials/`. Requires:
1. Vote-detection heuristic in the PDF extractor
2. Structured vote schema
3. Name matching against `officials/mi/*.yaml`

### Illinois registry

Chicago alone uses Legistar (`chicago.legistar.com`) — would be the highest-volume single body in the dataset. Adding Illinois requires only `registry/illinois.yaml`. See [CONTRIBUTING.md](CONTRIBUTING.md) Path C.

### Wisconsin registry

Milwaukee (`milwaukee.legistar.com`) and Madison are likely Legistar. Same pattern as Indiana.

### Grandville Public Schools (Edlio CMS)

**org_slug:** `grandville-public-schools-mi`
No Edlio scraper exists. If static HTML, a direct scraper works. If JS-rendered, inspect XHR traffic for a non-JS API endpoint.

### Grand Rapids city (PrimeGov)

In registry, returns 0. PrimeGov's API version used by grandrapidscity.gov needs investigation. The compiled document pattern (`/Public/CompiledDocument?meetingTemplateId=ID`) was confirmed working — check if the meeting list endpoint also works.

### Zeeland Charter Township body map

DoD subdomain confirmed working; Planning Commission and ZBA filename prefixes unknown. Run once and check `body_name` output.

---

## Fixed (this sprint — 2026-04-01)

| Item | Resolution |
|---|---|
| **Legistar platform scraper** | New `scrapers/platforms/legistar.py` — Granicus Legistar REST API. Covers Detroit, Ann Arbor, Lansing, Flint (MI); Columbus, Cleveland, Cincinnati, Akron (OH); Indianapolis, South Bend, Fort Wayne (IN) and hundreds more nationwide. |
| **4 html_board bodies** | Direct scrapers written: `allegan_county.py` (CivicPlus calendar), `ionia_county.py` (WordPress), `newaygo_county.py` (WordPress), `muskegon_city.py` (custom doc library). |
| **ionia-mi URL** | Fixed: `agendacenter` → `AgendaCenter`. Plus CivicEngage scraper extended with category-page following and `?fileID=NNN` fallback regex. |
| **22 new Michigan bodies** | Kent, Ottawa, Allegan, Muskegon, Barry, Ionia counties — all added with `# TODO verify`. |
| **Washtenaw + Oakland County** | 17 new bodies added. |
| **Indiana registry** | `registry/indiana.yaml` — 16 bodies, third state proof-of-concept. |
| **Ohio Legistar cities** | Columbus, Cleveland, Cincinnati, Akron added. |
| **Test suite: 93 → 157 tests** | Added `test_legistar.py` (18 tests), `test_civicengage.py` (36 tests), `test_run.py` Indiana tests (5 tests). All 157 pass in ~1.2s. |
| **`ionia-mi` URL fixed** | `agendacenter` → `AgendaCenter`. |

## Fixed (2026-03-31)

| Item | Resolution |
|---|---|
| **Thrillshare folder traversal** | Fixed in `scrapers/platforms/thrillshare.py`. |
| **BoardDocs PL school districts** | All 7 Kent County BoardDocs PL schools now have direct or Foxbright scrapers. |
| **Walker city (CivicEngage SPA)** | Registered under `walker-city-mi` with `platform: civicweb`. |
| **Grand Rapids (PrimeGov)** | `/Public/CompiledDocument` endpoint confirmed working without auth. |
| **Kent County (OnBase)** | Switched to `/DownloadFileBytes/` endpoint. |
| **Wyoming (DNN)** | `AttachmentDownload` URLs accepted by extractor. |
| **5 dead/wrong registry URLs** | zeeland-mi, allegan-county-mi, ionia-county-mi, newaygo-county-mi, muskegon-city-mi corrected. |
| **`level` field in MeetingAsset** | Added, propagated through all scrapers and export. |
| **Virtual meeting URL extraction** | Zoom/Teams/WebEx/Meet URLs extracted from PDFs. |
| **Officials data** | 8 bodies have `officials/mi/*.yaml`. |

---

## Known non-starters

| Body | Reason |
|---|---|
| Any BoardDocs PL site without a companion website | Returns `[]` from meeting list API |
| Sites behind login walls | Out of scope — public records only |
| Fully JS-rendered SPAs with no underlying API | Requires browser automation (out of scope unless an XHR endpoint exists) |
