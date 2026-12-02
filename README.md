# claude-skills-census

Counts the Claude Code skills you have and shows where each one comes from:
marketplace plugins, built-in plugins, bundled with Claude Code, synced from
claude.ai, or your own. Every skill is counted once.

```
python3 skills_census.py            # summary: skills by source, all plugins
python3 skills_census.py --detail   # adds every skill name and what isn't counted
```

Needs Python 3.8+ and the `claude` CLI. Nothing is hardcoded: it reads a headless
`claude -p` session's startup event (killed before the model replies), `claude plugin`
commands, your settings files, and the official commands reference page.

## claude_env.py

Lists the environment variables Claude Code gets, with their values, which settings
file (yours, project, local, org or managed) or your shell sets each one, and what it
does according to the docs. Values are printed in full, including tokens and auth
headers, so don't paste the output anywhere public.

```
python3 claude_env.py
```

## claude_hooks.py

Lists every hook (a script Claude Code runs automatically on an event) by source,
from plugins and settings files, and how fast each event's hooks run, from your recent
session transcripts. `--detail` adds every hook's matcher and command.

```
python3 claude_hooks.py
python3 claude_hooks.py --detail
```

## claude_agents.py

Lists every agent (subagent) Claude Code can hand work to: built-in, from plugins, your
own (`~/.claude/agents`) or the project's, with what each is for. The total should match
the agents count of `/reload-plugins`.

```
python3 claude_agents.py
```

## Notes

The bundled count reflects headless mode and can differ by a few from `/reload-skills`
in the terminal. The script's docstring explains why.
