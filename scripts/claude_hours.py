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
CARD_DARK = REPO / "assets" / "claude-hours-dark.svg"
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


THEMES = {
    "light": dict(bg="#f2f0ec", ink="#101216", mute="#585c65", g1="#ffb48c", g2="#a8d8c4", g3="#aacdfa",
                  glass="#ffffff", glass_op=".6", edge="#ffffff", edge_op=".9", line="#101218", line_op=".1",
                  acc="#d63d17", on_acc="#ffffff"),
    "dark": dict(bg="#0d1117", ink="#f4f3f0", mute="#a4a8b1", g1="#c4532a", g2="#22735a", g3="#2d5c9e",
                 glass="#1c1e24", glass_op=".6", edge="#ffffff", edge_op=".14", line="#ffffff", line_op=".1",
                 acc="#ff6a3d", on_acc="#1a0a04"),
}
SANS = "Geist, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'Geist Mono', 'SF Mono', ui-monospace, Menlo, Consolas, monospace"


def card_svg(total_h, recent_h, first_day, last_day, last14, theme="light"):
    """A Steam-style library card in the liquid-glass look. last14 = minutes per day, oldest first."""
    t = THEMES[theme]
    since = dt.date.fromisoformat(first_day).strftime("%b %Y")
    last = dt.date.fromisoformat(last_day).strftime("%-d %b")
    top = max(last14) or 1
    bars = "".join(
        f'<rect x="{620 + i * 16}" y="{150 - max(3, m / top * 70):.1f}" width="10" height="{max(3, m / top * 70):.1f}" rx="3" '
        f'fill="{t["acc"] if i == len(last14) - 1 else t["ink"]}" fill-opacity="{1 if i == len(last14) - 1 else .78}"/>'
        for i, m in enumerate(last14))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="200" viewBox="0 0 880 200">
  <defs>
    <clipPath id="c"><rect width="880" height="200" rx="28"/></clipPath>
    <filter id="b" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="46"/></filter>
  </defs>
  <g clip-path="url(#c)">
    <rect width="880" height="200" fill="{t['bg']}"/>
    <g filter="url(#b)"><circle cx="40" cy="10" r="120" fill="{t['g1']}"/><circle cx="860" cy="20" r="110" fill="{t['g3']}"/><circle cx="520" cy="230" r="110" fill="{t['g2']}"/></g>
    <rect x="16" y="16" width="848" height="168" rx="22" fill="{t['glass']}" fill-opacity="{t['glass_op']}" stroke="{t['edge']}" stroke-opacity="{t['edge_op']}"/>
    <rect x="40" y="40" width="120" height="120" rx="22" fill="{t['acc']}"/>
    <g transform="translate(100 100)" fill="{t['on_acc']}">
      <rect x="-4" y="-34" width="8" height="68" rx="4"/><rect x="-4" y="-34" width="8" height="68" rx="4" transform="rotate(45)"/>
      <rect x="-4" y="-34" width="8" height="68" rx="4" transform="rotate(90)"/><rect x="-4" y="-34" width="8" height="68" rx="4" transform="rotate(135)"/>
    </g>
    <g font-family="{SANS}" fill="{t['ink']}">
      <text x="186" y="68" font-size="22" font-weight="600" letter-spacing="-.3">Claude Code</text>
      <text x="186" y="118" font-family="{MONO}" font-size="40" font-weight="500" letter-spacing="-1.5">{fmt(total_h)}<tspan font-family="{SANS}" font-size="17" fill="{t['mute']}" letter-spacing="0"> hrs on record</tspan></text>
      <text x="186" y="150" font-size="14" fill="{t['mute']}">{fmt(recent_h)} hrs past 2 weeks · since {since} · last played {last}</text>
      <text x="620" y="62" font-size="12" fill="{t['mute']}">Past 2 weeks</text>
    </g>
    <line x1="620" x2="840" y1="150.5" y2="150.5" stroke="{t['line']}" stroke-opacity="{t['line_op']}"/>
    {bars}
  </g>
</svg>
"""


def update_readme(total_h):
    block = (f'{START}\n<p align="center">\n'
             f'  <picture><source media="(prefers-color-scheme: dark)" srcset="assets/claude-hours-dark.svg">'
             f'<img src="assets/claude-hours.svg" alt="Claude Code: {fmt(total_h)} hrs on record" width="100%" /></picture>\n'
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
    last14 = [ledger.get((today - dt.timedelta(days=13 - i)).isoformat(), 0) for i in range(14)]
    CARD.write_text(card_svg(total_h, recent_h, days[0], days[-1], last14, "light"))
    CARD_DARK.write_text(card_svg(total_h, recent_h, days[0], days[-1], last14, "dark"))
    update_readme(total_h)
    print(f"{fmt(total_h)} hrs on record, {fmt(recent_h)} hrs past 2 weeks")

    if push:
        git("add", "README.md", str(CARD.relative_to(REPO)), str(CARD_DARK.relative_to(REPO)), str(LEDGER.relative_to(REPO)))
        if subprocess.run(["git", "-C", str(REPO), "diff", "--cached", "--quiet"]).returncode:
            git("commit", "-q", "-m", f"Claude Code: {fmt(total_h)} hrs on record")
        git("push", "-q")


if __name__ == "__main__":
    main()
