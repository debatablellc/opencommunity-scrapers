# OpenCommunity

[![CI](https://github.com/debatablellc/opencommunity-scrapers/actions/workflows/scrape.yml/badge.svg)](https://github.com/debatablellc/opencommunity-scrapers/actions)
[![Tests](https://img.shields.io/badge/tests-147%20passing-brightgreen.svg)](t/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Open source infrastructure for civic intelligence. Collects public meeting records from city councils, county boards, townships, and school boards — across any jurisdiction — extracts structured signals from the documents, and runs AI analysis entirely on your own hardware.

**Live example:** [debatable.world](https://debatable.world) — a citizen civic platform built on this pipeline.

---

## What it found automatically

Every item below came out of a government PDF that received zero advance media coverage:

| Finding | Source |
|---|---|
| Cascade Township 6-month moratorium on new data center applications — 3 pending at vote | Board packet, Mar 2026 |
| Kent County $20M opioid settlement — $855K/yr allocated to prevention through 2038 | Executive Committee minutes |
| Ada Township $215M mixed-use development approved — Thornapple River Dr | Planning Commission, Nov 2025 |
| 7 school districts with agendas posted but no published minutes in 6 months | Cross-registry analysis |
| Grand Rapids solar + RNG energy procurement contract | City Commission packet |
| Wyoming $6.5M brownfield redevelopment plan at 3738 52nd St SE | City Council records |

---

## Get started

```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install -r requirements.txt

# Scrape a government body
python run.py --slug cascade-township-mi

# Launch the terminal dashboard
python tools/oc-tui.py
```

The TUI auto-builds a DuckDB from scraped records, shows coverage and topic stats, and lets you run any AI task against any document — output streams in live. No separate export step needed.

---

## Add your city

Most government websites run on one of ten widely-deployed platforms. Adding a new body is a short configuration file entry — no programming required.

```bash
# Identify which platform your city uses and generate the config entry
python tools/probe.py https://yourcity.gov/AgendaCenter

# Test it immediately
python run.py --slug your-city-xx
```

[→ Adding a body](DEVELOPMENT.md#adding-a-new-government-body) | [→ Registry format](registry/mi.yaml)

**Supported platforms** — one scraper covers every body on that system:

| Platform | Scale |
|---|---|
| Legistar (Granicus) | 500+ cities — Detroit, Ann Arbor, NYC, Chicago, LA |
| CivicEngage | 3,000+ municipalities |
| BoardDocs | 10,000+ school boards |
| CivicClerk (Granicus) | Hundreds of county commissions |
| BoardBook | School boards, regional agencies |
| CivicWeb / iCompass | Townships, mid-size cities |
| PrimeGov | Dozens of cities |
| Foxbright | Regional CMS |
| Granicus (classic) | Legacy installs |
| HTML Board | Generic static HTML pages |

---

## AI analysis — your hardware, your data

After scraping, `ai/ai.sh` runs named AI tasks against the downloaded documents using Ollama or LMStudio running on your own machine. No cloud account. No API key. No cost per document.

```bash
# Setup (one time — detects Ollama or LMStudio automatically)
./ai/ai.sh --setup

# Analyze a meeting packet
./ai/ai.sh -t gov-tag     output/mi/township/cascade-township-mi/packet.pdf
./ai/ai.sh -t gov-alert   output/mi/township/cascade-township-mi/packet.pdf
./ai/ai.sh -t gov-extract output/mi/township/cascade-township-mi/packet.pdf
```

A 7B instruction model handles government meeting records reliably — the structure of motions, votes, dollar amounts, and case numbers is consistent across jurisdictions even when document formatting varies.

[→ AI setup and task reference](ai/README.md)

---

## The ecosystem

```
OpenCommunity (this repo)
Scrapes records → extracts structured signals → local AI analysis
        ↓                                ↓
debatable.world                  debatable.us
Citizen civic platform           Government office portal
Live hearings · civic AI         Meeting briefs · constituent signal
KB for every local decision      OMA compliance · case tracking
```

---

## Architecture

```
opencommunity/
├── scrapers/platforms/     # Platform scrapers (civicengage, boarddocs, legistar, ...)
├── scrapers/direct/        # Custom scrapers for non-platform sites
├── extract/extractors/     # Votes, dollar amounts, case numbers, public comment, ...
└── schema.py               # MeetingAsset dataclass

registry/
├── mi.yaml                 # Michigan bodies (200+)
└── oh.yaml  in.yaml  ...   # Ohio, Indiana, and stub registries for other states

ai/
└── ai.sh                   # Local AI dispatcher — Ollama and LMStudio

tools/
└── oc-tui.py           # Terminal dashboard: browse + live AI analysis
    oc.py               # CLI: search, stats, bodies
    probe.py            # Identify a city's platform and generate config
    export.py           # Export to DuckDB / Parquet
    report_*.py  ...

run.py                      # Main runner — reads registry, dispatches scrapers
```

Tests: `python -m pytest t/ -v` — 147 tests, ~2 seconds, no network calls.

---

[DEVELOPMENT.md](DEVELOPMENT.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · MIT License
