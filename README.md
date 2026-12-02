# claude-code-census

One script that shows what your Claude Code setup loads, where each piece comes from,
and how the numbers line up with `/reload-plugins`, `/reload-skills` and `/context`.

```
python3 claude_census.py                 # summary, then every report
python3 claude_census.py --detail        # adds each report's detail tables
python3 claude_census.py skills mcp      # only these reports (no summary)
```

It opens with a summary table that puts each count next to the `/reload-plugins` or
`/context` figure it should match, then the reports:

| Report | Shows | Matches |
|---|---|---|
| `skills` | Skills by source with token cost, and every plugin | `/reload-plugins` skills; `/context` skills |
| `agents` | Agents (subagents) by source | `/reload-plugins` agents |
| `hooks` | Hooks by source, and how fast they run | `/reload-plugins` hooks |
| `mcp` | MCP and LSP servers: status, use, tools and token cost | `/reload-plugins` MCP and LSP servers; `/context` MCP tools |
| `env` | Environment variables, values, where each is set | — |

Needs Python 3.8+ and the `claude` CLI. Nothing is hardcoded. The script reads a
headless `claude -p` session's startup event (killed before the model replies) and
`/context` run the same way (no model turn, no cost), each once per run, plus
`claude plugin` commands, your settings files, recent session transcripts and the
official docs. Run it from the folder whose project settings you want included.

## What can differ from your terminal

`claude -p` sessions load almost exactly what your terminal does. The script waits for
MCP servers to connect and turns on Chrome when your setting does, as the terminal
does. What remains:

| Difference | Why |
|---|---|
| `/reload-skills` a few higher than "Claude can use" | Some skills (such as ship and steward) never load with `-p`; `--detail` lists them |
| `/context` MCP tokens higher | Artifacts never load with `-p` (per the docs); the `mcp` report lists them as "terminal only" |
| One agent "not loaded by -p" | Filled in from the docs' built-in subagents list |

## Reports

**skills**: every skill counted once, by source (marketplace plugins, built-in plugins,
bundled with Claude Code, synced from claude.ai, your own), with the tokens each adds to
every session. "Only you can run" = loaded but left out of `/context`.

**agents**: built-in, plugin, your own (`~/.claude/agents`) and the project's agents,
with what each is for.

**hooks**: every hook from plugins and settings files, and how fast each event's hooks
ran in your recent sessions. `--detail` adds each hook's matcher and command.

**mcp**: every MCP server by source, its status, whether it's off for this folder, how
often you called it recently, and its tools and token cost. Commands, URLs and headers
are never printed. Also lists LSP servers that plugins add.

**env**: the environment variables Claude Code gets, which settings file or your shell
sets each one, and what it does per the docs. Values are printed in full, including
tokens and auth headers, so don't paste the output anywhere public.
