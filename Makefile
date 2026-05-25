# OpenCommunity Scrapers — developer shortcuts
# Usage: make <target>

.PHONY: help install test lint probe scrape-mi scrape-oh scrape-in extract export reports clean

PYTHON    := python3
SEGMENT   := output/mi
OH_SEGMENT := output/oh
IN_SEGMENT := output/in
START     := $(shell date -d '30 days ago' +%Y-%m-%d 2>/dev/null || date -v-30d +%Y-%m-%d)

help:
	@echo "OpenCommunity Scrapers"
	@echo ""
	@echo "Setup:"
	@echo "  make install        Install Python dependencies"
	@echo ""
	@echo "Development:"
	@echo "  make test           Run the test suite"
	@echo "  make lint           Run ruff linter"
	@echo "  make probe URL=https://...   Identify platform, confirm endpoint, get YAML entry"
	@echo ""
	@echo "Scraping (Michigan):"
	@echo "  make scrape-mi      Run all Michigan scrapers (last 30 days)"
	@echo "  make scrape-mi SLUG=cascade-township-mi   Run a single body"
	@echo ""
	@echo "Scraping (Ohio — beta):"
	@echo "  make scrape-oh      Run all Ohio scrapers (last 30 days)"
	@echo "  make scrape-oh SLUG=dublin-oh             Run a single body"
	@echo ""
	@echo "Scraping (Indiana — beta):"
	@echo "  make scrape-in      Run all Indiana scrapers (last 30 days)"
	@echo "  make scrape-in SLUG=indianapolis-in       Run a single body"
	@echo ""
	@echo "Pipeline:"
	@echo "  make extract        Extract text from PDFs (Michigan, incremental)"
	@echo "  make export         Export DuckDB + Parquet (Michigan)"
	@echo "  make reports        Generate all accountability reports"
	@echo ""
	@echo "Utilities:"
	@echo "  make calendar       Print upcoming meetings (next 7 days)"
	@echo "  make search Q='...' Full-text search across all records"
	@echo "  make clean          Remove generated output and reports"

install:
	pip install -r requirements.txt

test:
	$(PYTHON) -m pytest tests/ -v

lint:
	$(PYTHON) -m ruff check . --select E,F,W

# ── Michigan ──────────────────────────────────────────────────────────────────

scrape-mi:
ifdef SLUG
	$(PYTHON) run.py --slug $(SLUG) --segment-dir $(SEGMENT) --start $(START)
else
	$(PYTHON) run.py --segment-dir $(SEGMENT) --start $(START)
endif

probe:
ifdef URL
	$(PYTHON) tools/probe.py $(URL)
else
	@echo "Usage: make probe URL=https://www.yourgovbody.org/AgendaCenter"
endif

extract:
	$(PYTHON) -m opencommunity.extract.pdf_extract \
		--segment-dir $(SEGMENT) \
		--since-days 30 \
		--skip-existing \
		--delay 1.0 \
		--max-pages 40 \
		--global-max 200 \
		--checkpoint output/extract_checkpoint.json

export:
	$(PYTHON) -m tools.export \
		--segment-dir $(SEGMENT) \
		--output output/opencommunity \
		--format both

reports:
	$(PYTHON) -m tools.dashboard          --segment-dir $(SEGMENT) --output reports/dashboard.html
	$(PYTHON) -m tools.report_transparency --segment-dir $(SEGMENT) --format text
	$(PYTHON) -m tools.report_anomaly      --segment-dir $(SEGMENT)
	$(PYTHON) -m tools.report_calendar     --segment-dir $(SEGMENT) --format html --output reports/calendar.html
	$(PYTHON) -m tools.foia                --segment-dir $(SEGMENT) --format html --output reports/foia.html

calendar:
	$(PYTHON) -m tools.report_calendar --segment-dir $(SEGMENT)

search:
ifdef Q
	$(PYTHON) -m tools.search --segment-dir $(SEGMENT) --query "$(Q)"
else
	$(PYTHON) -m tools.search --segment-dir $(SEGMENT) --interactive
endif

# ── Ohio (beta) ───────────────────────────────────────────────────────────────

scrape-oh:
ifdef SLUG
	$(PYTHON) run.py --registry registry/ohio.yaml --slug $(SLUG) --segment-dir $(OH_SEGMENT) --start $(START)
else
	$(PYTHON) run.py --registry registry/ohio.yaml --segment-dir $(OH_SEGMENT) --start $(START)
endif

# ── Indiana (beta) ───────────────────────────────────────────────────────────

scrape-in:
ifdef SLUG
	$(PYTHON) run.py --registry registry/indiana.yaml --slug $(SLUG) --segment-dir $(IN_SEGMENT) --start $(START)
else
	$(PYTHON) run.py --registry registry/indiana.yaml --segment-dir $(IN_SEGMENT) --start $(START)
endif

# ── Housekeeping ──────────────────────────────────────────────────────────────

clean:
	rm -rf output/ reports/ __pycache__ **/__pycache__ .pytest_cache
