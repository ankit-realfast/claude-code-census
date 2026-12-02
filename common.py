"""Helpers shared by the claude_*.py scripts."""
import functools
import json
import os
import re
import shutil
import subprocess
import textwrap
import urllib.request
from pathlib import Path

_CONFIG_DIR = os.environ.get("CLAUDE_CONFIG_DIR")
HOME = Path(_CONFIG_DIR or Path.home() / ".claude").expanduser()
# Claude Code's own state file; moves into CLAUDE_CONFIG_DIR when that is set (docs:
# claude-directory). Holds MCP servers and per-folder state.
CLAUDE_JSON = (HOME if _CONFIG_DIR else Path.home()) / ".claude.json"
DOCS = "https://code.claude.com/docs/en/"

def _settings_sources():
    """Settings files, lowest priority first; where a key is set twice, the later one wins.
    A file is listed once: run from your home folder, "project" settings are your own."""
    seen, out = set(), []
    for label, path in [
        ("you", HOME / "settings.json"),
        ("you (local)", HOME / "settings.local.json"),
        ("project", Path.cwd() / ".claude/settings.json"),
        ("project (local)", Path.cwd() / ".claude/settings.local.json"),
        ("org", HOME / "remote-settings.json"),
        ("managed", Path("/Library/Application Support/ClaudeCode/managed-settings.json")),
        ("managed", Path("/etc/claude-code/managed-settings.json")),
    ]:
        key = path.resolve()
        if key not in seen:
            seen.add(key)
            out.append((label, path))
    return out


SETTINGS_SOURCES = _settings_sources()


def find_claude():
    """The claude CLI: PATH first, then the usual install spots (editors often run
    scripts with a PATH that lacks ~/.local/bin)."""
    for c in [shutil.which("claude"), Path.home() / ".local/bin/claude",
              Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude"),
              Path.home() / ".npm-global/bin/claude"]:
        if c and Path(c).is_file():
            return str(c)
    return None


NO_CLAUDE = ("Can't find the `claude` command. Add its folder to PATH "
             "(usually ~/.local/bin) and run again.")
CLAUDE = find_claude()
# Child env with claude's folder on PATH: claude re-runs itself by name, and without
# this your org's managed plugins silently fail to load (seen when run from an editor).
CLAUDE_ENV = {**os.environ, "PATH": os.pathsep.join(
    [str(Path(CLAUDE).parent) if CLAUDE else "", os.environ.get("PATH", "")])}
# MCP servers connect in the background by default, so a headless session would report
# them before they finish. Wait for them (docs: env-vars, MCP_CONNECTION_NONBLOCKING).
CLAUDE_ENV["MCP_CONNECTION_NONBLOCKING"] = "0"
CLAUDE_ENV.setdefault("MCP_CONNECT_TIMEOUT_MS", "15000")


def session_flags():
    """Flags so a headless session loads what your terminal does. Headless ignores
    claudeInChromeDefaultEnabled in .claude.json, so pass --chrome when it is on."""
    return ["--chrome"] if load_json(CLAUDE_JSON).get("claudeInChromeDefaultEnabled") else []


def artifacts_on():
    """Whether artifacts are on for you. Headless sessions never load them (docs:
    artifacts, Availability), so scripts can only report them, not measure them."""
    env = {k: str(v) for _, p in SETTINGS_SOURCES for k, v in (load_json(p).get("env") or {}).items()}
    if (os.environ.get("CLAUDE_CODE_DISABLE_ARTIFACT") or env.get("CLAUDE_CODE_DISABLE_ARTIFACT")) == "1":
        return False
    on = True
    for _, p in SETTINGS_SOURCES:  # lowest priority first; the last one wins
        s = load_json(p)
        if s.get("disableArtifact") is True:
            on = False
        if "enableArtifact" in s:
            on = bool(s["enableArtifact"])
    return on


def run(args, timeout=60):
    """stdout of a command run with CLAUDE_ENV, or "" if it fails."""
    if args and args[0] is None:
        raise SystemExit(NO_CLAUDE)
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                              env=CLAUDE_ENV).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


@functools.lru_cache(maxsize=None)
def session_init():
    """Start a headless session, return its init event, kill it before the model answers."""
    if CLAUDE is None:
        raise SystemExit(NO_CLAUDE)
    p = subprocess.Popen(
        [CLAUDE, "-p", "--output-format", "stream-json", "--verbose",
         "--max-turns", "1", "--no-session-persistence", *session_flags()],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        env=CLAUDE_ENV)
    p.stdin.write("hi")
    p.stdin.close()
    try:
        for line in p.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "system" and event.get("subtype") == "init":
                return event
    finally:
        p.kill()
    raise SystemExit("Could not read the session init event from `claude -p`.")


@functools.lru_cache(maxsize=None)
def context_usage():
    """`/context` run in a headless session (no model turn, no cost), as
    {section title: [row cells, ...]} with header rows dropped, or {} if it fails."""
    if CLAUDE is None:
        raise SystemExit(NO_CLAUDE)
    try:
        out = subprocess.run([CLAUDE, "-p", "--output-format", "json",
                              "--no-session-persistence", *session_flags()], input="/context",
                             capture_output=True, text=True, timeout=180, env=CLAUDE_ENV).stdout
        text = json.loads(out).get("result", "")
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        return {}
    sections, current = {}, None
    for line in text.splitlines():
        if line.startswith("#"):
            current = line.lstrip("# ").strip()
            sections[current] = []
        elif current and line.startswith("|") and not set(line) <= set("|-: "):
            sections[current].append([c.strip() for c in line.strip().strip("|").split("|")])
    return {k: rows[1:] for k, rows in sections.items()}


def tokens(text):
    """A /context token figure ("~330", "1.2k", "< 20") as an int."""
    m = re.search(r"([\d.]+)\s*(k?)", text or "")
    return round(float(m.group(1)) * (1000 if m.group(2) else 1)) if m else 0


def load_json(path):
    """Parsed JSON file, or {} if it is missing or invalid."""
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def fetch_docs(page):
    """Text of a Claude Code docs page (e.g. "commands.md"), or None if unreachable."""
    try:
        req = urllib.request.Request(DOCS + page, headers={"User-Agent": "claude-code-census"})
        return urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
    except Exception:
        return None


def recent_transcripts(n=50):
    """The n most recently changed session transcripts, and their date range as
    (count, "dd Mon", "dd Mon") or None."""
    import time
    files = sorted(HOME.glob("projects/*/*.jsonl"), key=lambda f: f.stat().st_mtime,
                   reverse=True)[:n]
    if not files:
        return [], None
    fmt = lambda f: time.strftime("%d %b", time.localtime(f.stat().st_mtime))
    return files, (len(files), fmt(files[-1]), fmt(files[0]))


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
