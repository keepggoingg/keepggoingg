#!/usr/bin/env python3
"""Count hours spent in Claude Code, Steam style, and put them on the profile README.

Time is read from the local transcripts (~/.claude/projects/**/*.jsonl). Every event in
every session goes on one timeline, so parallel sessions and subagents are not counted
twice. The gap between two events counts as play time when it is at most IDLE_MINUTES;
a longer gap means you were away.

Claude Code deletes old transcripts, so the minutes of each day are kept in a ledger
(LEDGER, committed with the card so a new machine starts from it) and a day's total never
goes down, which also makes it safe to run on several machines.

Usage: claude_hours.py [--push]
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

IDLE_MINUTES = 5
PROJECTS = Path.home() / ".claude" / "projects"
REPO = Path(__file__).resolve().parent.parent
README = REPO / "README.md"
CARD = REPO / "assets" / "claude-hours.svg"
LEDGER = REPO / "data" / "claude-hours.json"
OLD_LEDGER = Path.home() / ".local" / "share" / "claude-hours" / "days.json"  # before the ledger was committed
START, END = "<!-- claude-hours:start -->", "<!-- claude-hours:end -->"
TS = re.compile(rb'"timestamp":"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z)"')


def event_times():
    times = []
    for f in PROJECTS.rglob("*.jsonl"):
        try:
            with f.open("rb") as fh:
                for line in fh:
                    m = TS.search(line)
                    if m:
                        s = m.group(1).decode()
                        times.append(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
        except OSError:
            pass
    return sorted(times)


def minutes_per_day(times):
    days = defaultdict(float)
    idle = IDLE_MINUTES * 60
    for a, b in zip(times, times[1:]):
        gap = b - a
        if 0 < gap <= idle:
            day = dt.datetime.fromtimestamp(a).date().isoformat()  # local time
            days[day] += gap / 60
    return days


def merge_ledger(computed):
    ledger = json.loads(LEDGER.read_text()) if LEDGER.exists() else {}
    if OLD_LEDGER.exists():
        computed = defaultdict(float, computed)
        for day, mins in json.loads(OLD_LEDGER.read_text()).items():
            computed[day] = max(computed[day], mins)
    for day, mins in computed.items():
        ledger[day] = round(max(ledger.get(day, 0), mins), 1)
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(dict(sorted(ledger.items())), indent=1))
    return ledger


def fmt(hours):
    return f"{hours:,.1f}"


def card_svg(total_h, recent_h, first_day, last_day):
    since = dt.date.fromisoformat(first_day).strftime("%b %Y")
    last = dt.date.fromisoformat(last_day).strftime("%-d %b").upper()
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="460" height="110" viewBox="0 0 460 110">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#1b2838"/><stop offset="1" stop-color="#2a475e"/>
    </linearGradient>
    <linearGradient id="art" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#e08a6d"/><stop offset="1" stop-color="#b85a3d"/>
    </linearGradient>
  </defs>
  <rect width="460" height="110" rx="6" fill="url(#bg)"/>
  <rect x="14" y="14" width="82" height="82" rx="4" fill="url(#art)"/>
  <g transform="translate(55 55)" fill="#fff">
    <rect x="-3" y="-26" width="6" height="52" rx="3"/>
    <rect x="-3" y="-26" width="6" height="52" rx="3" transform="rotate(45)"/>
    <rect x="-3" y="-26" width="6" height="52" rx="3" transform="rotate(90)"/>
    <rect x="-3" y="-26" width="6" height="52" rx="3" transform="rotate(135)"/>
  </g>
  <g font-family="'Motiva Sans', Arial, Helvetica, sans-serif">
    <text x="112" y="38" fill="#ffffff" font-size="20" font-weight="bold">Claude Code</text>
    <text x="112" y="62" fill="#c6d4df" font-size="14">{fmt(total_h)} hrs on record</text>
    <text x="112" y="82" fill="#8f98a0" font-size="12">{fmt(recent_h)} hrs past 2 weeks · since {since}</text>
    <text x="446" y="98" fill="#66c0f4" font-size="10" text-anchor="end" letter-spacing="1">LAST PLAYED {last}</text>
  </g>
</svg>
"""


def update_readme(total_h):
    block = (f'{START}\n<p align="center">\n'
             f'  <img src="assets/claude-hours.svg" alt="Claude Code: {fmt(total_h)} hrs on record" />\n'
             f'</p>\n{END}')
    text = README.read_text()
    if START in text:
        text = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: block, text, flags=re.S)
    else:  # first run: put the card under the "Agentic development" badges
        anchor = "**Agentic development**"
        i = text.index(anchor)
        j = text.index("</p>", i) + len("</p>")
        text = text[:j] + "\n\n" + block + text[j:]
    README.write_text(text)


def main():
    push = "--push" in sys.argv
    git = lambda *a: subprocess.run(["git", "-C", str(REPO), *a], check=True)
    if push:  # take the other machines' days first
        git("pull", "--rebase", "--autostash", "-q")
    ledger = merge_ledger(minutes_per_day(event_times()))
    if not ledger:
        sys.exit("no Claude Code activity found")
    today = dt.date.today()
    cutoff = (today - dt.timedelta(days=13)).isoformat()
    total_h = sum(ledger.values()) / 60
    recent_h = sum(m for d, m in ledger.items() if d >= cutoff) / 60
    days = sorted(d for d, m in ledger.items() if m > 0)
    CARD.parent.mkdir(exist_ok=True)
    CARD.write_text(card_svg(total_h, recent_h, days[0], days[-1]))
    update_readme(total_h)
    print(f"{fmt(total_h)} hrs on record, {fmt(recent_h)} hrs past 2 weeks")

    if push:
        git("add", "README.md", str(CARD.relative_to(REPO)), str(LEDGER.relative_to(REPO)))
        if subprocess.run(["git", "-C", str(REPO), "diff", "--cached", "--quiet"]).returncode:
            git("commit", "-q", "-m", f"Claude Code: {fmt(total_h)} hrs on record")
        git("push", "-q")


if __name__ == "__main__":
    main()
