"""Convert Markdown to Nexus BBCode or Steam Workshop markup; build release-note text."""
import re

import mrp_changelog


def _inline(text, flavor):
    code = []

    def stash(m):
        code.append(m.group(1))
        return f"\x00{len(code) - 1}\x00"
    text = re.sub(r"`([^`]+)`", stash, text)
    text = re.sub(r"!\[[^\]]*\]\(([^)\s]+)[^)]*\)", lambda m: f"[img]{m.group(1)}[/img]", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)[^)]*\)", lambda m: f"[url={m.group(2)}]{m.group(1)}[/url]", text)
    text = re.sub(r"\*\*([^*]+)\*\*|__([^_]+)__", lambda m: f"[b]{m.group(1) or m.group(2)}[/b]", text)
    text = re.sub(r"(?<![*\w])\*([^*\n]+)\*(?![*\w])", r"[i]\1[/i]", text)
    text = re.sub(r"~~([^~]+)~~", r"[strike]\1[/strike]", text)

    def unstash(m):
        body = code[int(m.group(1))]
        return f"[code]{body}[/code]" if flavor == "steam" else f"[font=Courier New]{body}[/font]"
    return re.sub(r"\x00(\d+)\x00", unstash, text)


def md_to_bbcode(md, flavor="nexus"):
    """flavor: 'nexus' or 'steam'. Handles headings, lists, code fences, quotes, rules, links."""
    out, in_code, in_list, code_buf = [], False, False, []

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("[/list]")
            in_list = False

    for raw in md.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if line.lstrip().startswith("```"):
            if in_code:
                out.append("[code]" + "\n".join(code_buf) + "[/code]")
                code_buf, in_code = [], False
            else:
                close_list()
                in_code = True
            continue
        if in_code:
            code_buf.append(raw)
            continue
        h = re.match(r"^(#{1,6})\s+(.*)$", line)
        li = re.match(r"^\s*[-*+]\s+(.*)$", line) or re.match(r"^\s*\d+[.)]\s+(.*)$", line)
        if li:
            if not in_list:
                out.append("[list]")
                in_list = True
            out.append("[*] " + _inline(li.group(1), flavor))
            continue
        close_list()
        if h:
            level, title = len(h.group(1)), _inline(h.group(2), flavor)
            if flavor == "steam":
                out.append(f"[h{min(level, 3)}]{title}[/h{min(level, 3)}]")
            else:
                size = {1: 6, 2: 5, 3: 4}.get(level, 3)
                out.append(f"[size={size}][b]{title}[/b][/size]")
        elif re.match(r"^\s*([-*_])\1{2,}\s*$", line):
            out.append("[hr][/hr]" if flavor == "steam" else "[line]")
        elif line.startswith(">"):
            out.append("[quote]" + _inline(line.lstrip("> "), flavor) + "[/quote]")
        else:
            out.append(_inline(line, flavor))
    close_list()
    if in_code:
        out.append("[code]" + "\n".join(code_buf) + "[/code]")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def release_notes_md(name, version, description, changelog_text):
    parts = [f"# {name.replace('_', ' ')} {version}", ""]
    if description:
        parts += [description, ""]
    body = mrp_changelog.section_for_version(changelog_text, version) if changelog_text else ""
    parts += ["## What's new", "", body or "_See the changelog._", ""]
    return "\n".join(parts)


def generated_readme(name, version, description, changelog_text, deps=()):
    lines = [f"# {name.replace('_', ' ')}", "", description or "", ""]
    if deps:
        lines += ["## Requirements", ""] + [f"- {d}" for d in deps] + [""]
    lines += ["## Installation", "",
              "Install with your mod manager, or extract the zip into the game's mod folder.", ""]
    body = mrp_changelog.section_for_version(changelog_text, version) if changelog_text else ""
    if body:
        lines += [f"## Changelog ({version})", "", body, ""]
    return "\n".join(lines)
