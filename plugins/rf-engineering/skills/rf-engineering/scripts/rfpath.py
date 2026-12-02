"""Terrain path profiles, knife-edge diffraction (ITU-R P.526) and ITU-R rain/gas attenuation.

Terrain heights come from a CSV (distance_m,elev_m) or, with --fetch, from the public
OpenTopoData API (SRTM 30 m). Fetching sends the two endpoint coordinates and the sampled
points to that service. ITU rain/gas models use ITU-Rpy (`pip install itur`) for the
P.837/P.838/P.676 data tables; P.530 rain scaling is implemented here directly.
"""
import argparse
import csv
import json
import math
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from itertools import pairwise
from typing import Any

from rfargs import SubParsers, dist, freq
from rfcore import C0
from rfterrain import delta_bullington

EARTH_R_M = 6_371_000.0
TOPO_URL = "https://api.opentopodata.org/v1/{dataset}?locations={locs}"
TOPO_MAX_POINTS = 100  # public API: locations per request
TOPO_REQUEST_GAP_S = 1.0  # public API: one request per second
PROFILE_SPACING_M = 90.0  # inside P.1812's recommended 30-250 m profile spacing
PROFILE_MAX_POINTS = 1000  # 10 requests; the public API allows 1000 a day
COARSE_SPACING_M = 250.0  # P.1812's upper limit on profile spacing
DEEP_SHADOW_DB = 100.0  # beyond this the loss figure only says "blocked"
HTTP_TIMEOUT_S = 30
TOPO_MAX_RESPONSE_BYTES = 2_000_000  # 100 results are about 10 kB
SERVICE_ERROR_MAX_CHARS = 200
K_MIN_DEFAULT = 2 / 3  # worst-case refractivity for clearance planning
DIFFRACTION_METHOD = "delta-Bullington (ITU-R P.526-16 sec. 4.5, P.1812-7 sec. 4.3)"


# ---------- diffraction ----------

def knife_edge_loss(v: float) -> float:
    """ITU-R P.526 eq. 31: J(v) = 6.9 + 20 log10(sqrt((v-0.1)^2 + 1) + v - 0.1), v > -0.78."""
    if v <= -0.78:
        return 0.0
    return 6.9 + 20 * math.log10(math.sqrt((v - 0.1) ** 2 + 1) + v - 0.1)


def fresnel_v(h_m: float, d1_m: float, d2_m: float, lam_m: float) -> float:
    return h_m * math.sqrt(2 * (d1_m + d2_m) / (lam_m * d1_m * d2_m))


def knife_edge(f_hz: float, d1_m: float, d2_m: float, h_m: float) -> dict[str, Any]:
    lam = C0 / f_hz
    v = fresnel_v(h_m, d1_m, d2_m, lam)
    return {"v": v, "loss_db": knife_edge_loss(v),
            "fresnel_radius_m": math.sqrt(lam * d1_m * d2_m / (d1_m + d2_m))}


# ---------- terrain ----------

def great_circle_points(lat1: float, lon1: float, lat2: float, lon2: float,
                        n: int) -> list[tuple[float, float, float]]:
    """n points (inclusive) along the great circle; returns [(lat, lon, dist_m)]."""
    p1, l1, p2, l2 = map(math.radians, (lat1, lon1, lat2, lon2))
    d = 2 * math.asin(math.sqrt(math.sin((p2 - p1) / 2) ** 2
                                + math.cos(p1) * math.cos(p2) * math.sin((l2 - l1) / 2) ** 2))
    out = []
    for i in range(n):
        f = i / (n - 1)
        if d == 0:
            out.append((lat1, lon1, 0.0))
            continue
        a = math.sin((1 - f) * d) / math.sin(d)
        b = math.sin(f * d) / math.sin(d)
        x = a * math.cos(p1) * math.cos(l1) + b * math.cos(p2) * math.cos(l2)
        y = a * math.cos(p1) * math.sin(l1) + b * math.cos(p2) * math.sin(l2)
        z = a * math.sin(p1) + b * math.sin(p2)
        out.append((math.degrees(math.atan2(z, math.hypot(x, y))),
                    math.degrees(math.atan2(y, x)), f * d * EARTH_R_M))
    return out


def path_length_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return great_circle_points(lat1, lon1, lat2, lon2, 2)[-1][2]


def sample_count(length_m: float, spacing_m: float = PROFILE_SPACING_M,
                 max_points: int = PROFILE_MAX_POINTS) -> int:
    """Points needed for the requested spacing, at least 3 and at most max_points."""
    if not (math.isfinite(spacing_m) and spacing_m > 0):
        raise ValueError("sample spacing must be a positive number")
    if not 3 <= max_points <= PROFILE_MAX_POINTS:
        raise ValueError(f"max points must be 3 to {PROFILE_MAX_POINTS} (the public API allows "
                         "1000 requests a day); split longer paths or use --csv")
    if not (math.isfinite(length_m) and length_m > 0):
        raise ValueError("path length must be a positive number")
    return max(3, min(max_points, math.ceil(length_m / spacing_m) + 1))


def _fetch_batch(pts: Sequence[tuple[float, float, float]], dataset: str) -> list[float]:
    locs = "|".join(f"{la:.6f},{lo:.6f}" for la, lo, _ in pts)
    url = TOPO_URL.format(
        dataset=urllib.parse.quote(dataset), locs=urllib.parse.quote(locs, safe=",|.")
    )
    req = urllib.request.Request(url, headers={"User-Agent": "rf-engineering-skill"})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
        body = resp.read(TOPO_MAX_RESPONSE_BYTES + 1)
    if len(body) > TOPO_MAX_RESPONSE_BYTES:
        raise ValueError("elevation service response is too large")
    return parse_elevations(json.loads(body), len(pts))


def _clean(text: object) -> str:
    """Upstream text for an error message: printable characters only, truncated."""
    s = "".join(ch for ch in str(text) if ch.isprintable())
    return s[:SERVICE_ERROR_MAX_CHARS]


def parse_elevations(data: Any, expected: int) -> list[float]:
    """Validate an OpenTopoData response and return its elevations in order."""
    if not isinstance(data, dict):
        raise ValueError("elevation service returned an unexpected response")
    if data.get("status") != "OK":
        raise ValueError("elevation service error: "
                         + _clean(data.get("error", data.get("status"))))
    results = data.get("results")
    if not isinstance(results, list) or not all(isinstance(r, dict) for r in results):
        raise ValueError("elevation service returned an unexpected response")
    if len(results) != expected:
        raise ValueError(f"elevation service returned {len(results)} of {expected} points")
    elev = [r.get("elevation") for r in results]
    if any(e is None for e in elev):
        raise ValueError("elevation service returned gaps (sea or outside dataset)")
    if not all(isinstance(e, int | float) and math.isfinite(e) for e in elev):
        raise ValueError("elevation service returned a non-numeric height")
    return [float(e) for e in elev]


def fetch_profile(lat1: float, lon1: float, lat2: float, lon2: float,
                  spacing_m: float = PROFILE_SPACING_M, max_points: int = PROFILE_MAX_POINTS,
                  dataset: str = "srtm30m",
                  pause: Callable[[float], None] = time.sleep) -> list[tuple[float, float]]:
    """Heights every spacing_m along the great circle, in batches the public API accepts.

    OpenTopoData's public API takes 100 locations per request and one request per second,
    so a 1000-point profile takes about 10 s.
    """
    for lat, lon in ((lat1, lon1), (lat2, lon2)):
        if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90
                and -180 <= lon <= 180):
            raise ValueError("coordinates must be latitude -90..90 and longitude -180..180")
    n = sample_count(path_length_m(lat1, lon1, lat2, lon2), spacing_m, max_points)
    pts = great_circle_points(lat1, lon1, lat2, lon2, n)
    elev: list[float] = []
    for start in range(0, n, TOPO_MAX_POINTS):
        if start:
            pause(TOPO_REQUEST_GAP_S)
        elev.extend(_fetch_batch(pts[start:start + TOPO_MAX_POINTS], dataset))
    return [(d, e) for (_, _, d), e in zip(pts, elev, strict=True)]


def load_profile_csv(path: str) -> list[tuple[float, float]]:
    """Rows of distance_m,elevation_m (a header or # comments are skipped), sorted by distance."""
    rows = []
    with open(path, newline="", encoding="utf-8") as fh:
        for line_no, row in enumerate(csv.reader(fh), start=1):
            if not row or row[0].strip().lower().startswith(("d", "#")):
                continue
            try:
                d, e = float(row[0]), float(row[1])
            except (IndexError, ValueError):
                raise ValueError(f"{path} line {line_no}: expected distance_m,elevation_m"
                                 ) from None
            if not (math.isfinite(d) and math.isfinite(e)):
                raise ValueError(f"{path} line {line_no}: values must be finite numbers")
            rows.append((d, e))
    if len(rows) < 3:
        raise ValueError("profile needs at least 3 points (distance_m, elevation_m)")
    rows.sort()
    for (d0, _), (d1, _) in pairwise(rows):
        if d1 == d0:
            raise ValueError(f"{path}: two rows at distance {d0:g} m")
    return rows


def _clearance_points(profile: Sequence[tuple[float, float]], lam: float, h_tx_m: float,
                      h_rx_m: float, k: float, clutter_m: float) -> list[dict[str, float]]:
    total = profile[-1][0] - profile[0][0]
    d0 = profile[0][0]
    re = k * EARTH_R_M
    y_tx = profile[0][1] + h_tx_m
    y_rx = profile[-1][1] + h_rx_m
    pts = []
    for d, e in profile[1:-1]:
        x = d - d0
        ground = e + x * (total - x) / (2 * re) + clutter_m
        los = y_tx + (y_rx - y_tx) * x / total
        r1 = math.sqrt(lam * x * (total - x) / total)
        pts.append({"d_m": x, "terrain_m": e, "effective_m": ground, "los_m": los,
                    "clearance_m": los - ground, "f1_m": r1,
                    "clearance_f1": (los - ground) / r1})
    return pts


def analyze_profile(profile: Sequence[tuple[float, float]], f_hz: float, h_tx_m: float,
                    h_rx_m: float, k: float = 4 / 3, clutter_m: float = 0.0,
                    k_min: float | None = K_MIN_DEFAULT, pol: str = "v",
                    sea_fraction: float = 0.0) -> dict[str, Any]:
    """LOS and first-Fresnel clearance plus terrain diffraction over a profile.

    profile = [(distance_m, elevation_m)] including both ends; antenna heights are above
    ground. The headline loss is delta-Bullington; Deygout (3 edges) is given alongside.
    """
    if len(profile) < 3:
        raise ValueError("profile needs at least 3 points (distance_m, elevation_m)")
    if min(h_tx_m, h_rx_m) <= 0:
        raise ValueError("antenna heights above ground must be positive")
    if any(b[0] <= a[0] for a, b in pairwise(profile)):
        raise ValueError("profile distances must increase strictly")
    if not all(math.isfinite(d) and math.isfinite(e) for d, e in profile):
        raise ValueError("profile values must be finite numbers")
    lam = C0 / f_hz
    total = profile[-1][0] - profile[0][0]
    d_km = [d / 1e3 for d, _ in profile]
    h_m = [e for _, e in profile]

    def at(kk: float) -> tuple[list[dict[str, float]], dict[str, float], dict[str, Any], float]:
        pts = _clearance_points(profile, lam, h_tx_m, h_rx_m, kk, clutter_m)
        worst = min(pts, key=lambda p: p["clearance_f1"])
        db = delta_bullington(d_km, h_m, h_tx_m, h_rx_m, f_hz / 1e9, kk * EARTH_R_M / 1e3,
                              clutter_m, pol, sea_fraction)
        dey = deygout([(p["d_m"], p["effective_m"]) for p in pts], 0.0, profile[0][1] + h_tx_m,
                      total, profile[-1][1] + h_rx_m, lam)
        return pts, worst, db, dey

    pts, worst, db, dey = at(k)
    fspl = 20 * math.log10(4 * math.pi * total / lam)
    out: dict[str, Any] = {
        "path_km": total / 1e3, "samples": len(profile),
        "sample_spacing_m": total / (len(profile) - 1), "k_factor": k, "lambda_m": lam,
        "worst_point_km": worst["d_m"] / 1e3, "worst_clearance_m": worst["clearance_m"],
        "worst_clearance_pct_F1": 100 * worst["clearance_f1"],
        "line_of_sight": worst["clearance_m"] > 0,
        "meets_60pct_F1": worst["clearance_f1"] >= 0.6,
        "diffraction_method": DIFFRACTION_METHOD,
        "diffraction_loss_db": db["Ld_db"], "fspl_db": fspl,
        "total_path_loss_db": fspl + db["Ld_db"],
        "bullington_terrain_db": db["Lbulla_db"], "spherical_earth_db": db["Ldsph_db"],
        "deygout_loss_db": dey,
    }
    if k_min is not None:
        _, worst_min, db_min, dey_min = at(k_min)
        out.update({"k_min": k_min, "worst_clearance_pct_F1_at_k_min":
                    100 * worst_min["clearance_f1"],
                    "worst_point_km_at_k_min": worst_min["d_m"] / 1e3,
                    "line_of_sight_at_k_min": worst_min["clearance_m"] > 0,
                    "diffraction_loss_db_at_k_min": db_min["Ld_db"],
                    "deygout_loss_db_at_k_min": dey_min})
    if db["Ld_db"] > DEEP_SHADOW_DB:
        out["diffraction_note"] = (f"over {DEEP_SHADOW_DB:.0f} dB of diffraction: the path is "
                                   "deep in shadow and the figure is an extrapolation; treat "
                                   "it as blocked")
    if out["sample_spacing_m"] > COARSE_SPACING_M:
        out["spacing_note"] = (f"samples are {out['sample_spacing_m']:.0f} m apart; ridges "
                               "narrower than that can be missed (refetch with --spacing 90m)")
    out["points"] = pts
    return out


def deygout(pts: Sequence[tuple[float, float]], xa: float, ya: float, xb: float, yb: float,
            lam: float, depth: int = 0, max_depth: int = 2) -> float:
    """Deygout multiple knife-edge: main edge, then up to one subsidiary edge each side."""
    best, best_v = None, -0.78
    for x, h in pts:
        if not xa < x < xb:
            continue
        los = ya + (yb - ya) * (x - xa) / (xb - xa)
        v = fresnel_v(h - los, x - xa, xb - x, lam)
        if v > best_v:
            best, best_v = (x, h), v
    if best is None:
        return 0.0
    loss = knife_edge_loss(best_v)
    if depth < max_depth:
        loss += deygout(pts, xa, ya, best[0], best[1], lam, depth + 1, max_depth)
        loss += deygout(pts, best[0], best[1], xb, yb, lam, depth + 1, max_depth)
    return loss


# ---------- ITU-R rain and gas ----------

def _itur() -> tuple[Any, Any, Any]:
    try:
        import itur  # noqa: F401
        from itur.models import itu676, itu837, itu838
    except ImportError as exc:
        raise ValueError("this needs ITU-Rpy: pip install itur "
                         "(or pass --k/--alpha and --r001 yourself)") from exc
    return itu676, itu837, itu838


def rain_link(f_ghz: float, d_km: float, p_pct: float = 0.01, r001: float | None = None,
              lat: float | None = None, lon: float | None = None, pol: str = "v",
              k: float | None = None, alpha: float | None = None) -> dict[str, Any]:
    """ITU-R P.530-17 sec. 2.4.1 rain attenuation exceeded p % of an average year."""
    if k is None or alpha is None:
        _, _, i838 = _itur()
        tau = 90 if pol == "v" else 0
        k, alpha = (float(x) for x in i838.rain_specific_attenuation_coefficients(f_ghz, 0, tau))
    if r001 is None:
        if lat is None or lon is None:
            raise ValueError("give --r001 (mm/h) or --lat/--lon for the P.837 map")
        _, i837, _ = _itur()
        r001 = float(i837.rainfall_rate(lat, lon, 0.01).value)
    gamma = k * r001 ** alpha
    r = 1 / (0.477 * d_km ** 0.633 * r001 ** (0.073 * alpha) * f_ghz ** 0.123
             - 10.579 * (1 - math.exp(-0.024 * d_km)))
    r = min(r, 2.5)
    a001 = gamma * d_km * r
    c0 = 0.12 + 0.4 * math.log10((f_ghz / 10) ** 0.8) if f_ghz >= 10 else 0.12
    c1 = 0.07 ** c0 * 0.12 ** (1 - c0)
    c2 = 0.855 * c0 + 0.546 * (1 - c0)
    c3 = 0.139 * c0 + 0.043 * (1 - c0)
    ap = a001 * c1 * p_pct ** -(c2 + c3 * math.log10(p_pct))
    out: dict[str, Any] = {"R001_mm_h": r001, "k": k, "alpha": alpha, "gamma_dB_km": gamma,
                           "distance_factor_r": r, "A001_db": a001, "p_pct": p_pct, "A_p_db": ap,
                           "availability_pct": 100 - p_pct}
    if not 0.001 <= p_pct <= 1:
        out["warning"] = "P.530 scaling is defined for 0.001 % <= p <= 1 %"
    return out


def gas_link(f_ghz: float, d_km: float, rho_g_m3: float = 7.5, p_hpa: float = 1013.25,
             t_k: float = 288.15) -> dict[str, Any]:
    """ITU-R P.676 Annex 1 line-by-line specific attenuation over a horizontal path."""
    i676, _, _ = _itur()
    a = i676.gaseous_attenuation_terrestrial_path(d_km, f_ghz, 0, rho_g_m3, p_hpa, t_k, "exact")
    total = float(getattr(a, "value", a))
    return {"gas_loss_db": total, "dB_per_km": total / d_km, "rho_g_m3": rho_g_m3,
            "pressure_hPa": p_hpa, "temp_K": t_k}


# ---------- CLI ----------

def register(sp: SubParsers) -> None:
    a = sp.add_parser("knife", help="single knife-edge diffraction loss (P.526)")
    a.add_argument("f", type=freq)
    a.add_argument("d1", type=dist)
    a.add_argument("d2", type=dist)
    a.add_argument("h", type=dist, help="edge height above the LOS line (negative = below)")
    a.set_defaults(func=lambda x: knife_edge(x.f, x.d1, x.d2, x.h))

    a = sp.add_parser("profile",
                      help="terrain path: clearance at k and k_min, delta-Bullington loss")
    a.add_argument("f", type=freq)
    profile_args(a)
    a.add_argument("--points", action="store_true", help="include every sample in output")
    a.set_defaults(func=_profile_cmd)

    a = sp.add_parser("rain", help="rain fade for a terrestrial link (P.530 / P.838 / P.837)")
    a.add_argument("f", type=freq)
    a.add_argument("d", type=dist)
    a.add_argument("--p", type=float, default=0.01, help="time %% exceeded (0.01 = 99.99 %%)")
    a.add_argument("--r001", type=float, help="rain rate exceeded 0.01 %% (mm/h)")
    a.add_argument("--lat", type=float)
    a.add_argument("--lon", type=float)
    a.add_argument("--pol", choices=["h", "v"], default="v")
    a.add_argument("--k", type=float)
    a.add_argument("--alpha", type=float)
    a.set_defaults(func=lambda x: rain_link(x.f / 1e9, x.d / 1e3, x.p, x.r001, x.lat, x.lon,
                                            x.pol, x.k, x.alpha))

    a = sp.add_parser("gas", help="oxygen + water vapour loss on a path (P.676)")
    a.add_argument("f", type=freq)
    a.add_argument("d", type=dist)
    a.add_argument("--rho", type=float, default=7.5, help="water vapour g/m^3")
    a.add_argument("--p", type=float, default=1013.25, help="pressure hPa")
    a.add_argument("--t", type=float, default=288.15, help="temperature K")
    a.set_defaults(func=lambda x: gas_link(x.f / 1e9, x.d / 1e3, x.rho, x.p, x.t))


def profile_args(a: argparse.ArgumentParser, heights: bool = True,
                 csv_flag: str = "--csv") -> None:
    """Profile source and terrain options, shared by `profile` and `budget --profile`."""
    src = a.add_mutually_exclusive_group()
    src.add_argument(csv_flag, dest="csv",
                     help="profile CSV: distance_m,elevation_m (TX end first)")
    src.add_argument("--fetch", nargs=4, type=float, metavar=("LAT1", "LON1", "LAT2", "LON2"),
                     help="download SRTM heights from opentopodata.org (sends coordinates)")
    a.add_argument("--spacing", type=dist, default=PROFILE_SPACING_M,
                   help="fetch sample spacing (default 90 m)")
    a.add_argument("--max-points", type=int, default=PROFILE_MAX_POINTS,
                   help="fetch at most this many samples (100 per request, 1 request/s)")
    a.add_argument("--save", help="write the fetched profile to CSV")
    if heights:
        a.add_argument("--htx", type=dist, required=True, help="TX antenna height above ground")
        a.add_argument("--hrx", type=dist, required=True, help="RX antenna height above ground")
        a.add_argument("--k", type=float, default=4 / 3)
        a.add_argument("--kmin", type=float, default=K_MIN_DEFAULT,
                       help="worst-case k for the second clearance check (default 2/3)")
        a.add_argument("--pol", choices=["h", "v"], default="v")
    a.add_argument("--clutter", type=dist, default=0.0, help="trees/buildings added to terrain")
    a.add_argument("--sea", type=float, default=0.0,
                   help="fraction of the path over sea (spherical-earth term only)")


def load_profile_arg(x: argparse.Namespace) -> list[tuple[float, float]] | None:
    """The profile from the CSV option or --fetch (saving with --save), or None if neither."""
    if x.save and not x.fetch:
        raise ValueError("--save stores a fetched profile; it needs --fetch")
    if x.save and not x.save.lower().endswith(".csv"):
        raise ValueError("--save writes a profile CSV; give a path ending in .csv")
    if x.csv:
        return load_profile_csv(x.csv)
    if not x.fetch:
        return None
    lat1, lon1, lat2, lon2 = x.fetch
    prof = fetch_profile(lat1, lon1, lat2, lon2, spacing_m=x.spacing, max_points=x.max_points)
    if x.save:
        with open(x.save, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([("distance_m", "elevation_m"), *prof])
    return prof


def _profile_cmd(x: argparse.Namespace) -> dict[str, Any]:
    prof = load_profile_arg(x)
    if prof is None:
        raise ValueError("give --csv FILE or --fetch LAT1 LON1 LAT2 LON2")
    out = analyze_profile(prof, x.f, x.htx, x.hrx, x.k, x.clutter, x.kmin,
                          x.pol, x.sea)
    if not x.points:
        out.pop("points")
    return out
