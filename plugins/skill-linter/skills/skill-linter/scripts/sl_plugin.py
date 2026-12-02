"""Checks for plugin folders (plugin.json) and marketplaces (marketplace.json)."""
import json
import re
from pathlib import Path

from sl_model import ERROR, WARN, INFO
from sl_skill import rel, read_text

# Top-level plugin.json keys listed on the plugin manifest reference page.
PLUGIN_KEYS = {
    "$schema", "name", "displayName", "version", "description", "author", "homepage", "repository",
    "license", "keywords", "metadata", "icon", "documentationUrl", "supportUrl", "privacyPolicyUrl",
    "termsOfServiceUrl", "defaultEnabled", "engines", "dependencies", "network", "userConfig", "types",
    "channels", "skills", "commands", "agents", "hooks", "mcpServers", "lspServers", "outputStyles",
    "workflows", "experimental",
}
PATH_KEYS = ("skills", "commands", "agents", "hooks", "mcpServers", "lspServers", "outputStyles", "workflows")
MARKET_KEYS = {"$schema", "name", "owner", "plugins", "description", "version", "metadata",
               "forceRemoveDeletedPlugins", "allowCrossMarketplaceDependenciesOn", "renames"}
ENTRY_KEYS = PLUGIN_KEYS | {"source", "category", "tags", "strict", "relevance", "headers", "headersHelper"}
RESERVED_MARKETPLACE = {
    "claude-code-marketplace", "claude-code-plugins", "claude-plugins-official", "anthropic-marketplace",
    "anthropic-plugins", "agent-skills", "anthropic-agent-skills", "life-sciences", "knowledge-work-plugins",
    "claude-for-legal", "claude-for-financial-services", "financial-services-plugins", "first-party-plugins",
    "claude-tag-plugins", "claude-community", "claude-plugins-community", "healthcare",
    "anthropic-plugin-directory", "claude-plugin-directory", "inline", "builtin", "skills-dir", "synced",
    "claude-plugin-test",
}
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
KEBAB_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
SOURCE_TYPES = {"github", "url", "git-subdir", "npm", "archive", "command"}


def load_json(path, report, root, rule):
    shown = rel(path, root)
    text = read_text(path)
    if text is None:
        report.add(rule, ERROR, "cannot read %s" % shown, shown)
        return None
    try:
        data = json.loads(text.lstrip("﻿"))
    except json.JSONDecodeError as exc:
        report.add(rule, ERROR, "invalid JSON: %s" % exc.msg, shown, exc.lineno)
        return None
    if not isinstance(data, dict):
        report.add(rule, ERROR, "top level must be a JSON object", shown)
        return None
    return data


def check_reserved_plugin_name(name, report, shown):
    low = re.sub(r"[-_ .]+", "-", name.lower())
    if (re.match(r"^(claude|anthropic|anthropics|cc-plugin)-", low)
            or low in ("claude", "anthropic", "anthropics", "claude-code", "claude-mods")
            or ("official" in low.split("-") and re.search(r"claude|anthropic", low))):
        report.add("PL003", ERROR, "plugin name %r passes as one of Anthropic's own and is reserved" % name, shown)
    elif re.search(r"(^|-)(claude|anthropic|anthropics)(-|$)", low):
        report.add("PL003", WARN, "plugin name %r reads as one of Anthropic's own" % name, shown)


def lint_plugin(plugin_dir, report, root, expected_name=None):
    """Check plugin.json and the plugin layout. Returns the parsed manifest or None."""
    plugin_dir = Path(plugin_dir)
    manifest = plugin_dir / ".claude-plugin" / "plugin.json"
    shown = rel(manifest, root)
    if not manifest.is_file():
        report.add("PL001", WARN, "no .claude-plugin/plugin.json (optional, but a published plugin "
                   "should have name, version and author)", rel(plugin_dir, root))
        data = None
    else:
        data = load_json(manifest, report, root, "PL001")
    if data is not None:
        check_manifest(data, plugin_dir, report, root, shown, expected_name)
    check_layout(plugin_dir, report, root)
    return data


def check_manifest(data, plugin_dir, report, root, shown, expected_name):
    name = data.get("name")
    if not isinstance(name, str) or not name:
        report.add("PL002", ERROR, "plugin.json needs a non-empty string 'name'", shown)
    else:
        if re.search(r"[\s@:/\\]|[\x00-\x1f]", name):
            report.add("PL002", ERROR, "plugin name %r has spaces, '@', ':' or path separators" % name, shown)
        elif not KEBAB_RE.match(name):
            report.add("PL002", WARN, "plugin name %r is not kebab-case (lowercase, hyphens)" % name, shown)
        check_reserved_plugin_name(name, report, shown)
        if expected_name and name != expected_name:
            report.add("PL005", WARN, "plugin name %r differs from its folder %r" % (name, expected_name), shown)
    for key in ("version", "description", "author"):
        if key not in data:
            report.add("PL004", WARN, "plugin.json has no %r" % key, shown)
    version = data.get("version")
    if isinstance(version, str) and not SEMVER_RE.match(version):
        report.add("PL011", INFO, "version %r is not semver (Claude Code accepts any string)" % version, shown)
    elif version is not None and not isinstance(version, str):
        report.add("PL011", ERROR, "version must be a string", shown)
    author = data.get("author")
    if author is not None:
        if not isinstance(author, dict) or not str(author.get("name", "")).strip():
            report.add("PL004", ERROR, "author must be an object with a non-empty 'name'", shown)
        elif "email" in author:
            report.add("PL012", INFO, "author.email is public once published; omit it if that is not intended", shown)
    for key in data:
        if key not in PLUGIN_KEYS:
            report.add("PL007", WARN, "unknown plugin.json key %r (stripped at load time)" % key, shown)
    check_component_paths(data, plugin_dir, report, shown)


def iter_paths(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for v in value:
            yield from iter_paths(v)


def check_component_paths(data, plugin_dir, report, shown):
    for key in PATH_KEYS:
        if key not in data:
            continue
        value = data[key]
        if isinstance(value, dict) and key == "commands":
            value = [v.get("source") for v in value.values() if isinstance(v, dict) and v.get("source")]
        if isinstance(value, dict):
            continue   # inline config, not a path
        for p in iter_paths(value):
            if re.match(r"^https?://", p):
                continue
            if p not in (".", "./") and not p.startswith("./"):
                report.add("PL006", ERROR, "%s path %r must start with './'" % (key, p), shown)
            elif ".." in Path(p).parts:
                report.add("PL006", ERROR, "%s path %r contains '..'" % (key, p), shown)
            elif not (plugin_dir / p).exists():
                report.add("PL006", ERROR, "%s path %r does not exist" % (key, p), shown)


def check_layout(plugin_dir, report, root):
    meta = plugin_dir / ".claude-plugin"
    if meta.is_dir():
        for child in sorted(meta.iterdir()):
            if child.name not in ("plugin.json", "marketplace.json"):
                report.add("PL009", WARN, "%s sits inside .claude-plugin/; only the manifest belongs there, "
                           "components go at the plugin root" % child.name, rel(child, root))
    if (plugin_dir / "CLAUDE.md").is_file():
        report.add("PL010", WARN, "CLAUDE.md at the plugin root is not loaded as context; put the "
                   "instructions in a skill", rel(plugin_dir / "CLAUDE.md", root))
    skills = plugin_dir / "skills"
    has_skill = (skills.is_dir() and any(skills.glob("*/SKILL.md"))) or (plugin_dir / "SKILL.md").is_file()
    components = ["commands", "agents", "hooks", "output-styles", "workflows", "monitors", "bin"]
    has_other = any((plugin_dir / c).exists() for c in components) or any(
        (plugin_dir / f).is_file() for f in (".mcp.json", ".lsp.json"))
    if not has_skill and not has_other:
        report.add("PL008", WARN, "the plugin has no skills or other components", rel(plugin_dir, root))


def lint_marketplace(root_dir, report, root):
    """Check marketplace.json. Returns a list of (entry, plugin_dir or None)."""
    mfile = Path(root_dir) / ".claude-plugin" / "marketplace.json"
    shown = rel(mfile, root)
    if not mfile.is_file():
        report.add("MK001", ERROR, "no .claude-plugin/marketplace.json", rel(root_dir, root) or ".")
        return []
    data = load_json(mfile, report, root, "MK001")
    if data is None:
        return []
    check_marketplace_header(data, report, shown)
    plugins = data.get("plugins")
    if not isinstance(plugins, list):
        report.add("MK002", ERROR, "'plugins' must be an array", shown)
        return []
    if not plugins:
        report.add("MK010", WARN, "the marketplace lists no plugins", shown)
    seen, results = set(), []
    for i, entry in enumerate(plugins):
        plugin_dir = check_entry(entry, i, Path(root_dir), data, seen, report, root, shown)
        results.append((entry, plugin_dir))
    check_unlisted(Path(root_dir), results, report, root, shown)
    return results


def check_marketplace_header(data, report, shown):
    name = data.get("name")
    if not isinstance(name, str) or not name:
        report.add("MK002", ERROR, "marketplace needs a non-empty 'name'", shown)
    else:
        if not ID_RE.match(name) or ".." in name:
            report.add("MK002", ERROR, "marketplace name %r may use only letters, digits, '.', '_' and '-', "
                       "starting with a letter or digit" % name, shown)
        if name.lower() in RESERVED_MARKETPLACE or name.lower().startswith("claudeai-"):
            report.add("MK002", ERROR, "marketplace name %r is reserved" % name, shown)
    owner = data.get("owner")
    if not isinstance(owner, dict) or not str(owner.get("name", "")).strip():
        report.add("MK002", ERROR, "marketplace needs owner.name", shown)
    meta = data.get("metadata")
    desc = data.get("description") or (meta.get("description") if isinstance(meta, dict) else None)
    if not desc:
        report.add("MK006", WARN, "no marketplace description", shown)
    for key in data:
        if key not in MARKET_KEYS:
            report.add("MK007", WARN, "unknown marketplace key %r (ignored)" % key, shown)


def check_entry(entry, i, root_dir, market, seen, report, root, shown):
    where = "plugins[%d]" % i
    if not isinstance(entry, dict):
        report.add("MK003", ERROR, "%s must be an object" % where, shown)
        return None
    name = entry.get("name")
    if not isinstance(name, str) or not ID_RE.match(name or ""):
        report.add("MK003", ERROR, "%s needs a 'name' of letters, digits, '.', '_' and '-'" % where, shown)
        name = None
    elif name in seen:
        report.add("MK003", ERROR, "duplicate plugin name %r" % name, shown)
    else:
        seen.add(name)
        check_reserved_plugin_name(name, report, shown)
    label = name or where
    for key in entry:
        if key not in ENTRY_KEYS:
            report.add("MK007", WARN, "%s: unknown entry key %r (ignored)" % (label, key), shown)
    if not entry.get("description"):
        report.add("MK006", WARN, "%s: no description" % label, shown)
    plugin_dir = check_source(entry, label, root_dir, market, report, shown)
    if plugin_dir is not None:
        compare_with_manifest(entry, label, plugin_dir, report, root)
    return plugin_dir


def check_source(entry, label, root_dir, market, report, shown):
    source = entry.get("source")
    if source is None:
        report.add("MK004", ERROR, "%s: missing 'source'" % label, shown)
        return None
    if isinstance(source, dict):
        kind = source.get("source")
        if kind not in SOURCE_TYPES:
            report.add("MK004", ERROR, "%s: source type %r is not one of %s" % (
                label, kind, ", ".join(sorted(SOURCE_TYPES))), shown)
        else:
            report.add("MK004", INFO, "%s: %s source cannot be verified locally" % (label, kind), shown)
        return None
    if not isinstance(source, str):
        report.add("MK004", ERROR, "%s: 'source' must be a string or object" % label, shown)
        return None
    pr = ((market.get("metadata") or {}).get("pluginRoot") if isinstance(market.get("metadata"), dict) else None)
    if not source.startswith("./") and source != ".":
        if pr and "/" not in source:
            source = pr.rstrip("/") + "/" + source
        else:
            report.add("MK004", ERROR, "%s: source %r must start with './'" % (label, source), shown)
            return None
    if "\\" in source:
        report.add("MK004", WARN, "%s: source %r uses backslashes" % (label, source), shown)
    if ".." in Path(source).parts:
        report.add("MK004", ERROR, "%s: source %r contains '..'" % (label, source), shown)
        return None
    target = root_dir / source
    if not target.is_dir():
        report.add("MK004", ERROR, "%s: source path %r does not exist" % (label, source), shown,
                   hint="install would fail with 'Source path does not exist'")
        return None
    return target


def compare_with_manifest(entry, label, plugin_dir, report, root):
    mp = plugin_dir / ".claude-plugin" / "plugin.json"
    shown = rel(mp, root)
    if not mp.is_file():
        return
    try:
        manifest = json.loads((read_text(mp) or "").lstrip("﻿"))
    except json.JSONDecodeError:
        return
    if not isinstance(manifest, dict):
        return
    if manifest.get("name") and entry.get("name") and manifest["name"] != entry["name"]:
        report.add("MK005", ERROR, "entry name %r differs from plugin.json name %r; installs by the "
                   "manifest name fail" % (entry["name"], manifest["name"]), shown)
    if entry.get("version") and manifest.get("version") and entry["version"] != manifest["version"]:
        report.add("MK008", WARN, "entry version %r differs from plugin.json %r (plugin.json wins)" % (
            entry["version"], manifest["version"]), shown)


def check_unlisted(root_dir, results, report, root, shown):
    listed = {d.resolve() for _, d in results if d is not None}
    plugins = root_dir / "plugins"
    if not plugins.is_dir():
        return
    for child in sorted(plugins.iterdir()):
        if (child / ".claude-plugin" / "plugin.json").is_file() and child.resolve() not in listed:
            report.add("MK009", WARN, "plugins/%s has a plugin.json but no marketplace entry" % child.name,
                       rel(child, root))
