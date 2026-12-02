"""Build deterministic release packages per platform."""
import hashlib
import os
import re
import shutil
import time
import zipfile
from pathlib import Path

import mrp_check
import mrp_files
import mrp_notes
import mrp_project as mp

PACKAGE_TYPES = ["thunderstore", "smapi", "minecraft", "workshop", "nexus"]
ZIP_FLOOR = (1980, 1, 1, 0, 0, 0)
GENERATED_README = "README.md"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def zip_timestamp(epoch=None):
    """Fixed timestamp for reproducible zips: --epoch, SOURCE_DATE_EPOCH, or the zip floor."""
    if epoch is None:
        env = os.environ.get("SOURCE_DATE_EPOCH")
        epoch = int(env) if env and env.isdigit() else None
    if epoch is None:
        return ZIP_FLOOR
    t = time.gmtime(max(epoch, 315532800))
    return (t.tm_year, t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec - t.tm_sec % 2)


def write_zip(dest, entries, epoch=None):
    """entries: {arcname: bytes | Path}. Sorted, fixed time and mode, forward slashes."""
    ts = zip_timestamp(epoch)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arc in sorted(entries):
            src = entries[arc]
            data = src if isinstance(src, bytes) else Path(src).read_bytes()
            zi = zipfile.ZipInfo(arc, ts)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zi.create_system = 3
            zf.writestr(zi, data, compresslevel=9)


def safe_name(s):
    return re.sub(r"[^A-Za-z0-9_.-]+", "", s.replace(" ", "_")) or "mod"


def collect_payload(base, root, include_pdb=False, include_source=False, extra=(), skip_names=(), skip_under=None):
    """{relative posix path: absolute Path} for non-excluded files under base, plus skipped list."""
    files, _ = mrp_files.scan(base)
    kept, skipped = {}, []
    skip_dir = None
    if skip_under is not None and Path(base).resolve() in Path(skip_under).resolve().parents:
        skip_dir = Path(skip_under).resolve()
    for rel in files:
        if skip_dir is not None and skip_dir in (Path(base) / rel).resolve().parents:
            continue
        reason = mrp_files.exclusion_reason(rel, include_pdb, include_source, extra)
        if reason is None and rel in skip_names:
            reason = "platform-specific"
        if reason:
            skipped.append((rel, reason))
        else:
            kept[rel] = Path(base) / rel
    return kept, skipped


def find_built_dlls(project, explicit=()):
    if explicit:
        return [Path(p) for p in explicit]
    asm = mp.assembly_name(project)
    if not asm:
        return []
    cands = [p for p in project.root.glob(f"**/bin/Release/**/{asm}.dll")]
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[:1]


def resolve_type(project, requested):
    if requested != "auto":
        return requested
    if project.target("thunderstore"):
        return "thunderstore"
    if project.target("smapi"):
        return "smapi"
    if any(project.target(k) for k in ("fabric", "forge", "neoforge")):
        return "minecraft"
    if project.target("workshop") and not project.target("bepinex") and not project.target("melonloader"):
        return "workshop"
    return "nexus"


def package(project, ptype, out_dir, name=None, include_pdb=False, include_source=False,
            exclude=(), dlls=(), wrap=None, appid=None, epoch=None):
    """Build one package. Returns a result dict with files, hashes and notes."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    prim = project.primary
    pt = project.target("thunderstore")
    version = (pt.version if pt else prim.version) or "0.0.0"
    for t in ([pt] if pt else []) + project.targets:
        if t.version and not mp.is_placeholder(t.version):
            version = t.version
            break
    name = name or (pt.name if pt else prim.name if prim.kind != "nexus" else project.root.name)
    name = safe_name(name)
    notes = []
    changelog = mp.find_changelog(project)
    cl_text = mrp_files.read_text(changelog) if changelog else ""
    desc = (pt.data.get("description") if pt else None) or prim.data.get("description") \
        or prim.data.get("Description") or ""
    stem = f"{name}-{version}-{ptype}"
    result = {"type": ptype, "name": name, "version": version, "outputs": [], "skipped": [], "notes": notes}

    if ptype == "minecraft":
        return _package_minecraft(project, result, out_dir, stem, cl_text, desc)
    if ptype == "workshop":
        return _package_workshop(project, result, out_dir, stem, cl_text, desc, include_pdb,
                                 include_source, exclude, appid)

    skip = set()
    base = _payload_base(project, ptype)
    if ptype == "nexus" and pt:
        skip |= {"manifest.json", "icon.png"}
    payload, skipped = collect_payload(base, project.root, include_pdb, include_source,
                                       exclude, skip, out_dir)
    result["skipped"] = skipped
    # drop the previous dist output if it lives inside the payload
    entries = dict(payload)
    built = [] if any(r.lower().endswith(".dll") for r in entries) else find_built_dlls(project, dlls)
    if dlls and not built:
        built = [Path(p) for p in dlls]
    for dll in built:
        if not dll.is_file():
            raise FileNotFoundError(f"DLL not found: {dll}")
        entries[_dll_dest(project, ptype, dll.name)] = dll
        notes.append(f"added built DLL {dll.name}")
    if not built and not any(r.lower().endswith((".dll", ".jar")) for r in entries) and \
            (project.csprojs or project.target("bepinex") or project.target("melonloader")):
        notes.append("no built DLL found; run a Release build or pass --dll")
    if ptype == "thunderstore":
        if GENERATED_README not in entries:
            entries[GENERATED_README] = mrp_notes.generated_readme(
                name, version, desc, cl_text, (pt.data.get("dependencies") if pt else [])).encode("utf-8")
            notes.append("README.md was missing; generated a minimal one")
        if changelog and "CHANGELOG.md" not in entries and changelog.parent == base:
            entries["CHANGELOG.md"] = changelog
    prefix = _prefix(project, ptype, name, wrap)
    if prefix:
        entries = {prefix + k: v for k, v in entries.items()}
    zip_path = out_dir / f"{stem}.zip"
    write_zip(zip_path, entries, epoch)
    digest = sha256_file(zip_path)
    (out_dir / f"{stem}.zip.sha256").write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8", newline="\n")
    result["outputs"].append({"file": str(zip_path), "sha256": digest, "entries": len(entries)})
    result["layout_findings"] = [f.as_dict() for f in mrp_check.check_zip(zip_path, _zip_kind(project, ptype))]
    _write_notes(result, out_dir, stem, ptype, name, version, desc, cl_text, project)
    return result


def _payload_base(project, ptype):
    if ptype == "thunderstore":
        return project.target("thunderstore").base
    if ptype == "smapi":
        return project.target("smapi").base
    t = project.primary
    return project.root if t.kind in ("bepinex", "melonloader", "nexus", "generic") else t.base


def _zip_kind(project, ptype):
    if ptype == "nexus":
        if project.target("bepinex"):
            return "bepinex"
        if project.target("melonloader"):
            return "melonloader"
        return "generic"
    return ptype


def _prefix(project, ptype, name, wrap):
    if wrap:
        return wrap.strip("/") + "/"
    if ptype == "smapi" or (ptype == "nexus" and project.target("smapi")):
        return safe_name(project.target("smapi").data.get("Name") or name) + "/"
    if ptype == "nexus":
        if project.target("bepinex"):
            return f"BepInEx/plugins/{name}/"
        if project.target("melonloader"):
            return "Mods/"
    return ""


def _dll_dest(project, ptype, dll_name):
    if ptype == "thunderstore":
        return f"plugins/{dll_name}"
    if ptype == "nexus" and project.target("melonloader"):
        return dll_name
    return dll_name


def _write_notes(result, out_dir, stem, ptype, name, version, desc, cl_text, project):
    readme = mp.find_readme(project)
    readme_text = mrp_files.read_text(readme) if readme else (desc or name)
    if ptype == "thunderstore":
        path = out_dir / f"{stem}-release-notes.md"
        path.write_text(mrp_notes.release_notes_md(name, version, desc, cl_text), encoding="utf-8", newline="\n")
    elif ptype == "nexus":
        body = readme_text
        cl = mrp_changelog_section(cl_text, version)
        if cl:
            body += f"\n\n## Changelog {version}\n\n{cl}\n"
        path = out_dir / f"{stem}-description.bbcode"
        path.write_text(mrp_notes.md_to_bbcode(body, "nexus"), encoding="utf-8", newline="\n")
    else:
        return
    result["outputs"].append({"file": str(path)})


def mrp_changelog_section(text, version):
    import mrp_changelog
    return mrp_changelog.section_for_version(text, version) if text else ""


def _package_minecraft(project, result, out_dir, stem, cl_text, desc):
    jars = [p for p in project.root.glob("build/libs/*.jar")
            if not re.search(r"-(sources|dev|javadoc|shadow-dev)\.jar$", p.name)]
    if not jars:
        raise FileNotFoundError("no release jar in build/libs; run the Gradle build first")
    jar = max(jars, key=lambda p: p.stat().st_mtime)
    dest = out_dir / f"{result['name']}-{result['version']}.jar"
    shutil.copyfile(jar, dest)
    digest = sha256_file(dest)
    (out_dir / (dest.name + ".sha256")).write_text(f"{digest}  {dest.name}\n", encoding="utf-8", newline="\n")
    result["outputs"].append({"file": str(dest), "sha256": digest})
    result["layout_findings"] = [f.as_dict() for f in mrp_check.check_zip(dest, "minecraft")]
    readme = mp.find_readme(project)
    body = mrp_files.read_text(readme) if readme else desc
    sec = mrp_changelog_section(cl_text, result["version"])
    path = out_dir / f"{stem}-modrinth.md"
    path.write_text(body + (f"\n\n## Changelog {result['version']}\n\n{sec}\n" if sec else "\n"), encoding="utf-8", newline="\n")
    result["outputs"].append({"file": str(path)})
    return result


def _package_workshop(project, result, out_dir, stem, cl_text, desc, include_pdb, include_source, exclude, appid):
    t = project.target("workshop")
    base = t.base if t and t.base != project.root else project.root
    stage = out_dir / f"{stem}"
    if stage.exists():
        shutil.rmtree(stage)
    skip = set()
    payload, skipped = collect_payload(base, project.root, include_pdb, include_source, exclude, skip_under=out_dir)
    for rel in list(payload):
        if re.fullmatch(r"preview\.(png|jpe?g|gif)", rel, re.I) or rel.lower() in (
                "workshop.json", "workshop_item.vdf", "workshop.vdf", "metadata.vdf"):
            payload.pop(rel)
            skipped.append((rel, "workshop metadata (uploaded separately)"))
    result["skipped"] = skipped
    sums = []
    for rel in sorted(payload):
        dest = stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(payload[rel], dest)
        sums.append(f"{sha256_file(dest)}  {rel}")
    (out_dir / f"{stem}.sha256").write_text("\n".join(sums) + "\n", encoding="utf-8", newline="\n")
    readme = mp.find_readme(project)
    body = (t.data.get("description") if t and t.data.get("description") else
            mrp_files.read_text(readme) if readme else desc)
    text = mrp_notes.md_to_bbcode(body, "steam")
    dpath = out_dir / f"{stem}-description.txt"
    dpath.write_text(text, encoding="utf-8", newline="\n")
    if len(text) > mrp_check.STEAM_DESC_MAX:
        result["notes"].append(f"description is {len(text)} chars; Steam allows about {mrp_check.STEAM_DESC_MAX}; shorten it")
    cn = mrp_notes.md_to_bbcode(mrp_changelog_section(cl_text, result["version"]) or "Update.", "steam")
    cpath = out_dir / f"{stem}-changenote.txt"
    cpath.write_text(cn, encoding="utf-8", newline="\n")
    result["outputs"] += [{"file": str(stage), "files": len(payload)}, {"file": str(dpath)}, {"file": str(cpath)}]
    if appid:
        vdf = out_dir / f"{stem}-workshop_item.vdf"
        title = (t.data.get("title") if t else None) or result["name"]
        prev = next((p for p in (base / f"preview.{e}" for e in ("png", "jpg", "jpeg", "gif")) if p.is_file()), None)
        pub = (t.data.get("publishedfileid") if t else None) or "0"
        esc = lambda s: str(s).replace("\\", "\\\\").replace('"', '\\"')
        vdf.write_text(
            '"workshopitem"\n{\n'
            f'\t"appid"\t"{esc(appid)}"\n\t"publishedfileid"\t"{esc(pub)}"\n'
            f'\t"contentfolder"\t"{esc(stage.resolve())}"\n'
            f'\t"previewfile"\t"{esc(prev.resolve()) if prev else ""}"\n'
            f'\t"title"\t"{esc(title)}"\n'
            f'\t"changenote"\t"{esc(mrp_changelog_section(cl_text, result["version"]) or "Update")}"\n}}\n',
            encoding="utf-8", newline="\n")
        result["outputs"].append({"file": str(vdf)})
    return result
