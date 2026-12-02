# claude-code-census

Five scripts that show what your Claude Code setup loads, where each piece comes from,
and how the numbers line up with `/reload-plugins` and `/reload-skills`.

**Start here:** `python3 claude_census.py` runs all five in one go (faster: one
background session shared by all) and opens with a summary table putting each count
next to the `/reload-plugins` or `/context` figure it should match. Add `--detail` for
every report's detail tables. Each script also runs on its own.

| Script | Shows | Matches |
|---|---|---|
| `claude_census.py` | All five below, with a summary first | All of the below |
| `claude_skills.py` | Skills by source with token cost, and every plugin | `/reload-plugins` skills; `/reload-skills` within a few |
| `claude_agents.py` | Agents (subagents) by source | `/reload-plugins` agents |
| `claude_hooks.py` | Hooks by source, and how fast they run | `/reload-plugins` hooks |
| `claude_mcp.py` | MCP servers and LSP servers, status, use and token cost | `/reload-plugins` MCP and LSP servers |
| `claude_env.py` | Environment variables, values, where each is set | — |

Needs Python 3.8+ and the `claude` CLI. Nothing is hardcoded: the scripts read a
headless `claude -p` session's startup event (killed before the model replies),
`claude plugin` commands, your settings files, your recent session transcripts, and the
official docs. Run them from the folder whose project settings you want to include.

## claude_skills.py

Counts your skills and shows where each comes from: marketplace plugins, built-in
plugins, bundled with Claude Code, synced from claude.ai, or your own. Every skill is
counted once. Token costs come from `/context` run headless (no model turn, no
cost), so they match the per-skill figures `/context` shows in your terminal.

```
python3 claude_skills.py            # summary: skills by source, all plugins
python3 claude_skills.py --detail   # adds every skill name and what isn't counted
```

"Claude can use" comes from `/context` and matches it exactly in a `claude -p` session.
Your terminal's `/reload-skills` can be a few higher: some skills (such as ship and
steward) never load with `-p`. `--detail` lists them.

## claude_agents.py

Lists every agent (subagent) Claude Code can hand work to: built-in, from plugins, your
own (`~/.claude/agents`) or the project's, with what each is for.

```
python3 claude_agents.py
```

## claude_hooks.py

Lists every hook (a script Claude Code runs automatically on an event) by source, from
plugins and settings files, and how fast each event's hooks run, from your recent
session transcripts. `--detail` adds every hook's matcher and command.

```
python3 claude_hooks.py
python3 claude_hooks.py --detail
```

## claude_mcp.py

Lists every MCP server (a connection to an external tool) by source: plugins, yours,
the project's, or claude.ai connectors. Shows each one's status, whether it is turned
off for the current folder, and how often you called it recently, and its tool count and token cost from `/context`. Also lists LSP servers
that plugins add. Commands, URLs and headers are never printed.

```
python3 claude_mcp.py
```

## claude_env.py

Lists the environment variables Claude Code gets, with their values, which settings
file (yours, project, local, org or managed) or your shell sets each one, and what it
does according to the docs. Values are printed in full, including tokens and auth
headers, so don't paste the output anywhere public.

```
python3 claude_env.py
```
