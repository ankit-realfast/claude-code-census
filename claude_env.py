#!/usr/bin/env python3
"""Claude env: the environment variables Claude Code gets, their values, where each is
set, and what it does.

Usage:
  python3 claude_env.py

Values are printed in full, including tokens and auth headers: don't paste the
output anywhere public.

Sources:
  - The `env` block of each settings file, lowest to highest priority:
    user (~/.claude/settings.json), project (./.claude/settings.json),
    local (./.claude/settings.local.json), org (~/.claude/remote-settings.json),
    managed (managed-settings.json). Where a key is set twice, the later one wins.
  - Your shell: any documented Claude Code variable present in the environment.
  - What each one does: https://code.claude.com/docs/en/env-vars.md (optional).
"""
import os
import re
from pathlib import Path

from common import HOME, fetch_docs, load_json, table, wrap

SOURCES = [  # (label, path), lowest priority first
    ("you", HOME / "settings.json"),
    ("project", Path.cwd() / ".claude/settings.json"),
    ("local", Path.cwd() / ".claude/settings.local.json"),
    ("org", HOME / "remote-settings.json"),
    ("managed", Path("/Library/Application Support/ClaudeCode/managed-settings.json")),
    ("managed", Path("/etc/claude-code/managed-settings.json")),
]


def documented_vars():
    """{name: first sentence of its description} from the docs, or {} if unreachable."""
    text = fetch_docs("env-vars.md") or ""
    out = {}
    for line in text.splitlines():
        m = re.match(r"\|\s*`([A-Z][A-Z0-9_]+)`\s*\|\s*(.+?)\s*\|\s*$", line)
        if m:
            desc = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m.group(2)).replace("`", "")
            out[m.group(1)] = re.split(r"(?<=\.)\s", desc, maxsplit=1)[0]
    return out


def main():
    docs = documented_vars()
    fallback = lambda k: ("Standard OpenTelemetry setting (see the monitoring docs)."
                          if k.startswith("OTEL_") else "(not in the docs)")
    what = lambda k: wrap(docs.get(k) or (fallback(k) if docs else "(docs not reachable)"))

    # key -> [(label, value)] in priority order; the last entry wins
    found = {}
    for label, path in SOURCES:
        for k, v in (load_json(path).get("env") or {}).items():
            found.setdefault(k, []).append((label, v))
    shell = {k: v for k, v in os.environ.items() if k in docs and k not in found}

    print(f"{len(found) + len(shell)} env vars set for Claude Code: {len(found)} in settings "
          f"files, {len(shell)} in your shell. Values are shown in full, secrets included.")

    rows = []
    for k in sorted(found):
        setters = found[k]
        by = setters[-1][0] + (f" (overrides {', '.join(s for s, _ in setters[:-1])})"
                               if len(setters) > 1 else "")
        rows.append((k, wrap(str(setters[-1][1]), 40), by, what(k)))
    if rows:
        table("1. Set in settings files", ["Variable", "Value", "Set by", "What it does"], rows)
    else:
        print("\n1. Set in settings files: none")

    rows = [(k, wrap(str(v), 40), what(k)) for k, v in sorted(shell.items())]
    if rows:
        table("2. Set in your shell (Claude Code variables only)",
              ["Variable", "Value", "What it does"], rows)
    else:
        print("\n2. Set in your shell: none")
    if os.environ.get("CLAUDECODE"):
        print("\nNote: run from inside Claude Code, so some shell variables above were set "
              "by Claude Code itself.")
    print(f"\n{len(docs)} variables are documented in all: "
          "https://code.claude.com/docs/en/env-vars")


if __name__ == "__main__":
    main()
