#!/usr/bin/env python3
"""Claude census: all five reports in one run, with a summary first.

Usage:
  python3 claude_census.py            summary, then every report
  python3 claude_census.py --detail   the same, with each report's --detail tables

Runs claude_skills, claude_agents, claude_hooks, claude_mcp and claude_env in one
process, so the headless session and /context are read once and shared (each script
alone starts its own). The summary puts each count next to the /reload-plugins or
/context figure it should match.
"""
import contextlib
import io

import claude_agents
import claude_env
import claude_hooks
import claude_mcp
import claude_skills
from common import context_usage, table, tokens

REPORTS = [("Skills", claude_skills), ("Agents", claude_agents), ("Hooks", claude_hooks),
           ("MCP and LSP servers", claude_mcp), ("Environment variables", claude_env)]


def main():
    # Run each report, keeping its output for after the summary.
    out, s = [], {}
    for title, module in REPORTS:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            s.update(module.main() or {})
        out.append((title, buf.getvalue()))

    cat = {r[0]: r[1] for r in context_usage().get("Estimated usage by category", []) if r}
    ctx_mcp = tokens(cat.get("MCP tools")) + tokens(cat.get("MCP tools (deferred)"))
    fmt = lambda n: f"{n / 1000:.1f}k" if n >= 1000 else str(n)
    rows = [
        ("Plugins (marketplace)", s["plugins"], "/reload-plugins: plugins", ""),
        ("Plugin skills", s["plugin_skills"], "/reload-plugins: skills",
         "includes skills only you can run"),
        ("Agents", s["agents"], "/reload-plugins: agents",
         f"{s['not_headless']} not loaded by -p" if s["not_headless"] else ""),
        ("Plugin hooks", s["plugin_hooks"], "/reload-plugins: hooks",
         f"+{s['hooks'] - s['plugin_hooks']} from settings files"),
        ("Plugin MCP servers", s["plugin_mcp"], "/reload-plugins: MCP servers", ""),
        ("Plugin LSP servers", s["lsp"], "/reload-plugins: LSP servers", ""),
        None,
        ("Skills Claude can use", s["can_use"], f"/context in -p: {s['ctx_skills']}",
         f"{s['skills']} loaded, {s['user_only']} only you can run; terminal\n"
         "/reload-skills adds a few -p can't load"),
        ("Skill tokens", s["skill_tokens"], f"/context: {s['ctx_skill_tokens'] or '?'}", ""),
        ("MCP servers", s["mcp"], "/mcp", "incl. not signed in and off here"),
        ("MCP tool tokens", s["mcp_tokens"], f"/context in -p: {fmt(ctx_mcp)}",
         "terminal adds artifacts (-p can't load them)"),
        None,
        ("Env variables", s["env"], "-", "settings files and shell"),
    ]
    table("Summary: each count next to what it should match",
          ["What", "Script", "Should match", "Notes"], rows, ["<", ">", "<", "<"])

    for title, text in out:
        print(f"\n\n{'═' * 80}\n{title.upper()}\n{'═' * 80}\n{text.rstrip()}")


if __name__ == "__main__":
    main()
