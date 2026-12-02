"""Release validation: manifests, versions, images, forbidden files, paths, zip layout."""
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import mrp_files
import mrp_images
import mrp_project as mp

ERROR, WARN, INFO = "error", "warn", "info"
TS_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")
TS_DEP_RE = re.compile(r"^[A-Za-z0-9_]+-[A-Za-z0-9_]+-\d+\.\d+\.\d+$")
FABRIC_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
FORGE_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
UPDATE_KEY_RE = re.compile(r"^(Nexus|GitHub|ModDrop|CurseForge|Chucklefish|Modrinth):\S+$", re.I)
STEAM_PREVIEW_MAX = 1_000_000
STEAM_TITLE_MAX = 128
STEAM_DESC_MAX = 8000
TS_DESC_MAX = 250
TS_NAME_MAX = 128


@dataclass
class Finding:
    severity: str
    code: str
    message: str
    path: str = ""

    def as_dict(self):
        return {"severity": self.severity, "code": self.code, "message": self.message, "path": self.path}


def _f(out, sev, code, msg, path=""):
    out.append(Finding(sev, code, msg, str(path)))


# ------------------------------------------------------------ manifests

def check_thunderstore_data(d, out, path="manifest.json"):
    for key in ("name", "version_number", "website_url", "description", "dependencies"):
        if key not in d:
            _f(out, ERROR, "ts-missing-field", f"manifest.json is missing required field '{key}'", path)
    name = d.get("name")
    if isinstance(name, str):
        if not TS_NAME_RE.match(name):
            _f(out, ERROR, "ts-name", f"name '{name}' may only use letters, digits and underscore (no spaces or hyphens)", path)
        if len(name) > TS_NAME_MAX:
            _f(out, ERROR, "ts-name-length", f"name is {len(name)} chars; maximum is {TS_NAME_MAX}", path)
    elif name is not None:
        _f(out, ERROR, "ts-name", "name must be a string", path)
    v = d.get("version_number")
    if v is not None and not (isinstance(v, str) and mp.STRICT_RE.match(v)):
        _f(out, ERROR, "ts-version", f"version_number '{v}' must be Major.Minor.Patch (no prerelease or build suffix)", path)
    desc = d.get("description")
    if isinstance(desc, str):
        if len(desc) > TS_DESC_MAX:
            _f(out, ERROR, "ts-description-length", f"description is {len(desc)} chars; maximum is {TS_DESC_MAX}", path)
        if not desc.strip():
            _f(out, WARN, "ts-description-empty", "description is empty", path)
    elif desc is not None:
        _f(out, ERROR, "ts-description", "description must be a string", path)
    url = d.get("website_url")
    if url is not None:
        if not isinstance(url, str):
            _f(out, ERROR, "ts-website", "website_url must be a string (use \"\" for none)", path)
        elif url and not re.match(r"^https?://", url):
            _f(out, WARN, "ts-website", f"website_url '{url}' does not start with http(s)://", path)
        elif not url:
            _f(out, INFO, "ts-website-empty", "website_url is empty; a repository link helps users", path)
    deps = d.get("dependencies")
    if deps is not None:
        if not isinstance(deps, list):
            _f(out, ERROR, "ts-deps", "dependencies must be a list of strings", path)
        else:
            for dep in deps:
                if not (isinstance(dep, str) and TS_DEP_RE.match(dep)):
                    _f(out, ERROR, "ts-dep-format", f"dependency {dep!r} must look like Author-Name-1.2.3", path)


def check_smapi_data(d, out, base, path="manifest.json"):
    is_pack = isinstance(d.get("ContentPackFor"), dict)
    required = ["Name", "Author", "Version", "Description", "UniqueID"]
    for key in required:
        if not d.get(key):
            _f(out, ERROR, "smapi-missing-field", f"manifest is missing '{key}'", path)
    if not is_pack and not d.get("EntryDll"):
        _f(out, ERROR, "smapi-entrydll", "manifest needs 'EntryDll' (or 'ContentPackFor' for a content pack)", path)
    elif d.get("EntryDll") and base and not (Path(base) / d["EntryDll"]).is_file():
        _f(out, WARN, "smapi-entrydll-file", f"EntryDll '{d['EntryDll']}' not found next to the manifest (build first?)", path)
    uid = d.get("UniqueID")
    if isinstance(uid, str) and not re.fullmatch(r"[A-Za-z0-9_.\-]+", uid):
        _f(out, WARN, "smapi-uniqueid", f"UniqueID '{uid}' should use only letters, digits, '_', '.' and '-' (convention: Author.ModName)", path)
    elif isinstance(uid, str) and "." not in uid:
        _f(out, INFO, "smapi-uniqueid-style", "UniqueID is conventionally Author.ModName", path)
    v = d.get("Version")
    if isinstance(v, str) and not mp.is_placeholder(v) and not mp.SEMVER_RE.match(v):
        _f(out, ERROR, "smapi-version", f"Version '{v}' is not a semantic version", path)
    if not is_pack:
        mav = d.get("MinimumApiVersion")
        if not mav:
            _f(out, WARN, "smapi-minapi", "MinimumApiVersion is missing; set the oldest SMAPI you tested", path)
        elif not mp.SEMVER_RE.match(str(mav)):
            _f(out, ERROR, "smapi-minapi", f"MinimumApiVersion '{mav}' is not a semantic version", path)
    keys = d.get("UpdateKeys")
    if not keys:
        _f(out, WARN, "smapi-updatekeys", "UpdateKeys is empty; players get no update alerts (e.g. \"Nexus:1234\")", path)
    elif isinstance(keys, list):
        for k in keys:
            if not (isinstance(k, str) and UPDATE_KEY_RE.match(k)):
                _f(out, WARN, "smapi-updatekey-format", f"UpdateKeys entry {k!r} does not look like Site:ID", path)
    for dep in d.get("Dependencies") or []:
        if not isinstance(dep, dict) or not dep.get("UniqueID"):
            _f(out, ERROR, "smapi-dependency", "each Dependencies entry needs a UniqueID", path)


def check_fabric_data(d, out, base, path="fabric.mod.json"):
    if d.get("schemaVersion") != 1:
        _f(out, WARN, "fabric-schema", "schemaVersion should be 1", path)
    mid = d.get("id")
    if not mid:
        _f(out, ERROR, "fabric-id", "missing 'id'", path)
    elif not FABRIC_ID_RE.match(str(mid)):
        _f(out, ERROR, "fabric-id", f"id '{mid}' must match [a-z][a-z0-9_-]{{1,63}}", path)
    v = d.get("version")
    if not v:
        _f(out, ERROR, "fabric-version", "missing 'version'", path)
    elif not mp.is_placeholder(str(v)) and not mp.SEMVER_RE.match(str(v)):
        _f(out, WARN, "fabric-version", f"version '{v}' is not semantic; Fabric prefers semver", path)
    for key in ("name", "description", "license"):
        if not d.get(key):
            _f(out, WARN, f"fabric-{key}", f"'{key}' is missing; mod listing sites show it", path)
    if d.get("environment") not in (None, "*", "client", "server"):
        _f(out, ERROR, "fabric-environment", "environment must be '*', 'client' or 'server'", path)
    icon = d.get("icon")
    if isinstance(icon, str) and base:
        ip = Path(base) / icon
        if not ip.is_file():
            _f(out, WARN, "fabric-icon", f"icon '{icon}' not found in the source folder (may be generated at build)", path)
        else:
            _check_square(ip, out)
    if not (d.get("depends") or {}).get("minecraft"):
        _f(out, INFO, "fabric-depends", "no 'minecraft' dependency; declare the supported game versions", path)


def check_forge_data(d, out, base, kind, path="mods.toml"):
    for key in ("modLoader", "loaderVersion", "license"):
        if not d.get(key):
            _f(out, ERROR, "forge-missing", f"{path}: '{key}' is required", path)
    mods = d.get("_mods", {})
    mid = mods.get("modId")
    if not mid:
        _f(out, ERROR, "forge-modid", "[[mods]] needs modId", path)
    elif not FORGE_ID_RE.match(mid):
        _f(out, ERROR, "forge-modid", f"modId '{mid}' must match [a-z][a-z0-9_]{{1,63}}", path)
    v = mods.get("version")
    if v and not mp.is_placeholder(v) and not mp.SEMVER_RE.match(v):
        _f(out, WARN, "forge-version", f"version '{v}' is not semantic", path)
    if not mods.get("displayName"):
        _f(out, WARN, "forge-displayname", "[[mods]] has no displayName", path)
    logo = mods.get("logoFile")
    if logo and base:
        found = list(Path(base).rglob(Path(logo).name))
        if not found:
            _f(out, WARN, "forge-logo", f"logoFile '{logo}' not found in the project", path)


def _check_square(path, out):
    info = mrp_images.image_info(path)
    if info and info[1] != info[2]:
        _f(out, WARN, "icon-not-square", f"icon is {info[1]}x{info[2]}; square icons display best", path)


def check_workshop(t, out):
    d, base = t.data, t.base
    if t.parse_error:
        return
    title = d.get("title")
    if t.manifest is not None and not title:
        _f(out, WARN, "workshop-title", "workshop metadata has no 'title'", t.manifest)
    if title and len(str(title)) > STEAM_TITLE_MAX:
        _f(out, WARN, "workshop-title-length", f"title is {len(str(title))} chars; Steam allows about {STEAM_TITLE_MAX}", t.manifest)
    desc = str(d.get("description", ""))
    if len(desc) > STEAM_DESC_MAX:
        _f(out, WARN, "workshop-description-length", f"description is {len(desc)} chars; Steam allows about {STEAM_DESC_MAX}", t.manifest)
    prev = d.get("preview") or d.get("previewfile")
    cands = [Path(base) / prev] if prev else []
    cands += [Path(base) / f"preview.{e}" for e in ("png", "jpg", "jpeg", "gif")]
    pf = next((p for p in cands if p.is_file()), None)
    if not pf:
        _f(out, WARN, "workshop-preview-missing", "no preview image found (preview.png/jpg)", base)
        return
    size = pf.stat().st_size
    if size >= STEAM_PREVIEW_MAX:
        _f(out, WARN, "workshop-preview-size", f"preview is {size} bytes; keep it under 1 MB (older games reject larger)", pf)
    info = mrp_images.image_info(pf)
    if info and (info[1] < 512 or info[2] < 512):
        _f(out, WARN, "workshop-preview-dims", f"preview is {info[1]}x{info[2]}; 512x512 or larger recommended", pf)
    if info is None and pf.suffix.lower() != ".gif":
        _f(out, ERROR, "workshop-preview-format", "preview is not a valid PNG or JPEG", pf)
    vis = d.get("visibility")
    if vis is not None and str(vis) not in ("0", "1", "2", "3", "public", "friends", "private", "unlisted"):
        _f(out, WARN, "workshop-visibility", f"visibility '{vis}' is not 0-3 or public/friends/private/unlisted", t.manifest)


def check_loader_source(project, t, out):
    if not t.manifest or not t.manifest.is_file():
        return
    text = mrp_files.read_text(t.manifest)
    if t.kind == "bepinex":
        m = re.search(r'BepInPlugin\(\s*([^,()]+),\s*([^,()]+),\s*([^)]+)\)', text)
        if m:
            guid = m.group(1).strip()
            lit = re.fullmatch(r'"([^"]+)"', guid)
            if lit and ("." not in lit.group(1) or not re.fullmatch(r"[A-Za-z0-9_.]+", lit.group(1))):
                _f(out, WARN, "bepinex-guid", f"plugin GUID '{lit.group(1)}' should be unique reverse-domain style (com.author.mod)", t.manifest)
    elif t.kind == "melonloader":
        if "MelonGame(" not in text and not any("MelonGame(" in mrp_files.read_text(project.root / r)
                                                for r in project.files if r.endswith(".cs")):
            _f(out, WARN, "melon-game", "no [assembly: MelonGame] attribute; the mod would load into every game", t.manifest)


# ------------------------------------------------------------ project check

def check_project(project):
    out = []
    root = project.root
    for t in project.targets:
        if t.parse_error:
            _f(out, ERROR, "manifest-parse", f"{t.kind} manifest: {t.parse_error}", t.manifest)
    if project.extra_manifests:
        _f(out, WARN, "multiple-manifests", "extra manifests ignored (using the shallowest of each kind): "
           + ", ".join(project.extra_manifests))
    for t in project.targets:
        if t.parse_error:
            continue
        if t.kind == "thunderstore":
            check_thunderstore_data(t.data, out, t.manifest)
            _check_thunderstore_files(t, out, project)
        elif t.kind == "smapi":
            check_smapi_data(t.data, out, t.base, t.manifest)
        elif t.kind == "fabric":
            check_fabric_data(t.data, out, t.base, t.manifest)
        elif t.kind in ("forge", "neoforge"):
            check_forge_data(t.data, out, t.base, t.kind, t.manifest)
        elif t.kind == "workshop":
            check_workshop(t, out)
        elif t.kind == "imod":
            for key in ("name", "version"):
                if not (t.data.get(key) or t.data.get(key.capitalize())):
                    _f(out, ERROR, "imod-missing-field", f"manifest.json is missing '{key}'", t.manifest)
            v = t.version
            if v and not mp.SEMVER_RE.match(v):
                _f(out, WARN, "imod-version", f"version '{v}' is not semantic", t.manifest)
        elif t.kind in ("bepinex", "melonloader"):
            check_loader_source(project, t, out)
    _check_versions(project, out)
    _check_files(project, out)
    readme = mp.find_readme(project)
    if not readme:
        _f(out, WARN, "readme-missing", "no README found; every platform page needs a description")
    if not mp.find_changelog(project):
        _f(out, INFO, "changelog-missing", "no CHANGELOG.md; run the changelog command to draft one")
    return out


def _check_thunderstore_files(t, out, project):
    icon = t.base / "icon.png"
    if not icon.is_file():
        _f(out, ERROR, "ts-icon-missing", "icon.png is required next to manifest.json", icon)
    else:
        info = mrp_images.image_info(icon)
        if not info or info[0] != "png":
            _f(out, ERROR, "ts-icon-format", "icon.png is not a valid PNG", icon)
        elif (info[1], info[2]) != (256, 256):
            _f(out, ERROR, "ts-icon-size", f"icon.png is {info[1]}x{info[2]}; it must be exactly 256x256", icon)
    readme = t.base / "README.md"
    if not readme.is_file():
        _f(out, ERROR, "ts-readme-missing", "README.md is required next to manifest.json (or `package` generates one)", readme)
    elif not readme.read_text(encoding="utf-8", errors="replace").strip():
        _f(out, ERROR, "ts-readme-empty", "README.md is empty", readme)
    if project.target("bepinex"):
        deps = t.data.get("dependencies") or []
        if not any("BepInEx" in str(x) for x in deps if isinstance(x, str)):
            _f(out, WARN, "ts-bepinex-dep", "BepInEx plugin but no BepInExPack dependency in manifest", t.manifest)


def _check_versions(project, out):
    locs = mp.find_version_locations(project)
    primary = None
    for t in [project.primary]:
        if t.version and not mp.is_placeholder(t.version):
            primary = t.version
    seen = []
    for loc in locs:
        if mp.is_placeholder(loc.version):
            _f(out, INFO, "version-placeholder", f"{loc.label} uses placeholder '{loc.version}' (filled by the build)", loc.path)
            continue
        seen.append(loc)
    if primary is None and seen:
        primary = seen[0].version
    if primary is None:
        _f(out, WARN, "version-none", "no version found anywhere")
        return
    ref = mp.norm_version(primary)
    for loc in seen:
        if mp.norm_version(loc.version) != ref:
            _f(out, ERROR, "version-mismatch",
               f"{loc.label} is {loc.version} but the main version is {primary}", loc.path)
    cl = mp.find_changelog(project)
    if cl:
        cv = mp.changelog_version(cl)
        if cv is None:
            _f(out, WARN, "changelog-no-entry", "CHANGELOG has no version heading like '## [1.2.3]'", cl)
        elif mp.norm_version(cv) != ref:
            _f(out, WARN, "changelog-version", f"latest CHANGELOG entry is {cv}, expected {primary}", cl)
    readme = mp.find_readme(project)
    if readme:
        for v in sorted(set(mp.readme_versions(readme))):
            if mp.norm_version(v) != ref:
                _f(out, INFO, "readme-version", f"README mentions version {v}, current is {primary}", readme)


def _check_files(project, out):
    root = project.root
    for d in project.junk_dirs:
        _f(out, INFO, "junk-dir", f"'{d}/' is left out of packages", d)
    for rel in project.files:
        name = rel.rsplit("/", 1)[-1]
        path = root / rel
        reason = mrp_files.exclusion_reason(rel, include_pdb=True, include_source=True)
        if reason == "secret":
            _f(out, ERROR, "secret-file", f"'{rel}' looks like a secrets file; it is never packaged, remove it or add it to .gitignore", rel)
            continue
        if reason == "junk" and name.lower() not in (".gitignore", ".gitattributes", ".gitkeep"):
            _f(out, INFO, "junk-file", f"'{rel}' is left out of packages", rel)
        if name.lower().endswith(".pdb"):
            _f(out, INFO, "pdb-file", f"'{rel}' is a debug symbol file; leave it out unless you want players to report line numbers", rel)
        if name.lower().endswith((".dll", ".pdb")):
            if path.stat().st_size < 50_000_000 and mrp_files.binary_user_path(path.read_bytes()):
                _f(out, WARN, "binary-user-path", f"'{rel}' embeds a C:\\Users\\<name> build path; build with PathMap or ship without the pdb", rel)
            continue
        if mrp_files.is_text(path):
            text = mrp_files.read_text(path)
            hits = mrp_files.user_path_hits(text)
            if hits:
                _f(out, WARN, "user-path", f"'{rel}' contains a personal path ({hits[0]}); use a placeholder like %USERPROFILE%", rel)
            for label in mrp_files.secret_hits(text):
                _f(out, ERROR, "secret-content", f"'{rel}' appears to contain a {label}", rel)


# ------------------------------------------------------------ zip check

TS_ROOT_DIRS = {"plugins", "patchers", "monomod", "core", "config"}


def check_zip(zip_path, kind="auto"):
    out = []
    zp = Path(zip_path)
    try:
        zf = zipfile.ZipFile(zp)
    except (zipfile.BadZipFile, OSError) as e:
        _f(out, ERROR, "zip-bad", f"cannot open zip: {e}", zp)
        return out
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        names = [i.filename for i in infos]
        if not names:
            _f(out, ERROR, "zip-empty", "zip contains no files", zp)
            return out
        _zip_hygiene(names, out)
        if kind == "auto":
            kind = _guess_zip_kind(names)
        _f(out, INFO, "zip-kind", f"layout checked as '{kind}'", zp)
        top = {n.split("/")[0] for n in names}
        rootfiles = {n for n in names if "/" not in n}
        if kind == "thunderstore":
            _ts_layout(zf, names, top, rootfiles, out)
        elif kind == "smapi":
            folders = {n.split("/")[0] for n in names if "/" in n}
            if rootfiles or len(folders) != 1:
                _f(out, ERROR, "smapi-layout", "SMAPI zip must contain exactly one top-level mod folder and no loose files", zp)
            elif not any(n == f"{next(iter(folders))}/manifest.json" for n in names):
                _f(out, ERROR, "smapi-manifest-location", "manifest.json must be directly inside the mod folder", zp)
        elif kind == "fabric":
            if "fabric.mod.json" not in names:
                _f(out, ERROR, "fabric-layout", "fabric.mod.json must be at the root of the jar", zp)
        elif kind in ("forge", "neoforge", "minecraft"):
            if not any(n in ("META-INF/mods.toml", "META-INF/neoforge.mods.toml", "fabric.mod.json") for n in names):
                _f(out, ERROR, "forge-layout", "META-INF/mods.toml (or neoforge.mods.toml / fabric.mod.json) missing from the jar", zp)
        elif kind == "bepinex":
            if any(n.lower().endswith(".dll") and not n.startswith("BepInEx/") for n in names):
                _f(out, WARN, "bepinex-layout", "manual-install zips should mirror the game folder: BepInEx/plugins/<Mod>/<Mod>.dll", zp)
        elif kind == "melonloader":
            if any(n.lower().endswith(".dll") and not n.startswith(("Mods/", "Plugins/", "UserLibs/")) for n in names):
                _f(out, WARN, "melon-layout", "MelonLoader zips should place mod DLLs under Mods/", zp)
        for i in infos:
            low = i.filename.lower()
            if low.endswith(".pdb"):
                _f(out, INFO, "zip-pdb", f"'{i.filename}' is a debug symbol file", i.filename)
            if PurePosixPath(i.filename).suffix.lower() in mrp_files.TEXT_EXT and i.file_size <= mrp_files.MAX_TEXT:
                text = zf.read(i).decode("utf-8-sig", errors="replace")
                hits = mrp_files.user_path_hits(text)
                if hits:
                    _f(out, WARN, "user-path", f"'{i.filename}' contains a personal path ({hits[0]})", i.filename)
                for label in mrp_files.secret_hits(text):
                    _f(out, ERROR, "secret-content", f"'{i.filename}' appears to contain a {label}", i.filename)
    return out


def _zip_hygiene(names, out):
    seen = set()
    for n in names:
        if "\\" in n:
            _f(out, ERROR, "zip-backslash", f"entry '{n}' uses backslashes; zips must use '/'", n)
        if n.startswith("/") or re.match(r"^[A-Za-z]:", n) or ".." in n.split("/"):
            _f(out, ERROR, "zip-unsafe-path", f"entry '{n}' is absolute or escapes the folder", n)
        if n in seen:
            _f(out, ERROR, "zip-duplicate", f"duplicate entry '{n}'", n)
        seen.add(n)
        parts = n.lower().split("/")
        if any(p in (".git", "obj", "bin", ".vs", "__macosx") for p in parts[:-1]) or parts[-1] in ("thumbs.db", ".ds_store", "desktop.ini"):
            _f(out, ERROR, "zip-junk", f"junk entry '{n}'", n)
        if mrp_files.is_secret_name(parts[-1]):
            _f(out, ERROR, "zip-secret", f"secrets-like file '{n}' in zip", n)
        if parts[-1].endswith(".user"):
            _f(out, WARN, "zip-junk", f"IDE file '{n}'", n)


def _guess_zip_kind(names):
    s = set(names)
    if "manifest.json" in s and "icon.png" in s:
        return "thunderstore"
    if "fabric.mod.json" in s:
        return "fabric"
    if "META-INF/mods.toml" in s or "META-INF/neoforge.mods.toml" in s:
        return "forge"
    if any(n.count("/") == 1 and n.endswith("/manifest.json") for n in names):
        return "smapi"
    if any(n.startswith("BepInEx/") for n in names):
        return "bepinex"
    if any(n.startswith("Mods/") for n in names):
        return "melonloader"
    return "generic"


def _ts_layout(zf, names, top, rootfiles, out):
    for req in ("manifest.json", "icon.png", "README.md"):
        if req in rootfiles:
            continue
        nested = [n for n in names if n.endswith("/" + req)]
        if nested:
            _f(out, ERROR, "ts-layout-nested", f"'{nested[0]}' is inside a folder; Thunderstore needs {req} at the zip root (zip the files, not the folder)", nested[0])
        else:
            _f(out, ERROR, "ts-layout-missing", f"{req} is missing from the zip root (names are case-sensitive)", req)
    if "BepInEx" in top:
        _f(out, WARN, "ts-layout-bepinex-prefix", "top-level BepInEx/ folder: Thunderstore expects plugins/, patchers/, config/ etc. without the BepInEx/ prefix")
    if any(n.lower().endswith(".dll") and "/" not in n for n in names):
        _f(out, WARN, "ts-layout-loose-dll", "a .dll sits at the zip root; place plugin DLLs under plugins/ (root-file handling is manager-specific)")
    if "manifest.json" in rootfiles:
        try:
            data, _ = mp.load_json_lenient(zf.read("manifest.json").decode("utf-8-sig"))
            check_thunderstore_data(data, out, "manifest.json (in zip)")
        except ValueError as e:
            _f(out, ERROR, "manifest-parse", f"manifest.json in zip: {e}")
    if "icon.png" in rootfiles:
        info = mrp_images.image_info_bytes(zf.read("icon.png"))
        if not info or (info[1], info[2]) != (256, 256):
            _f(out, ERROR, "ts-icon-size", "icon.png in zip is not a 256x256 PNG", "icon.png")


def summarize(findings):
    return {s: sum(1 for f in findings if f.severity == s) for s in (ERROR, WARN, INFO)}
