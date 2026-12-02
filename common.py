"""Helpers shared by skills_census.py and claude_env.py."""
import json
import textwrap
import urllib.request
from pathlib import Path

HOME = Path.home() / ".claude"
DOCS = "https://code.claude.com/docs/en/"


def load_json(path):
    """Parsed JSON file, or {} if it is missing or invalid."""
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def fetch_docs(page):
    """Text of a Claude Code docs page (e.g. "commands.md"), or None if unreachable."""
    try:
        req = urllib.request.Request(DOCS + page, headers={"User-Agent": "claude-skills-census"})
        return urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
    except Exception:
        return None


def fill(items, width=62):
    """Comma-separated items wrapped to a cell width; returns a multi-line string."""
    lines, line = [], ""
    for n in items:
        piece = n if not line else ", " + n
        if line and len(line) + len(piece) > width:
            lines.append(line + ",")
            line = n
        else:
            line += piece
    lines.append(line or "-")
    return "\n".join(lines)


def wrap(text, width=50):
    """Plain text wrapped to a cell width on word boundaries."""
    return textwrap.fill(text, width) if text else "-"


def table(title, headers, rows, align=None):
    """Box table. Cells may hold newlines; a None row draws a separator."""
    align = align or ["<"] * len(headers)
    cells = [[str(c).split("\n") for c in r] if r else None for r in rows]
    widths = [max([len(headers[i])] + [len(x) for r in cells if r for x in r[i]])
              for i in range(len(headers))]
    bar = lambda l, m, r: l + m.join("─" * (w + 2) for w in widths) + r
    line = lambda vals: "│" + "│".join(f" {v:{a}{w}} " for v, w, a in zip(vals, widths, align)) + "│"
    print(f"\n{title}")
    print(bar("┌", "┬", "┐"))
    print(line(headers))
    print(bar("├", "┼", "┤"))
    for r in cells:
        if r is None:
            print(bar("├", "┼", "┤"))
            continue
        for k in range(max(len(c) for c in r)):
            print(line([c[k] if k < len(c) else "" for c in r]))
    print(bar("└", "┴", "┘"))
