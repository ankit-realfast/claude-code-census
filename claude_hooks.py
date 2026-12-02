#!/usr/bin/env python3
"""Claude hooks: every hook Claude Code runs, where it comes from, and how fast it is.

Usage:
  python3 claude_hooks.py            hooks by source, and speed per event
  python3 claude_hooks.py --detail   adds every hook with its matcher and command

Hooks are scripts Claude Code runs automatically on events (session start, before or
after a tool call, when you send a prompt, ...).

Sources:
  - Loaded plugins: the `system/init` event of a headless `claude -p` session (killed
    before the model replies), then each plugin's hooks/hooks.json and the `hooks` key
    of its .claude-plugin/plugin.json.
  - Settings files: the `hooks` key of yours, project, local, org and managed settings.
  - Speed: hook runs recorded in your ~50 most recent session transcripts. Runs whose
    output was empty are never recorded, so silent hooks show no timing.

Built-in plugins (privacy, telemetry, ...) live inside Claude Code; any hooks they add
cannot be read here. The plugins total should match `/reload-plugins`.
"""
import json
import re
import statistics
import sys
from pathlib import Path

from common import HOME, SETTINGS_SOURCES, load_json, session_init, table, wrap

TRANSCRIPTS = 50


def hook_rows(source, hooks, root=None):
    """Flatten a hooks block {event: [{matcher, hooks: [...]}]} into one row per hook."""
    rows = []
    for event, groups in (hooks or {}).items():
        for group in groups or []:
            for h in group.get("hooks", []):
                what = h.get("command") or h.get("url") or h.get("prompt") or "?"
                if root:
                    what = what.replace(str(root), "${CLAUDE_PLUGIN_ROOT}")
                rows.append({"source": source, "event": event,
                             "matcher": group.get("matcher") or "*",
                             "type": h.get("type", "command"), "runs": what,
                             "timeout": h.get("timeout"), "async": bool(h.get("async"))})
    return rows


def plugin_hooks(plugin):
    """Hooks a loaded plugin declares, from hooks/hooks.json and plugin.json."""
    root = Path(plugin.get("path") or "")
    if not root.is_dir():
        return []
    blocks = [load_json(root / "hooks/hooks.json").get("hooks")]
    declared = load_json(root / ".claude-plugin/plugin.json").get("hooks")
    if isinstance(declared, dict):
        blocks.append(declared.get("hooks", declared))
    elif isinstance(declared, str):
        blocks.append(load_json(root / declared).get("hooks"))
    return [r for b in blocks for r in hook_rows(plugin["name"], b, root)]


def hook_timings():
    """{(event, trigger): [durations ms], ...}, timeouts, and the transcript date range."""
    files = sorted(HOME.glob("projects/*/*.jsonl"), key=lambda f: f.stat().st_mtime,
                   reverse=True)[:TRANSCRIPTS]
    runs, timeouts = {}, {}
    for f in files:
        try:
            lines = f.read_text(errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if '"hook_' not in line:
                continue
            try:
                a = json.loads(line).get("attachment") or {}
            except ValueError:
                continue
            if not str(a.get("type", "")).startswith("hook_") or a.get("durationMs") is None:
                continue
            name = str(a.get("hookName") or a.get("hookEvent") or "?")
            event, _, trigger = name.partition(":")
            key = (event, trigger or "*")
            runs.setdefault(key, []).append(a["durationMs"])
            if a.get("timedOut"):
                timeouts[key] = timeouts.get(key, 0) + 1
    span = None
    if files:
        days = [f.stat().st_mtime for f in files]
        fmt = lambda t: __import__("time").strftime("%d %b", __import__("time").localtime(t))
        span = (len(files), fmt(min(days)), fmt(max(days)))
    return runs, timeouts, span


def secs(ms):
    return f"{ms / 1000:.1f}s" if ms >= 1000 else f"{ms:.0f}ms"


def main():
    detail = "--detail" in sys.argv[1:]
    init = session_init()

    plugins = [p for p in init.get("plugins", []) if not p.get("source", "").endswith("@builtin")]
    hooks = [r for p in plugins for r in plugin_hooks(p)]
    from_plugins = len(hooks)
    for label, path in SETTINGS_SOURCES:
        hooks += hook_rows(label, load_json(path).get("hooks"))

    # ---- Table 1: hooks by source
    by_source = {}
    for h in hooks:
        by_source.setdefault(h["source"], []).append(h)
    plugin_names = {p["name"] for p in plugins}
    print(f"{len(hooks)} hooks: {from_plugins} from plugins, "
          f"{len(hooks) - from_plugins} from settings files.")
    rows = [(src, "plugin" if src in plugin_names else "settings", len(hs),
             wrap(", ".join(sorted({h["event"] for h in hs})), 50))
            for src, hs in sorted(by_source.items(), key=lambda kv: -len(kv[1]))]
    silent = sorted(plugin_names - set(by_source))
    if silent:
        rows.append(None)
        rows.append((wrap(", ".join(silent), 30), "plugin", 0, "-"))
    rows += [None, ("Total", "", len(hooks), f"{from_plugins} from plugins (should match "
                                             "/reload-plugins)")]
    table("1. Hooks by source", ["Source", "Kind", "Hooks", "Events"], rows,
          ["<", "<", ">", "<"])

    # ---- Table 2: every hook (detail only)
    if detail:
        rows = []
        for h in sorted(hooks, key=lambda h: (h["source"], h["event"], h["matcher"])):
            flags = ", ".join(x for x in [f"timeout {h['timeout']}s" if h["timeout"] else "",
                                          "background" if h["async"] else ""] if x) or "-"
            runs = wrap(f"[{h['type']}] {h['runs']}", 56).split("\n")
            runs = "\n".join(runs[:3] + (["… (long command, see the plugin's hooks file)"]
                                         if len(runs) > 3 else []))
            rows.append((h["source"], h["event"], wrap(h["matcher"], 24), runs, flags))
        table("2. Every hook", ["Source", "Event", "Matcher", "Runs", "Options"], rows)

    # ---- Table 3: speed
    runs, timeouts, span = hook_timings()
    n = "3" if detail else "2"
    if not runs:
        print(f"\n{n}. Speed: no hook runs recorded in your recent transcripts.")
    else:
        slow = lambda ev, ms: ms > (10000 if ev in ("SessionStart", "Stop") else 2000)
        rows = []
        for (ev, trig), ds in sorted(runs.items(), key=lambda kv: -statistics.median(kv[1])):
            med = statistics.median(ds)
            rows.append((ev, wrap(trig, 40), len(ds), secs(med), secs(max(ds)),
                         timeouts.get((ev, trig), 0), "SLOW" if slow(ev, med) else "ok"))
        table(f"{n}. Speed, from your last {span[0]} sessions ({span[1]} to {span[2]})",
              ["Event", "Trigger", "Runs", "Typical", "Worst", "Timed out", "Verdict"], rows,
              ["<", "<", ">", ">", ">", ">", "<"])
        print("\nSLOW = typical run over 2s (10s for SessionStart and Stop). Hooks whose "
              "output\nis empty are never recorded, so they don't appear here.")
    if not detail:
        print("Run with --detail to see every hook's matcher and command.")


if __name__ == "__main__":
    main()
