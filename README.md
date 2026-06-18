# OpenCommunity

[![CI](https://github.com/debatablellc/opencommunity-scrapers/actions/workflows/scrape.yml/badge.svg)](https://github.com/debatablellc/opencommunity-scrapers/actions)
[![Tests](https://img.shields.io/badge/tests-147%20passing-brightgreen.svg)](t/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**OpenCommunity is to local government what [OpenStates](https://openstates.org) is to state legislatures.**

OpenStates tracks every bill, vote, and legislator in 50 state capitols. OpenCommunity tracks the layer below — city councils, county boards, townships, and school boards — the government that decides where the data center gets built, whether your rent goes up, and what gets taught in your kids' schools. It scrapes their meeting records, reads the PDFs, and makes it all queryable.

The records are public. They're just not findable. This changes that.

---

## What the pipeline does

```
Registry YAML  →  Platform scrapers  →  meetings.json
                                              ↓
                                       PDF extraction
                                              ↓
                               votes · cases · dollar amounts
                               public comments · agenda items
                                              ↓
                                    DuckDB / Parquet
                                              ↓
                              Local AI (Ollama / LMStudio)
                                              ↓
                             gov-tag · gov-alert · gov-citizen
                              gov-transcript-map · gov-extract
                                              ↓
                              Debatable Platform (debatable.world)
```

1. **Scrape** — registry-driven. Add a YAML entry for any body on a supported platform; the scraper runs with no code changes.
2. **Extract** — `pdf_extract.py` downloads agendas and minutes and runs a suite of extractors: vote records, case numbers, dollar amounts, named applicants, public comment text, virtual meeting URLs.
3. **Query** — output lands in `output/{state}/{level}/{slug}/meetings.json` and a unified DuckDB file. Query with SQL or the `oc` CLI.
4. **AI** — optional downstream step in [debatable-rag-pipeline](https://github.com/debatablellc/debatable-rag-pipeline): `ai.sh` dispatches AI tasks (tagging, alerting, citizen summaries, voice mapping) to a local Ollama or LMStudio instance. No cloud API required — a 4B–7B model handles government minutes reliably because the semantic structure is consistent across jurisdictions even when formatting isn't.
5. **Publish** — ingested into the [Debatable](https://debatable.world) civic platform via `oc-ingest.py`, synced to prod automatically.

---

## Coverage

| State | Bodies | Records | Notes |
|---|---|---|---|
| Michigan | 200+ | 14,000+ | Kent, Ottawa, Allegan, Muskegon, Macomb, Oakland, Washtenaw, and 28 more counties |
| Ohio | 22 | 1,800+ | Columbus, Franklin County suburbs, Dayton metro |
| Indiana | 15 | 500+ | Indianapolis (Legistar), Hamilton County suburbs |

**Supported platforms** — any government body on these systems is a YAML entry, no code:

| Platform | Scale | Example deployments |
|---|---|---|
| **Legistar** (Granicus) | 500+ cities nationally | Detroit, Ann Arbor, Columbus, Indianapolis, NYC, Chicago, LA, SF, Minneapolis |
| **CivicEngage** | 3,000+ municipalities | Used by cities and townships across most states |
| **BoardDocs** | 10,000+ school boards | Dominant platform for K–12 school boards nationally |
| **BoardBook** | Hundreds of districts | School boards, regional agencies |
| **CivicWeb** / iCompass | Hundreds of townships | Common in Michigan, Ontario, midwest |
| **CivicClerk** (Granicus) | Hundreds of counties | County commissions, mid-size cities |
| **Granicus** (classic) | Legacy installs | Older Granicus RSS/MetaViewer |
| **PrimeGov** | Dozens of cities | Grand Rapids, others |
| **Foxbright** | Regional CMS | West Michigan school districts |
| **Revize** | Regional CMS | Kent County municipalities |
| **Documents on Demand** | Township CMS | Ameriscan-hosted townships |

Adding a new state = write a `registry/{state}.yaml`. Every platform scraper works verbatim.

---

## Quick start

```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install -r requirements.txt

# Run scrapers for Michigan (last 90 days)
python run.py --start 2025-01-01

# Run a single body
python run.py --slug cascade-township-mi

# Explore what you got
python other/bin/oc.py stats
python other/bin/oc.py search "data center"
python other/bin/oc.py meetings --slug ann-arbor-mi --limit 10
```

Or install the `oc` CLI globally:

```bash
pip install -e .
oc stats
oc search "housing" --tag zoning --since 30
oc bodies --state mi --level township
```

---

## The `oc` CLI

```
$ oc stats

  OpenCommunity Data Overview
  Segment dir: output/mi
  ────────────────────────────────────────────────────────────
  Bodies (orgs):   202
  Total records:   14,312

  By state:  mi:14312
  By level:  school:5841  township:3920  county:2180  city:2371
  By type:   agenda:6201  minutes:4890  packet:2180  notice:1041

  Top topic tags:
  zoning                        3201  ████████████████
  budget                        2801  ██████████████
  development                   2540  █████████████
  tax-abatement                 1830  █████████
  school-board                  1640  ████████
  planning-commission           1520  ███████
  data-center                    842  ████
  police-accountability          318  █
```

```
$ oc search "data center moratorium" --since 90

  4 results for 'data center moratorium'
  ────────────────────────────────────────────────────────────

  2026-03-11  cascade-township-mi  [packet]
  Cascade Township Board of Trustees
  Cascade Township Board of Trustees Packet 2026-03-11
  tags: data-center, zoning, township-board
  https://www.cascadetwp.com/docs/2026-03-11-packet.pdf
```

---

## The extraction layer

Running PDF extraction against scraped records:

```bash
python -m opencommunity.extract.pdf_extract \
    --segment-dir output/mi \
    --since-days 30 \
    --skip-existing \
    --max-pages 40 \
    --checkpoint output/extract_checkpoint.json
```

Each extracted record gets:

```json
{
  "org_slug": "cascade-township-mi",
  "meeting_date": "2026-03-11",
  "asset_type": "packet",
  "page_count": 47,
  "vote_records": [
    {
      "motion": "approve moratorium on new data center permit applications",
      "mover": "Trustee Schuitmaker",
      "seconder": "Trustee Christoffersen",
      "result": "passed",
      "vote_text": "IT WAS MOVED BY Trustee Schuitmaker AND SUPPORTED BY Trustee Christoffersen to approve..."
    }
  ],
  "dollar_amounts": [
    { "amount": 215000000.0, "context": "Mosaic Properties PUD — $215M mixed-use development" }
  ],
  "case_numbers": ["PC-2025-0847", "SUP-2026-0012"],
  "public_comments": [
    { "speaker": "Jane Resident", "sentiment": "opposed", "text": "..." }
  ],
  "tags": ["data-center", "zoning", "township-board", "development"]
}
```

**Extractors live in `opencommunity/extract/extractors/`** — each is a self-contained class with a `.extract(text)` interface. Adding a new signal means adding a new extractor file; the pipeline assembles them automatically.

| Extractor | What it finds |
|---|---|
| `VoteExtractor` | Roll-call votes (4 formats: Michigan motion style, Robert's Rules, NYC roll-call, count) |
| `PublicCommentExtractor` | Speaker names, comment text, basic sentiment |
| `AgendaItemExtractor` | Numbered/lettered agenda items with titles |
| `CaseExtractor` | Planning case numbers, permit IDs, zoning docket numbers |
| `DollarAmountExtractor` | Dollar amounts with 120-char context window |
| `NamedOrgExtractor` | Organizations mentioned by name |
| `AttendeeExtractor` | Board members present/absent |
| `ResolutionExtractor` | Formal resolution language |
| `VirtualURLExtractor` | Zoom/Teams/WebEx/Meet meeting links |
| `FullTextTagger` | Topic tags from full document text |

---

## DuckDB — analytical queries

```bash
# Export to DuckDB + Parquet
python -m other.bin.export --segment-dir output/mi --output output/opencommunity --format both

# Query directly
duckdb output/opencommunity.duckdb
```

```sql
-- Bodies that haven't posted minutes in 6 months
SELECT org_slug, MAX(meeting_date) AS last_minutes
FROM meetings WHERE asset_type = 'minutes'
GROUP BY 1 HAVING last_minutes < CURRENT_DATE - INTERVAL 6 MONTHS
ORDER BY 2;

-- Every body that discussed data centers
SELECT DISTINCT place, body_name, meeting_date
FROM meetings WHERE list_contains(tags, 'data-center')
ORDER BY meeting_date DESC;

-- Dollar amounts extracted from Kent County PDFs
SELECT place, dollar_amount, context, meeting_date
FROM extracted_records, UNNEST(dollar_amounts)
WHERE county = 'kent' ORDER BY dollar_amount DESC LIMIT 20;
```

---

## What this found automatically

Every item below surfaced from a PDF that received zero advance media coverage:

| Finding | Source |
|---|---|
| Cascade Township 6-month data center moratorium — 3 applications pending at vote | Board packet, Mar 2026 |
| Kent County $20M opioid settlement — $855K/yr to prevention through 2038 | Executive Committee minutes |
| Ada Township $215M Mosaic Properties PUD approved | Planning Commission, Nov 2025 |
| Grand Rapids solar + RNG energy procurement | City Commission packet |
| 7 school districts with agendas but zero published minutes | Cross-registry analysis |
| Wyoming $6.5M brownfield plan at 3738 52nd St SE | City Council records |

---

## Adding a body

Any government body on a supported platform is a 7-line YAML entry. Open `registry/mi.yaml` and add:

```yaml
- name: "Vergennes Charter Township Board"
  org_slug: "vergennes-township-mi"
  place: "Vergennes Township"
  state: mi
  level: township
  platform: civicengage
  platform_url: "https://www.vergennestownship.org/AgendaCenter"
  priority: 2
```

Test it:
```bash
python run.py --slug vergennes-township-mi
cat output/mi/township/vergennes-township-mi/meetings.json | python -m json.tool | head -30
```

For a body with a custom website, write a direct scraper in `opencommunity/scrapers/direct/` — the simplest example is `hastings_township.py` (~50 lines). See [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Architecture

```
opencommunity/
├── schema.py              # MeetingAsset + Official dataclasses
├── tagger.py              # Tag assets from body name + title + full text
├── known_orgs.py          # Named org enrichment (national + state-specific)
├── orgs/
│   └── mi.yaml            # State-specific org aliases for enrichment
├── officials.py           # Official dataclass + loader
├── scrapers/
│   ├── platforms/         # Reusable: legistar, civicengage, boarddocs, ...
│   └── direct/            # One-off: cascade_township, kent_county, ...
└── extract/
    ├── pdf_extract.py     # Orchestrator: download → extract → write
    └── extractors/        # Individual signal extractors (one class per file)

registry/
├── mi.yaml                # 200+ Michigan bodies
├── oh.yaml                # 22 Ohio bodies
├── in.yaml                # 15 Indiana bodies
└── ...                    # ca, mn, ny, tx, wi, az, ga, pa stubs

run.py                     # Main runner — reads registry, dispatches scrapers
other/bin/                 # CLI tools (oc, dashboard, export, digest, alert, ...)
t/                         # 147 tests — schema, scrapers, taggers; no network calls
```

Everything that knows about a specific government body lives in the registry YAML. The `opencommunity/` package is state-agnostic.

---

## Running the tests

```bash
python -m pytest t/ -v
# 147 tests, ~2 seconds, no network calls
```

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full guide. The short version:

- **Add a body** — find the platform URL, add a YAML entry to `registry/{state}.yaml`, verify it returns records, open a PR. No Python required.
- **Fix a scraper** — look at the failing CI run, reproduce locally with `python run.py --slug {slug}`, fix and test.
- **Add a new state** — create `registry/{state}.yaml` with `state: xx` on each entry. The platform scrapers need no changes.
- **Add an extractor** — create `opencommunity/extract/extractors/yourextractor.py` with a class that exposes `.extract(text: str) -> list[dict]`. Import it in `__init__.py` and wire it into `pdf_extract.py`.

---

## License

MIT. All data is sourced from public government records.
