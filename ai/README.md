# AI Analysis

`ai.sh` dispatches named analysis tasks to a local AI model — no cloud account, no API key, no cost per document.

## Setup

```bash
# Run the setup wizard — detects Ollama or LMStudio on your machine
./ai/ai.sh --setup
```

Supports [Ollama](https://ollama.com) and [LMStudio](https://lmstudio.ai). Either works. A 7B instruction model handles government meeting records reliably — `qwen2.5:7b` is the default.

If your AI runs on a different machine on the same network:
```bash
# ~/.config/ai-sh/config
OLLAMA_API="http://192.168.1.x:11434"
PREFERRED_BACKEND="ollama"
MODEL="qwen2.5:7b"
```

## Usage

```bash
# Classify a document — what type, what topics, priority score, brief summary
./ai/ai.sh -t gov-tag packet.pdf

# Flag what residents should know about — votes, spending, service changes
./ai/ai.sh -t gov-alert packet.pdf

# Pull every motion, dollar amount, case number, and named individual into JSON
./ai/ai.sh -t gov-extract packet.pdf > facts.json

# Full structured extract — attendance, motions, votes, what was tabled
./ai/ai.sh -t gov-meeting-summary packet.pdf

# Plain-language citizen summary — what happened, why it matters, what's next
./ai/ai.sh -t gov-citizen packet.pdf
```

## Batch processing

```bash
# Process all new documents in a state's output directory
for pdf in output/mi/township/cascade-township-mi/*.pdf; do
    ./ai/ai.sh -t gov-alert "$pdf"
done
```

## What you get

**gov-tag** returns JSON:
```json
{
  "doc_type": "packet",
  "body_name": "Cascade Township Board of Trustees",
  "meeting_date": "2026-03-11",
  "topics": ["data-center", "zoning", "moratorium"],
  "priority": 9,
  "summary": "Board voted 4-1 to impose 6-month moratorium on new data center applications."
}
```

**gov-alert** returns prioritized story leads:
```
TIER 1 — High resident impact:
• Moratorium on new data center permits approved 4-1. Three applications pending.
• $215M mixed-use PUD at Thornapple River Dr — Planning Commission approval.

TIER 2 — Industry / policy intelligence:
• Township retained outside counsel for environmental review of data center impacts.
```

**gov-extract** returns every structured fact:
```json
{
  "motions": [{"text": "approve 180-day moratorium", "result": "passed", "vote": "4-1"}],
  "dollar_amounts": [{"amount": 215000000, "context": "Mosaic Properties PUD"}],
  "case_numbers": ["PC-2025-0847"],
  "individuals": ["Trustee Schuitmaker", "Trustee Christoffersen"]
}
```
