#!/usr/bin/env python3
"""Claude MCP: every MCP server and LSP server Claude Code connects to, where each comes
from, its status, and how much you use it.

Usage:
  python3 claude_mcp.py

MCP servers are connections to external tools (Slack, a database, a browser...). LSP
servers are code-intelligence backends that plugins can add.

Sources:
  - Servers and their status: the `system/init` event of a headless `claude -p` session
    (killed before the model replies), run from the current folder.
  - Turned off here: `disabledMcpServers` for the current folder in ~/.claude.json
    (or $CLAUDE_CONFIG_DIR/.claude.json if that is set).
    Turning a server off with /mcp applies to one folder (project) at a time.
  - Use: MCP tool calls in your ~50 most recent session transcripts, all projects.
  - Tools and tokens: `/context` run headless (no model turn, no cost). The script waits for
    servers to connect first (MCP_CONNECTION_NONBLOCKING=0), as a terminal session does.
  - LSP servers: each loaded plugin's .lsp.json or the `lspServers` key of its plugin.json.

No server commands, URLs, environment values or headers are printed: they can hold
secrets. The plugins count should match "plugin MCP server(s)" in `/reload-plugins`.
"""
import json
import re
import time
from pathlib import Path

from common import (CLAUDE_JSON, artifacts_on, context_usage, load_json, recent_transcripts,
                    session_init, table, tokens, wrap)

SOURCES = {"plugin": "Plugins", "dynamic": "Claude Code (e.g. Chrome)", "user": "Yours (~/.claude.json)", "local": "This folder only",
           "project": "Project (.mcp.json)", "claudeai": "claude.ai connectors",
           "managed": "Managed by your org", "terminal": "Terminal only (not measured)"}
STATUS = {"connected": "connected", "needs-auth": "needs sign-in", "pending": "not checked*",
          "failed": "failed", "disabled": "off"}


def normalize(name):
    """The server name as it appears in tool names: mcp__<normalized>__<tool>."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)


def usage():
    """{normalized server: (calls, last used timestamp)} from recent transcripts."""
    files, span = recent_transcripts()
    calls = {}
    for f in files:
        mtime = f.stat().st_mtime
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        for server in re.findall(r'"type":\s*"tool_use"[^{}]*?"name":\s*"mcp__(.+?)__', text):
            n, last = calls.get(server, (0, 0))
            calls[server] = (n + 1, max(last, mtime))
    return calls, span


def lsp_servers(plugins):
    """[(plugin, server name)] for LSP servers that loaded plugins declare."""
    out = []
    for p in plugins:
        root = Path(p.get("path") or "")
        declared = load_json(root / ".lsp.json") or \
            load_json(root / ".claude-plugin/plugin.json").get("lspServers") or {}
        if isinstance(declared, str):
            declared = load_json(root / declared)
        out += [(p["name"], name) for name in declared] if isinstance(declared, dict) else []
    return out


def main():
    init = session_init()
    servers = init.get("mcp_servers", [])
    here = load_json(CLAUDE_JSON).get("projects", {}).get(str(Path.cwd()), {})
    off_here = set(here.get("disabledMcpServers") or [])
    calls, span = usage()
    measured = {}  # normalized server -> (tools, tokens)
    for r in context_usage().get("MCP Tools", []):
        if len(r) >= 3:
            n, t = measured.get(r[1], (0, 0))
            measured[r[1]] = (n + 1, t + tokens(r[2]))
    fmt_tok = lambda n: f"{n / 1000:.1f}k" if n >= 1000 else str(n)

    rows_all, by_source = [], {}
    for s in servers:
        name, src = s["name"], s.get("source", "?")
        status = "off here" if name in off_here else STATUS.get(s.get("status"), s.get("status"))
        n, last = calls.get(normalize(name), (0, 0))
        tools, tok = measured.get(normalize(name), (None, None))
        rows_all.append((src, name, status, n, last, tools, tok))
        by_source.setdefault(src, []).append((status, n, tok))

    if artifacts_on():  # on for you, but headless sessions never load it
        rows_all.append(("terminal", "Artifacts (claude.ai pages)", "terminal only", 0, 0, None, None))
        by_source.setdefault("terminal", []).append(("terminal only", 0, None))
    used = sum(1 for r in rows_all if r[3])
    print(f"{len(rows_all)} MCP servers: " + ", ".join(
        f"{SOURCES.get(k, k).split(' (')[0]} {len(v)}" for k, v in by_source.items())
        + f". {used} used in your last {span[0] if span else 0} sessions.")

    # ---- Table 1: by source
    rows = []
    for src, items in by_source.items():
        count = lambda st: sum(1 for s, *_ in items if s == st)
        rows.append([SOURCES.get(src, src), len(items), count("connected"),
                     count("needs sign-in"), count("off here"),
                     sum(1 for _, n, _ in items if n), sum(t or 0 for *_, t in items)])
    all_tok = sum(r[6] for r in rows)
    rows = [r[:6] + [fmt_tok(r[6]) if r[6] else "-"] for r in rows]
    rows += [None, ("Total", len(rows_all), sum(r[2] for r in rows), sum(r[3] for r in rows),
                    sum(r[4] for r in rows), used, fmt_tok(all_tok))]
    table("1. MCP servers by source", ["Source", "Servers", "Connected", "Needs sign-in",
                                       "Off here", "Used recently", "Tokens"], rows,
          ["<", ">", ">", ">", ">", ">", ">"])
    print(f"Plugins row should match \"plugin MCP server\" in /reload-plugins "
          f"({len(by_source.get('plugin', []))}).")

    # ---- Table 2: every server
    order = list(SOURCES)
    rows = [(wrap(name, 44), SOURCES.get(src, src).split(" (")[0], status, tools or "-",
             fmt_tok(tok) if tok else "-", n or "-",
             time.strftime("%d %b", time.localtime(last)) if last else "-")
            for src, name, status, n, last, tools, tok in sorted(
                rows_all, key=lambda r: (order.index(r[0]) if r[0] in order else 99, -r[3],
                                         r[1].lower()))]
    when = f"last {span[0]} sessions, {span[1]} to {span[2]}" if span else "no transcripts"
    table(f"2. Every MCP server (calls from your {when})",
          ["Server", "Source", "Status", "Tools", "Tokens", "Calls", "Last used"], rows,
          ["<", "<", "<", ">", ">", ">", "<"])
    print("'off here' = turned off with /mcp for this folder only; it may be on elsewhere.\n"
          "Tokens = size of the server's tool definitions, from /context. Most tools are\n"
          "deferred: they cost tokens only once Claude loads them. '-' = not connected.")
    if artifacts_on():
        print("'terminal only' = artifacts are on for you, but sessions started with -p never\n"
              "load them (docs: artifacts, Availability), so their tokens aren't counted here;\n"
              "see /context in your terminal.")
    if any(r[2] == STATUS["pending"] for r in rows_all):
        print("'not checked*' = still connecting after the wait (MCP_CONNECT_TIMEOUT_MS); "
              "these\nconnect normally in a real session.")

    # ---- Table 3: LSP servers
    plugins = [p for p in init.get("plugins", []) if not p.get("source", "").endswith("@builtin")]
    lsp = lsp_servers(plugins)
    if lsp:
        table("3. LSP servers", ["Plugin", "Server"], lsp)
    else:
        print(f"\n3. LSP servers: none (checked {len(plugins)} plugins; should match "
              "/reload-plugins).")

    return {"plugin_mcp": len(by_source.get("plugin", [])), "mcp": len(rows_all),
            "mcp_tokens": fmt_tok(all_tok), "lsp": len(lsp)}


if __name__ == "__main__":
    main()
