#!/usr/bin/env python3
"""Skills census: how many Claude Code skills you have, and where they come from.

Usage:
  python3 skills_census.py            short summary (answer first)
  python3 skills_census.py --detail   adds bundled-skill names and other commands

Each skill is counted exactly once, by source:
  plugins (marketplace) | built-in plugins | bundled | synced from claude.ai | your own

No hardcoded skill lists. Sources:
  - Skills, loaded plugins, slash commands: the `system/init` event of a
    headless session (`claude -p --output-format stream-json`). The script
    reads that first event and kills the session before the model replies.
  - Built-in plugin skills: `claude plugin details <id>`.
  - Built-in plugins: `claude plugin list --json`.
  - Who enabled a plugin: ~/.claude/settings.json vs remote-settings.json (org).
  - User-only skills: `disable-model-invocation: true` in a SKILL.md on disk.
  - Official bundled-skill names (--detail only): rows marked **Skill** in
    https://code.claude.com/docs/en/commands.md

Headless vs the interactive terminal: everything matches the terminal except
the bundled count. 8 bundled skills (batch, claude-approvals, debug, design,
design-sync, doctor, run-skill-generator, verify) are invocable headless but
user-only in the terminal, and skills that need terminal-only tools (Artifact,
Chrome) never appear headless. artifact-design and keybindings-help are in no
readable source. So the invocable total can differ by a few from /reload-skills.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

HOME = Path.home() / ".claude"


def find_claude():
    """The claude CLI: PATH first, then the usual install spots (editors often run
    scripts with a PATH that lacks ~/.local/bin)."""
    for c in [shutil.which("claude"), Path.home() / ".local/bin/claude",
              Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude"),
              Path.home() / ".npm-global/bin/claude"]:
        if c and Path(c).is_file():
            return str(c)
    raise SystemExit("Can't find the `claude` command. Add its folder to PATH "
                     "(usually ~/.local/bin) and run again.")


CLAUDE = find_claude()
# Child env with claude's folder on PATH: claude re-runs itself by name, and without
# this your org's managed plugins silently fail to load (seen when run from an editor).
CLAUDE_ENV = {**os.environ,
              "PATH": os.pathsep.join([str(Path(CLAUDE).parent), os.environ.get("PATH", "")])}
DOCS_URL = "https://code.claude.com/docs/en/commands.md"


# ---------------------------------------------------------------- sources

def run(args, timeout=60):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                              env=CLAUDE_ENV).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def load_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def session_init():
    """Start a headless session, return its init event, kill it before the model answers."""
    p = subprocess.Popen(
        [CLAUDE, "-p", "--output-format", "stream-json", "--verbose",
         "--max-turns", "1", "--no-session-persistence"],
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


def builtin_skills(plugin_id):
    """Skill names a built-in plugin adds, from `claude plugin details`."""
    m = re.search(r"Skills \((\d+)\)\s*(.*)", run([CLAUDE, "plugin", "details", plugin_id]))
    if not m or m.group(1) == "0":
        return []
    return [s for s in re.split(r"[,\s]+", m.group(2).strip()) if s]


def documented_bundled_skills():
    """Names of rows marked **Skill** in the official commands reference, or None."""
    try:
        req = urllib.request.Request(DOCS_URL, headers={"User-Agent": "skills-census"})
        text = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
    except Exception:
        return None
    names = [m.group(1) for line in text.splitlines()
             if (m := re.match(r"\|\s*`/([a-z0-9][a-z0-9-]*)[^`]*`\s*\|\s*\*\*\[?Skill\b", line))]
    return names or None


def user_only(skill_md):
    try:
        text = skill_md.read_text(errors="replace")
    except OSError:
        return False
    fm = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    return bool(fm and re.search(r"^disable-model-invocation:\s*true\s*$", fm.group(1), re.M))


# ---------------------------------------------------------------- output

def fill(names, width=62):
    """Comma-separated names wrapped to a cell width; returns a multi-line string."""
    lines, line = [], ""
    for n in names:
        piece = n if not line else ", " + n
        if line and len(line) + len(piece) > width:
            lines.append(line + ",")
            line = n
        else:
            line += piece
    lines.append(line or "-")
    return "\n".join(lines)


def table(title, headers, rows, align=None):
    """Box table. Cells may hold newlines; rows=None entries draw a separator."""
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


# ---------------------------------------------------------------- main

def main():
    detail = "--detail" in sys.argv[1:]

    init = session_init()
    skills = init.get("skills", [])
    skill_set = set(skills)
    loaded = {p["source"]: p for p in init.get("plugins", [])}

    listed = run([CLAUDE, "plugin", "list", "--json"])
    listed = json.loads(listed) if listed.strip() else []
    listed = listed if isinstance(listed, list) else listed.get("plugins", [])
    builtins = sorted((p for p in listed if p["id"].endswith("@builtin")), key=lambda p: p["id"])

    user_enabled = load_json(HOME / "settings.json").get("enabledPlugins", {}) or {}
    org_enabled = load_json(HOME / "remote-settings.json").get("enabledPlugins", {}) or {}
    own_dirs = {d.name for d in (HOME / "skills").glob("*") if (d / "SKILL.md").is_file()}

    who = lambda src: "org" if org_enabled.get(src) else "you"
    short = lambda pid: pid.split("@")[0].replace("cc-plugin-", "")
    label = lambda src: short(src) + (" (org)" if who(src) == "org" else "")

    # Assign every skill in the session to exactly one bucket.
    market = {src: p for src, p in loaded.items() if not src.endswith("@builtin")}
    by_prefix = {p["name"]: src for src, p in market.items()}
    builtin_map = {s: p["id"] for p in builtins for s in builtin_skills(p["id"])}
    buckets = {src: [] for src in market}
    buckets.update({k: [] for k in ("builtin", "bundled", "synced", "own", "other")})
    for s in skills:
        prefix, _, name = s.rpartition(":")
        key = (by_prefix[prefix] if prefix in by_prefix
               else "synced" if prefix == "anthropic-skills"
               else "other" if prefix
               else "own" if s in own_dirs
               else "builtin" if s in builtin_map
               else "bundled")
        buckets[key].append(name if key in market or key == "synced" else s)

    # One entry per source, in display order: (group, label, names, skill dir or None).
    plugins = sorted(market, key=lambda src: -len(buckets[src]))
    sources = [("Plugins", label(src), buckets[src], Path(market[src]["path"]) / "skills")
               for src in plugins]
    sources += [("Built-in", "Built-in plugin", buckets["builtin"], None),
                ("Bundled", "Bundled", buckets["bundled"], None),
                ("Synced", "Synced", buckets["synced"], None),
                ("Your own", "Your own", buckets["own"], HOME / "skills")]
    if buckets["other"]:
        sources.append(("Other", "Other", buckets["other"], None))

    uo = [n for _, _, names, d in sources if d for n in names if user_only(d / n / "SKILL.md")]
    total = sum(len(names) for _, _, names, _ in sources)
    group_total = lambda g: sum(len(n) for grp, _, n, _ in sources if grp == g)
    total_a = group_total("Plugins")
    names_of = lambda g: [n for grp, _, ns, _ in sources if grp == g for n in ns]

    problems = []
    if len(set(skills)) != len(skills):
        problems.append("duplicate skill names")
    if total != len(skills):
        problems.append(f"rows add to {total}, session reported {len(skills)}")

    # ---- Table 1: skills by source
    print(f"You have {total - len(uo)} skills Claude can use "
          f"({total} total, {len(uo)} only you can run).")
    notes = {
        "Plugins": f"{len(market)} marketplace plugins (table 2)",
        "Built-in": ", ".join(names_of("Built-in")) + " (via built-in plugin)",
        "Bundled": "ships with Claude Code, no plugin",
        "Synced": "from your claude.ai account",
        "Your own": ", ".join(names_of("Your own")),
        "Other": ", ".join(names_of("Other")),
    }
    groups = list(dict.fromkeys(g for g, *_ in sources))
    rows = [(g, group_total(g), notes[g] if names_of(g) else "-") for g in groups]
    rows += [None, ("Total", total, ""),
             ("Only you can run", -len(uo), ", ".join(uo) or "-"),
             ("Claude can use", total - len(uo), "")]
    table("1. Skills by source", ["Source", "Skills", "Notes"], rows, ["<", ">", "<"])

    # ---- Table 2: all plugins (marketplace + built-in)
    rows = [(short(s), s.split("@")[1], who(s), "on", len(buckets[s])) for s in plugins]
    rows.append(None)
    rows += [(short(p["id"]), "built-in", "Claude Code", "on" if p.get("enabled") else "off",
              sum(1 for v in builtin_map.values() if v == p["id"])) for p in builtins]
    table(f"2. Plugins ({len(market)} marketplace, {len(builtins)} built-in)",
          ["Plugin", "Source", "Enabled by", "Status", "Skills"], rows,
          ["<", "<", "<", "<", ">"])

    print(f"\nCheck: {'OK' if not problems else 'FAILED - ' + '; '.join(problems)}. "
          f"Plugin skills ({total_a}) match /reload-plugins; the bundled count is headless"
          f"\nand may differ from /reload-skills by a few (see docstring).")

    if not detail:
        print("Run with --detail for every skill name and what is not counted.")
        return

    # ---- Table 3: every skill, by source
    mark = lambda names: [n + ("*" if n in uo else "") for n in sorted(names)]
    rows = []
    for _, lbl, names, _ in sources:
        rows += [(lbl, len(names), fill(mark(names))), None]
    table(f"3. All {total} skills (* = only you can run)", ["Source", "#", "Skills"],
          rows[:-1], ["<", ">", "<"])

    # ---- Table 4: not counted
    docs = documented_bundled_skills() or []
    bundled = buckets["bundled"]
    unseen = sorted(set(docs) - set(bundled))
    rest = sorted(c for c in init.get("slash_commands", [])
                  if c not in skill_set and c not in docs)
    note = "in docs, not loaded headless" if docs else f"docs not reachable ({DOCS_URL})"
    rows = [("Bundled skills", len(unseen), fill(unseen) + f"\n({note}: terminal-only"
             "\ntool, or feature-gated and off for you)"), None,
            ("Slash commands", len(rest), fill(rest) + "\n(not skills)")]
    table("4. Not counted in the total", ["Group", "#", "Names"], rows, ["<", ">", "<"])

    sets = [skill_set, set(unseen), set(rest)]
    clash = any(sets[i] & sets[j] for i in range(3) for j in range(i + 1, 3))
    print(f"\nDetail check: {'FAILED' if clash else 'OK'}. Each skill appears once in table 3; "
          f"table 4 overlaps with nothing.")


if __name__ == "__main__":
    main()
