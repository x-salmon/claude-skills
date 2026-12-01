"""Resolve a Cura printer profile into flat CuraEngine settings, the way Cura's own app does.

CuraEngine run from the command line only reads each setting's `default_value`. Cura's app normally
evaluates the Python `value` formulas (infill spacing from density, wall speeds from print speed...)
and sends the results. This module rebuilds that step for one printer and its first extruder:
definition chain + nozzle variant + material + quality + definition changes + your user settings,
formulas evaluated, one value per setting.

Used by slice_check.py; stdlib only.
"""

from __future__ import annotations

import configparser
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote_plus

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cura_formula import checked

DEFAULT_PRINTER = "NEPTUNE 4 Max"  # matched case-insensitively against Cura's printer names
PROGRAM_DIRS = [
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
    Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs",
]
INSTALL_PATTERNS = ("UltiMaker Cura *", "Ultimaker Cura *")
# Start/end G-code holds {placeholders} that only Cura's app fills in; the analysis doesn't need it.
BLANKED_SETTINGS = ("machine_start_gcode", "machine_end_gcode")
MATERIAL_NS = "{http://www.ultimaker.com/material}"
# Material XML <setting key> -> Cura setting name, for the settings that change a slice.
MATERIAL_KEYS = {
    "print temperature": "material_print_temperature",
    "heated bed temperature": "material_bed_temperature",
    "standby temperature": "material_standby_temperature",
    "print cooling": "cool_fan_speed",
    "retraction amount": "retraction_amount",
    "retraction speed": "retraction_speed",
}
DEFAULT_DENSITY = 1.24  # g/cm3, PLA, if the material file has none


@dataclass(frozen=True)
class Formula:
    expr: str


@dataclass(frozen=True)
class Layer:
    """One container in a Cura stack: setting name -> literal value or Formula."""

    name: str
    values: Mapping[str, Any]
    is_definition: bool = False


@dataclass(frozen=True)
class CuraInstall:
    version: str
    engine: Path
    resources: Path
    user_dir: Path


@dataclass(frozen=True)
class Profile:
    install: CuraInstall
    printer: str
    containers: list[str]
    global_settings: dict[str, Any]
    extruder_settings: dict[str, Any]
    density: float
    fallbacks: dict[str, str] = field(default_factory=dict)


# ---- finding Cura ------------------------------------------------------------


def _version_key(text: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", text))


def find_cura() -> CuraInstall:
    """Newest Cura install, or $CURA_DIR, plus the matching %APPDATA%\\cura\\<major.minor> folder."""
    roots = [Path(os.environ["CURA_DIR"])] if os.environ.get("CURA_DIR") else []
    for base in PROGRAM_DIRS:
        for pattern in INSTALL_PATTERNS:
            roots.extend(sorted(base.glob(pattern), key=lambda p: _version_key(p.name), reverse=True))
    install = next((r for r in roots if (r / "CuraEngine.exe").exists()), None)
    if install is None:
        sys.exit("Cura not found. Install UltiMaker Cura, or set CURA_DIR to its install folder.")
    version = ".".join(str(n) for n in _version_key(install.name)[:2]) or "?"
    appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "cura"
    user_dirs = sorted((d for d in appdata.glob("*") if d.is_dir()), key=lambda p: _version_key(p.name))
    user_dir = appdata / version if (appdata / version).is_dir() else (user_dirs[-1] if user_dirs else None)
    if user_dir is None:
        sys.exit(f"No Cura settings folder in {appdata}. Open Cura once and add your printer.")
    return CuraInstall(
        version, install / "CuraEngine.exe", install / "share" / "cura" / "resources", user_dir
    )


# ---- reading containers -------------------------------------------------------


def _container_id(path: Path, suffix: str) -> str:
    return unquote_plus(path.name[: -len(suffix)])


def _index(roots: list[Path], suffix: str) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for root in roots:
        for path in root.rglob(f"*{suffix}") if root.is_dir() else []:
            found.setdefault(_container_id(path, suffix), path)
    return found


def read_cfg(path: Path, required: tuple[str, ...] = ()) -> configparser.ConfigParser:
    """Parse a Cura .cfg; exit naming the file if it can't be read or lacks a needed section."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # type: ignore[assignment,method-assign]  # keep setting names' case
    try:
        if not parser.read(path, encoding="utf-8"):
            sys.exit(f"Can't read Cura file {path}")
    except (configparser.Error, UnicodeDecodeError) as err:
        sys.exit(f"Can't parse Cura file {path}: {err}")
    missing = [name for name in required if not parser.has_section(name)]
    if missing:
        sys.exit(f"Cura file {path} has no [{'], ['.join(missing)}] section")
    return parser


def _flatten(settings: Mapping[str, Any]) -> Iterator[tuple[str, dict]]:
    for key, props in settings.items():
        if props.get("type") != "category":
            yield key, {k: v for k, v in props.items() if k != "children"}
        yield from _flatten(props.get("children", {}))


def load_definition(
    name: str, definitions: Mapping[str, Path], seen: tuple[str, ...] = ()
) -> dict[str, dict]:
    """Setting name -> merged properties along the `inherits` chain (child properties win)."""
    if name not in definitions:
        sys.exit(f"Cura definition {name!r} not found")
    if name in seen:
        sys.exit(f"Cura definitions inherit in a loop: {' -> '.join([*seen, name])}")
    try:
        data = json.loads(definitions[name].read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        sys.exit(f"Can't read Cura definition {definitions[name]}: {err}")
    parent = data.get("inherits")
    merged = load_definition(parent, definitions, (*seen, name)) if parent else {}
    own = [*_flatten(data.get("settings", {})), *data.get("overrides", {}).items()]
    return {**merged, **{key: {**merged.get(key, {}), **props} for key, props in own}}


def definition_layer(name: str, props: Mapping[str, dict]) -> Layer:
    values = {
        key: Formula(p["value"])
        if isinstance(p.get("value"), str)
        else p.get("value", p.get("default_value"))
        for key, p in props.items()
        if "value" in p or "default_value" in p
    }
    return Layer(name, values, is_definition=True)


def typed(raw: str, setting_type: str | None) -> Any:
    """A literal from an .inst.cfg file as the Python value Cura would hold."""
    if raw.startswith("="):
        return Formula(raw[1:])
    try:
        if setting_type == "float":
            return float(raw)
        if setting_type in ("int", "extruder", "optional_extruder"):
            return int(float(raw))
        if setting_type == "bool":
            return raw.strip().lower() == "true"
    except ValueError:
        return raw
    return raw


def material_layer(path: Path, defs: Mapping[str, dict]) -> tuple[Layer, float]:
    # Material files from Cura's install or the user's Cura folder; stdlib expat doesn't resolve
    # external entities. Per-printer <machine> overrides inside the file aren't applied.
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as err:
        sys.exit(f"Can't read Cura material {path}: {err}")
    values: dict[str, Any] = {}
    diameter = root.find(f"{MATERIAL_NS}properties/{MATERIAL_NS}diameter")
    if diameter is not None and diameter.text:
        values["material_diameter"] = float(diameter.text)
    for setting in root.findall(f"{MATERIAL_NS}settings/{MATERIAL_NS}setting"):
        key = MATERIAL_KEYS.get(setting.get("key", ""))
        if key and setting.text:
            values[key] = typed(setting.text.strip(), defs.get(key, {}).get("type"))
    density = root.find(f"{MATERIAL_NS}properties/{MATERIAL_NS}density")
    try:
        grams_per_cm3 = float(density.text) if density is not None and density.text else DEFAULT_DENSITY
    except ValueError:
        grams_per_cm3 = DEFAULT_DENSITY
    return Layer(path.name, values), grams_per_cm3


# ---- evaluating formulas -------------------------------------------------------


class Resolver:
    """Evaluates settings the way Cura's stacks do, for a one-extruder printer. Three lookups:

    global    GlobalStack.getProperty: machine-wide value; a setting with a `resolve` formula that no
              profile sets is computed from the extruders (bed temperature = max over extruders).
    extruder  ExtruderStack.getProperty: per-extruder value; machine-wide settings go to global.
    raw       getRawProperty, what extruderValue(s) read: the extruder stack's containers without the
              redirect, so a material's bed temperature reaches the global `resolve`.
    """

    def __init__(
        self, defs: Mapping[str, dict], global_layers: list[Layer], extruder_layers: list[Layer]
    ) -> None:
        self.defs = defs
        both = extruder_layers + global_layers
        self.stacks = {"global": global_layers, "extruder": both, "raw": both}
        self.cache: dict[tuple[str, str], Any] = {}
        self.active: set[tuple[str, str]] = set()
        self.resolving: set[str] = set()
        self.fallbacks: dict[str, str] = {}
        self.functions = {
            "__builtins__": {},
            "math": math,
            **{
                f.__name__: f
                for f in (abs, all, any, bool, float, int, len, list, map, max, min, round, str, sum)
            },
            "extruderValue": lambda _nr, key: self.value(key, "raw"),
            "extruderValues": lambda key: [self.value(key, "raw")],
            "resolveOrValue": lambda key: self.value(key, "global"),
            "defaultExtruderPosition": lambda: "0",
            "anyExtruderWithMaterial": lambda key: bool(self.value(key, "raw")),
            # Cura reads one container of the stack here; the resolved value is the nearest stand-in.
            "extruderValueFromContainer": lambda _nr, key, _i: self.value(key, "raw"),
        }
        self.callables = frozenset(k for k in self.functions if k not in ("__builtins__", "math"))

    def value(self, key: str, ctx: str) -> Any:
        if ctx == "extruder" and not self.defs.get(key, {}).get("settable_per_extruder", True):
            ctx = "global"
        slot = (key, ctx)
        if slot in self.cache:
            return self.cache[slot]
        if slot in self.active:
            return self._fallback(key, "circular reference")
        self.active.add(slot)
        try:
            result = self._evaluate(key, ctx)
        finally:
            self.active.discard(slot)
        self.cache[slot] = result
        return result

    def _should_resolve(self, key: str) -> bool:
        if key in self.resolving or not self.defs.get(key, {}).get("resolve"):
            return False
        return not any(key in lay.values for lay in self.stacks["global"] if not lay.is_definition)

    def _evaluate(self, key: str, ctx: str) -> Any:
        formula_ctx = "global" if ctx == "global" else "extruder"
        if ctx == "global" and self._should_resolve(key):
            self.resolving.add(key)
            try:
                return self._run(key, self.defs[key]["resolve"], "global")
            finally:
                self.resolving.discard(key)
        for layer in self.stacks[ctx]:
            if key in layer.values:
                raw = layer.values[key]
                return self._run(key, raw.expr, formula_ctx) if isinstance(raw, Formula) else raw
        return self._fallback(key, "no value in any container")

    def _run(self, key: str, expr: str, ctx: str) -> Any:
        try:
            # checked() rejects anything but plain expressions over setting names and known
            # functions (see cura_formula.py), so eval only ever runs whitelisted syntax.
            tree = checked(expr, self.callables)
            return eval(compile(tree, "<cura formula>", "eval"), self.functions, _Names(self, ctx))
        except Exception as err:  # noqa: BLE001  # any formula error -> the definition default
            return self._fallback(key, f"{type(err).__name__}: {err}")

    def _fallback(self, key: str, reason: str) -> Any:
        self.fallbacks.setdefault(key, reason)
        return self.defs.get(key, {}).get("default_value")


class _Names(Mapping[str, Any]):
    """Name lookup for eval: setting names resolve to their value in this stack."""

    def __init__(self, resolver: Resolver, ctx: str) -> None:
        self.resolver, self.ctx = resolver, ctx

    def __getitem__(self, name: str) -> Any:
        if name not in self.resolver.defs:
            raise KeyError(name)
        return self.resolver.value(name, self.ctx)

    def __iter__(self) -> Iterator[str]:
        return iter(self.resolver.defs)

    def __len__(self) -> int:
        return len(self.resolver.defs)


# ---- assembling a printer's stacks ---------------------------------------------


def _stack_ids(cfg: configparser.ConfigParser) -> list[str]:
    """Container ids from the top (user) to the bottom (definition); keys are their positions."""
    containers = cfg["containers"]
    positions = sorted((k for k in containers if k.isdigit()), key=int)
    return [containers[k] for k in positions]


def _find_machine(
    user_dir: Path, printer: str
) -> tuple[configparser.ConfigParser, configparser.ConfigParser]:
    paths = sorted((user_dir / "machine_instances").glob("*.global.cfg"))
    machines = [read_cfg(p, ("general", "containers")) for p in paths]
    wanted = printer.lower()
    exact = [m for m in machines if m["general"].get("name", "").lower() == wanted]
    matches = exact or [m for m in machines if wanted in m["general"].get("name", "").lower()]
    if len(matches) != 1:
        names = [m["general"].get("name", "?") for m in machines]
        sys.exit(
            f"Printer {printer!r} matched {len(matches)} of Cura's printers {names}; pass --printer NAME"
        )
    machine = matches[0]
    machine_id = machine["general"]["id"]
    for path in sorted((user_dir / "extruders").glob("*.extruder.cfg")):
        extruder = read_cfg(path, ("containers",))
        meta = extruder["metadata"] if extruder.has_section("metadata") else {}
        if meta.get("machine") == machine_id and str(meta.get("position", "0")) == "0":
            return machine, extruder
    sys.exit(f"Cura printer {machine_id!r} has no extruder 0 stack in {user_dir / 'extruders'}")


def _material_path(cid: str, materials: Mapping[str, Path]) -> Path | None:
    """Cura names per-printer copies of a material `<base>_<printer>_<nozzle>`. They are read from
    the base material's file, so fall back to the longest id prefix that names a material file."""
    parts = cid.split("_")
    prefixes = ("_".join(parts[:n]) for n in range(len(parts), 0, -1))
    return next((materials[p] for p in prefixes if p in materials), None)


def _instance_layers(
    ids: list[str], cfgs: Mapping[str, Path], materials: Mapping[str, Path], defs: Mapping[str, dict]
) -> tuple[list[Layer], float | None, list[str]]:
    """Layers for a stack's instance containers, the material's density, and ids with no file."""
    layers: list[Layer] = []
    density, missing = None, []
    for cid in ids:
        if cid.startswith("empty"):
            continue
        if cid in cfgs:
            values = read_cfg(cfgs[cid])
            raw = values["values"] if values.has_section("values") else {}
            layers.append(Layer(cid, {k: typed(v, defs.get(k, {}).get("type")) for k, v in raw.items()}))
        elif material := _material_path(cid, materials):
            layer, density = material_layer(material, defs)
            layers.append(layer)
        else:
            missing.append(cid)
    return layers, density, missing


def load_profile(printer: str = DEFAULT_PRINTER, overrides: Mapping[str, str] | None = None) -> Profile:
    cura = find_cura()
    res, user = cura.resources, cura.user_dir
    definitions = _index([res / "definitions", res / "extruders", user / "definitions"], ".def.json")
    cfgs = _index(
        [user / d for d in ("user", "quality_changes", "definition_changes", "quality", "variants", "intent")]
        + [res / d for d in ("quality", "variants", "intent")],
        ".inst.cfg",
    )
    materials = _index([user / "materials", res / "materials"], ".xml.fdm_material")
    machine, extruder = _find_machine(user, printer)
    global_ids, extruder_ids = _stack_ids(machine), _stack_ids(extruder)

    defs = load_definition(global_ids[-1], definitions)
    extruder_defs = load_definition(extruder_ids[-1], definitions)
    all_defs = {**defs, **{k: v for k, v in extruder_defs.items() if k not in defs}}

    unknown = sorted(set(overrides or {}) - set(all_defs))
    if unknown:
        sys.exit(f"Unknown Cura setting(s) {unknown}: use the internal name, e.g. support_enable")
    top = [
        Layer("--set", {k: typed(v, all_defs.get(k, {}).get("type")) for k, v in (overrides or {}).items()})
    ]
    blank = Layer("blanked", dict.fromkeys(BLANKED_SETTINGS, ""))
    global_inst, _, global_missing = _instance_layers(global_ids[:-1], cfgs, materials, all_defs)
    extruder_inst, density, extruder_missing = _instance_layers(extruder_ids[:-1], cfgs, materials, all_defs)
    skipped = {
        f"container {cid}": "no file found; its settings were skipped"
        for cid in global_missing + extruder_missing
    }
    resolver = Resolver(
        all_defs,
        [*top, blank, *global_inst, definition_layer(global_ids[-1], defs)],
        [*top, *extruder_inst, definition_layer(extruder_ids[-1], extruder_defs)],
    )
    extruder_only = [k for k in extruder_defs if k not in defs]
    return Profile(
        install=cura,
        printer=machine["general"]["name"],
        containers=[lay.name for lay in [*extruder_inst, *global_inst]] + [global_ids[-1], extruder_ids[-1]],
        global_settings={k: resolver.value(k, "global") for k in defs},
        extruder_settings={k: resolver.value(k, "extruder") for k in [*defs, *extruder_only]},
        density=density or DEFAULT_DENSITY,
        fallbacks={**skipped, **resolver.fallbacks},
    )


def engine_json(settings: Mapping[str, Any]) -> str:
    """A flat definition CuraEngine's -j reads: every setting as a plain default_value."""
    clean = {k: {"default_value": v} for k, v in settings.items() if v is not None}
    return json.dumps({"name": "resolved", "version": 2, "metadata": {}, "settings": clean}, default=str)
