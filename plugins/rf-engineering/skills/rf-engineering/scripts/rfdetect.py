"""Detection range: required SNR (Albersheim, Shnidman, exact Swerling 1), radar range per RCS
with optional ground multipath (propagation factor F^4), and passive RF detection of an emitter.

Formulas and sources are in references/link-budget.md. Generic textbook engineering only.
"""
import argparse
import math
from typing import Any

from rfargs import dist, freq, qty
from rfcomms import radar
from rfcore import C0
from rflink import (
    LOBING_NOTE,
    SCAN_MIN_M,
    ground_args,
    max_range,
    reflection,
    scan_range,
    sensitivity,
)
from rfprop import radio_horizon

Result = dict[str, Any]
TARGETS = ("steady", "swerling0", "swerling1", "swerling2", "swerling3", "swerling4")
MULTIPATH_SCAN_SPAN = 2.05  # F <= 2, so range is never more than twice free space
MAX_ELEVATION_DEG = 10.0  # coverage is judged below this elevation; overhead nulls ignored


# ---------- required SNR ----------

def albersheim_snr(pd: float, pfa: float, n: int = 1) -> float:
    """Per-pulse SNR (dB) for a steady target with N noncoherently integrated pulses."""
    a = math.log(0.62 / pfa)
    b = math.log(pd / (1 - pd))
    return -5 * math.log10(n) + (6.2 + 4.54 / math.sqrt(n + 0.44)) * math.log10(
        a + 0.12 * a * b + 1.7 * b)


def swerling1_snr(pd: float, pfa: float) -> float:
    """Exact single-pulse SNR (dB), Swerling 1 (Rayleigh) target: Pd = Pfa^(1/(1+SNR))."""
    return 10 * math.log10(math.log(pfa) / math.log(pd) - 1)


def shnidman_snr(pd: float, pfa: float, n: int = 1, case: int = 0) -> float:
    """Per-pulse SNR (dB), Swerling 0-4, N noncoherent pulses (Shnidman 2002 closed form)."""
    k_fluct = {0: math.inf, 1: 1, 2: n, 3: 2, 4: 2 * n}[case]
    alpha = 0.0 if n < 40 else 0.25
    eta = (math.sqrt(-0.8 * math.log(4 * pfa * (1 - pfa)))
           + math.copysign(1, pd - 0.5) * math.sqrt(-0.8 * math.log(4 * pd * (1 - pd))))
    x_inf = eta * (eta + 2 * math.sqrt(n / 2 + alpha - 0.25))
    if math.isinf(k_fluct):
        c = 1.0
    else:
        c1 = (((17.7006 * pd - 18.4496) * pd + 14.5339) * pd - 3.525) / k_fluct
        c2 = (math.exp(27.31 * pd - 25.14)
              + (pd - 0.8) * (0.7 * math.log(1e-5 / pfa) + (2 * n - 20) / 80)) / k_fluct
        c = 10 ** ((c1 if pd <= 0.872 else c1 + c2) / 10)
    return 10 * math.log10(c * x_inf / n)


def required_snr(pd: float, pfa: float, n: int = 1,
                 target: str = "steady") -> tuple[float, str, list[str]]:
    if not (0 < pd < 1 and 0 < pfa < 1 and pd > pfa):
        raise ValueError("need 0 < Pfa < Pd < 1")
    if n < 1:
        raise ValueError("pulse counts must be >= 1")
    if target not in TARGETS:
        raise ValueError(f"target must be one of {', '.join(TARGETS)}")
    warnings: list[str] = []
    if target == "steady":
        if not (1e-7 <= pfa <= 1e-3 and 0.1 <= pd <= 0.9 and n <= 8096):
            warnings.append("Albersheim is fitted for Pfa 1e-7..1e-3, Pd 0.1..0.9, N 1..8096")
        return albersheim_snr(pd, pfa, n), "Albersheim (Swerling 0)", warnings
    if target == "swerling1" and n == 1:
        return swerling1_snr(pd, pfa), "Swerling 1 exact, single pulse", warnings
    if not (1e-9 <= pfa <= 1e-3 and 0.1 <= pd <= 0.99 and n <= 100):
        warnings.append("Shnidman is fitted for Pfa 1e-9..1e-3, Pd 0.1..0.99, N 1..100")
    case = int(target[-1])
    return shnidman_snr(pd, pfa, n, case), f"Shnidman (Swerling {case})", warnings


# ---------- radar ----------

def lobe_angles(f_hz: float, h_radar_m: float) -> Result:
    """Flat-earth lobing (gamma = -1): peaks at sin e = (2n-1) lam / 4h, nulls at n lam / 2h."""
    lam = C0 / f_hz
    return {"first_lobe_peak_deg": math.degrees(math.asin(min(1.0, lam / (4 * h_radar_m)))),
            "first_null_above_horizon_deg": math.degrees(
                math.asin(min(1.0, lam / (2 * h_radar_m))))}


def detect_radar(pt_w: float, g_dbi: float, f_hz: float, rcs_list: list[float], bw_hz: float,
                 nf_db: float, losses_db: float = 0.0, pd: float = 0.9, pfa: float = 1e-6,
                 n_coh: int = 1, n_noncoh: int = 1, target: str = "steady",
                 h_radar_m: float | None = None, h_target_m: float | None = None,
                 k: float = 4 / 3, multipath: bool = False, ground: str = "average",
                 pol: str = "v", earth: str = "curved",
                 max_elev_deg: float = MAX_ELEVATION_DEG, rough_m: float = 0.0) -> Result:
    """Detection range per RCS, capped by the radar horizon; optional two-way ground multipath.

    Multipath coverage is scanned outward from the range where the target sits max_elev_deg
    above the radar, so lobing nulls almost overhead (outside a surveillance beam) do not end it.
    """
    if n_coh < 1 or n_noncoh < 1:
        raise ValueError("pulse counts must be >= 1")
    if any(r <= 0 for r in rcs_list):
        raise ValueError("RCS must be > 0 m^2")
    heights = ((h_radar_m, h_target_m) if h_radar_m is not None and h_target_m is not None
               else None)
    if multipath and heights is None:
        raise ValueError("multipath needs the radar and target heights")
    snr, basis, warnings = required_snr(pd, pfa, n_noncoh, target)
    hz = radio_horizon(*heights, k)["max_los_km"] if heights is not None else None
    rows = []
    lobing_note = None
    for rcs in rcs_list:
        r0 = radar(pt_w, g_dbi, f_hz, rcs, bw_hz, nf_db, snr, losses_db,
                   n_pulses=n_coh)["max_range_km"] * 1e3
        row: Result = {"rcs_m2": rcs, "rcs_dBsm": 10 * math.log10(rcs),
                       "free_space_range_km": r0 / 1e3}
        if multipath and heights is not None:
            hr, ht = heights
            # two-way: SNR(R) = SNR_req * (R0 F(R) / R)^4, so it closes while R <= R0 F(R)
            def closes(d: float, r0: float = r0, hr: float = hr, ht: float = ht) -> bool:
                r = reflection(d, f_hz, hr, ht, ground, pol, earth, k, rough_m)
                return r["d_direct_m"] <= r0 * r["factor"]  # slant range vs R0 F
            r_min = max(SCAN_MIN_M, abs(ht - hr)
                        / math.tan(math.radians(max_elev_deg)))
            mp = scan_range(closes, upper_m=max(MULTIPATH_SCAN_SPAN * r0, 2 * r_min),
                            lower_m=r_min)
            row["multipath_range_km"] = mp["max_range_m"] / 1e3
            if "last_lobe_m" in mp:
                row["multipath_last_lobe_km"] = mp["last_lobe_m"] / 1e3
                if rough_m == 0:
                    lobing_note = LOBING_NOTE
        if hz is not None:
            best = row.get("multipath_range_km", r0 / 1e3)
            row["detection_range_km"] = min(best, hz)
            row["horizon_limited"] = best > hz
        rows.append(row)
    out: Result = {"required_snr_db": snr, "detection_model": basis, "pd": pd, "pfa": pfa,
                   "coherent_pulses": n_coh, "noncoherent_pulses": n_noncoh, "ranges": rows}
    if hz is not None:
        out["radar_horizon_km"] = hz
    if multipath and heights is not None:
        if lobing_note:
            out["lobing_note"] = lobing_note
        out.update({"multipath": f"{earth} earth, {ground} ground, {pol}-pol, "
                                 f"rough {rough_m:g} m",
                    "coverage_checked_below_elevation_deg": max_elev_deg,
                    **lobe_angles(f_hz, heights[0])})
        warnings.append("multipath assumes equal antenna gain on the direct and reflected rays "
                        "and a smooth surface; rough ground and narrow beams weaken the lobing")
    warnings.append("clutter, terrain masking and target aspect usually shorten these ranges "
                    "for low-flying targets")
    out["warnings"] = warnings
    return out


# ---------- passive RF ----------

def detect_rf(emitter_eirp_dbm: float, f_hz: float, bw_hz: float, nf_db: float,
              snr_db: float = 10.0, g_sensor: float = 0.0, l_sensor: float = 0.0,
              l_misc: float = 0.0, h_sensor_m: float | None = None,
              h_target_m: float | None = None, ground: str = "average", pol: str = "v",
              k: float = 4 / 3, earth: str = "curved", rough_m: float = 0.0) -> Result:
    """Range at which a passive receiver hears an emitter (control link, video, telemetry)."""
    s = sensitivity(bw_hz, nf_db, snr_db)
    allowed = emitter_eirp_dbm + g_sensor - l_sensor - l_misc - s["sensitivity_dBm"]
    out: Result = {**s, "allowed_path_loss_db": allowed,
                   "free_space_range_km": max_range(allowed, f_hz)["max_range_m"] / 1e3}
    if h_sensor_m is not None and h_target_m is not None:
        tr = max_range(allowed, f_hz, "tworay", h_sensor_m, h_target_m, ground, pol, earth, k,
                       rough_m)
        hz = radio_horizon(h_sensor_m, h_target_m, k)["max_los_km"]
        out.update({"two_ray_range_km": tr["max_range_m"] / 1e3, "radio_horizon_km": hz,
                    "detection_range_km": min(tr["max_range_m"] / 1e3, hz)})
        if "last_lobe_m" in tr:
            out["last_lobe_km"] = tr["last_lobe_m"] / 1e3
            if rough_m == 0:
                out["lobing_note"] = LOBING_NOTE
    out["note"] = ("emitter EIRP and duty cycle vary by model and mode; a hopping or bursty "
                   "signal needs the sensor bandwidth and dwell to match it")
    return out


# ---------- CLI ----------

def register(sp: Any) -> None:
    a = sp.add_parser("detect-radar", help="radar detection range vs RCS (Pd/Pfa based)")
    a.add_argument("--pt", type=qty, required=True, help="peak power W")
    a.add_argument("--g", type=float, required=True, help="antenna gain dBi")
    a.add_argument("--f", type=freq, required=True)
    a.add_argument("--rcs", type=float, nargs="+", required=True, help="m^2, one or more")
    a.add_argument("--bw", type=freq, required=True)
    a.add_argument("--nf", type=float, required=True)
    a.add_argument("--losses", type=float, default=0.0)
    a.add_argument("--pd", type=float, default=0.9)
    a.add_argument("--pfa", type=float, default=1e-6)
    a.add_argument("--pulses", type=int, default=1, help="coherently integrated pulses")
    a.add_argument("--noncoh", type=int, default=1, help="noncoherently integrated pulses")
    a.add_argument("--target", default="steady", choices=list(TARGETS))
    a.add_argument("--hradar", type=dist)
    a.add_argument("--htarget", type=dist)
    a.add_argument("--k", type=float, default=4 / 3)
    a.add_argument("--multipath", action="store_true", help="two-way ground reflection (F^4)")
    a.add_argument("--max-elev", type=float, default=MAX_ELEVATION_DEG,
                   help="judge multipath coverage below this target elevation, deg")
    ground_args(a)

    def run(x: argparse.Namespace) -> Result:
        return detect_radar(x.pt, x.g, x.f, x.rcs, x.bw, x.nf, x.losses, x.pd, x.pfa,
                            x.pulses, x.noncoh, x.target, x.hradar, x.htarget, x.k,
                            x.multipath, x.ground, x.pol, x.earth, x.max_elev, x.rough)
    a.set_defaults(func=run)

    a = sp.add_parser("detect-rf", help="passive RF detection range of an emitter")
    a.add_argument("--eirp", type=float, required=True, help="emitter EIRP dBm")
    a.add_argument("--f", type=freq, required=True)
    a.add_argument("--bw", type=freq, required=True, help="sensor detection bandwidth")
    a.add_argument("--nf", type=float, required=True)
    a.add_argument("--snr", type=float, default=10.0)
    a.add_argument("--g", type=float, default=0.0, help="sensor antenna gain dBi")
    a.add_argument("--l", type=float, default=0.0, help="sensor feeder loss dB")
    a.add_argument("--lmisc", type=float, default=0.0)
    a.add_argument("--hsensor", type=dist)
    a.add_argument("--htarget", type=dist)
    ground_args(a)
    a.add_argument("--k", type=float, default=4 / 3)
    a.set_defaults(func=lambda x: detect_rf(
        x.eirp, x.f, x.bw, x.nf, x.snr, x.g, x.l, x.lmisc, x.hsensor, x.htarget, x.ground,
        x.pol, x.k, x.earth, x.rough))
