#!/usr/bin/env python3
"""Claude agents: every subagent Claude Code can hand work to, and where it comes from.

Usage:
  python3 claude_agents.py

Agents (subagents) are helpers Claude starts for a focused job, such as searching a
codebase or planning, each with its own context.

Sources:
  - Agents a session loads: the `system/init` event of a headless `claude -p` session
    (killed before the model replies).
  - Built-in agents: the "Built-in subagents" section of
    https://code.claude.com/docs/en/sub-agents.md (fills in ones headless mode leaves
    out, such as claude-code-guide).
  - Your own: ~/.claude/agents/*.md. Project: ./.claude/agents/*.md.
  - Plugin agents: each loaded plugin's agents/*.md.

The total should match the agents count of `/reload-plugins`, which includes built-ins.
"""
import re
from pathlib import Path

from common import HOME, fetch_docs, session_init, table, wrap

LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def frontmatter(md):
    """{key: value} from a markdown file's YAML frontmatter (simple one-line values)."""
    try:
        text = md.read_text(errors="replace")
    except OSError:
        return {}
    m = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    return dict(re.findall(r"^([A-Za-z_-]+):\s*(.*)$", m.group(1), re.M)) if m else {}


def agent_files(folder):
    """{name: description} for agent definition files in a folder."""
    out = {}
    for md in sorted(Path(folder).glob("*.md")):
        fm = frontmatter(md)
        if fm.get("name"):
            out[fm["name"].strip("'\"")] = fm.get("description", "").strip("'\"")
    return out


def documented_builtins():
    """{name: what it's for} from the docs' built-in subagents section, or {}."""
    text = fetch_docs("sub-agents.md") or ""
    start = text.find("## Built-in subagents")
    if start < 0:
        return {}
    section = text[start:text.find("\n## ", start + 5)]
    out = {}
    for name, desc in re.findall(r"> \[tab\] (.+)\n>\n> (.+)", section):
        if name != "Other":
            out[name.lower()] = LINK.sub(r"\1", desc)
    for name, _model, when in re.findall(r"> \|\s*([a-z][a-z-]+)\s*\|([^|]*)\|\s*([^|]+?)\s*\|", section):
        out[name] = LINK.sub(r"\1", when).replace("`", "")
    return out


def main():
    init = session_init()
    loaded = init.get("agents", [])
    plugins = {p["name"]: Path(p.get("path") or "") for p in init.get("plugins", [])
               if not p.get("source", "").endswith("@builtin")}
    docs = documented_builtins()
    mine = agent_files(HOME / "agents")
    project = agent_files(Path.cwd() / ".claude/agents") if Path.cwd() != Path.home() else {}
    from_plugins = {f"{name}:{a}": d for name, root in plugins.items()
                    for a, d in agent_files(root / "agents").items()}

    # One entry per agent name: (source, description)
    agents = {}
    for name, desc in from_plugins.items():
        agents[name] = ("plugin", desc)
    for name, desc in mine.items():
        agents[name] = ("yours", desc)
    for name, desc in project.items():
        agents[name] = ("project", desc)
    lower = {a.lower(): a for a in loaded}
    for name in set(docs) | {a.lower() for a in loaded if a not in agents}:
        shown = lower.get(name, name)
        if shown not in agents:
            agents[shown] = ("built-in", docs.get(name, "Catch-all agent for any task "
                                                       "(not described in the docs)."))

    counts = {}
    for src, _ in agents.values():
        counts[src] = counts.get(src, 0) + 1
    print(f"{len(agents)} agents: " + ", ".join(f"{n} {s}" for s, n in counts.items()) + ".")

    order = {"built-in": 0, "plugin": 1, "yours": 2, "project": 3}
    rows = [(s, counts.get(s, 0)) for s in order] + [None, ("Total", len(agents))]
    table("1. Agents by source (total should match /reload-plugins)", ["Source", "Agents"],
          rows, ["<", ">"])

    rows = [(name, src, "yes" if name in loaded else "no", wrap(desc, 60))
            for name, (src, desc) in sorted(agents.items(),
                                            key=lambda kv: (order[kv[1][0]], kv[0].lower()))]
    table("2. Every agent", ["Agent", "Source", "Loaded headless", "What it's for"], rows)
    missing = [r[0] for r in rows if r[2] == "no"]
    if missing:
        print(f"\nNot loaded headless: {', '.join(missing)} (listed in the docs; available "
              "in the terminal).")


if __name__ == "__main__":
    main()
