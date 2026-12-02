"""Link budgets: EIRP, sensitivity, Rayleigh/Rician fade margin, two-ray path loss over real and
curved ground, Fresnel clearance at an obstacle, rain fade, and max-range solving.

Detection range (radar and passive RF) lives in rfdetect.py. Formulas and sources are in
references/link-budget.md. Everything here is generic textbook engineering.
"""
import argparse
import cmath
import math
from typing import Any

from rfargs import dist, freq
from rfcore import C0, T0, dbm_to_w, noise_floor
from rfpath import (
    K_MIN_DEFAULT,
    analyze_profile,
    knife_edge_loss,
    load_profile_arg,
    profile_args,
    rain_link,
)
from rfprop import EARTH_R_KM, fspl, radio_horizon

# Typical ground constants (relative permittivity, conductivity S/m) after ITU-R P.527 curves
# at VHF/UHF. They vary with frequency and moisture; "pec" is the ideal reflector (gamma = -1).
GROUNDS = {"pec": None, "sea": (70.0, 5.0), "fresh-water": (80.0, 3e-3),
           "wet": (30.0, 1e-2), "average": (15.0, 1e-3), "dry": (3.0, 1e-4)}
EARTHS = ("curved", "flat")
SCAN_POINTS = 4000
SCAN_MIN_M = 1.0
SCAN_MAX_M = 2e6
RICIAN_K_MAX_DB = 30.0
RICIAN_MARGIN_MAX_DB = 120.0
RAIN_P_MIN, RAIN_P_MAX = 0.001, 1.0  # P.530 scaling range, percent of time
PROFILE_LENGTH_TOL = 0.01  # --d may differ from the profile length by 1 %
TERRAIN_KEYS = ("diffraction_method", "diffraction_loss_db", "deygout_loss_db",
                "worst_clearance_pct_F1", "worst_point_km", "line_of_sight", "meets_60pct_F1",
                "worst_clearance_pct_F1_at_k_min", "line_of_sight_at_k_min",
                "diffraction_loss_db_at_k_min", "deygout_loss_db_at_k_min", "samples",
                "spacing_note", "diffraction_note")
# Above about this gain the beam (HPBW roughly < 20 deg) discriminates against the ground ray,
# which two-ray assumes arrives with full antenna gain.
NARROW_BEAM_GAIN_DBI = 20.0
LOBING_NOTE = ("nulls assume smooth ground; real terrain fills them, so pass --rough "
               "(RMS height) for a realistic continuous range")

Result = dict[str, Any]


# ---------- powers ----------

def eirp(p_tx_dbm: float, g_tx_dbi: float = 0.0, l_tx_db: float = 0.0) -> Result:
    e = p_tx_dbm - l_tx_db + g_tx_dbi
    return {"eirp_dBm": e, "eirp_dBW": e - 30, "eirp_W": dbm_to_w(e), "erp_dBm": e - 2.15,
            "erp_W": dbm_to_w(e - 2.15)}


def sensitivity(bw_hz: float, nf_db: float, snr_db: float, temp_k: float = T0) -> Result:
    """Sensitivity = kTB + NF + required SNR (all in dB)."""
    n = noise_floor(bw_hz, nf_db, temp_k, snr_db)
    return {"noise_floor_dBm": n["noise_floor_dBm"], "sensitivity_dBm": n["sensitivity_dBm"],
            "kTB_dBm": n["kTB_dBm"]}


# ---------- fading ----------

def rayleigh_fade_margin(reliability: float) -> float:
    """Margin so a Rayleigh-faded signal stays above threshold `reliability` of the time.

    P(r^2 < mean / F) = 1 - exp(-1/F)  ->  F = -1 / ln(reliability).
    """
    if not 0 < reliability < 1:
        raise ValueError("reliability must be between 0 and 1 (e.g. 0.99)")
    return -10 * math.log10(-math.log(reliability))


def rayleigh_reliability(margin_db: float) -> float:
    return math.exp(-10 ** (-margin_db / 10))


def _ncx2_cdf_2dof(lam: float, x: float) -> float:
    """CDF of a noncentral chi-square with 2 degrees of freedom (Poisson-mixture series)."""
    if x <= 0:
        return 0.0
    y = x / 2
    half = lam / 2
    stop = int(half + 12 * math.sqrt(half + 1) + 60)
    log_term = -y  # log of e^-y y^j / j!, j = 0
    upper = 0.0  # e^-y sum_{m<=j} y^m/m! = regularized upper gamma Q(j+1, y)
    total = 0.0
    for j in range(stop + 1):
        upper += math.exp(log_term)
        log_w = -half + (j * math.log(half) if half > 0 else 0.0) - math.lgamma(j + 1)
        if half == 0 and j > 0:
            break
        total += math.exp(log_w) * max(0.0, 1.0 - upper)
        log_term += math.log(y) - math.log(j + 1)
    return min(1.0, total)


def marcum_q1(a: float, b: float) -> float:
    """First-order Marcum Q function Q1(a, b) = P(noncentral chi2_2(a^2) > b^2).

    Computed as 1 - CDF, so it is accurate to about 1e-13 absolute: fine for outage work, not
    for deep upper tails (e.g. Q1(40, 60) ~ 1e-89 comes back as ~1e-13).
    """
    return 1.0 - _ncx2_cdf_2dof(a * a, b * b)


def rician_outage(k_lin: float, margin_db: float) -> float:
    """P(received power < mean power / margin) for a Rician channel with K = LOS/scatter."""
    if margin_db == -math.inf:
        return 1.0  # no signal at all (e.g. beyond the horizon)
    f = 10 ** (margin_db / 10)
    if f == 0:
        return 1.0
    return _ncx2_cdf_2dof(2 * k_lin, 2 * (k_lin + 1) / f)


def rician_fade_margin(reliability: float, k_db: float) -> float:
    if not 0 < reliability < 1:
        raise ValueError("reliability must be between 0 and 1 (e.g. 0.99)")
    if k_db > RICIAN_K_MAX_DB:
        raise ValueError(f"K above {RICIAN_K_MAX_DB:.0f} dB is effectively unfaded")
    k_lin = 10 ** (k_db / 10)
    lo, hi = -20.0, RICIAN_MARGIN_MAX_DB
    if rician_outage(k_lin, hi) > 1 - reliability:
        raise ValueError(f"reliability needs more than {hi:.0f} dB of margin")
    for _ in range(80):
        mid = (lo + hi) / 2
        if rician_outage(k_lin, mid) > 1 - reliability:
            lo = mid
        else:
            hi = mid
    return hi


def fade_margin(reliability: float | None = None, margin_db: float | None = None,
                k_db: float | None = None) -> Result:
    """reliability is a fraction (0.999); the CLI converts its percent argument.

    k_db=None is Rayleigh (no line-of-sight path); otherwise Rician with that K-factor.
    """
    if margin_db is not None and reliability is not None:
        raise ValueError("give a reliability or a fade margin, not both")
    model = "Rayleigh (no line-of-sight component)" if k_db is None else \
        f"Rician, K = {k_db:g} dB"
    if margin_db is not None:
        rel = rayleigh_reliability(margin_db) if k_db is None else \
            1 - rician_outage(10 ** (k_db / 10), margin_db)
        return {"fade_margin_db": margin_db, "reliability_pct": 100 * rel,
                "outage_pct": 100 * (1 - rel), "model": model}
    if reliability is None:
        raise ValueError("give a reliability (e.g. 99.9 %) or a fade margin")
    fm = rayleigh_fade_margin(reliability) if k_db is None else \
        rician_fade_margin(reliability, k_db)
    return {"reliability_pct": 100 * reliability, "fade_margin_db": fm,
            "outage_pct": 100 * (1 - reliability), "model": model}


# ---------- reflection geometry ----------

def ground_gamma(psi_rad: float, f_hz: float, ground: str = "average", pol: str = "v") -> complex:
    """Fresnel reflection coefficient at grazing angle psi for a lossy flat ground."""
    if ground not in GROUNDS:
        raise ValueError(f"ground must be one of {', '.join(GROUNDS)}")
    constants = GROUNDS[ground]
    if constants is None:
        return complex(-1, 0)
    er, sigma = constants
    ec = complex(er, -60 * sigma * C0 / f_hz)
    s, root = math.sin(psi_rad), cmath.sqrt(ec - math.cos(psi_rad) ** 2)
    if pol == "h":
        return (s - root) / (s + root)
    if pol == "v":
        return (ec * s - root) / (ec * s + root)
    raise ValueError("pol must be h or v")


def reflection_point(d_m: float, h1_m: float, h2_m: float, k: float = 4 / 3) -> tuple[float, float]:
    """Specular point on a smooth sphere of radius k*Re (Kerr/Blake cubic). Returns (d1, d2)."""
    ae = k * EARTH_R_KM * 1e3
    swap = h1_m < h2_m
    hi, lo = (h2_m, h1_m) if swap else (h1_m, h2_m)
    p = 2 / math.sqrt(3) * math.sqrt(ae * (hi + lo) + d_m ** 2 / 4)
    phi = math.acos(max(-1.0, min(1.0, 2 * ae * (hi - lo) * d_m / p ** 3)))
    d_hi = d_m / 2 + p * math.cos((phi + math.pi) / 3)
    return (d_m - d_hi, d_hi) if swap else (d_hi, d_m - d_hi)


def reflection(d_m: float, f_hz: float, h1_m: float, h2_m: float, ground: str = "average",
               pol: str = "v", earth: str = "curved", k: float = 4 / 3,
               rough_m: float = 0.0) -> Result:
    """Direct + ground-reflected ray. `factor` is |E / E_free_space| along the direct ray.

    rough_m is the RMS surface height; the Ament factor exp(-2 (2 pi s sin psi / lambda)^2)
    weakens the specular ray (0 = smooth ground).
    """
    if rough_m < 0:
        raise ValueError("surface roughness must be >= 0")
    if min(d_m, h1_m, h2_m) <= 0:
        raise ValueError("distance and both heights must be > 0")
    if earth not in EARTHS:
        raise ValueError("earth must be curved or flat")
    lam = C0 / f_hz
    d_dir = math.hypot(d_m, h1_m - h2_m)
    if earth == "flat":
        d_ref = math.hypot(d_m, h1_m + h2_m)
        psi = math.atan2(h1_m + h2_m, d_m)
        delta, rho, div, region = d_ref - d_dir, d_dir / d_ref, 1.0, "interference"
    else:
        ae = k * EARTH_R_KM * 1e3
        if d_m >= math.sqrt(2 * ae * h1_m) + math.sqrt(2 * ae * h2_m):
            return {"factor": 0.0, "region": "beyond horizon", "d_direct_m": d_dir}
        d1, d2 = reflection_point(d_m, h1_m, h2_m, k)
        h1e, h2e = h1_m - d1 ** 2 / (2 * ae), h2_m - d2 ** 2 / (2 * ae)
        if h1e <= 0 or h2e <= 0:
            return {"factor": 1.0, "region": "intermediate (no specular reflection)",
                    "d_direct_m": d_dir, "reflection_point_m": d1}
        psi = math.atan(h1e / d1)
        delta, rho = 2 * h1e * h2e / d_m, 1.0
        div = (1 + 2 * d1 * d2 / (ae * d_m * math.tan(psi))) ** -0.5
        region = "interference"
    g = ground_gamma(psi, f_hz, ground, pol)
    rough = math.exp(-2 * (2 * math.pi * rough_m * math.sin(psi) / lam) ** 2)
    total = 1 + g * rough * div * rho * cmath.exp(-2j * math.pi * delta / lam)
    out = {"factor": abs(total), "region": region, "d_direct_m": d_dir,
           "grazing_angle_deg": math.degrees(psi), "gamma_mag": abs(g),
           "gamma_phase_deg": math.degrees(cmath.phase(g)), "divergence": div,
           "path_difference_m": delta, "roughness_factor": rough}
    if earth == "curved":
        out.update({"reflection_point_m": d1, "h1_effective_m": h1e, "h2_effective_m": h2e})
    return out


def two_ray_ground(d_m: float, f_hz: float, ht_m: float, hr_m: float, ground: str = "average",
                   pol: str = "v", earth: str = "curved", k: float = 4 / 3,
                   rough_m: float = 0.0) -> Result:
    """Two-ray path loss: free-space loss of the direct ray minus the interference gain."""
    r = reflection(d_m, f_hz, ht_m, hr_m, ground, pol, earth, k, rough_m)
    lam = C0 / f_hz
    loss = (math.inf if r["factor"] <= 0 else
            fspl(r["d_direct_m"], f_hz)["fspl_db"] - 20 * math.log10(max(r["factor"], 1e-12)))
    out = {"path_loss_db": loss, "fspl_db": fspl(d_m, f_hz)["fspl_db"],
           "two_ray_far_db": 40 * math.log10(d_m) - 20 * math.log10(ht_m * hr_m),
           "crossover_m": 4 * math.pi * ht_m * hr_m / lam, "ground": ground, "pol": pol,
           "earth": earth, **{key: v for key, v in r.items() if key != "d_direct_m"}}
    if r["region"] != "interference":
        out["warning"] = ("beyond the radio horizon: needs a diffraction model"
                          if r["region"] == "beyond horizon" else
                          "intermediate region: reflected ray is shadowed, direct ray only; "
                          "real loss is higher (diffraction)")
    return out


def path_loss(model: str, d_m: float, f_hz: float, ht_m: float | None = None,
              hr_m: float | None = None, ground: str = "average", pol: str = "v",
              earth: str = "curved", k: float = 4 / 3, rough_m: float = 0.0) -> float:
    if model == "fspl":
        return fspl(d_m, f_hz)["fspl_db"]
    if model == "tworay":
        if ht_m is None or hr_m is None:
            raise ValueError("two-ray needs both antenna heights")
        return two_ray_ground(d_m, f_hz, ht_m, hr_m, ground, pol, earth, k,
                              rough_m)["path_loss_db"]
    raise ValueError("model must be fspl or tworay")


def compare_models(f_hz: float, d_m: float, ht_m: float, hr_m: float, ground: str = "average",
                   pol: str = "v", earth: str = "curved", k: float = 4 / 3,
                   rough_m: float = 0.0) -> Result:
    tr = two_ray_ground(d_m, f_hz, ht_m, hr_m, ground, pol, earth, k, rough_m)
    region = ("beyond crossover (40 dB/decade)" if d_m > tr["crossover_m"]
              else "inside crossover (lobing about free space)")
    return {**tr, "two_ray_minus_fspl_db": tr["path_loss_db"] - tr["fspl_db"],
            "lobing": region}


def scan_range(closes: Any, upper_m: float = SCAN_MAX_M,
               lower_m: float = SCAN_MIN_M) -> Result:
    """Scan a log grid for the continuous range (to the first failure) and the last lobe."""
    ratio = (upper_m / lower_m) ** (1 / (SCAN_POINTS - 1))
    continuous, ok_last, failed = 0.0, None, False
    for i in range(SCAN_POINTS):
        d = lower_m * ratio ** i
        if closes(d):
            ok_last = d
            if not failed:
                continuous = d
        else:
            failed = True
    out: Result = {"max_range_m": continuous}
    if ok_last is not None and ok_last > continuous:
        out["last_lobe_m"] = ok_last
    if not failed:
        out["warning"] = f"still closes at the {upper_m / 1e3:.0f} km scan limit"
    return out


def max_range(allowed_loss_db: float, f_hz: float, model: str = "fspl",
              ht_m: float | None = None, hr_m: float | None = None, ground: str = "average",
              pol: str = "v", earth: str = "curved", k: float = 4 / 3,
              rough_m: float = 0.0) -> Result:
    """Distance out to which path loss stays within allowed_loss_db without a gap.

    FSPL is solved in closed form. Two-ray has nulls, so it is scanned on a log grid (0.36 %
    steps; a null narrower than that can be missed). max_range_m is the continuous range up to
    the first failing sample; last_lobe_m is the farthest constructive lobe that closes again.
    """
    lam = C0 / f_hz
    if model == "fspl":
        return {"max_range_m": lam / (4 * math.pi) * 10 ** (allowed_loss_db / 20)}
    return scan_range(lambda d: path_loss(model, d, f_hz, ht_m, hr_m, ground, pol, earth, k,
                                          rough_m)
                      <= allowed_loss_db)


# ---------- Fresnel clearance ----------

def clearance(f_hz: float, d_m: float, d1_m: float, h_tx_m: float, h_rx_m: float,
              h_obs_m: float, k: float = 4 / 3, required_pct: float = 60.0,
              k_min: float | None = K_MIN_DEFAULT) -> Result:
    """Clearance of a single obstacle. Heights share one datum (e.g. metres above sea level)."""
    if not 0 < d1_m < d_m:
        raise ValueError("obstacle distance must lie between the two ends")
    lam = C0 / f_hz
    d2 = d_m - d1_m
    los = h_tx_m + (h_rx_m - h_tx_m) * d1_m / d_m
    f1 = math.sqrt(lam * d1_m * d2 / d_m)
    need = required_pct / 100 * f1

    def at(kk: float) -> tuple[float, float, float]:
        bulge = d1_m * d2 / (2 * kk * EARTH_R_KM * 1e3)
        clear = los - (h_obs_m + bulge)
        return bulge, clear, knife_edge_loss(-math.sqrt(2) * clear / f1)

    bulge, clear, loss = at(k)
    out = {"los_height_m": los, "earth_bulge_m": bulge, "fresnel_f1_m": f1,
           "clearance_m": clear, "clearance_pct_f1": 100 * clear / f1,
           "required_m": need, "meets_requirement": clear >= need,
           "raise_both_ends_by_m": max(0.0, need - clear),
           "fresnel_v": -math.sqrt(2) * clear / f1, "knife_edge_loss_db": loss, "k_factor": k}
    if k_min is not None:
        _, c_min, l_min = at(k_min)
        out.update({"k_min": k_min, "clearance_pct_f1_at_k_min": 100 * c_min / f1,
                    "knife_edge_loss_db_at_k_min": l_min, "clear_at_k_min": c_min >= 0})
    return out


# ---------- rain ----------

def rain_outage(margin_db: float, f_hz: float, d_m: float, **rain_kw: Any) -> tuple[float, str]:
    """Percent of time rain fade exceeds margin_db, by inverting P.530 A_p over 0.001-1 %.

    Returns (percent, bound): bound is "exact", "at most" (margin beats the 0.001 % fade) or
    "at least" (margin is below the 1 % fade, outside the P.530 scaling range).
    """
    def fade(p: float) -> float:
        return rain_link(f_hz / 1e9, d_m / 1e3, p, **rain_kw)["A_p_db"]
    if margin_db >= fade(RAIN_P_MIN):
        return RAIN_P_MIN, "at most"
    if margin_db <= fade(RAIN_P_MAX):
        return RAIN_P_MAX, "at least"
    return _invert_rain(margin_db, fade), "exact"


def rain_outage_pct(margin_db: float, f_hz: float, d_m: float, **rain_kw: Any) -> float:
    return rain_outage(margin_db, f_hz, d_m, **rain_kw)[0]


def _invert_rain(margin_db: float, fade: Any) -> float:
    lo, hi = math.log10(RAIN_P_MIN), math.log10(RAIN_P_MAX)
    for _ in range(60):
        mid = (lo + hi) / 2
        if fade(10 ** mid) > margin_db:
            lo = mid
        else:
            hi = mid
    return 10 ** hi


# ---------- link budget ----------

def budget(f_hz: float, d_m: float, p_tx_dbm: float, g_tx: float = 0.0, g_rx: float = 0.0,
           l_tx: float = 0.0, l_rx: float = 0.0, l_misc: float = 0.0, model: str = "fspl",
           ht_m: float | None = None, hr_m: float | None = None, ground: str = "average",
           pol: str = "v", pl_db: float | None = None, sens_dbm: float | None = None,
           bw_hz: float | None = None, nf_db: float | None = None, snr_db: float | None = None,
           reliability: float | None = None, fade_db: float | None = None,
           k: float = 4 / 3, earth: str = "curved", k_rician_db: float | None = None,
           obstacle: tuple[float, float] | None = None, k_min: float = K_MIN_DEFAULT,
           rain: Result | None = None, rough_m: float = 0.0,
           terrain: Result | None = None) -> Result:
    """Full budget. obstacle = (distance from TX, top height) on the antennas' ground datum.

    terrain = an rfpath.analyze_profile result for this path (free-space model only).

    rain = {"p": percent, "r001": mm/h, "k": .., "alpha": .., "lat": .., "lon": ..} (P.530).
    """
    if terrain is not None:
        if obstacle is not None:
            raise ValueError("use a terrain profile or --obstacle, not both")
        if pl_db is not None:
            raise ValueError("--pl replaces the path-loss model; drop it to use the profile")
        if model != "fspl":
            raise ValueError("a terrain profile adds diffraction to free-space loss; "
                             "use --model fspl (two-ray would count the ground twice)")
        if abs(terrain["path_km"] * 1e3 - d_m) > PROFILE_LENGTH_TOL * d_m:
            raise ValueError(f"--d is {d_m / 1e3:.3f} km but the profile is "
                             f"{terrain['path_km']:.3f} km long")
    e = eirp(p_tx_dbm, g_tx, l_tx)["eirp_dBm"]
    pl = pl_db if pl_db is not None else path_loss(model, d_m, f_hz, ht_m, hr_m, ground, pol,
                                                   earth, k, rough_m)
    diff = 0.0
    out: Result = {"eirp_dBm": e, "path_loss_model": "given" if pl_db is not None else model}
    if model == "tworay" and pl_db is None:
        out["earth"] = earth
    out["path_loss_db"] = pl
    if model == "tworay" and pl_db is None and max(g_tx, g_rx) >= NARROW_BEAM_GAIN_DBI:
        out["beam_note"] = ("high-gain antennas suppress the ground-reflected ray that two-ray "
                            "assumes at full gain; use --model fspl for this link")
    if obstacle is not None:
        if ht_m is None or hr_m is None:
            raise ValueError("an obstacle needs both antenna heights on the same datum")
        c = clearance(f_hz, d_m, obstacle[0], ht_m, hr_m, obstacle[1], k, k_min=k_min)
        diff = c["knife_edge_loss_db"]
        out.update({"obstacle_clearance_pct_f1": c["clearance_pct_f1"],
                    "obstacle_meets_60pct": c["meets_requirement"], "diffraction_loss_db": diff})
        if "k_min" in c:
            out.update({"obstacle_clearance_pct_f1_at_k_min": c["clearance_pct_f1_at_k_min"],
                        "diffraction_loss_db_at_k_min": c["knife_edge_loss_db_at_k_min"]})
    if terrain is not None:
        diff = terrain["diffraction_loss_db"]
        out.update({key: terrain[key] for key in TERRAIN_KEYS if key in terrain})
    prx = e - pl - diff - l_misc + g_rx - l_rx
    out.update({"misc_loss_db": l_misc, "received_dBm": prx})
    if bw_hz and nf_db is not None:
        floor = noise_floor(bw_hz, nf_db)["noise_floor_dBm"]
        out.update({"noise_floor_dBm": floor, "snr_db": prx - floor})
    if sens_dbm is None:
        if out.get("noise_floor_dBm") is None or snr_db is None:
            raise ValueError("give a sensitivity, or bandwidth, noise figure and SNR")
        sens_dbm = out["noise_floor_dBm"] + snr_db
        out["sensitivity_source"] = "kTB + NF + SNR"
    out["sensitivity_dBm"] = sens_dbm
    margin = prx - sens_dbm
    out["link_margin_db"] = margin
    if "diffraction_loss_db_at_k_min" in out:
        out["link_margin_db_at_k_min"] = margin - (out["diffraction_loss_db_at_k_min"] - diff)
    need = 0.0
    if fade_db is not None or reliability is not None:
        fm = fade_margin(reliability, fade_db, k_rician_db)
        need = fm["fade_margin_db"]
        out.update({"required_fade_margin_db": need, "fade_model": fm["model"],
                    "fading_outage_pct": 100 - fade_margin(None, margin, k_rician_db)[
                        "reliability_pct"]})
    fade_need = need
    rain_kw: Result = {}
    if rain is not None:
        rain_kw = {"pol": pol, **{key: rain.get(key) for key in ("r001", "lat", "lon", "k",
                                                                  "alpha")}}
        a_p = rain_link(f_hz / 1e9, d_m / 1e3, rain["p"], **rain_kw)["A_p_db"]
        outage, bound = rain_outage(margin, f_hz, d_m, **rain_kw)
        out.update({"rain_fade_db": a_p, "rain_p_pct": rain["p"], "rain_outage_pct": outage,
                    "rain_outage_bound": bound})
        need = max(need, a_p)
    out["excess_margin_db"] = margin - need
    out["closes"] = out["excess_margin_db"] >= 0
    if terrain is not None:
        out["range_note"] = ("terrain diffraction depends on the profile, so max range is "
                             "not scanned; rerun with the profile to the new end point")
    elif pl_db is None and obstacle is None:
        allowed = e - l_misc + g_rx - l_rx - sens_dbm - fade_need
        if rain is None:
            rng = max_range(allowed, f_hz, model, ht_m, hr_m, ground, pol, earth, k, rough_m)
        else:  # rain fade grows with distance, so re-evaluate it at every scanned range
            def closes(d: float) -> bool:
                a = rain_link(f_hz / 1e9, d / 1e3, rain["p"], **rain_kw)["A_p_db"]
                pl_d = path_loss(model, d, f_hz, ht_m, hr_m, ground, pol, earth, k, rough_m)
                return pl_d + max(0.0, a - fade_need) <= allowed
            rng = scan_range(closes)
        out["max_range_km"] = rng["max_range_m"] / 1e3
        if "last_lobe_m" in rng:
            out["last_lobe_km"] = rng["last_lobe_m"] / 1e3
            if rough_m == 0:
                out["lobing_note"] = LOBING_NOTE
        if "warning" in rng:
            out["scan_warning"] = rng["warning"]
    if ht_m is not None and hr_m is not None and terrain is None:
        hz = radio_horizon(ht_m, hr_m, k)["max_los_km"]
        out["radio_horizon_km"] = hz
        if d_m / 1e3 > hz:
            out["warning"] = "distance is beyond the radio horizon: link is not line of sight"
        elif out.get("max_range_km", 0) > hz:
            out["range_note"] = "max range is horizon-limited"
    if out["closes"] and "max_range_km" in out and d_m / 1e3 > out["max_range_km"]:
        out["lobe_note"] = ("this distance closes inside a lobe beyond the first null at "
                            f"{out['max_range_km']:.2f} km; nearer ranges have gaps")
    return out


# ---------- CLI ----------

def ground_args(a: argparse.ArgumentParser) -> None:
    a.add_argument("--ground", default="average", choices=list(GROUNDS))
    a.add_argument("--pol", default="v", choices=["v", "h"])
    a.add_argument("--earth", default="curved", choices=list(EARTHS))
    a.add_argument("--rough", type=dist, default=0.0,
                   help="RMS terrain/sea height for the Ament roughness factor (0 = smooth)")


def pct_to_fraction(value: float | None) -> float | None:
    return None if value is None else value / 100


def _rain_spec(x: argparse.Namespace) -> Result | None:
    if x.rain_p is None:
        return None
    return {"p": x.rain_p, "r001": x.rain_r001, "k": x.rain_k, "alpha": x.rain_alpha,
            "lat": x.rain_lat, "lon": x.rain_lon}


def _budget_cmd(x: argparse.Namespace) -> Result:
    prof = load_profile_arg(x)
    terrain = None
    if prof is not None:
        if x.ht is None or x.hr is None:
            raise ValueError("a terrain profile needs --ht and --hr (above ground)")
        terrain = analyze_profile(prof, x.f, x.ht, x.hr, x.k, x.clutter, x.kmin, x.pol,
                                  x.sea)
        if x.d is None:
            x.d = terrain["path_km"] * 1e3
    if x.d is None:
        raise ValueError("give --d, or a terrain profile (--profile or --fetch)")
    return budget(x.f, x.d, x.ptx, x.gtx, x.grx, x.ltx, x.lrx, x.lmisc, x.model, x.ht, x.hr,
                  x.ground, x.pol, x.pl, x.sens, x.bw, x.nf, x.snr,
                  pct_to_fraction(x.reliability), x.fade, x.k, x.earth, x.kfactor,
                  tuple(x.obstacle) if x.obstacle else None, x.kmin, _rain_spec(x), x.rough,
                  terrain)


def register(sp: Any) -> None:
    a = sp.add_parser("eirp", help="EIRP / ERP from TX power, gain and feeder loss")
    a.add_argument("ptx", type=float, help="TX power dBm")
    a.add_argument("--gtx", type=float, default=0.0)
    a.add_argument("--ltx", type=float, default=0.0)
    a.set_defaults(func=lambda x: eirp(x.ptx, x.gtx, x.ltx))

    a = sp.add_parser("sens", help="receive sensitivity = kTB + NF + SNR")
    a.add_argument("bw", type=freq)
    a.add_argument("--nf", type=float, required=True)
    a.add_argument("--snr", type=float, required=True)
    a.set_defaults(func=lambda x: sensitivity(x.bw, x.nf, x.snr))

    a = sp.add_parser("fademargin", help="Rayleigh / Rician fade margin <-> reliability")
    a.add_argument("--reliability", type=float, help="percent, e.g. 99.9")
    a.add_argument("--margin", type=float, help="dB")
    a.add_argument("--kfactor", type=float, help="Rician K in dB (omit for Rayleigh)")
    a.set_defaults(func=lambda x: fade_margin(pct_to_fraction(x.reliability), x.margin,
                                              x.kfactor))

    a = sp.add_parser("pathloss", help="free space vs two-ray over real (curved) ground")
    a.add_argument("f", type=freq)
    a.add_argument("d", type=dist)
    a.add_argument("ht", type=dist)
    a.add_argument("hr", type=dist)
    ground_args(a)
    a.add_argument("--k", type=float, default=4 / 3)
    a.set_defaults(func=lambda x: compare_models(x.f, x.d, x.ht, x.hr, x.ground, x.pol,
                                                 x.earth, x.k, x.rough))

    a = sp.add_parser("clearance", help="Fresnel clearance of one obstacle (common datum)")
    a.add_argument("f", type=freq)
    a.add_argument("d", type=dist, help="path length")
    a.add_argument("d1", type=dist, help="obstacle distance from TX")
    a.add_argument("--htx", type=dist, required=True, help="TX antenna height on the datum")
    a.add_argument("--hrx", type=dist, required=True)
    a.add_argument("--hobs", type=dist, required=True, help="obstacle top on the datum")
    a.add_argument("--k", type=float, default=4 / 3)
    a.add_argument("--kmin", type=float, default=K_MIN_DEFAULT, help="also check this k")
    a.add_argument("--pct", type=float, default=60.0, help="required %% of F1")
    a.set_defaults(func=lambda x: clearance(x.f, x.d, x.d1, x.htx, x.hrx, x.hobs, x.k, x.pct,
                                            x.kmin))

    a = sp.add_parser("budget", help="link budget: fades, obstacle, rain, max range, horizon")
    a.add_argument("--f", type=freq, required=True)
    a.add_argument("--d", type=dist, help="path length (taken from the profile if omitted)")
    a.add_argument("--ptx", type=float, required=True, help="dBm")
    for name in ("gtx", "grx", "ltx", "lrx", "lmisc"):
        a.add_argument(f"--{name}", type=float, default=0.0)
    a.add_argument("--model", default="fspl", choices=["fspl", "tworay"])
    a.add_argument("--ht", type=dist, help="TX antenna height above ground")
    a.add_argument("--hr", type=dist)
    ground_args(a)
    a.add_argument("--pl", type=float, help="use this path loss instead of a model")
    a.add_argument("--sens", type=float, help="dBm; or give --bw --nf --snr")
    a.add_argument("--bw", type=freq)
    a.add_argument("--nf", type=float)
    a.add_argument("--snr", type=float)
    a.add_argument("--reliability", type=float, help="fading reliability, percent")
    a.add_argument("--kfactor", type=float, help="Rician K dB (default Rayleigh)")
    a.add_argument("--fade", type=float, help="required fade margin dB")
    a.add_argument("--obstacle", type=dist, nargs=2, metavar=("D1", "HEIGHT"),
                   help="knife edge: distance from TX and top height above ground")
    a.add_argument("--k", type=float, default=4 / 3)
    a.add_argument("--kmin", type=float, default=K_MIN_DEFAULT)
    a.add_argument("--rain-p", type=float, help="rain: percent of time exceeded (0.01)")
    a.add_argument("--rain-r001", type=float, help="rain rate exceeded 0.01 %% (mm/h)")
    a.add_argument("--rain-k", type=float)
    a.add_argument("--rain-alpha", type=float)
    a.add_argument("--rain-lat", type=float)
    a.add_argument("--rain-lon", type=float)
    profile_args(a, heights=False, csv_flag="--profile")
    a.set_defaults(func=_budget_cmd)
