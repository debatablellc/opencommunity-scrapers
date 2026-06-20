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

TYPE_SPEED = 0.07   # seconds per character

# AI response streaming time estimates (chars × 0.018s + punctuation pauses)
AI_Q1     = 11.5   # Q1 answer (~580 chars)
AI_FOLLOW =  8.0   # follow-up answer (~420 chars)
AI_BRIEF  = 18.5   # body brief synthesis (~820 chars)

DWELL_READ = 3.5   # pause after AI response so viewer can absorb it
DWELL_LONG = 5.5   # extended pause on body brief — the flagship moment


def _type(text: str) -> list[tuple[float, str]]:
    return [(TYPE_SPEED * (0.7 if ch in " -_" else 1.0), ch) for ch in text]


def build_script() -> list[tuple[float, str]]:
    steps: list[tuple[float, str]] = []

    def wait(s):  steps.append((s,   ""))
    def send(k):  steps.append((0,    k))
    def enter():  steps.append((0.5, "\r"))
    def j():      steps.append((0.5, "j"))

    # ── WELCOME SCREEN ────────────────────────────────────────────────────────
    wait(3.0)   # boot: sample questions + recent alerts visible

    # ── Q1 ────────────────────────────────────────────────────────────────────
    steps.extend(_type("What did Cascade Township vote on recently?"))
    enter()
    wait(AI_Q1)      # stream: moratorium 5-2, Waterfall Shoppes PUD, vote details
    wait(DWELL_READ) # let viewer read

    # ── FOLLOW-UP ─────────────────────────────────────────────────────────────
    send("?")        # open follow-up (retains conversation history)
    wait(0.4)
    steps.extend(_type("Who opposed it and what was their argument?"))
    enter()
    wait(AI_FOLLOW)  # stream: Spayde (economic signal), De Boer (legal defensibility)
    wait(DWELL_READ)

    # ── BROWSE — quick look at org coverage ───────────────────────────────────
    send("b")        # switch to BROWSE
    wait(2.5)        # org list loads
    j()              # scroll to show there are many orgs
    j()
    wait(2.0)        # viewer sees the breadth

    # ── BODY BRIEF — AI synthesis of all meetings ─────────────────────────────
    send("g")        # jump back to top (cascade-township-mi)
    wait(0.6)
    send("\r")       # select org / load meetings
    wait(1.2)
    send("b")        # trigger body brief
    wait(AI_BRIEF)   # stream: TOPICS / RECENT DECISIONS / PATTERNS / PUBLIC VOICE
    wait(DWELL_LONG) # flagship feature — give it room to land

    # ── QUIT ──────────────────────────────────────────────────────────────────
    send("q")

    return steps


def dry_run():
    steps = build_script()
    total = sum(d for d, _ in steps)
    typed = sum(1 for _, k in steps if len(k) == 1 and k.isprintable())
    print(f"Demo: ~{total:.0f}s  ·  {typed} typed chars\n")
    acc = 0.0
    for delay, keys in steps:
        if not keys:
            acc += delay
        else:
            if acc:
                print(f"  ··· {acc:.1f}s")
                acc = 0.0
            print(f"  → {repr(keys)}")
    if acc:
        print(f"  ··· {acc:.1f}s")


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
    print(f"\nSaved: {output}  ({size_kb}KB, {duration:.0f}s)")
    return output


def to_svg(cast_file: pathlib.Path, svg_file: pathlib.Path):
    if not shutil.which("termtosvg"):
        print("\n  pip install termtosvg  then retry --to-svg")
        return
    cmd = ["termtosvg", "render", str(cast_file), str(svg_file)]
    print(f"SVG: {' '.join(cmd)}")
    subprocess.run(cmd, check=True)
    print(f"Saved: {svg_file}  ({svg_file.stat().st_size // 1024}KB)")


def print_guide(cast_file: pathlib.Path):
    print(f"""
── Convert ────────────────────────────────────────────────────────────
SVG (embeds in GitHub README):
  termtosvg render {cast_file} demo.svg

Animated GIF:
  cargo install agg
  agg --cols 160 --rows 44 --theme monokai {cast_file} demo.gif

Hosted share link:
  asciinema upload {cast_file}
───────────────────────────────────────────────────────────────────────""")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output",  default="demo.cast")
    ap.add_argument("--to-svg",  action="store_true")
    ap.add_argument("--cols",    type=int, default=160)
    ap.add_argument("--rows",    type=int, default=44)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.dry_run:
        dry_run(); return

    output = pathlib.Path(args.output)
    cast   = record(output, cols=args.cols, rows=args.rows)
    if args.to_svg:
        to_svg(cast, output.with_suffix(".svg"))
    else:
        print_guide(cast)


if __name__ == "__main__":
    main()
