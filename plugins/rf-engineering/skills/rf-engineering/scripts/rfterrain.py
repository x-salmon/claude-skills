"""General-terrain diffraction: the delta-Bullington method.

ITU-R P.526-16 sec. 4.5 and P.1812-7 sec. 4.3 (equation numbers below follow P.1812-7):
Ld = Lbulla + max(Ldsph - Lbulls, 0), where Lbulla is Bullington's single equivalent edge
over the real profile, Lbulls is the same with the terrain flattened to a smooth earth, and
Ldsph is the spherical-earth diffraction loss (first-term residue) for that smooth earth.

Units follow the Recommendation: distances in km, heights in m, frequency in GHz.
"""
import math
from collections.abc import Sequence
from itertools import pairwise
from typing import Any

from rfcore import C0

EARTH_R_KM = 6371.0
# Electrical constants for the first-term spherical-earth loss (P.1812 eq. 28)
LAND = (22.0, 0.003)
SEA = (80.0, 5.0)
J_MIN_V = -0.78  # below this the knife-edge loss is zero (P.526 eq. 31)


def j_loss(v: float) -> float:
    """Knife-edge loss J(v) in dB (P.526 eq. 31, P.1812 eq. 12)."""
    if v <= J_MIN_V:
        return 0.0
    return 6.9 + 20 * math.log10(math.sqrt((v - 0.1) ** 2 + 1) + v - 0.1)


def _wavelength_m(f_ghz: float) -> float:
    return C0 / (f_ghz * 1e9)


def bullington(d_km: Sequence[float], g_m: Sequence[float], hts: float, hrs: float,
               ae_km: float, f_ghz: float) -> float:
    """Bullington loss (eqs. 13-21). hts/hrs are antenna heights amsl; g includes clutter."""
    lam = _wavelength_m(f_ghz)
    ce = 1 / ae_km
    dtot = d_km[-1] - d_km[0]
    inner = [(d - d_km[0], g) for d, g in zip(d_km[1:-1], g_m[1:-1], strict=True)]
    if not inner:
        return 0.0

    def bulge(di: float) -> float:
        return 500 * ce * di * (dtot - di)

    stim = max((g + bulge(di) - hts) / di for di, g in inner)
    s_tr = (hrs - hts) / dtot
    if stim < s_tr:  # line of sight: the worst Fresnel parameter on the path
        v = max((g + bulge(di) - (hts * (dtot - di) + hrs * di) / dtot)
                * math.sqrt(0.002 * dtot / (lam * di * (dtot - di))) for di, g in inner)
    else:  # transhorizon: the Bullington point where the two horizon rays meet
        srim = max((g + bulge(di) - hrs) / (dtot - di) for di, g in inner)
        dbp = (hrs - hts + srim * dtot) / (stim + srim)
        v = ((hts + stim * dbp - (hts * (dtot - dbp) + hrs * dbp) / dtot)
             * math.sqrt(0.002 * dtot / (lam * dbp * (dtot - dbp))))
    luc = j_loss(v)
    return luc + (1 - math.exp(-luc / 6)) * (10 + 0.02 * dtot)


def _first_term_one(eps: float, sigma: float, d: float, hte: float, hre: float, adft: float,
                    f: float, pol: str) -> float:
    """First-term spherical-earth loss for one ground type (eqs. 29-36)."""
    k = (0.036 * (adft * f) ** (-1 / 3)
         * ((eps - 1) ** 2 + (18 * sigma / f) ** 2) ** -0.25)
    if pol == "v":
        k *= math.sqrt(eps ** 2 + (18 * sigma / f) ** 2)
    beta = (1 + 1.6 * k ** 2 + 0.67 * k ** 4) / (1 + 4.5 * k ** 2 + 1.53 * k ** 4)
    x = 21.88 * beta * (f / adft ** 2) ** (1 / 3) * d
    fx = (11 + 10 * math.log10(x) - 17.6 * x if x >= 1.6
          else -20 * math.log10(x) - 5.6488 * x ** 1.425)
    g_floor = 2 + 20 * math.log10(k)

    def height_gain(h: float) -> float:
        y = 0.9575 * beta * (f ** 2 / adft) ** (1 / 3) * h  # eq. 32
        b = beta * y  # eq. 35
        g = (17.6 * math.sqrt(b - 1.1) - 5 * math.log10(b - 1.1) - 8 if b > 2
             else 20 * math.log10(b + 0.1 * b ** 3))
        return max(g, g_floor)

    return -fx - height_gain(hte) - height_gain(hre)


def first_term(d_km: float, hte: float, hre: float, adft_km: float, f_ghz: float,
               pol: str = "v", sea_fraction: float = 0.0) -> float:
    """Land/sea-weighted first-term spherical-earth loss (eq. 28)."""
    land = _first_term_one(*LAND, d_km, hte, hre, adft_km, f_ghz, pol)
    if sea_fraction <= 0:
        return land
    sea = _first_term_one(*SEA, d_km, hte, hre, adft_km, f_ghz, pol)
    return sea_fraction * sea + (1 - sea_fraction) * land


def spherical_earth(d_km: float, hte: float, hre: float, ae_km: float, f_ghz: float,
                    pol: str = "v", sea_fraction: float = 0.0) -> float:
    """Spherical-earth diffraction loss Ldsph (eqs. 22-27)."""
    lam = _wavelength_m(f_ghz)
    dlos = math.sqrt(2 * ae_km) * (math.sqrt(0.001 * hte) + math.sqrt(0.001 * hre))
    if d_km >= dlos:
        return first_term(d_km, hte, hre, ae_km, f_ghz, pol, sea_fraction)
    c = (hte - hre) / (hte + hre)
    m = 250 * d_km ** 2 / (ae_km * (hte + hre))
    b = 2 * math.sqrt((m + 1) / (3 * m)) * math.cos(
        math.pi / 3 + math.acos(1.5 * c * math.sqrt(3 * m / (m + 1) ** 3)) / 3)
    dse1 = d_km / 2 * (1 + b)
    dse2 = d_km - dse1
    hse = ((hte - 500 * dse1 ** 2 / ae_km) * dse2 + (hre - 500 * dse2 ** 2 / ae_km) * dse1) / d_km
    hreq = 17.456 * math.sqrt(dse1 * dse2 * lam / d_km)
    if hse > hreq:
        return 0.0
    aem = 500 * (d_km / (math.sqrt(hte) + math.sqrt(hre))) ** 2
    ldft = max(first_term(d_km, hte, hre, aem, f_ghz, pol, sea_fraction), 0.0)
    return (1 - hse / hreq) * ldft


def smooth_earth_heights(d_km: Sequence[float], h_m: Sequence[float], hts: float,
                         hrs: float) -> tuple[float, float]:
    """Smooth-earth surface heights hstd, hsrd amsl for the diffraction model.

    Least-squares straight line through the terrain (P.1812 Attachment 1, eqs. 85-91),
    lowered where needed so the smooth surface stays below any obstruction.
    """
    d0 = d_km[0]
    d = [x - d0 for x in d_km]
    dtot = d[-1]
    v1 = sum((d[i] - d[i - 1]) * (h_m[i] + h_m[i - 1]) for i in range(1, len(d)))
    v2 = sum((d[i] - d[i - 1]) * (h_m[i] * (2 * d[i] + d[i - 1])
                                  + h_m[i - 1] * (d[i] + 2 * d[i - 1]))
             for i in range(1, len(d)))
    hst = (2 * v1 * dtot - v2) / dtot ** 2
    hsr = (v2 - v1 * dtot) / dtot ** 2
    hh = [h_m[i] - (hts * (dtot - d[i]) + hrs * d[i]) / dtot for i in range(1, len(d) - 1)]
    inner_d = d[1:-1]
    if hh:
        hobs = max(hh)
        if hobs > 0:
            a_t = max(x / di for x, di in zip(hh, inner_d, strict=True))
            a_r = max(x / (dtot - di) for x, di in zip(hh, inner_d, strict=True))
            hst -= hobs * a_t / (a_t + a_r)
            hsr -= hobs * a_r / (a_t + a_r)
    return min(hst, h_m[0]), min(hsr, h_m[-1])


def delta_bullington(d_km: Sequence[float], h_m: Sequence[float], htg_m: float, hrg_m: float,
                     f_ghz: float, ae_km: float, clutter_m: float | Sequence[float] = 0.0,
                     pol: str = "v", sea_fraction: float = 0.0) -> dict[str, Any]:
    """Delta-Bullington loss over a terrain profile (eq. 39).

    d_km/h_m include both terminals; htg/hrg are antenna heights above ground. clutter_m is
    added to the intermediate points only (one value, or one per profile point).
    """
    if len(d_km) != len(h_m) or len(d_km) < 3:
        raise ValueError("profile needs matching distance and height lists of 3+ points")
    if any(b <= a for a, b in pairwise(d_km)):
        raise ValueError("profile distances must increase strictly")
    if min(htg_m, hrg_m) <= 0:
        raise ValueError("antenna heights above ground must be positive")
    if not 0 <= sea_fraction <= 1:
        raise ValueError("sea fraction must be between 0 and 1")
    if pol not in ("h", "v"):
        raise ValueError("polarisation must be 'h' or 'v'")
    n = len(h_m)
    clut = [clutter_m] * n if isinstance(clutter_m, int | float) else list(clutter_m)
    if len(clut) != n:
        raise ValueError("clutter list must match the profile length")
    g = [h_m[0]] + [h + c for h, c in zip(h_m[1:-1], clut[1:-1], strict=True)] + [h_m[-1]]
    hts, hrs = h_m[0] + htg_m, h_m[-1] + hrg_m
    hstd, hsrd = smooth_earth_heights(d_km, h_m, hts, hrs)
    lbulla = bullington(d_km, g, hts, hrs, ae_km, f_ghz)
    hte, hre = hts - hstd, hrs - hsrd
    lbulls = bullington(d_km, [0.0] * n, hte, hre, ae_km, f_ghz)
    ldsph = spherical_earth(d_km[-1] - d_km[0], hte, hre, ae_km, f_ghz, pol, sea_fraction)
    return {"Ld_db": lbulla + max(ldsph - lbulls, 0.0), "Lbulla_db": lbulla,
            "Lbulls_db": lbulls, "Ldsph_db": ldsph, "hstd_m": hstd, "hsrd_m": hsrd}
