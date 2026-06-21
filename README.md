# OpenCommunity

[![CI](https://github.com/debatablellc/opencommunity-scrapers/actions/workflows/scrape.yml/badge.svg)](https://github.com/debatablellc/opencommunity-scrapers/actions)
[![Tests](https://img.shields.io/badge/tests-176%20passing-brightgreen.svg)](t/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Ask questions about what your local government is doing. Get real answers, backed by primary sources.**

OpenCommunity collects meeting records from any government body, extracts structured data from the documents, and gives you a terminal where you can ask plain-English questions about what your local government is actually doing — using a local AI that runs entirely on your own machine. No API keys, no cloud, no subscription.

---

![OpenCommunity ASK mode — answer with cited sources](screenshots/oc-tui-chat-answer.png)

*ASK mode — AI answer with 13 source documents ranked by relevance. Press `Tab` to read a source, `?` for a follow-up.*

---

## Quick start

```bash
git clone https://github.com/debatablellc/opencommunity-scrapers
cd opencommunity-scrapers
pip install -r requirements.txt

# Scrape a body
python run.py --slug cascade-township-mi

# Extract structured data from the PDFs
python -m opencommunity.extract.pdf_extract --segment-dir output/mi --since-days 90 --skip-existing

# Open the terminal
python tools/oc-tui.py
```

You need [Ollama](https://ollama.ai) or [LMStudio](https://lmstudio.ai) running locally. Pull any instruction-tuned model — `gemma3:4b` works well and runs on a laptop.

---

## Three modes

**ASK** — Type a question, get an AI answer with citations. Follow-up questions retain the conversation. Sources link to the original government PDFs.

**BROWSE** — Navigate all registered bodies, drill into meeting history, read documents in a structured reader, and get an AI **body brief** — a synthesis of what a body has been doing across all recent meetings.

![OpenCommunity BROWSE mode with body brief](screenshots/oc-tui-browse-body-brief.png)

*BROWSE mode — cascade-township-mi selected. Body brief on the right synthesizes topics, decisions, vote patterns, and public voice across 24 meetings.*

**PIPELINE** — Run scrape, extract, and AI analysis jobs across your full registry from the same interface.

---

## Add your city

Most government sites run one of ten common platforms. Adding a body is a YAML entry:

```yaml
# registry/mi.yaml
- name: "Example City Commission"
  org_slug: example-city-mi
  platform: civicengage
  platform_url: https://examplecity.gov/AgendaCenter
```

Then `python run.py --slug example-city-mi`.

**Supported platforms:** Legistar · CivicEngage · BoardDocs · CivicClerk · BoardBook · CivicWeb · PrimeGov · Foxbright · Granicus · Revize · HTML

---

## Coverage

OpenCommunity works in any US state. Registry files exist for all 50 states — add
a body with a 7-line YAML entry and it scrapes immediately.

| State | Bodies | Status |
|-------|--------|--------|
| Michigan | 202 | Active — fully verified |
| Ohio | 22 | Active |
| Indiana | 15 | Active (partial) |
| All other states | — | Registry files ready, contributions welcome |

---

## Live example

[debatable.world](https://debatable.world) — a civic intelligence platform for Cascade Township, MI, built on this pipeline.

---

[Documentation](https://opencommunityproject.org/docs) · [opencommunityproject.org](https://opencommunityproject.org) · MIT License
