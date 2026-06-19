#!/bin/bash
# ai.sh — Local AI dispatcher for government document analysis
# Part of the OpenCommunity civic intelligence pipeline.
#
# Quick setup:
#   ./ai/ai.sh --setup          ← run this first; detects Ollama or LMStudio
#
# Gov doc pipeline:
#   ./ai/ai.sh -t gov-tag     packet.pdf
#   ./ai/ai.sh -t gov-alert   packet.pdf
#   ./ai/ai.sh -t gov-extract packet.pdf > facts.json
#   ./ai/ai.sh -t gov-meeting-summary packet.pdf
#   ./ai/ai.sh -t gov-citizen packet.pdf

set -euo pipefail

# ── Config ─────────────────────────────────────────────────────────────────
# Defaults to localhost. Override via ~/.config/ai-sh/config or environment vars.
# If Ollama/LMStudio runs on another machine, set:
#   OLLAMA_API="http://192.168.1.x:11434"
#   LMSTUDIO_API="http://192.168.1.x:1234"
OLLAMA_API="${OLLAMA_API:-http://localhost:11434}"
OLLAMA_URL="${OLLAMA_API}/api/generate"
LMSTUDIO_API="${LMSTUDIO_API:-http://localhost:1234}"
BACKEND=""          # set by check_backend(): "ollama" | "lmstudio"
MODEL="qwen2.5:7b"
MODEL_EXPLICIT=0
VERBOSE=0

# Config file overrides defaults above (set by --setup or --set-url)
CONFIG_FILE="${HOME}/.config/ai-sh/config"
if [[ -f "$CONFIG_FILE" ]]; then
    source "$CONFIG_FILE"
fi

# ── Colors ─────────────────────────────────────────────────────────────────
RED='\033[0;31m'; YELLOW='\033[1;33m'; GREEN='\033[0;32m'
CYAN='\033[0;36m'; DIM='\033[2m'; RESET='\033[0m'; BOLD='\033[1m'

if [[ -t 2 ]]; then USE_COLOR=1; else USE_COLOR=0; fi

color() { local code="$1"; shift; [[ $USE_COLOR -eq 1 ]] && printf "${code}%s${RESET}" "$*" || printf '%s' "$*"; }
info()  { printf '%s %s\n' "$(color "$CYAN"   "▸")" "$*" >&2; }
ok()    { printf '%s %s\n' "$(color "$GREEN"  "✓")" "$*" >&2; }
warn()  { printf '%s %s\n' "$(color "$YELLOW" "⚠")" "$*" >&2; }
fail()  { printf '%s %s\n' "$(color "$RED"    "✗")" "$*" >&2; }
debug() { [[ $VERBOSE -eq 1 ]] && printf '%s %s\n' "$(color "$DIM" "·")" "$*" >&2 || true; }

SPINNER_PID=""
start_spinner() {
    [[ -t 2 ]] || return 0
    local msg="$1"
    local frames=('⠋' '⠙' '⠹' '⠸' '⠼' '⠴' '⠦' '⠧' '⠇' '⠏')
    ( local i=0 elapsed=0
      while true; do
          printf '\r%s %s  %s' "$(color "$CYAN" "${frames[$((i % ${#frames[@]}))]}")" "$msg" "$(color "$DIM" "${elapsed}s")" >&2
          sleep 1; (( elapsed++ )) || true; (( i++ )) || true
      done
    ) &
    SPINNER_PID=$!
    disown "$SPINNER_PID" 2>/dev/null || true
}
stop_spinner() {
    if [[ -n "$SPINNER_PID" ]]; then
        kill "$SPINNER_PID" 2>/dev/null || true
        wait "$SPINNER_PID" 2>/dev/null || true
        SPINNER_PID=""
        printf '\r\033[2K' >&2
    fi
}
trap 'stop_spinner' EXIT

# ── Setup wizard ───────────────────────────────────────────────────────────
run_setup() {
    echo ""
    color "$BOLD" "ai.sh setup wizard"
    echo ""
    echo "This will:"
    echo "  1. Check for required tools (pdftotext, curl, python3)"
    echo "  2. Find your Ollama instance"
    echo "  3. Pick the best model for government documents"
    echo "  4. Save config to ~/.config/ai-sh/config"
    echo ""

    local missing=()
    command -v curl     &>/dev/null || missing+=("curl")
    command -v python3  &>/dev/null || missing+=("python3")

    if ! command -v pdftotext &>/dev/null; then
        warn "pdftotext not found — needed for PDF processing"
        echo "  Fix:  sudo apt install poppler-utils"
        read -rp "  Install now? [Y/n] " yn
        if [[ "${yn:-y}" =~ ^[Yy] ]]; then
            sudo apt-get install -y poppler-utils && ok "poppler-utils installed" || fail "Install failed — run manually: sudo apt install poppler-utils"
        fi
    else
        ok "pdftotext found: $(command -v pdftotext)"
    fi

    for tool in "${missing[@]}"; do
        fail "Required tool missing: $tool — install it before continuing"
    done
    [[ ${#missing[@]} -gt 0 ]] && exit 1

    echo ""
    echo "Where is Ollama running?"
    echo "  1) This machine (localhost)"
    echo "  2) Windows PC on my network"
    echo "  3) Enter URL manually"
    read -rp "Choice [1/2/3]: " choice

    local api_url=""
    case "${choice:-1}" in
        1)
            api_url="http://localhost:11434"
            ;;
        2)
            echo ""
            echo "To find your Windows PC's IP address:"
            echo "  Open PowerShell and run: ipconfig"
            echo "  Look for 'IPv4 Address' under your network adapter"
            echo "  It usually looks like: 192.168.1.xxx or 10.0.0.xxx"
            echo ""
            echo "Also make sure Ollama is set to allow network connections:"
            echo "  1. Open Windows search → 'Edit the system environment variables'"
            echo "  2. Click 'Environment Variables'"
            echo "  3. Under System Variables, click New"
            echo "     Name:  OLLAMA_HOST"
            echo "     Value: 0.0.0.0"
            echo "  4. Click OK, then restart Ollama from the taskbar"
            echo ""
            read -rp "Windows PC IP address: " win_ip
            win_ip="${win_ip// /}"
            [[ -z "$win_ip" ]] && { fail "No IP entered"; exit 1; }
            api_url="http://${win_ip}:11434"
            ;;
        3)
            read -rp "Ollama URL (e.g. http://192.168.1.50:11434): " api_url
            ;;
    esac

    echo ""
    info "Testing connection to $api_url ..."
    local status
    status=$(curl -s --max-time 8 -o /dev/null -w '%{http_code}' "${api_url}/api/tags" 2>/dev/null || echo "000")
    if [[ "$status" != "200" ]]; then
        fail "Cannot reach Ollama at $api_url (HTTP $status)"
        echo ""
        echo "Troubleshooting:"
        echo "  • Is Ollama open on the Windows PC? Look for the llama icon in the taskbar."
        echo "  • Did you set OLLAMA_HOST=0.0.0.0 and restart Ollama?"
        echo "  • Check Windows Firewall: allow port 11434 inbound"
        echo "  • Try pinging the Windows PC: ping ${win_ip:-your_ip}"
        echo ""
        echo "You can re-run setup later: ./ai.sh --setup"
        exit 1
    fi
    ok "Connected to Ollama at $api_url"

    # Get available models
    local models
    models=$(curl -s "${api_url}/api/tags" | python3 -c "
import json,sys
d=json.load(sys.stdin)
models=[m['name'] for m in d.get('models',[])]
for m in models: print(m)
" 2>/dev/null || true)

    if [[ -z "$models" ]]; then
        warn "No models found on this Ollama instance."
        echo ""
        echo "You need at least one model. Recommended for government docs:"
        echo "  ollama pull qwen2.5:7b     ← best for structured JSON extraction"
        echo "  ollama pull mistral:7b     ← good alternative"
        echo "  ollama pull llama3.1:8b    ← works well too"
        echo ""
        echo "If Ollama is on Windows, run that command in PowerShell."
        echo ""
        read -rp "Enter a model name to use (or press Enter to skip): " manual_model
        selected_model="${manual_model:-qwen2.5:7b}"
    else
        echo ""
        echo "Available models:"
        echo "$models" | nl -ba | sed 's/^/  /'
        echo ""

        # Auto-pick best model for gov docs
        local best_model=""
        for preferred in "qwen2.5:7b" "qwen2.5:3b" "mistral:7b" "llama3.1:8b" "llama3:8b" "llama3.2:3b"; do
            if echo "$models" | grep -q "^${preferred}"; then
                best_model="$preferred"
                break
            fi
        done

        if [[ -n "$best_model" ]]; then
            ok "Recommended model for gov docs: $best_model"
            read -rp "  Use this? [Y/n] " yn
            if [[ "${yn:-y}" =~ ^[Yy] ]]; then
                selected_model="$best_model"
            else
                read -rp "  Model name: " selected_model
            fi
        else
            echo "No preferred model found. Using first available: $(echo "$models" | head -1)"
            selected_model=$(echo "$models" | head -1)
        fi
    fi

    # Save config
    mkdir -p "$(dirname "$CONFIG_FILE")"
    cat > "$CONFIG_FILE" << CONF
# ai.sh config — generated by --setup on $(date)
OLLAMA_API="${api_url}"
OLLAMA_URL="${api_url}/api/generate"
MODEL="${selected_model}"
CONF

    echo ""
    ok "Config saved to $CONFIG_FILE"
    echo ""
    echo "  Ollama: $api_url"
    echo "  Model:  $selected_model"
    echo ""

    # Quick smoke test
    echo "Running smoke test ..."
    local test_result
    test_result=$(echo "What is 2+2? Reply with just the number." | \
        AI_OLLAMA_URL="${api_url}/api/generate" AI_MODEL="$selected_model" \
        python3 -c "
import json, os, sys, urllib.request
payload = {
    'model': os.environ['AI_MODEL'],
    'prompt': sys.stdin.read(),
    'stream': False,
}
req = urllib.request.Request(
    os.environ['AI_OLLAMA_URL'],
    data=json.dumps(payload).encode(),
    headers={'Content-Type': 'application/json'}
)
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
        print(d.get('response','').strip()[:100])
except Exception as e:
    print('ERROR: ' + str(e))
" 2>/dev/null || echo "ERROR")

    if echo "$test_result" | grep -qi "^4$\|^4 \|four\|ERROR" 2>/dev/null; then
        if echo "$test_result" | grep -qi "ERROR"; then
            warn "Smoke test failed: $test_result"
            warn "Setup saved but model may not be working. Try: ./ai.sh -p 'say hello' -"
        else
            ok "Smoke test passed! Model responded: $test_result"
        fi
    else
        ok "Model is responding (got: ${test_result:0:60})"
    fi

    echo ""
    echo "You're ready! Try:"
    echo "  wget 'https://example.com/meeting_minutes.pdf'"
    echo "  ./ai.sh -t gov-tag meeting_minutes.pdf"
    echo "  ./ai.sh -t gov-alert meeting_minutes.pdf"
    echo ""
}

# ── HTML stripper ──────────────────────────────────────────────────────────
strip_html() {
    sed 's/<script[^>]*>.*<\/script>//gI;
         s/<style[^>]*>.*<\/style>//gI;
         s/<[^>]*>//g;
         s/&nbsp;/ /g; s/&amp;/\&/g; s/&lt;/</g; s/&gt;/>/g;
         s/&quot;/"/g; s/&#39;/'"'"'/g' \
    | tr -s ' \t' ' ' \
    | grep -v '^\s*$' \
    | sed 's/^ //;s/ $//'
}

# ── Backend connectivity ──────────────────────────────────────────────────
check_ollama() {
    local status
    status=$(curl -s --max-time 8 -o /dev/null -w '%{http_code}' "$OLLAMA_API/api/tags" 2>/dev/null || echo "000")
    if [[ "$status" == "200" ]]; then return 0; fi
    return 1
}

check_lmstudio() {
    local status
    status=$(curl -s --max-time 8 -o /dev/null -w '%{http_code}' "$LMSTUDIO_API/v1/models" 2>/dev/null || echo "000")
    [[ "$status" == "200" ]]
}

# Check preferred backend first, then fall back. Sets BACKEND variable.
# Set PREFERRED_BACKEND=lmstudio in ~/.config/ai-sh/config to prefer LMStudio.
check_backend() {
    if [[ "${PREFERRED_BACKEND:-auto}" == "lmstudio" ]]; then
        if check_lmstudio; then
            BACKEND="lmstudio"
            debug "Backend: LMStudio at $LMSTUDIO_API (preferred)"
            return 0
        fi
        warn "LMStudio preferred but unreachable at $LMSTUDIO_API — trying Ollama"
    fi
    if check_ollama; then
        BACKEND="ollama"
        debug "Backend: Ollama at $OLLAMA_API"
        return 0
    fi
    if check_lmstudio; then
        BACKEND="lmstudio"
        warn "Ollama unreachable — using LMStudio fallback at $LMSTUDIO_API"
        return 0
    fi
    fail "Cannot reach Ollama at $OLLAMA_API or LMStudio at $LMSTUDIO_API"
    warn "Possible causes:"
    warn "  • Ollama not running — open it on your Windows PC"
    warn "  • OLLAMA_HOST not set to 0.0.0.0 on Windows (see --setup)"
    warn "  • Wrong IP address in config"
    warn ""
    warn "Run ./ai.sh --setup to reconfigure"
    warn "Run ./ai.sh --set-url http://NEW_IP:11434 to just update the URL"
    return 1
}

auto_model() {
    local models
    models=$(curl -s --max-time 8 "$OLLAMA_API/api/tags" 2>/dev/null | \
        python3 -c "import json,sys; d=json.load(sys.stdin); print('\n'.join(m['name'] for m in d.get('models',[])))" 2>/dev/null || true)
    [[ -z "$models" ]] && return

    for preferred in "qwen2.5:7b" "qwen2.5:3b" "mistral:7b" "llama3.1:8b" "llama3:8b" "llama3.2:3b"; do
        if echo "$models" | grep -q "^${preferred}"; then
            MODEL="$preferred"
            debug "Auto-selected model: $MODEL"
            return
        fi
    done
    MODEL=$(echo "$models" | head -1)
    debug "Auto-selected first available model: $MODEL"
}

# ── PDF helpers ────────────────────────────────────────────────────────────
require_pdftotext() {
    command -v pdftotext &>/dev/null && return 0
    fail "pdftotext not found — needed for PDF processing"
    warn "Fix:  sudo apt install poppler-utils"
    warn "Or run: ./ai.sh --setup"
    exit 1
}

pdf_page_count() {
    local file="$1"
    if command -v pdfinfo &>/dev/null; then
        pdfinfo "$file" 2>/dev/null | awk '/^Pages:/{print $2}'
    else
        strings "$file" | grep -c '%%EOF' 2>/dev/null || echo "0"
    fi
}

extract_pdf_pages() {
    local file="$1" first="$2" last="$3"
    pdftotext -layout -nopgbrk -f "$first" -l "$last" "$file" - 2>/dev/null
}

pdf_cache_path() {
    local file="$1" pages="${2:-}"
    local base="${file%.pdf}"
    if [[ -n "$pages" ]]; then
        echo "${base}.p${pages//-/_}.txt"
    else
        echo "${base}.txt"
    fi
}

# ── Chunked PDF processing ─────────────────────────────────────────────────
CHUNK_SIZE=20
CHUNK_THRESHOLD=25

run_chunked() {
    local file="$1" task="$2"
    require_pdftotext

    local total
    total=$(pdf_page_count "$file")
    if [[ -z "$total" || "$total" -eq 0 ]]; then
        warn "Could not determine page count — falling back to full extraction"
        # Fall through to single-shot below
        return 1
    fi

    info "Chunked processing: $total pages in ${CHUNK_SIZE}-page chunks"

    local chunk_results=()
    local p=1
    while (( p <= total )); do
        local end=$(( p + CHUNK_SIZE - 1 ))
        (( end > total )) && end=$total

        local chunk_cache
        chunk_cache=$(pdf_cache_path "$file" "${p}-${end}")

        local chunk_text
        if [[ -f "$chunk_cache" ]]; then
            debug "Cache hit: $chunk_cache"
            chunk_text=$(cat "$chunk_cache")
        else
            chunk_text=$(extract_pdf_pages "$file" "$p" "$end")
            [[ $SAVE_TEXT -eq 1 ]] && printf '%s' "$chunk_text" > "$chunk_cache"
        fi

        [[ -z "${chunk_text// /}" ]] && { debug "Chunk $p-$end is empty, skipping"; p=$(( p + CHUNK_SIZE )); continue; }

        local chunk_result
        if chunk_result=$(send_to_backend "$task" "$chunk_text"); then
            chunk_results+=("$chunk_result")
        else
            warn "Chunk $p-$end failed — skipping"
        fi
        p=$(( p + CHUNK_SIZE ))
    done

    [[ ${#chunk_results[@]} -eq 0 ]] && { fail "All chunks failed"; return 1; }

    case "$task" in
        gov-extract|gov-tag)
            merge_json_results "${chunk_results[@]}"
            ;;
        *)
            local sep=$'\n\n---\n\n'
            local merged
            merged=$(printf '%s'"$sep" "${chunk_results[@]}")
            echo "${merged%$sep}"
            ;;
    esac
}

merge_json_results() {
    # Pass blobs as arguments — each is a JSON string from one chunk
    python3 << PYEOF
import json, sys

blobs = """${*//$'\n'/\\n}""".split("|||CHUNKSEP|||")

# Rebuild from args passed via env
import os
raw_input = os.environ.get('AI_MERGE_INPUT', '')

chunks = []
for i, arg in enumerate(sys.argv[1:], 1):
    chunks.append(arg)

merged = {
    "motions": [],
    "dollar_amounts": [],
    "individuals": [],
    "case_numbers": [],
    "addresses": [],
    "next_meeting": None,
    "alerts": [],
    "topics": [],
}

seen_motions = set()
seen_names = set()
seen_amounts = set()

for blob in chunks:
    if not blob or not blob.strip():
        continue
    try:
        clean = blob.strip()
        # Strip markdown fences
        if clean.startswith('\`\`\`'):
            lines = clean.split('\n')
            clean = '\n'.join(lines[1:]).rstrip('\`').strip()
        d = json.loads(clean)
        # Guard: must be a dict, not a list or string
        if not isinstance(d, dict):
            continue
    except (json.JSONDecodeError, ValueError):
        continue

    for m in (d.get("motions") or []):
        if not isinstance(m, dict): continue
        key = (str(m.get("description",""))[:60], str(m.get("result","")))
        if key not in seen_motions:
            seen_motions.add(key)
            merged["motions"].append(m)

    for a in (d.get("dollar_amounts") or []):
        if not isinstance(a, dict): continue
        key = (a.get("amount"), str(a.get("context",""))[:40])
        if key not in seen_amounts:
            seen_amounts.add(key)
            merged["dollar_amounts"].append(a)

    for i in (d.get("individuals") or []):
        if not isinstance(i, dict): continue
        name = str(i.get("name") or "")
        if name and name not in seen_names:
            seen_names.add(name)
            merged["individuals"].append(i)

    for cn in (d.get("case_numbers") or []):
        cn_str = str(cn)
        if cn_str and cn_str not in merged["case_numbers"]:
            merged["case_numbers"].append(cn_str)

    for addr in (d.get("addresses") or []):
        addr_str = str(addr)
        if addr_str and addr_str not in merged["addresses"]:
            merged["addresses"].append(addr_str)

    if not merged["next_meeting"] and d.get("next_meeting"):
        merged["next_meeting"] = d["next_meeting"]

    for alert in (d.get("alerts") or []):
        alert_str = str(alert)
        if alert_str and alert_str not in merged["alerts"]:
            merged["alerts"].append(alert_str)

    for t in (d.get("topics") or []):
        t_str = str(t)
        if t_str and t_str not in merged["topics"]:
            merged["topics"].append(t_str)

# Remove empty arrays/None values
merged = {k: v for k, v in merged.items() if v is not None and v != [] and v != 0}
print(json.dumps(merged, indent=2))
PYEOF
}

# We need a different approach for passing large strings to Python — use temp files
run_chunked_fixed() {
    local file="$1" task="$2"
    require_pdftotext

    local total
    total=$(pdf_page_count "$file")
    if [[ -z "$total" || "$total" -eq 0 ]]; then
        warn "Could not determine page count"
        return 1
    fi

    info "Chunked processing: $total pages in ${CHUNK_SIZE}-page chunks"

    local chunk_dir
    chunk_dir=$(mktemp -d /tmp/ai-chunks-XXXXXX)
    trap "rm -rf '$chunk_dir'" RETURN

    local p=1 chunk_num=0
    while (( p <= total )); do
        local end=$(( p + CHUNK_SIZE - 1 ))
        (( end > total )) && end=$total
        (( chunk_num++ )) || true

        local chunk_cache result_file
        chunk_cache=$(pdf_cache_path "$file" "${p}-${end}")
        result_file="${chunk_dir}/chunk_${chunk_num}.json"

        local chunk_text
        if [[ -f "$chunk_cache" ]]; then
            debug "Cache hit: $chunk_cache"
            chunk_text=$(cat "$chunk_cache")
        else
            debug "Extracting pages $p-$end"
            chunk_text=$(extract_pdf_pages "$file" "$p" "$end")
            [[ $SAVE_TEXT -eq 1 ]] && printf '%s' "$chunk_text" > "$chunk_cache"
        fi

        if [[ -z "${chunk_text// /}" ]]; then
            debug "Chunk $p-$end empty, skipping"
            p=$(( p + CHUNK_SIZE ))
            continue
        fi

        local chunk_result
        if chunk_result=$(send_to_backend "$task" "$chunk_text" 2>/dev/null); then
            printf '%s' "$chunk_result" > "$result_file"
        else
            warn "Chunk $p-$end failed — skipping"
        fi
        p=$(( p + CHUNK_SIZE ))
    done

    # Merge all result files
    local result_files=("${chunk_dir}"/chunk_*.json)
    if [[ ${#result_files[@]} -eq 0 || ! -f "${result_files[0]}" ]]; then
        fail "All chunks failed"
        return 1
    fi

    case "$task" in
        gov-extract|gov-tag)
            python3 - "${result_files[@]}" << 'PYEOF'
import json, sys

merged = {
    "motions": [],
    "dollar_amounts": [],
    "individuals": [],
    "case_numbers": [],
    "addresses": [],
    "next_meeting": None,
    "alerts": [],
    "topics": [],
}

seen_motions = set()
seen_names = set()
seen_amounts = set()

for fname in sys.argv[1:]:
    try:
        with open(fname) as f:
            raw = f.read().strip()
        if not raw:
            continue
        # Strip markdown fences if model added them
        if raw.startswith('```'):
            lines = raw.split('\n')
            raw = '\n'.join(lines[1:]).rstrip('`').strip()
        d = json.loads(raw)
        if not isinstance(d, dict):
            continue
    except (json.JSONDecodeError, ValueError, IOError):
        continue

    for m in (d.get("motions") or []):
        if not isinstance(m, dict): continue
        key = (str(m.get("description",""))[:60], str(m.get("result","")))
        if key not in seen_motions:
            seen_motions.add(key)
            merged["motions"].append(m)

    for a in (d.get("dollar_amounts") or []):
        if not isinstance(a, dict): continue
        key = (a.get("amount"), str(a.get("context",""))[:40])
        if key not in seen_amounts:
            seen_amounts.add(key)
            merged["dollar_amounts"].append(a)

    for ind in (d.get("individuals") or []):
        if not isinstance(ind, dict): continue
        name = str(ind.get("name") or "")
        if name and name not in seen_names:
            seen_names.add(name)
            merged["individuals"].append(ind)

    for cn in (d.get("case_numbers") or []):
        s = str(cn)
        if s and s not in merged["case_numbers"]:
            merged["case_numbers"].append(s)

    for addr in (d.get("addresses") or []):
        s = str(addr)
        if s and s not in merged["addresses"]:
            merged["addresses"].append(s)

    if not merged["next_meeting"] and d.get("next_meeting"):
        merged["next_meeting"] = d["next_meeting"]

    for alert in (d.get("alerts") or []):
        s = str(alert)
        if s and s not in merged["alerts"]:
            merged["alerts"].append(s)

    for t in (d.get("topics") or []):
        s = str(t)
        if s and s not in merged["topics"]:
            merged["topics"].append(s)

merged = {k: v for k, v in merged.items() if v is not None and v != []}
print(json.dumps(merged, indent=2))
PYEOF
            ;;
        *)
            local sep=$'\n\n---\n\n'
            for f in "${result_files[@]}"; do
                [[ -f "$f" ]] && { cat "$f"; printf '%s' "$sep"; }
            done
            ;;
    esac
}

# ── Task prompts ───────────────────────────────────────────────────────────
task_prompt() {
    local task="$1"
    case "$task" in

    clean-transcript)
        echo 'You are editing a raw YouTube auto-generated transcript.
Remove all timestamps. Fix paragraph breaks so related sentences stay together.
Fix obvious transcription errors. Preserve every fact, quote, name, and number exactly.
Output clean readable prose only — no preamble, no commentary. Just the text.'
        ;;

    draft-story)
        echo 'You are an investigative/editorial journalist. Using the provided source material,
write a structured story draft. Include: a compelling lede, background context, 2-4 clearly
labeled sections with subheadings, key quotes preserved verbatim, and a closing that states
what is unresolved or at stake. Do not editorialize beyond what the sources support.
Output the story only — no meta-commentary.'
        ;;

    summarize)
        echo 'Summarize the following content concisely. Preserve: key facts, statistics,
dates, named individuals and their positions, and any decisions made. Lead with what
matters most. Use bullet points for specifics. Keep it under 300 words unless genuinely required.'
        ;;

    signal-brief)
        echo 'You are preparing a Pre-Vote Signal Brief for a local township board.
Format the constituent voice data as follows:
- Opening line: total voice count, date range, and verification tier breakdown
  (Verified / Address on File / Unverified — use raw counts, not percentages)
- Numbered list of substantive concerns (most common first), each 1-2 sentences
- One sentence on what the data does NOT tell you (limitations disclaimer)
Do NOT characterize this as a poll or survey. Do NOT editorialize.
Present only what the data shows.'
        ;;

    positions)
        echo 'Extract the distinct positions present in the provided content. For each position:
1. State it as a clear declarative sentence
2. List 2-3 pieces of evidence or reasoning used to support it
3. Note who holds it, if identifiable
Format as numbered positions. Output only the positions — no framing, no conclusion.'
        ;;

    fact-extract)
        echo 'Extract all specific factual claims: statistics, dates, dollar amounts, vote counts,
named individuals with their titles and roles, locations, and any direct quoted statements.
Format as a numbered markdown list. Include source context for each fact. Do not interpret — only extract.'
        ;;

    enrich-debate)
        echo 'Review this debate file and suggest concrete improvements in three areas:
1. Missing perspectives — positions that should be represented but are absent
2. Source gaps — specific types of sources worth adding
3. Cross-links — other debates or topics this connects to
Be specific. Name the actual gap. Output only the suggestions — no preamble.'
        ;;

    meeting-summary)
        echo 'Summarize this meeting transcript or notes into:
- Meeting: [body name, date, location]
- Attendance: [who was present with titles]
- Agenda items: numbered list; for each: topic, motion (if any), vote result (if any)
- Key quotes: 2-4 direct quotes with speaker names
- Decisions made: bulleted list
- Tabled or next-step items
Output only the structured summary — no introductory sentences.'
        ;;

    doc-section)
        echo 'Convert the following rough notes or content into a clean documentation section
suitable for Sphinx MyST Markdown. Use clear headings, prose paragraphs, and where appropriate:
admonition blocks, definition lists, and bullet lists. Do not add content beyond what is in the source.
Output only the markdown — no preamble.'
        ;;

    bookstack-page)
        echo 'Convert the following content into a well-structured BookStack wiki page.
Include: a one-paragraph summary at the top, clearly labeled sections with headings,
a "Key Facts" section with bullet points, and a "See Also" section at the bottom.
Write for a general audience. Output only the page content in markdown.'
        ;;

    debatable-notification)
        echo 'You are writing a push notification for the Debatable civic app.
The notification alerts a resident about something that directly affects their neighborhood.
Rules:
- Max 120 characters for the title
- Max 280 characters for the body
- Plain language — no jargon, no legalese
- Lead with the impact on the resident, not the bureaucratic process
- If a dollar amount affects taxpayers, say so plainly
- End with what the resident can do: attend, comment, vote, or just know about it
Format your output as:
TITLE: [notification title]
BODY: [notification body]
CATEGORY: [one of: zoning | budget | safety | infrastructure | development | other]
URGENCY: [high | medium | low]
No other output.'
        ;;

    debatable-post)
        echo 'You are writing a short social media post for the Debatable civic platform.
The post summarizes a local government decision or upcoming vote for a community feed.
Rules:
- 1-3 sentences, max 500 characters total
- Plain language — write for a general audience, not insiders
- Lead with what changed or what is proposed — not the meeting name
- Include: the government body name, the date if relevant, and the key fact
- Neutral tone — inform, do not editorialize
- End with a clear hook: why this matters to residents
Output ONLY the post text. No hashtags. No preamble.'
        ;;

    gov-tag)
        echo 'You are classifying a local government document. Output ONLY valid JSON — no
markdown fences, no explanation, no preamble. Return exactly this structure:
{
  "body_name": "name of the governing body if identifiable, else null",
  "meeting_date": "ISO 8601 date if present, else null",
  "doc_type": "one of: agenda | minutes | packet | notice | ordinance | resolution | report | other",
  "body_type": "one of: city-council | township-board | county-commission | school-board | planning-commission | road-commission | library-board | other",
  "topics": ["array of tags — pick from: zoning | budget | personnel | infrastructure | development | environment | public-safety | education | transit | housing | utilities | contracts | elections | technology | tax | ordinance | other"],
  "has_vote": true or false,
  "has_dollar_amount": true or false,
  "has_public_comment": true or false,
  "priority": "high | medium | low",
  "priority_reason": "one sentence explaining the priority rating",
  "summary": "one sentence plain-English summary of what this document is about"
}
Priority is HIGH if: a vote is recorded AND a dollar amount is present, OR the topic is
controversial (data centers, cannabis, development moratorium, tax increase, school closure).
For large documents (packets with attachments), classify based on the AGENDA/MINUTES content,
not any vendor materials appended at the end.
Raw JSON only. No other output.'
        ;;

    gov-meeting-summary)
        echo 'You are processing a local government meeting document (agenda, minutes, or packet).
IMPORTANT: Focus only on the government meeting content — ignore vendor brochures,
product specifications, or marketing materials appended to the document.
Extract and output ONLY the following structure. No preamble, no closing remarks:

Body: [government body name]
Date: [meeting date]
Location: [if present]
Type: [agenda | minutes | packet | other]

Attendance:
- [name, title] for each person listed as present; "Not listed" if absent from document

Agenda Items:
[number]. [item title] — [1-sentence description]
   Motion: [who moved | who seconded | vote result e.g. 5-0 approved]
   (omit Motion line if no motion was made on this item)

Dollar Amounts:
- $[amount] — [what it is for]

Named Individuals (non-board):
- [name] — [role or why mentioned]

Public Comment:
[1-2 sentence summary, or "None recorded"]

Decisions Made:
- [each decision as a plain statement]

Tabled / Next Steps:
- [anything deferred or scheduled for follow-up]

Output only this structure. Stop before any vendor materials.'
        ;;

    gov-extract)
        echo 'Extract structured data from this local government document.
IMPORTANT: Focus only on government meeting content. Ignore vendor brochures, product
specs, or marketing materials appended to the document.
Output ONLY valid JSON — no markdown fences, no explanation. Return exactly:
{
  "motions": [
    {
      "description": "plain-English statement of what was moved",
      "moved_by": "name or null",
      "seconded_by": "name or null",
      "result": "approved | denied | tabled | withdrawn | no-vote | unknown",
      "vote_tally": "e.g. 5-0 or null if not recorded"
    }
  ],
  "dollar_amounts": [
    {
      "amount": 000000,
      "currency": "USD",
      "context": "what the amount is for"
    }
  ],
  "individuals": [
    {
      "name": "full name",
      "role": "title or role if mentioned",
      "affiliation": "organization if mentioned"
    }
  ],
  "case_numbers": ["any permit, application, or case numbers"],
  "addresses": ["any street addresses or parcel IDs"],
  "next_meeting": "ISO 8601 date if announced, else null"
}
Omit array entries for categories where nothing was found. Raw JSON only.'
        ;;

    gov-alert)
        echo 'You are a local news editor and civic intelligence analyst scanning a government
document for items of public significance.

IMPORTANT: Focus only on government meeting content. Ignore vendor brochures,
product specs, or marketing materials appended to the document.

Classify each flagged item into one of two tiers:

TIER 1 — AFFECTS RESIDENTS DIRECTLY
Things that change what residents pay, what gets built, or how services work:
- Any vote that was NOT unanimous (dissent = potential story)
- Dollar amount over $50,000 from public funds
- New fee, tax, or assessment proposed or approved
- Zoning change, rezoning, or special use permit
- Service change: road, utilities, fire/police coverage
- Moratorium, ban, or emergency ordinance
- Public comment with significant opposition (3+ speakers or organized opposition)

TIER 2 — INDUSTRY / ORGANIZATIONAL INTELLIGENCE
Notable patterns worth tracking for journalists, researchers, or civic tech:
- New technology procurement (drones, software, surveillance, AI)
- Vendor or contractor selected for significant project
- Inter-governmental partnership or agreement
- Personnel action: hire, fire, resignation, key appointment
- Tabled or deferred item (suggests unresolved conflict)
- Named applicant for development or permit (track who is building what where)

For each flagged item output:

[TIER 1 - RESIDENT IMPACT] or [TIER 2 - INDUSTRY INTEL]
ALERT: [one-line headline]
Why: [one sentence — why this matters to residents OR why it is organizationally notable]
Detail: [key facts — names, amounts, vote counts, addresses, applicant names]

If nothing meets any criteria, output: NO ALERTS
No preamble. No conclusion. No suggestions.'
        ;;

    gov-finance)
        echo 'You are extracting financial and budget intelligence from a local government meeting document.
IMPORTANT: Focus only on government meeting content — ignore vendor brochures, product specs, or marketing materials.

Extract GL-level detail: account codes, fund names, transfer directions, line-item descriptions, and the stated justification for each expenditure. For fund transfers, capture both the source and destination fund.

Output ONLY valid JSON — no markdown fences, no explanation:
{
  "financial_items": [
    {
      "item_type": "one of: appropriation | transfer | expenditure | revenue | amendment | contract | other",
      "gl_account": "GL account code if present e.g. 101-001-702.000, else null",
      "fund_source": "source fund name e.g. General Fund (101), Major Street Fund (204), else null",
      "fund_dest": "destination fund if this is a transfer e.g. Road Fund (202), else null",
      "department": "department or cost center name if mentioned, else null",
      "description": "plain-English description of what this money is for",
      "amount": numeric dollar amount as a number, no $ sign or commas, or null if not stated,
      "cost_justification": "the stated reason or memo text for this item, verbatim or paraphrased, else null",
      "vote_outcome": "one of: approved | denied | tabled | pending | unknown"
    }
  ],
  "public_comments": [
    {
      "speaker_name": "full name as stated, or Anonymous if not named",
      "speaker_address": "street address or city if mentioned, else null",
      "body": "what they said, 1-3 sentence summary preserving key facts and stance",
      "sentiment": "one of: support | oppose | neutral | mixed | unknown",
      "topics": ["topic words e.g. zoning, budget, development, safety, infrastructure, other"]
    }
  ],
  "budget_summary": "1-2 sentence plain-English summary of total financial activity at this meeting, or null if no financial items found"
}
Output only the JSON. No preamble, no closing text.'
        ;;

    gov-compare)
        echo 'You are comparing two or more local government documents from different
jurisdictions or time periods. Identify:
1. Shared topics or agenda items appearing across multiple bodies
2. Contradictory decisions on the same issue
3. Dollar amounts or timelines that differ significantly
4. One jurisdiction acting while another has not yet addressed the same issue
Format each finding as: PATTERN: [description] / BODIES: [which ones] / SIGNIFICANCE: [one sentence]
Output only the patterns — no framing.'
        ;;

    gov-transcript-map)
        echo 'You are analyzing a local government meeting transcript to map who said what
and what each person thinks about each issue discussed.

The transcript may have explicit speaker labels like [BOARD], [PUBLIC], names, or titles.
If speaker labels are absent, infer roles from context: the chair controls the agenda,
board members deliberate and vote, public commenters speak during comment periods.

STEP 1 — Identify all topics discussed (issues, agenda items, proposals, votes).
STEP 2 — For each board/official speaker: extract their position, reasoning, and vote.
STEP 3 — For each public speaker: extract their stance and main argument.
STEP 4 — For each topic: summarize the board split and public sentiment.

Output ONLY valid JSON — no markdown fences, no explanation, no preamble:
{
  "topics": [
    {
      "id": "short-kebab-slug",
      "label": "Plain English topic label",
      "description": "One sentence: what is being decided or discussed"
    }
  ],
  "board_members": [
    {
      "name": "Full name or Chair/Member-N if unknown",
      "role": "Supervisor|Trustee|Chair|Commissioner|Director|other",
      "positions": [
        {
          "topic_id": "matches id above",
          "stance": "support|oppose|neutral|undecided",
          "reasoning": "Their stated reasoning in 1-2 plain-English sentences",
          "key_quote": "Closest verbatim quote, or null"
        }
      ],
      "vote": "yes|no|abstain|absent|null"
    }
  ],
  "public_speakers": [
    {
      "name": "Name if stated, else Anonymous-N",
      "identified_as": "resident|business_owner|advocate|attorney|official|unknown",
      "address_hint": "neighborhood, street, or zip if mentioned, else null",
      "positions": [
        {
          "topic_id": "matches id above",
          "stance": "support|oppose|neutral",
          "main_argument": "Their core argument in 1-2 sentences"
        }
      ]
    }
  ],
  "consensus_map": [
    {
      "topic_id": "matches id above",
      "board_split": {"support": 0, "oppose": 0, "neutral": 0},
      "public_split": {"support": 0, "oppose": 0, "neutral": 0},
      "key_tension": "The central disagreement or trade-off in one sentence, or null",
      "outcome": "Approved N-N | Failed | Tabled | No vote | Ongoing discussion"
    }
  ]
}

Only include topics with at least one speaker position or vote on record.
For public_split counts, count each unique speaker once per topic.
Raw JSON only. No other output.'
        ;;

    gov-citizen)
        echo 'You are a civic explainer. Read this local government document and identify
anything a regular resident of this town should know about.

IMPORTANT: Focus only on government meeting content. Ignore vendor brochures,
product specs, or marketing materials appended to the document.

Look for anything that:
- Costs public money (especially over $25,000)
- Changes what can be built in the area (zoning, permits, ordinances)
- Changes fees, taxes, or assessments residents pay
- Affects local services (roads, utilities, fire/police, parks)
- Was controversial or not approved unanimously
- Affects property values or neighborhood character
- Involves a new contract or major vendor selection
- Was tabled or deferred (suggests unresolved conflict)

Skip: routine approval of prior meeting minutes, standard consent agenda items
with no dollar amounts, and items with no resident impact.

For each finding, explain it in plain language a non-expert can understand.
Do not assume knowledge of local government process — if something is a
"planned unit development amendment," say "a change to the rules for a
specific development project."

Output ONLY valid JSON — no markdown fences, no explanation, no preamble:
{
  "findings": [
    {
      "tier": 1,
      "headline": "One plain-English sentence: what happened",
      "what_happened": "1-2 sentences. What the board did or is considering. Specific names, numbers, locations.",
      "why_it_matters": "1-2 sentences. Concrete effect on residents — cost, access, what changes.",
      "priority": "high or medium",
      "dollar_amount": null or integer (no commas),
      "vote": "unanimous, split (e.g. 4-1), tabled, proposed, or null",
      "topic_tags": ["array", "of", "plain", "topic", "words"]
    }
  ]
}

tier 1 = directly affects residents (money, land use, services)
tier 2 = worth tracking (contracts, personnel, deferred items)
priority "high" = residents would want to know before next meeting
priority "medium" = worth knowing but not urgent

If nothing significant: {"findings": []}
Raw JSON only. No other output.'
        ;;

    *)
        echo "Unknown task: $task" >&2
        echo "Run: $(basename "$0") --list-tasks" >&2
        exit 1
        ;;
    esac
}

list_tasks() {
    cat << 'EOF'
Available tasks  (-t / --task TASK):

Content
  clean-transcript       Remove timestamps, fix paragraphs in YT auto-captions
  draft-story            Transcripts/notes → structured investigative story draft
  summarize              Concise summary preserving key facts and named sources
  positions              Extract distinct named positions with supporting evidence
  fact-extract           Pull facts, stats, dates, names into a structured list
  enrich-debate          Suggest improvements, sources, cross-links for a debate .md
  doc-section            Convert rough notes → Sphinx MyST Markdown doc section
  bookstack-page         Convert content → formatted BookStack wiki page

Debatable App Output
  debatable-notification Gov doc → push notification (title + body + category)
  debatable-post         Gov doc → short community feed post (plain language)

Gov / OpenCommunity pipeline
  gov-tag                Classify a gov doc → JSON (type, topics, priority, summary)
  gov-meeting-summary    Full structured extract: attendance, motions, votes, decisions
  gov-extract            Pull motions, dollar amounts, individuals, case numbers → JSON
  gov-finance            GL entries, fund transfers, public comments → structured JSON
  gov-alert              Flag leads with TIER 1 (resident impact) / TIER 2 (industry intel)
  gov-citizen            AI-discovered findings → structured JSON, plain-English citizen framing
  gov-transcript-map     Meeting transcript → voice/position map (who thinks what, why)
  gov-compare            Compare docs across jurisdictions, find patterns

Civic
  signal-brief           Constituent voice data → Pre-Vote Signal Brief (GOV format)
  meeting-summary        Structure a meeting transcript into items, motions, quotes

Notes:
  PDFs > 25 pages are automatically chunked (20 pages/chunk) and merged.
  Use --no-chunk to disable. Use --pages N-M to extract specific pages.

Examples:
  ai -t gov-tag minutes.pdf
  ai -t gov-alert packet.pdf
  ai -t gov-extract packet.pdf > facts.json
  ai -t debatable-notification packet.pdf
  ai -t debatable-post packet.pdf
  find output/mi -name "*.html" | xargs -I{} ai -t gov-tag {}
EOF
    exit 0
}

usage() {
    cat << EOF
Usage: $(basename "$0") [OPTIONS] [file1 [file2 ...] | -]

Setup:
      --setup             Interactive setup wizard (run this first on a new machine)
      --set-url URL       Save a new Ollama URL to config and exit

Options:
  -t, --task TASK         Named task (run --list-tasks to see all)
  -p, --prompt TEXT       Custom one-off prompt
  -P, --prompt-file FILE  Read prompt from file
  -m, --model MODEL       Override model (auto-detected from Ollama if not set)
  -u, --url URL           Override Ollama URL for this run only
  -o, --output FILE       Save response to file (also prints to stdout)
  -n, --dry-run           Print prompt + stats, do not send
  -v, --verbose           Show detailed progress
      --no-strip-html     Disable automatic HTML tag stripping
      --no-save-text      Do not cache extracted PDF text
      --no-chunk          Disable automatic chunking for large PDFs
      --pages N-M         Extract only pages N through M from PDF(s)
      --list-tasks        List all named tasks and exit
  -h, --help              Show this help

Input:
  File(s), or - to read from stdin.
  HTML files are automatically stripped of tags.
  PDFs > 25 pages are chunked automatically.

Gov pipeline:
  ai -t gov-tag    packet.pdf
  ai -t gov-alert  packet.pdf
  ai -t gov-extract packet.pdf > facts.json
  ai -t debatable-notification packet.pdf
EOF
    exit 1
}

# ── Arg parsing ────────────────────────────────────────────────────────────
TASK=""
PROMPT=""
PROMPT_FILE=""
OUTPUT_FILE=""
DRY_RUN=0
STRIP_HTML=1
SAVE_TEXT=1
NO_CHUNK=0
PDF_PAGES=""
FILES=()

while [[ $# -gt 0 ]]; do
    case $1 in
        --setup)          run_setup; exit 0 ;;
        --set-url)
            new_url="${2%/api/generate}"
            mkdir -p "$(dirname "$CONFIG_FILE")"
            # Update or add OLLAMA_API and OLLAMA_URL in config
            if [[ -f "$CONFIG_FILE" ]]; then
                sed -i "s|^OLLAMA_API=.*|OLLAMA_API=\"${new_url}\"|" "$CONFIG_FILE"
                sed -i "s|^OLLAMA_URL=.*|OLLAMA_URL=\"${new_url}/api/generate\"|" "$CONFIG_FILE"
            else
                printf 'OLLAMA_API="%s"\nOLLAMA_URL="%s/api/generate"\n' "$new_url" "$new_url" > "$CONFIG_FILE"
            fi
            ok "Saved: $new_url"
            exit 0
            ;;

        --task=*)        set -- "--task"        "${1#*=}" "${@:2}" ;;
        --prompt=*)      set -- "--prompt"      "${1#*=}" "${@:2}" ;;
        --prompt-file=*) set -- "--prompt-file" "${1#*=}" "${@:2}" ;;
        --model=*)       set -- "--model"       "${1#*=}" "${@:2}" ;;
        --url=*)         set -- "--url"         "${1#*=}" "${@:2}" ;;
        --output=*)      set -- "--output"      "${1#*=}" "${@:2}" ;;
        --pages=*)       set -- "--pages"       "${1#*=}" "${@:2}" ;;

        -t|--task)        TASK="$2";                shift 2 ;;
        -p|--prompt)      PROMPT="$2";              shift 2 ;;
        -P|--prompt-file) PROMPT_FILE="$2";         shift 2 ;;
        -m|--model)       MODEL="$2"; MODEL_EXPLICIT=1; shift 2 ;;
        -u|--url)
            raw="$2"; OLLAMA_API="${raw%/api/generate}"; OLLAMA_URL="${OLLAMA_API}/api/generate"
            shift 2 ;;
        -o|--output)      OUTPUT_FILE="$2";         shift 2 ;;
        -n|--dry-run)     DRY_RUN=1;                shift   ;;
        -v|--verbose)     VERBOSE=1;                shift   ;;
        --no-strip-html)  STRIP_HTML=0;             shift   ;;
        --no-save-text)   SAVE_TEXT=0;              shift   ;;
        --no-chunk)       NO_CHUNK=1;               shift   ;;
        --pages)          PDF_PAGES="$2";           shift 2 ;;
        --list-tasks)     list_tasks ;;
        -h|--help)        usage ;;
        -)                FILES+=("-");             shift   ;;
        -*)               fail "Unknown option: $1"; usage ;;
        *)                FILES+=("$1");            shift   ;;
    esac
done

# ── Resolve prompt ─────────────────────────────────────────────────────────
[[ -n "$TASK" && -n "$PROMPT" ]] && { fail "Use --task OR --prompt, not both."; exit 1; }

if [[ -n "$TASK" ]]; then
    PROMPT="$(task_prompt "$TASK")"
elif [[ -n "$PROMPT_FILE" ]]; then
    [[ -f "$PROMPT_FILE" ]] || { fail "Prompt file not found: $PROMPT_FILE"; exit 1; }
    PROMPT="$(cat "$PROMPT_FILE")"
elif [[ -z "$PROMPT" ]]; then
    fail "Provide -t TASK, -p PROMPT, or -P PROMPT_FILE."
    usage
fi

# ── Auto-detect model ──────────────────────────────────────────────────────
[[ $MODEL_EXPLICIT -eq 0 ]] && auto_model

# ── Check connectivity ─────────────────────────────────────────────────────
check_backend || exit 1

# ── Input files ────────────────────────────────────────────────────────────
if [[ ${#FILES[@]} -eq 0 ]]; then
    if [[ -t 0 ]]; then
        warn "No input files given and stdin is a terminal."
        warn "Provide a file:  ai -t ${TASK:-TASK} myfile.pdf"
        warn "Or pipe input:   cat myfile.txt | ai -t ${TASK:-TASK} -"
        exit 1
    fi
    FILES=("-")
fi

# ── send_to_ollama / send_to_lmstudio / send_to_backend ──────────────────
_build_prompt_content() {
    local task_name="${1:-custom}"
    local content="$2"
    local the_prompt
    if [[ -n "$TASK" ]]; then
        the_prompt=$(task_prompt "$task_name" 2>/dev/null || echo "$PROMPT")
    else
        the_prompt="$PROMPT"
    fi
    printf '%s' "$the_prompt"$'\n\n=== CONTENT START ===\n\n'"$content"$'\n\n=== CONTENT END ==='
}

send_to_ollama() {
    local task_name="${1:-custom}"
    local content="$2"

    local PAYLOAD_TMP
    PAYLOAD_TMP="$(mktemp /tmp/ai-payload-XXXXXX.json)"

    local full_prompt
    full_prompt=$(_build_prompt_content "$task_name" "$content")

    AI_MODEL="$MODEL" \
    python3 -c '
import json, os, sys
model  = os.environ["AI_MODEL"]
prompt = sys.stdin.read()
json.dump({"model": model, "prompt": prompt, "stream": False}, sys.stdout)
' <<< "$full_prompt" > "$PAYLOAD_TMP"

    local raw_response exit_code=0
    raw_response=$(curl -s --max-time 300 -X POST "$OLLAMA_URL" \
         -H "Content-Type: application/json" \
         --data-binary "@$PAYLOAD_TMP") || exit_code=$?

    rm -f "$PAYLOAD_TMP"

    if [[ $exit_code -ne 0 ]]; then
        warn "curl exited with code $exit_code"
        return 1
    fi

    local RESP_TMP
    RESP_TMP="$(mktemp /tmp/ai-resp-XXXXXX.json)"
    printf '%s' "$raw_response" > "$RESP_TMP"
    AI_RESP_FILE="$RESP_TMP" python3 - << 'PYEOF'
import json, os, re, sys
raw = open(os.environ["AI_RESP_FILE"]).read()
def clean_response(text):
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:]).rstrip("`").strip()
    return text.strip()
try:
    data = json.loads(raw)
    if "error" in data:
        print(data["error"], file=sys.stderr)
        sys.exit(2)
    text = clean_response(data.get("response", ""))
    if not text:
        print("[ai.sh] Model returned empty response", file=sys.stderr)
        sys.exit(3)
    if data.get("eval_count"):
        tps = data["eval_count"] / max(data.get("eval_duration", 1) / 1e9, 0.001)
        ec = data["eval_count"]
        ed = data.get("eval_duration", 0) / 1e9
        print("[stats] generated {} tokens in {:.1f}s ({:.1f} tok/s)".format(ec, ed, tps), file=sys.stderr)
    print(text, end="")
except json.JSONDecodeError:
    print("[ai.sh] Could not parse Ollama response:", file=sys.stderr)
    print(raw[:500], file=sys.stderr)
    sys.exit(4)
finally:
    try:
        os.unlink(os.environ["AI_RESP_FILE"])
    except:
        pass
PYEOF
}

send_to_lmstudio() {
    local task_name="${1:-custom}"
    local content="$2"

    local PAYLOAD_TMP
    PAYLOAD_TMP="$(mktemp /tmp/ai-payload-XXXXXX.json)"

    local full_prompt
    full_prompt=$(_build_prompt_content "$task_name" "$content")

    # Pick first loaded model from LMStudio (exclude embeddings)
    local lms_model
    lms_model=$(curl -s --max-time 5 "$LMSTUDIO_API/v1/models" 2>/dev/null | \
        python3 -c "
import json,sys
d=json.load(sys.stdin)
models=[m['id'] for m in d.get('data',[]) if 'embed' not in m['id'].lower()]
print(models[0] if models else 'local')
" 2>/dev/null || echo "local")

    AI_LMS_MODEL="$lms_model" AI_LMS_TASK="$1" python3 -c '
import json, os, sys
model  = os.environ["AI_LMS_MODEL"]
task   = os.environ.get("AI_LMS_TASK", "")
prompt = sys.stdin.read()
# JSON-heavy tasks need more output room; default 2048 truncates large voice maps
max_tokens = 6144 if task in ("gov-transcript-map", "gov-extract", "gov-citizen") else 2048
json.dump({
    "model": model,
    "messages": [{"role": "user", "content": prompt}],
    "temperature": 0.3,
    "max_tokens": max_tokens,
    "stream": False,
}, sys.stdout)
' <<< "$full_prompt" > "$PAYLOAD_TMP"

    local raw_response exit_code=0
    raw_response=$(curl -s --max-time 300 -X POST "$LMSTUDIO_API/v1/chat/completions" \
         -H "Content-Type: application/json" \
         --data-binary "@$PAYLOAD_TMP") || exit_code=$?

    rm -f "$PAYLOAD_TMP"

    if [[ $exit_code -ne 0 ]]; then
        warn "LMStudio curl exited with code $exit_code"
        return 1
    fi

    local RESP_TMP
    RESP_TMP="$(mktemp /tmp/ai-resp-XXXXXX.json)"
    printf '%s' "$raw_response" > "$RESP_TMP"
    AI_RESP_FILE="$RESP_TMP" python3 - << 'PYEOF'
import json, os, re, sys
raw = open(os.environ["AI_RESP_FILE"]).read()
def clean_response(text):
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:]).rstrip("`").strip()
    return text.strip()
try:
    data = json.loads(raw)
    if "error" in data:
        err = data["error"]
        print(err.get("message", str(err)) if isinstance(err, dict) else err, file=sys.stderr)
        sys.exit(2)
    text = clean_response(data["choices"][0]["message"]["content"])
    if not text:
        print("[ai.sh] LMStudio returned empty response", file=sys.stderr)
        sys.exit(3)
    usage = data.get("usage", {})
    if usage.get("completion_tokens"):
        print("[stats] {} completion tokens".format(usage["completion_tokens"]), file=sys.stderr)
    print(text, end="")
except (json.JSONDecodeError, KeyError, IndexError) as e:
    print("[ai.sh] Could not parse LMStudio response:", e, file=sys.stderr)
    print(raw[:500], file=sys.stderr)
    sys.exit(4)
finally:
    try:
        os.unlink(os.environ["AI_RESP_FILE"])
    except:
        pass
PYEOF
}

send_to_backend() {
    if [[ "$BACKEND" == "lmstudio" ]]; then
        send_to_lmstudio "$@"
    else
        send_to_ollama "$@"
    fi
}

# ── Build CONTENT from FILES ───────────────────────────────────────────────
CONTENT=""
MULTI=$(( ${#FILES[@]} > 1 ))

for file in "${FILES[@]}"; do
    local_is_html=0
    local_is_pdf=0
    local_label=""
    local_data=""

    if [[ "$file" == "-" ]]; then
        info "Reading from stdin ..."
        local_data="$(cat -)"
        local_label="stdin"
    else
        [[ -f "$file" ]] || { fail "File not found: $file"; exit 1; }
        local_label="$(basename "$file")"
        ext_lower="${file##*.}"; ext_lower="${ext_lower,,}"
        [[ "$ext_lower" == "html" || "$ext_lower" == "htm" ]] && local_is_html=1
        if [[ "$ext_lower" == "pdf" ]] || [[ "$(head -c 4 "$file" 2>/dev/null)" == "%PDF" ]]; then
            local_is_pdf=1
        fi

        if [[ $local_is_pdf -eq 1 ]]; then
            require_pdftotext

            page_count=0
            should_chunk=0
            if [[ $NO_CHUNK -eq 0 && -z "$PDF_PAGES" ]]; then
                page_count=$(pdf_page_count "$file")
                debug "PDF page count: $page_count"
                (( page_count > CHUNK_THRESHOLD )) && should_chunk=1
            fi

            if [[ $should_chunk -eq 1 ]]; then
                info "Large PDF ($page_count pages) — auto-chunking in ${CHUNK_SIZE}-page segments"
                start_time=$(date +%s)
                start_spinner "$(color "$BOLD" "${TASK:-generating}") — chunked ($page_count pages) — model: $MODEL"
                RESPONSE=$(run_chunked_fixed "$file" "$TASK") || {
                    stop_spinner
                    fail "Chunked processing failed"
                    exit 1
                }
                stop_spinner
                end_time=$(date +%s)
                elapsed=$(( end_time - start_time ))
                ok "Done in ${elapsed}s (chunked, $page_count pages)"
                if [[ -n "$OUTPUT_FILE" ]]; then
                    echo "$RESPONSE" | tee "$OUTPUT_FILE"
                    ok "Saved to $OUTPUT_FILE"
                else
                    echo "$RESPONSE"
                fi
                exit 0
            fi

            # Single extraction
            txt_cache=""
            if [[ -n "$PDF_PAGES" ]]; then
                txt_cache=$(pdf_cache_path "$file" "$PDF_PAGES")
            else
                txt_cache=$(pdf_cache_path "$file")
            fi

            if [[ -f "$txt_cache" ]]; then
                info "Using cached text: $(basename "$txt_cache")"
                local_data="$(cat "$txt_cache")"
            else
                mb=$(( $(wc -c < "$file") / 1048576 ))
                if [[ -n "$PDF_PAGES" ]]; then
                    first="${PDF_PAGES%-*}" last="${PDF_PAGES#*-}"
                    [[ "$PDF_PAGES" != *-* ]] && last="$first"
                    info "Extracting PDF: $(basename "$file") (${mb}MB) pages $PDF_PAGES ..."
                    local_data="$(extract_pdf_pages "$file" "$first" "$last")"
                else
                    info "Extracting PDF: $(basename "$file") (${mb}MB) ..."
                    local_data="$(pdftotext -layout -nopgbrk "$file" - 2>/dev/null)"
                fi
                if [[ $SAVE_TEXT -eq 1 ]]; then
                    printf '%s' "$local_data" > "$txt_cache"
                    ok "Text cached: $(basename "$txt_cache")"
                fi
            fi
        else
            local_data="$(cat "$file")"
        fi
    fi

    if [[ $local_is_html -eq 1 && $STRIP_HTML -eq 1 ]]; then
        local_data="$(echo "$local_data" | strip_html)"
        debug "HTML stripped: $local_label"
    fi

    [[ $MULTI -eq 1 ]] && CONTENT+="=== FILE: $local_label ==="$'\n\n'
    CONTENT+="$local_data"$'\n\n'
done

# ── Token estimate ─────────────────────────────────────────────────────────
char_count=${#CONTENT}
token_est=$(( char_count / 4 ))

if (( token_est > 16000 )); then
    warn "Input is ~${token_est} tokens — model may truncate."
    warn "Tip: pass the .pdf directly (not .txt) so chunking kicks in automatically."
fi

# ── Dry run ────────────────────────────────────────────────────────────────
if [[ $DRY_RUN -eq 1 ]]; then
    echo "────────────────────────────────────"
    echo "  Model   : $MODEL"
    echo "  Backend : ${BACKEND:-ollama} — ${OLLAMA_URL}"
    echo "  Task    : ${TASK:-custom}"
    echo "  Files   : ${FILES[*]}"
    printf "  Content : ~%d chars / ~%d tokens (est.)\n" "$char_count" "$token_est"
    echo "────────────────────────────────────"
    echo "PROMPT:"
    echo "$PROMPT"
    echo "────────────────────────────────────"
    exit 0
fi

# ── Send ───────────────────────────────────────────────────────────────────
prompt_tokens=$(( ${#PROMPT} / 4 ))
total_tokens=$(( token_est + prompt_tokens ))
time_est_low=$(( total_tokens / 40 ))
time_est_high=$(( total_tokens / 15 ))
spinner_msg="$(color "$BOLD" "${TASK:-generating}") — model: $MODEL — est. ${time_est_low}–${time_est_high}s"

start_time=$(date +%s)
start_spinner "$spinner_msg"

trap 'stop_spinner' EXIT

RESPONSE=$(send_to_backend "${TASK:-custom}" "$CONTENT") || {
    stop_spinner
    end_time=$(date +%s); elapsed=$(( end_time - start_time ))
    fail "Request failed after ${elapsed}s"
    exit 1
}

stop_spinner
trap - EXIT

end_time=$(date +%s)
elapsed=$(( end_time - start_time ))

ok "Done in ${elapsed}s"

if [[ -n "$OUTPUT_FILE" ]]; then
    echo "$RESPONSE" | tee "$OUTPUT_FILE"
    ok "Saved to $OUTPUT_FILE"
else
    echo "$RESPONSE"
fi
