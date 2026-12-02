"""Turn a plan step into commands (and, for plain pip, file edits).

No command here runs through a shell; every name and version is validated first.
"""
import re
from pathlib import Path

import du_common as common
import du_declared as declared

_SPEC = re.compile(r"^(\s*)(===|==|~=|>=)(\s*)([A-Za-z0-9.*+!_-]+)(.*)$")


def rewrite_spec(rest, new):
    """Rewrite the version in a PEP 508 specifier tail ('==1.2.3', '>=1.0'). Returns
    (new_rest, changed). Raises DuError when an upper bound would exclude ``new``."""
    if not rest.strip() or rest.strip().startswith(";"):
        return rest, False
    m = _SPEC.match(rest)
    if not m:
        raise common.DuError(f"cannot rewrite specifier {rest.strip()!r} automatically; edit it by hand")
    tail = m.group(5)
    if "<" in tail.split(";")[0]:
        raise common.DuError(f"specifier {rest.strip()!r} has an upper bound; edit it by hand")
    return f"{m.group(1)}{m.group(2)}{m.group(3)}{new}{tail}", m.group(4) != new


def _edit_requirements_text(text, key, new):
    changed, out = False, []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        eol = line[len(body):]
        m = re.match(r"^(.*?)(\s+#.*)?$", body)
        code, comment = m.group(1), m.group(2) or ""
        parsed = declared.parse_requirement(code)
        if parsed and declared.norm_py(parsed[0]) == key:
            rest, did = rewrite_spec(parsed[2], new)
            if did:
                idx = code.index(parsed[2]) if parsed[2] else len(code)
                code = code[:idx] + rest
                changed = True
            body = code + comment
        out.append(body + eol)
    return "".join(out), changed


_QUOTED = re.compile(r"""(["'])([A-Za-z0-9][^"'\n]*)\1""")


def _edit_pyproject_text(text, key, new):
    changed = False

    def sub(m):
        nonlocal changed
        parsed = declared.parse_requirement(m.group(2))
        if not parsed or declared.norm_py(parsed[0]) != key:
            return m.group(0)
        rest, did = rewrite_spec(parsed[2], new)
        if not did:
            return m.group(0)
        changed = True
        idx = m.group(2).index(parsed[2]) if parsed[2] else len(m.group(2))
        return m.group(1) + m.group(2)[:idx] + rest + m.group(1)

    return _QUOTED.sub(sub, text), changed


def edit_pip_files(root, items, info):
    """Pin new versions into requirements*.txt / pyproject.toml. Returns changed rel paths."""
    root = Path(root)
    decl = declared.pip_declared(root, info["files"])
    changed = set()
    for it in items:
        key = declared.norm_py(it["name"])
        entry = decl.get(key)
        if not entry:
            raise common.DuError(f"{it['name']} is not declared in any requirements file or pyproject.toml")
        path = root / entry["file"]
        text = path.read_bytes().decode("utf-8")
        editor = _edit_pyproject_text if entry["file"].endswith(".toml") else _edit_requirements_text
        new_text, did = editor(text, key, it["target"])
        if did:
            path.write_bytes(new_text.encode("utf-8"))
            changed.add(entry["file"])
    return sorted(changed)


def upgrade_commands(info, step, root, python="python"):
    """Return the argv lists that perform ``step`` for this ecosystem."""
    items = step["items"]
    for it in items:
        common.check_name(it["name"])
        common.check_version(it["target"])
    eco, mgr = step["ecosystem"], info["manager"]
    if eco == "npm":
        return _npm(mgr, items, root)
    if eco == "pip":
        return _pip(mgr, items, python)
    if eco == "cargo":
        return [["cargo", "add"] + (["--dev"] if it["dev"] else []) + [f"{it['name']}@{it['target']}"] for it in items]
    if eco == "go":
        return [["go", "get"] + [f"{it['name']}@{it['target']}" for it in items], ["go", "mod", "tidy"]]
    if eco == "dotnet":
        cmds = []
        for it in items:
            proj = [common.check_name(it["project"])] if it.get("project") else []
            cmds.append(["dotnet", "add", *proj, "package", it["name"], "--version", it["target"]])
        return cmds
    raise common.DuError(f"unsupported ecosystem {eco}")


def _npm(mgr, items, root):
    pkg_specs = {n: d["spec"] for n, d in declared.npm_declared(root).items()}
    cmds = []
    for dev in (False, True):
        for exact in (False, True):
            sel = [i for i in items if i["dev"] == dev and _is_exact(pkg_specs.get(i["name"], "")) == exact]
            if not sel:
                continue
            args = [f"{i['name']}@{i['target']}" for i in sel]
            if mgr == "npm":
                cmd = ["npm", "install"] + (["--save-dev"] if dev else []) + (["--save-exact"] if exact else []) + args
            elif mgr == "pnpm":
                cmd = ["pnpm", "add"] + (["--save-dev"] if dev else []) + (["--save-exact"] if exact else []) + args
            else:
                cmd = ["yarn", "add"] + (["--dev"] if dev else []) + (["--exact"] if exact else []) + args
            cmds.append(cmd)
    return cmds


def _is_exact(spec):
    return bool(re.match(r"^\d+\.\d+\.\d+", spec or ""))


def _pip(mgr, items, python):
    if mgr == "uv":
        return [["uv", "add"] + (["--dev"] if it["dev"] else []) + [f"{it['name']}>={it['target']}"] for it in items]
    if mgr == "poetry":
        return [["poetry", "add"] + (["--group", "dev"] if it["dev"] else []) + [f"{it['name']}@^{it['target']}"]
                for it in items]
    return [[python, "-m", "pip", "install"] + [f"{it['name']}=={it['target']}" for it in items]]


def restore_commands(info, root, python="python"):
    """Commands that rebuild installed packages from the (restored) lockfile after a rollback."""
    eco, mgr = info["ecosystem"], info["manager"]
    if eco == "npm":
        return [{"npm": ["npm", "ci"], "pnpm": ["pnpm", "install", "--frozen-lockfile"],
                 "yarn": ["yarn", "install", "--frozen-lockfile"]}[mgr]]
    if eco == "pip":
        if mgr == "uv":
            return [["uv", "sync"]]
        if mgr == "poetry":
            return [["poetry", "install"]]
        return [[python, "-m", "pip", "install", "-r", f] for f in info["files"] if f.endswith(".txt")]
    if eco == "go":
        return [["go", "mod", "download"]]
    if eco == "dotnet":
        return [["dotnet", "restore"]]
    return []
