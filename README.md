# OpenCommunity

[![CI](https://github.com/debatablellc/opencommunity-scrapers/actions/workflows/scrape.yml/badge.svg)](https://github.com/debatablellc/opencommunity-scrapers/actions)
[![Tests](https://img.shields.io/badge/tests-147%20passing-brightgreen.svg)](t/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Ask questions about what your local government is doing. Get real answers, backed by primary sources.**

<!-- To record a demo GIF: python tools/demo_record.py --to-svg -->
<!-- Then replace this comment with: ![OpenCommunity demo](demo.svg) -->

OpenCommunity turns public government meeting records into a searchable civic intelligence base you can query in plain English — using a local AI running entirely on your own machine. No API keys, no cloud, no subscription.

The records are public. The tools are free.

---

## See it in action

```
$ python tools/oc-tui.py --ask "What did the planning commission vote on recently?"

OpenCommunity · civic intelligence
Searching: What did the planning commission vote on recently?

Sources (4):
  [82%] 2026-05-13  Board of Trustees Packet
  [71%] 2026-03-02  Planning Commission Packet
  [KW]  2026-05-13  Board of Trustees Packet
  [65%] 2025-11-19  Planning Commission Packet

AI: gemma3:4b (ollama)

The Cascade Township Planning Commission has reviewed two significant PUD amendments recently.
On March 2, 2026, the Commission considered an ordinance to amend the Sentinel Pointe PUD.
On May 13, 2026, the Board of Trustees took up Ordinance 006-2026 to amend the Waterfall
Shoppes PUD — the ordinance was posted for public review prior to the vote.

Source: Cascade Twp Board Packet 2026-05-13 · cascadetwp.com/media/...
```

Or launch the full terminal:

```bash
python tools/oc-tui.py
```

---

## Quick start

**Docker — no setup, one command:**
```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers

# Try the demo right now (no AI, no data needed):
docker compose run tui --demo

# Full setup:
docker compose run setup                      # scrape cascade-township-mi + build index
docker compose --profile ai up -d ollama      # start local AI (Ollama)
docker compose run ollama-pull                # pull gemma3:4b model (once)
docker compose run tui                        # launch the terminal
```

**Local install:**
```bash
pip install -r requirements.txt -r requirements-tui.txt
python run.py --slug cascade-township-mi
python tools/oc-vectorize.py
python tools/oc-tui.py
```

Ollama: `ollama pull gemma3:4b` — runs on any laptop, no GPU required.

---

## What it found automatically

Every item below came from a government PDF with zero prior media coverage:

| Finding | Source |
|---------|--------|
| Cascade Township 6-month moratorium on data center applications — 3 applications pending | Board packet, Mar 2026 |
| Kent County $20M opioid settlement — $855K/yr to prevention through 2038 | Executive Committee minutes |
| Ada Township $215M mixed-use development approved on Thornapple River Dr | Planning Commission, Nov 2025 |
| 7 school districts: agendas posted but no published minutes in 6 months | Cross-registry analysis |
| Grand Rapids solar + RNG energy procurement contract | City Commission packet |
| Wyoming $6.5M brownfield redevelopment at 3738 52nd St SE | City Council records |

---

## The terminal

`oc-tui.py` has three modes. **ASK is where most people spend their time.**

```
 OpenCommunity  ASK  BROWSE  PIPELINE                 ● ollama  566v
──────────────────────────────────────────────────────────────────────
 EVIDENCE 8          │ CIVIC INTELLIGENCE
 ─────────────────── │ ──────────────────────────────────────────────
  82% 2026-05-13     │ The Cascade Township Planning Commission has
      Board of Trus… │ reviewed two significant PUD amendments...
                     │
  71% 2026-03-02     │ On March 2, 2026, the Commission considered
      Planning Comm… │ an ordinance to amend Sentinel Pointe PUD.
                     │
  KW  2026-05-13     │ On May 13, 2026, the Board of Trustees took
      Board of Trus… │ up Ordinance 006-2026 (Waterfall Shoppes PUD).
──────────────────────────────────────────────────────────────────────
 ❯ What did the planning commission vote on recently?_
  Enter=ask  Tab=sources  ?=follow-up  /=new  b=browse  p=pipeline
```

| Mode | Key | Use it for |
|------|-----|------------|
| **ASK** | `/` | Ask anything in plain English. AI answers from real meeting records. |
| **BROWSE** | `b` | Navigate orgs → meetings → read AI analysis of any document. |
| **PIPELINE** | `p` | Scrape, extract, AI-tag, and re-index meetings. |

**ASK shortcuts:** `Tab` — navigate sources · `Enter` on source — read full text inline · `?` — ask a follow-up (retains conversation history) · `u` — update vector index in background · `/` — new question

---

## Add your city

Most government sites run one of ten common platforms. Adding a body is a config entry:

```bash
# Identify the platform
python tools/probe.py https://yourcity.gov/AgendaCenter

# Add to registry/mi.yaml (or oh.yaml, in.yaml):
# - name: "Example City Commission"
#   org_slug: example-city-mi
#   platform: civicengage
#   platform_url: https://examplecity.gov/AgendaCenter

# Run it
python run.py --slug example-city-mi
```

**Supported platforms:** Legistar · CivicEngage · BoardDocs · CivicClerk · BoardBook · CivicWeb · PrimeGov · Foxbright · Granicus · Revize · HTML

[→ Adding a body](DEVELOPMENT.md) | [→ Registry format](registry/mi.yaml)

---

## How the pipeline works

```
Government websites
       │
       ▼  run.py
PDF / HTML meeting packets
       │
       ▼  extract/pdf_extract.py
Votes · dollar amounts · agenda items · attendees · case numbers
       │
       ▼  oc-ai-tag.py  (local Ollama/LMStudio, no cloud)
AI tags: topic · priority · resident-impact alerts · summary
       │
       ▼  oc-vectorize.py  (fastembed + Qdrant, CPU-only)
Vector index for semantic search
       │
       ▼  oc-tui.py  →  plain-English questions
Real answers with primary source citations
```

A 4B instruction model handles government meeting records reliably. The structure of motions, votes, and dollar amounts is consistent across jurisdictions even when document formatting varies.

---

## Coverage

| State | Bodies | Notes |
|-------|--------|-------|
| Michigan | 202 | Active — all verified |
| Ohio | 22 | Active |
| Indiana | 15 | Active (some partial) |

Kent County (MI) fully covered: 40+ bodies including all 7 BoardDocs school districts.
Ottawa, Barry, Muskegon, Allegan, Grand Traverse counties added.

---

## Repository layout

```
run.py                       Main scraper runner
registry/                    Government body registry (YAML, by state)
opencommunity/               Core library
  scrapers/platforms/        Platform scrapers (civicengage, boarddocs, legistar…)
  extract/                   PDF extraction pipeline
  schema.py                  MeetingAsset dataclass
tools/                       All CLI tools
  oc-tui.py                 Civic intelligence terminal  ← start here
  oc-vectorize.py           Build the Qdrant vector index
  probe.py                  Identify a government site's platform
  search.py                 Command-line search (no TUI)
  export.py                 Export to DuckDB / Parquet
  report_*.py               Coverage, transparency, money, beat reports
t/                           Tests (147 passing, ~2s, no network calls)
```

---

## For developers

```bash
# Run tests
pytest t/ -q

# Coverage report across all registered bodies
python tools/report_coverage.py --segment-dir output/mi --format text

# Transparency report (who's posting minutes on time?)
python tools/report_transparency.py --segment-dir output/mi

# Export everything to Parquet for analysis
python tools/export.py --segment-dir output/mi --output output/export --format parquet
```

---

## Live example

[debatable.world](https://debatable.world) — a citizen civic platform for Cascade Township, MI, built entirely on this pipeline. The AI chat, meeting feed, and knowledge base pull directly from OpenCommunity data.

---

---

## Record a demo GIF

```bash
# Record a scripted demo (~64 seconds)
python tools/demo_record.py --output demo.cast

# Convert to SVG (embeds directly in GitHub READMEs)
pip install termtosvg
termtosvg render demo.cast demo.svg

# Or convert to GIF with agg (cargo install agg)
agg --cols 160 --rows 42 --theme monokai demo.cast demo.gif
```

The demo script (`tools/demo_record.py`) uses `pexpect` to drive the TUI with
scripted keystrokes — three AI questions, a follow-up, source browsing, and BROWSE mode.
Edit `DEMO_SCRIPT` in that file to customize the sequence.

---

## Related projects

- **[Free Law Project / Juriscraper](https://free.law/projects/juriscraper/)** — structured scraping of court opinions and oral arguments across US federal and state courts. A natural complement to OpenCommunity for full civic intelligence: legislative + administrative (us) + judicial (Juriscraper). Future integration could pull case numbers from meeting minutes to court docket records automatically.
- **[GDELT](https://www.gdeltproject.org/)** — global event database; already integrated for national news enrichment in ASK mode.

[DEVELOPMENT.md](DEVELOPMENT.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [opencommunityproject.org](https://opencommunityproject.org) · MIT License
