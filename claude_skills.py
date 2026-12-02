#!/usr/bin/env python3
"""Skills census: how many Claude Code skills you have, and where they come from.

Usage:
  python3 claude_skills.py            short summary (answer first)
  python3 claude_skills.py --detail   adds bundled-skill names and other commands

Each skill is counted exactly once, by source:
  plugins (marketplace) | built-in plugins | bundled | synced from claude.ai | your own

No hardcoded skill lists. Sources:
  - Skills, loaded plugins, slash commands: the `system/init` event of a
    headless session (`claude -p --output-format stream-json`). The script
    reads that first event and kills the session before the model replies.
  - Built-in plugin skills: `claude plugin details <id>`.
  - Built-in plugins: `claude plugin list --json`.
  - Who enabled a plugin: enabledPlugins in every settings file (yours, project,
    local, org, managed); the highest-priority one wins.
  - Tokens: `/context` run headless (no model turn, no cost); the same per-skill
    figures your terminal's /context shows.
  - User-only skills: `disable-model-invocation: true` in a SKILL.md on disk.
  - Official bundled-skill names (--detail only): rows marked **Skill** in
    https://code.claude.com/docs/en/commands.md

Headless vs the interactive terminal: everything matches the terminal except
a few skills -p can't load (they show in --detail, table 4). The session is
started with --chrome when your claudeInChromeDefaultEnabled setting is on, as
the terminal does. "Only you can run" = loaded but missing from /context, which
lists only skills Claude can use (falls back to SKILL.md frontmatter).
"""
import json
import re
import sys
from pathlib import Path

from common import (CLAUDE, DOCS, HOME, SETTINGS_SOURCES, context_usage, fetch_docs, fill,
                    load_json, run, session_init, table, tokens)

DOCS_URL = DOCS + "commands.md"


# ---------------------------------------------------------------- sources

def builtin_skills(plugin_id):
    """Skill names a built-in plugin adds, from `claude plugin details`."""
    m = re.search(r"Skills \((\d+)\)\s*(.*)", run([CLAUDE, "plugin", "details", plugin_id]))
    if not m or m.group(1) == "0":
        return []
    return [s for s in re.split(r"[,\s]+", m.group(2).strip()) if s]


def documented_bundled_skills():
    """Names of rows marked **Skill** in the official commands reference, or None."""
    text = fetch_docs("commands.md")
    if text is None:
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


# ---------------------------------------------------------------- main

def main():
    detail = "--detail" in sys.argv[1:]

    init = session_init()
    skills = init.get("skills", [])
    skill_set = set(skills)
    loaded = {p["source"]: p for p in init.get("plugins", [])}
    ctx = context_usage()
    skill_tok = {r[0]: tokens(r[2]) for r in ctx.get("Skills", []) if len(r) >= 3}
    ctx_skills = next((r[1] for r in ctx.get("Estimated usage by category", [])
                       if r and r[0] == "Skills"), None)

    listed = run([CLAUDE, "plugin", "list", "--json"])
    listed = json.loads(listed) if listed.strip() else []
    listed = listed if isinstance(listed, list) else listed.get("plugins", [])
    builtins = sorted((p for p in listed if p["id"].endswith("@builtin")), key=lambda p: p["id"])

    enabled_by = {}  # lowest priority first; the last one wins
    for lbl, path in SETTINGS_SOURCES:
        for pid, on in (load_json(path).get("enabledPlugins") or {}).items():
            if on:
                enabled_by[pid] = lbl
            else:
                enabled_by.pop(pid, None)
    own_dirs = {d.name for d in (HOME / "skills").glob("*") if (d / "SKILL.md").is_file()}

    who = lambda src: enabled_by.get(src, "?")
    short = lambda pid: pid.split("@")[0].replace("cc-plugin-", "")
    label = lambda src: short(src) + (" (org)" if who(src) == "org" else "")

    # Assign every skill in the session to exactly one bucket.
    market = {src: p for src, p in loaded.items() if not src.endswith("@builtin")}
    by_prefix = {p["name"]: src for src, p in market.items()}
    builtin_map = {s: p["id"] for p in builtins for s in builtin_skills(p["id"])}
    buckets = {src: [] for src in market}
    buckets.update({k: [] for k in ("builtin", "bundled", "synced", "own", "other")})
    toks = {k: {} for k in buckets}  # bucket -> {shown name: tokens or None}
    matched = set()  # /context skill names that match a loaded skill
    for s in skills:
        prefix, _, name = s.rpartition(":")
        key = (by_prefix[prefix] if prefix in by_prefix
               else "synced" if prefix == "anthropic-skills"
               else "other" if prefix
               else "own" if s in own_dirs
               else "builtin" if s in builtin_map
               else "bundled")
        shown = name if key in market or key == "synced" else s
        buckets[key].append(shown)
        hit = s if s in skill_tok else name if name in skill_tok else None
        toks[key][shown] = skill_tok.get(hit)
        matched.add(hit)

    # One entry per source, in display order:
    # (group, label, names, skill dir or None, {name: tokens}).
    plugins = sorted(market, key=lambda src: -len(buckets[src]))
    sources = [("Plugins", label(src), buckets[src], Path(market[src]["path"]) / "skills",
                toks[src]) for src in plugins]
    sources += [("Built-in", "Built-in plugin", buckets["builtin"], None, toks["builtin"]),
                ("Bundled", "Bundled", buckets["bundled"], None, toks["bundled"]),
                ("Synced", "Synced", buckets["synced"], None, toks["synced"]),
                ("Your own", "Your own", buckets["own"], HOME / "skills", toks["own"])]
    if buckets["other"]:
        sources.append(("Other", "Other", buckets["other"], None, toks["other"]))

    # Only you can run: /context lists every skill Claude can use, so a loaded skill missing
    # from it is user-only. Without /context, fall back to the SKILL.md frontmatter.
    if skill_tok:
        uo = [n for *_, names, _, tk in sources for n in names if tk.get(n) is None]
    else:
        uo = [n for _, _, names, d, _ in sources if d for n in names
              if user_only(d / n / "SKILL.md")]
    extra = sorted(set(skill_tok) - matched)  # /context skills that aren't session skills
    total = sum(len(names) for _, _, names, *_ in sources)
    group_total = lambda g: sum(len(n) for grp, _, n, *_ in sources if grp == g)
    group_tok = lambda g: sum(t or 0 for grp, *_, tk in sources if grp == g
                              for t in tk.values())
    fmt_tok = lambda n: (f"{n / 1000:.1f}k" if n >= 1000 else str(n)) if ctx else "?"
    total_a = group_total("Plugins")
    names_of = lambda g: [n for grp, _, ns, *_ in sources if grp == g for n in ns]

    problems = []
    if len(set(skills)) != len(skills):
        problems.append("duplicate skill names")
    if total != len(skills):
        problems.append(f"rows add to {total}, session reported {len(skills)}")

    # ---- Table 1: skills by source
    can_use = total - len(uo) + len(extra)
    print(f"You have {can_use} skills Claude can use ({total} loaded, {len(uo)} only you can "
          f"run" + (f", {len(extra)} more listed by /context" if extra else "") + ").")
    notes = {
        "Plugins": f"{len(market)} marketplace plugins (table 2)",
        "Built-in": ", ".join(names_of("Built-in")) + " (via built-in plugin)",
        "Bundled": "ships with Claude Code, no plugin",
        "Synced": "from your claude.ai account",
        "Your own": ", ".join(names_of("Your own")),
        "Other": ", ".join(names_of("Other")),
    }
    groups = list(dict.fromkeys(g for g, *_ in sources))
    rows = [(g, group_total(g), fmt_tok(group_tok(g)), notes[g] if names_of(g) else "-")
            for g in groups]
    all_tok = sum(group_tok(g) for g in groups)
    summary = {"plugins": len(market), "plugin_skills": total_a, "skills": total,
               "user_only": len(uo), "can_use": can_use, "skill_tokens": fmt_tok(all_tok),
               "ctx_skills": len(skill_tok), "ctx_skill_tokens": ctx_skills}
    rows += [None, ("Total", total, fmt_tok(all_tok), ""),
             ("Only you can run", -len(uo), "", fill(sorted(uo), 38) if uo else "-")]
    if extra:
        rows.append(("Commands /context\nlists as skills", len(extra), "", ", ".join(extra)))
    rows.append(("Claude can use", can_use, "", "should match /context" if skill_tok else ""))
    table("1. Skills by source", ["Source", "Skills", "Tokens", "Notes"], rows,
          ["<", ">", ">", "<"])
    if ctx:
        print(f"Tokens = what each skill adds to every session, from /context. Total "
              f"{fmt_tok(all_tok)}; /context says {ctx_skills or '?'}.")
    else:
        print("Tokens: ? = /context could not be read.")

    # ---- Table 2: all plugins (marketplace + built-in)
    rows = [(short(s), s.split("@")[1], who(s), "on", len(buckets[s])) for s in plugins]
    rows.append(None)
    rows += [(short(p["id"]), "built-in", "Claude Code", "on" if p.get("enabled") else "off",
              sum(1 for v in builtin_map.values() if v == p["id"])) for p in builtins]
    table(f"2. Plugins ({len(market)} marketplace, {len(builtins)} built-in)",
          ["Plugin", "Source", "Enabled by", "Status", "Skills"], rows,
          ["<", "<", "<", "<", ">"])

    print(f"\nCheck: {'OK' if not problems else 'FAILED - ' + '; '.join(problems)}. "
          f"Plugin skills ({total_a}) match /reload-plugins. 'Claude can use' matches\n"
          f"/context in a -p session; your terminal's /reload-skills adds the few skills -p\n"
          f"can't load (table 4 with --detail).")

    if not detail:
        print("Run with --detail for every skill name and what is not counted.")
        return summary

    # ---- Table 3: every skill, by source
    mark = lambda names, tk: [n + ("*" if n in uo else "") +
                              (f" {tk[n]}" if tk.get(n) else "") for n in sorted(names)]
    rows = []
    for _, lbl, names, _, tk in sources:
        rows += [(lbl, len(names), fill(mark(names, tk))), None]
    table(f"3. All {total} skills, with tokens (* = only you can run)",
          ["Source", "#", "Skills"], rows[:-1], ["<", ">", "<"])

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

    return summary


if __name__ == "__main__":
    main()
