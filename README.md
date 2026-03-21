# opencommunity-scrapers

Open-source scrapers for local government meeting data in Michigan — the document discovery layer for the [debatable](https://debatable.app) civic transparency platform.

This repository collects agendas, minutes, and public notices from county boards, city commissions, townships, and school districts. It is designed to be contributed to and maintained by the community as coverage expands statewide.

---

## What this is

Local governments post meeting documents on dozens of different platforms — custom PHP sites, WordPress, Revize CMS, CivicEngage, PrimeGov, BoardDocs, BoardBook, and more. There is no unified feed. This project scrapes them all and normalizes the output into a single JSON schema.

The output is consumed by **debatable-pl** (the app), which combines it with state and federal data from OpenStates and GIS boundary data from the Michigan DTMB to show a resident everything their government is doing — county commission, city council, township board, school board — based on where they live.

**This repo's job:** produce `meetings.json` and `officials.json` per governing body, keyed by `org_slug`.

**Not this repo's job:** PDF text extraction, AI enrichment, address-to-jurisdiction lookup, or the app UI. Those live in debatable-pl.

---

## Current coverage — Kent & Barry County, Michigan

**23 bodies | 8,000+ meeting records | 140+ sub-bodies**

### Kent County

| Body | Platform | Sub-bodies | Records |
|---|---|---|---|
| Kent County Board of Commissioners | Direct (Hyland OnBase) | 1 | ~300 |
| City of Grand Rapids City Commission | PrimeGov | 5+ | ~500 |
| City of East Grand Rapids | CivicEngage | 5 | ~200 |
| City of Kentwood | Direct (Revize CMS) | 10+ | ~200 |
| City of Wyoming | Direct (DNN CMS) | 16 | 1,837 |
| City of Rockford | Direct (Revize CMS) | 4 | 222 |
| City of Lowell | Direct (Revize CMS) | 2 | 965 |
| Cascade Charter Township | Direct (MuniCMS) | 10 | ~150 |
| Ada Township | Direct (Ameriscan DoD) | 6 | 1,112 |
| Alpine Charter Township | Direct (Revize CMS) | 2 | 164 |
| Byron Township | Direct (Ameriscan DoD) | 3 | 970 |
| Caledonia Charter Township | CivicEngage | 2 | ~100 |
| Gaines Charter Township | Direct (Revize CMS) | 3 | 166 |
| Grand Rapids Public Schools | BoardDocs | 4 committees | 613 meetings |
| Forest Hills Public Schools | BoardBook | 1 | 905 |

### Barry County

| Body | Platform | Sub-bodies | Records |
|---|---|---|---|
| Barry County Board of Commissioners | Direct (Revize CMS) | 97 | 2,136 |
| Barry County Road Commission | Direct (WordPress) | 1 | 570 |
| City of Hastings | Direct (WordPress) | 10 | ~200 |
| Hastings Charter Township | Direct (static HTML) | 1 | ~80 |
| Thornapple Kellogg Schools | BoardDocs | 1 | 62 meetings |

> **In registry but scraper not yet built:** City of Grandville, Hastings Area Schools, Delton Kellogg Schools.

---

## Quick start

```bash
pip install httpx beautifulsoup4 pyyaml

# Run all bodies
python run.py --out output.json

# Run a single body
python run.py --slug grand-rapids-mi

# Run all Kent County bodies
python run.py --place "Kent County"

# Date-filtered run
python run.py --place "Kent County" --start 2026-01-01 --end 2026-03-31

# Segmented output — one file per body (what debatable-pl consumes)
python run.py --segment-dir /output/mi
# -> /output/mi/county/kent-county-mi/meetings.json
# -> /output/mi/city/grand-rapids-mi/meetings.json
# -> /output/mi/township/ada-township-mi/meetings.json
# -> /output/mi/school/forest-hills-public-schools-mi/meetings.json
```

---

## Project layout

```
opencommunity-scrapers/
├── run.py                          <- entrypoint: reads registry, runs scrapers, writes JSON
├── registry/
│   └── michigan.yaml               <- contribution interface: one entry per body
├── normalize/
│   └── schema.py                   <- MeetingAsset dataclass (shared output format)
├── scrapers/
│   ├── platforms/                  <- reusable scrapers for known CMS platforms
│   │   ├── boardbook.py            <- BoardBook Premier (Sparq Data)
│   │   ├── boarddocs.py            <- BoardDocs Pro (Diligent)
│   │   ├── civicengage.py          <- CivicEngage AgendaCenter
│   │   ├── documents_on_demand.py  <- Ameriscan Documents-On-Demand
│   │   └── primegov.py             <- PrimeGov JSON API
│   └── direct/                     <- one-off scrapers for custom sites
│       ├── ada_township.py
│       ├── alpine_township.py
│       ├── barry_county.py
│       ├── barry_county_road_commission.py
│       ├── byron_township.py
│       ├── cascade_township.py
│       ├── gaines_township.py
│       ├── hastings_city.py
│       ├── hastings_township.py
│       ├── kent_county.py
│       ├── kentwood.py
│       ├── lowell.py
│       ├── rockford.py
│       └── wyoming.py
└── officials/
    └── mi/                         <- YAML seed files: current elected officials per body
        ├── kent-county-mi.yaml
        ├── barry-county-mi.yaml
        ├── hastings-city-mi.yaml
        └── hastings-township-mi.yaml
```

---

## Output schema

Every scraper returns `list[MeetingAsset]`. Serialized to JSON:

```json
{
  "org_slug": "ada-township-mi",
  "body_name": "Ada Township Planning Commission",
  "place": "Ada Township",
  "state": "mi",
  "asset_type": "agenda",
  "meeting_date": "2026-03-17",
  "title": "Ada Township Planning Commission Agenda — 2026-03-17",
  "url": "https://adatwpmi.documents-on-demand.com/Document/abc123/pc-agenda-03-17-2026.pdf",
  "source_url": "https://adatwpmi.documents-on-demand.com/"
}
```

`asset_type` is one of: `agenda` | `minutes` | `packet` | `notice` | `document`

---

## Adding a new body

**If it's on a supported platform** (CivicEngage, PrimeGov, BoardDocs, BoardBook, Ameriscan DoD), add an entry to `registry/michigan.yaml` and you're done:

```yaml
- name: "City of Example City Commission"
  org_slug: "example-city-mi"
  place: "Example City"
  level: city
  platform: civicengage
  platform_url: "https://www.examplecity.gov/AgendaCenter"
  priority: 2
```

**If it's a custom site**, also write a scraper in `scrapers/direct/` and register it in `DIRECT_SCRAPERS` in `run.py`. See `scrapers/direct/hastings_township.py` for the simplest example or `scrapers/direct/wyoming.py` for a complex multi-category AJAX site.

### Registry fields

| Field | Description |
|---|---|
| `name` | Display name of the governing body |
| `org_slug` | Unique kebab-case key used everywhere |
| `place` | City or county name |
| `level` | `county` / `city` / `township` / `school` |
| `platform` | `primegov` / `civicengage` / `boarddocs` / `boardbook` / `direct` |
| `scraper` | (direct only) module name in `scrapers/direct/` |
| `platform_url` | Full URL to agenda center or public portal |
| `priority` | `1` = high-population, `2` = medium, `3` = rural/low volume |

---

## Platform coverage map

The platform scrapers are reusable across any Michigan body on that system:

| Platform | Used by | Notes |
|---|---|---|
| **PrimeGov** | Grand Rapids, many mid-size cities | Clean JSON API, best data quality |
| **CivicEngage** | East Grand Rapids, Caledonia Township, 200+ MI bodies | Server-rendered HTML, `ViewFile` links |
| **BoardDocs** | GRPS, Thornapple Kellogg, most MI school districts | Public meeting list via SEO endpoint; documents require auth |
| **BoardBook** | Forest Hills Schools, many rural districts | Full history, no JS rendering needed |
| **Ameriscan DoD** | Ada Township, Byron Township | AJAX search API, 500-result cap, search year-by-year |
| **Revize CMS** | Barry County, Kentwood, Rockford, Lowell, Alpine, Gaines | PDF links in HTML; CDN base URL varies per install |
| **MuniCMS** | Cascade Township | UUID-based attachment URLs |

---

## Docker

```bash
docker build -t opencommunity-scrapers:latest .

# All bodies, segmented output
docker run --rm \
  -v $(pwd)/output:/output \
  opencommunity-scrapers:latest

# Single body
docker run --rm \
  -v $(pwd)/output:/output \
  -e SCRAPE_SLUG=grand-rapids-mi \
  opencommunity-scrapers:latest
```

### Environment variables

| Variable | Default | Description |
|---|---|---|
| `SCRAPE_SLUG` | _(all)_ | Run only this `org_slug` |
| `SCRAPE_PLACE` | _(all)_ | Run only bodies in this place |
| `SCRAPE_START` | 90 days ago | Earliest meeting date |
| `SCRAPE_END` | today | Latest meeting date |
| `OUTPUT_DIR` | `/output` | Output directory inside container |
| `LOG_LEVEL` | `INFO` | Python logging level |

---

## Roadmap

### Now — Kent & Barry County (current)
23 bodies across 2 counties. Document discovery layer complete. Officials files exist for 4 of 23 bodies.

### Next
- Officials seed files for remaining 19 Kent/Barry bodies
- Scrapers for 3 bodies currently in registry but not yet built (Grandville, Hastings Area Schools, Delton Kellogg)

### V1.1 — Expand Kent County
Add remaining Kent County bodies: City of Walker, Lowell Township, Solon Township, Spencer Township, Vergennes Township, Nelson Township.

### V1.2 — Neighboring counties
Ottawa County (Holland, Zeeland, Grand Haven), Muskegon County, Allegan County — same platform mix, existing scrapers reuse directly.

### V2 — Statewide
All 83 Michigan counties. Prioritized by population: Wayne (Detroit), Oakland, Macomb, Washtenaw (Ann Arbor), Ingham (Lansing), Genesee (Flint), Kalamazoo, Saginaw, Jackson, Berrien. Target: 500+ bodies, 100,000+ records.

### Future
- GitHub Actions nightly runs with artifact storage
- `validate.py` to smoke-test a new registry entry before PR merge
- Auto-detection of new bodies from Michigan DTMB Minor Civil Division registry

---

## Contributing

The registry (`registry/michigan.yaml`) is the contribution surface. If you know a Michigan local government body that's missing:

1. Find their agenda/minutes page
2. Identify the platform (see platform map above)
3. Add an entry to `michigan.yaml`
4. Open a pull request

If the body uses a platform not yet supported, open an issue with the URL and we'll build the platform scraper so it serves all future bodies on that system.

---

## License

MIT. Data produced by the scrapers is public government information with no copyright claim.
