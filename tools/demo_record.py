#!/usr/bin/env python3
"""
OpenCommunity TUI demo recorder.

Drives oc-tui.py in --demo mode (scripted AI responses, no backend needed)
and records the session as an asciinema v2 cast file.

Usage:
    python tools/demo_record.py                 # record → demo.cast
    python tools/demo_record.py --to-svg        # also produce demo.svg
    python tools/demo_record.py --dry-run       # show script and timing

Convert the cast:
    termtosvg render demo.cast demo.svg         # SVG, embeds in GitHub README
    agg --cols 160 --rows 44 --theme monokai demo.cast demo.gif  (cargo install agg)
    asciinema upload demo.cast                  # free hosted share link
"""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).parent
REPO = HERE.parent
TUI  = HERE / "oc-tui.py"

# Typing speed — 70 ms/char gives a natural look without being too slow
TYPE_SPEED = 0.07

# Streaming time allowances — calibrated from _demo_stream() at 18 ms/char:
#   Q1 answer  : 889 chars → 17.3s actual  (add 1.7s margin → 19.0s)
#   Q2 answer  : 580 chars → 11.4s actual  (add 1.6s margin → 13.0s)
#   Q3 answer  : 600 chars → 11.8s actual  (add 1.7s margin → 13.5s)
#   Body brief : 673 chars → 13.7s actual  (add 1.3s margin → 15.0s)
AI_Q1    = 19.0
AI_Q2    = 13.0
AI_Q3    = 13.5
AI_BRIEF = 15.0

# How long to pause after AI finishes so viewer can absorb the answer
DWELL_READ = 3.0   # after each question/follow-up
DWELL_LONG = 5.0   # after body brief — flagship moment, give it room

# Extra safety gap before sending `?` for follow-up: ensures _runner.done=True.
# Without this, `?` is silently dropped and subsequent typed spaces toggle fullscreen.
FOLLOWUP_PRE_WAIT = 1.5


def _type(text: str) -> list[tuple[float, str]]:
    """Return (delay, char) pairs at TYPE_SPEED, slightly faster on spaces."""
    return [(TYPE_SPEED * (0.7 if ch in " -_" else 1.0), ch) for ch in text]


def _down() -> tuple[float, str]:
    """Curses KEY_DOWN escape sequence."""
    return (0.6, "\x1b[B")


def build_script() -> list[tuple[float, str]]:
    """
    Demo flow — ~105 seconds total:

      [ASK mode]
      1. Boot / welcome screen (TUI draws at ~7.5s; wait 10s so it's visible) 10.0 s
      2. Q1: recent votes →stream→ dwell                                      26.0 s
      3. Follow-up: who opposed it? →stream→ dwell                            20.5 s
      4. Follow-up: public comments? →stream→ dwell                           19.2 s

      [BROWSE mode]
      5. Switch to BROWSE, /cascade filter, j to load meetings                 5.0 s
         Navigate ↓×5 to a Planning Commission Packet (50 items, AI summary)
         Enter → fullscreen reader (2.5 s) → Esc back

      [Body Brief]
      6. b → AI synthesizes 24 meetings                                       20.0 s
      7. Quit                                                                   0.5 s
    """
    steps: list[tuple[float, str]] = []

    def wait(s: float):  steps.append((s, ""))
    def key(k: str):     steps.append((0, k))
    def enter():         steps.append((0.5, "\r"))

    # ── 1. WELCOME SCREEN ──────────────────────────────────────────────────
    # TUI takes ~7.5 s to boot (scan_orgs over 200+ directories).
    # Waiting 10 s ensures the screen is fully drawn AND visible for ~2.5 s
    # before typing starts — rather than typing into an undrawn terminal.
    wait(10.0)

    # ── 2. Q1: recent votes ────────────────────────────────────────────────
    steps.extend(_type("What did Cascade Township vote on recently?"))
    enter()
    wait(AI_Q1)
    wait(DWELL_READ)

    # ── 3. FOLLOW-UP: who opposed it? ──────────────────────────────────────
    # Wait before ? to guarantee _runner.done=True (stream is finished)
    wait(FOLLOWUP_PRE_WAIT)
    key("?")                    # open follow-up input (retains conversation history)
    wait(0.7)                   # let the input box appear
    steps.extend(_type("Who opposed the moratorium and why?"))
    enter()
    wait(AI_Q2)
    wait(DWELL_READ)

    # ── 4. FOLLOW-UP: public comments? ─────────────────────────────────────
    wait(0.5)
    key("?")
    wait(0.7)
    steps.extend(_type("Were there public comments?"))
    enter()
    wait(AI_Q3)
    wait(DWELL_READ)

    # ── 5. BROWSE: search for cascade-township-mi, open a meeting ──────────
    key("b")            # switch to BROWSE mode
    wait(2.0)           # viewer sees full org list (200+ bodies visible)

    key("/")            # open org search filter
    wait(0.3)
    steps.extend([(0.09, ch) for ch in "cascade"])   # type filter — live-updates list
    key("\r")           # close search; filter stays, cascade-township-mi is the only result
    wait(1.0)           # viewer sees single filtered result

    key("j")            # j at position 0 → clamps, but calls _load_meetings(cascade-twp)
    wait(1.2)           # meeting list populates on right panel

    # Navigate ↓ through the meeting list to a Planning Commission Packet
    # (index 5 from top = 2026-05-18 PC Agenda, 10 items + AI summary)
    for _ in range(3):
        steps.append(_down())   # each _down() has 0.6 s built-in delay
    wait(1.0)                   # pause at this meeting — viewer reads right-panel summary
    steps.append(_down())
    steps.append(_down())       # land on index 5
    wait(1.5)                   # settled; viewer absorbs meeting summary

    enter()             # Enter → fullscreen reader: agenda items, AI summary, extractions
    wait(3.0)           # give the reader room — shows 10 agenda items + AI analysis
    key("\x1b")         # Esc — exit reader, back to BROWSE
    wait(0.8)

    # ── 6. BODY BRIEF: AI synthesis of all 24 meetings ─────────────────────
    key("b")            # trigger body brief for cascade-township-mi
    wait(AI_BRIEF)      # stream: TOPICS / RECENT DECISIONS / PATTERNS / PUBLIC VOICE
    wait(DWELL_LONG)    # let it land — this is the flagship feature

    # ── 7. QUIT ────────────────────────────────────────────────────────────
    key("q")

    return steps


def dry_run():
    steps = build_script()
    total = sum(d for d, _ in steps)
    typed = sum(1 for _, k in steps if len(k) == 1 and k not in ("\r", "\x1b", "\x1b[B"))
    print(f"Demo: ~{total:.0f}s  ·  {typed} typed chars\n")
    acc = 0.0
    for delay, keys in steps:
        if not keys:
            acc += delay
        else:
            if acc:
                print(f"  ··· {acc:.1f}s")
                acc = 0.0
            label = repr(keys) if len(keys) > 1 else repr(keys)
            print(f"  → {label}")
    if acc:
        print(f"  ··· {acc:.1f}s")
    print(f"\nTotal: ~{total:.0f}s")


def record(output: pathlib.Path, cols: int = 160, rows: int = 44) -> pathlib.Path:
    try:
        import pexpect
    except ImportError:
        sys.exit("pip install pexpect")

    steps = build_script()
    events: list[tuple[float, str]] = []
    start = time.time()
    total_s = sum(d for d, _ in steps)

    env = {
        **os.environ,
        "OC_DEMO_MODE": "1",
        "TERM":         "xterm-256color",
        "COLUMNS":      str(cols),
        "LINES":        str(rows),
        "COLORTERM":    "truecolor",
    }

    print(f"Recording {cols}×{rows}  ·  ~{total_s:.0f}s  →  {output}")

    child = pexpect.spawn(
        sys.executable, [str(TUI), "--demo"],
        encoding="utf-8",
        timeout=total_s + 30,
        dimensions=(rows, cols),
        env=env,
        cwd=str(REPO),
    )

    class _Cap:
        def write(self, data):  events.append((time.time() - start, data))
        def flush(self):        pass

    child.logfile_read = _Cap()

    for i, (delay, keys) in enumerate(steps):
        if delay > 0:
            deadline = time.time() + delay
            while time.time() < deadline:
                try:    child.read_nonblocking(size=8192, timeout=0.04)
                except: pass
                time.sleep(0.01)
        if keys:
            try:    child.send(keys)
            except: break

        pct = int(100 * (i + 1) / len(steps))
        bar = "█" * (pct // 5) + "░" * (20 - pct // 5)
        print(f"\r  [{bar}] {pct:3d}%  {time.time()-start:.0f}s", end="", flush=True)

    try:    child.expect(pexpect.EOF, timeout=5)
    except: pass
    try:    child.terminate()
    except: pass

    elapsed = time.time() - start
    print(f"\r  [████████████████████] 100%  {elapsed:.0f}s  ✓              ")

    header = {
        "version": 2, "width": cols, "height": rows,
        "timestamp": int(start),
        "title": "OpenCommunity — civic intelligence terminal",
        "env": {"TERM": "xterm-256color"},
    }
    with output.open("w") as f:
        f.write(json.dumps(header) + "\n")
        for ts, data in events:
            f.write(json.dumps([round(ts, 6), "o", data]) + "\n")

    size_kb  = output.stat().st_size // 1024
    duration = events[-1][0] if events else 0
    print(f"\nSaved: {output}  ({size_kb} KB, {duration:.0f}s)")
    return output


def to_svg(cast_file: pathlib.Path, svg_file: pathlib.Path):
    if not shutil.which("termtosvg"):
        print("\n  pip install termtosvg  then retry --to-svg")
        return
    cmd = ["termtosvg", "render", str(cast_file), str(svg_file)]
    print(f"SVG: {' '.join(cmd)}")
    subprocess.run(cmd, check=True)
    print(f"Saved: {svg_file}  ({svg_file.stat().st_size // 1024} KB)")


def print_guide(cast_file: pathlib.Path):
    print(f"""
── Convert ─────────────────────────────────────────────────────────────
SVG (embeds in GitHub README):
  termtosvg render {cast_file} demo.svg

Animated GIF:
  cargo install agg
  agg --cols 160 --rows 44 --theme monokai {cast_file} demo.gif

Hosted share link:
  asciinema upload {cast_file}
────────────────────────────────────────────────────────────────────────""")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output",  default="demo.cast")
    ap.add_argument("--to-svg",  action="store_true")
    ap.add_argument("--cols",    type=int, default=160)
    ap.add_argument("--rows",    type=int, default=44)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.dry_run:
        dry_run()
        return

    output = pathlib.Path(args.output)
    cast   = record(output, cols=args.cols, rows=args.rows)
    if args.to_svg:
        to_svg(cast, output.with_suffix(".svg"))
    else:
        print_guide(cast)


if __name__ == "__main__":
    main()
