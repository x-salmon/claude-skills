# Link budget and detection range (`scripts/rflink.py`, `scripts/rfdetect.py`)

Load this when you need to show working for `eirp`, `sens`, `fademargin`, `pathloss`, `clearance`,
`budget`, `detect-radar` or `detect-rf`. Each section gives the formula, the test that pins it to a
textbook or exact value (`tests/test_link.py`), and the source.

## Power and sensitivity
- EIRP(dBm) = Ptx - Lfeeder + Gtx(dBi); ERP = EIRP - 2.15 dB
- Noise floor = 10 log10(k T0 B) + 30 + NF, with kT0 = -173.98 dBm/Hz at T0 = 290 K
- Sensitivity = floor + required SNR (or Eb/N0 + 10 log(Rb / B))
- Received = EIRP - PL - Ldiffraction - Lmisc + Grx - Lrx; link margin = received - sensitivity
- Excess margin = link margin - max(required fading margin, rain fade at the target percentage)
- Check: 25 kHz, NF 8 dB, SNR 10 dB gives -112.0 dBm
- Source: Friis, "Noise figures of radio receivers", Proc. IRE 32 (1944); IEEE Std 145 (antenna terms)

## Fade margin: Rayleigh and Rician
- Rayleigh (no line-of-sight path): P(p < p_mean / F) = 1 - exp(-1/F), so FM = -10 log10(-ln R)
- Check: 90 % = 9.8 dB, 99 % = 20.0 dB, 99.9 % = 30.0 dB (10 dB per decade of outage)
- Rician (`--kfactor`, K = LOS power / scattered power, in dB): normalised so the mean power is 1,
  2(K+1) p follows a noncentral chi-square with 2 degrees of freedom and noncentrality 2K, so
  P(p < 1/F) = 1 - Q1(sqrt(2K), sqrt(2(K+1)/F)), where Q1 is the Marcum Q function. It is computed by
  the Poisson-mixture series, and the margin is found by bisection.
- K = 0 dB is linear K = 1, not Rayleigh. Rayleigh is K -> -inf dB, i.e. omit `--kfactor`.
- Checks: linear K = 0 reproduces Rayleigh to 1e-12; Q1(1,1) = 0.7329; a seeded 200k-sample Monte Carlo at
  K = 10; 99.9 % needs 30.0 dB (Rayleigh) but only 9.5 dB at K = 10 dB
- Source: Simon and Alouini, *Digital Communication over Fading Channels*, 2nd ed., ch. 2 and 4 (Rician
  distribution, Marcum Q); Goldsmith, *Wireless Communications*, ch. 3

## Free-space path loss
- FSPL = 20 log10(4 pi d / lambda) = 20 log d_km + 20 log f_MHz + 32.44
- Check: 1 km at 1 GHz = 92.45 dB; 100 m at 2.4 GHz = 80.05 dB
- Valid in the far field only (d >> lambda, and d > 2 D^2 / lambda for an aperture D)
- Source: ITU-R P.525 (calculation of free-space attenuation); Friis, Proc. IRE 34 (1946)

## Two-ray ground reflection
- PL = FSPL(r_direct) - 20 log10 |F|, with F = 1 + Gamma D rho exp(-j 2 pi Delta / lambda)
- Complex permittivity ec = er - j 60 sigma lambda; grazing angle psi
- Gamma_h = (sin psi - sqrt(ec - cos^2 psi)) / (sin psi + sqrt(ec - cos^2 psi))
- Gamma_v = (ec sin psi - sqrt(ec - cos^2 psi)) / (ec sin psi + sqrt(ec - cos^2 psi))
- `--earth flat`: Delta = r2 - r1 exactly, rho = r1 / r2, D = 1, psi = atan((ht + hr) / d)
- `--earth curved` (default), smooth sphere of radius ae = k Re:
  - Reflection point (Kerr/Blake cubic, h1 >= h2): p = (2 / sqrt 3) sqrt(ae (h1 + h2) + d^2 / 4),
    Phi = arccos(2 ae (h1 - h2) d / p^3), d1 = d/2 + p cos((Phi + pi) / 3), d2 = d - d1
  - Effective heights h1' = h1 - d1^2 / (2 ae), h2' = h2 - d2^2 / (2 ae); psi = atan(h1' / d1)
  - Path difference Delta = 2 h1' h2' / d; divergence D = [1 + 2 d1 d2 / (ae d tan psi)]^(-1/2)
  - If h1' or h2' <= 0, the reflected ray is shadowed (intermediate region): direct ray only, flagged,
    and the real loss is higher. Beyond the radio horizon the loss is infinite, because a diffraction
    model is needed there.
- Far field (Gamma -> -1, beyond the crossover 4 pi ht hr / lambda): PL = 40 log d - 20 log(ht hr)
- Antenna pattern: two-ray assumes the reflected ray gets the same antenna gain as the direct one
  (broad beams: mobiles, whips, sector antennas). Dishes and other high-gain antennas (about 20 dBi and up)
  discriminate against it, so use free space. `budget` adds `beam_note` when two-ray is used with them.
- Checks: Gamma -> -1 at grazing; Gamma_v = 0 at the Brewster angle sin psi_B = 1 / sqrt(er + 1);
  far-field 110.46 dB for 50 m / 1.5 m / 5 km; equal grazing angles at the reflection point; midpoint
  reflection for equal heights; huge ae reproduces flat earth to 0.01 dB with D -> 1
- Max range is scanned. `max_range_km` / `two_ray_range_km` is continuous coverage up to the first null
  that breaks the link. `last_lobe_km` is the farthest lobe that closes again, which is intermittent
  coverage only. The grid steps 0.36 %, so a null narrower than that can be missed.
- Source: Rappaport, *Wireless Communications*, 2nd ed., sec. 4.5-4.6; Blake, *Radar Range-Performance
  Analysis*, ch. 6 (reflection point, divergence factor); Kerr, *Propagation of Short Radio Waves*,
  MIT Radiation Laboratory Series vol. 13 (1951)

### Ground constants (`--ground`), typical VHF/UHF values after ITU-R P.527
| Preset | er | sigma (S/m) |
|---|---|---|
| sea | 70 | 5 |
| fresh-water | 80 | 0.003 |
| wet | 30 | 0.01 |
| average (medium dry) | 15 | 0.001 |
| dry | 3 | 0.0001 |
| pec | ideal reflector, Gamma = -1 | |

These change with frequency, moisture and temperature. They are good enough for a model, but they aren't measurements.

### Surface roughness (`--rough`, RMS height sigma_h)
- Ament factor rho_s = exp(-2 (2 pi sigma_h sin psi / lambda)^2) multiplies Gamma
- With the default 0 (a smooth mirror), a tall antenna at microwave sees deep nulls every
  lambda / (2 h) radians of elevation, so the continuous range can end at the first one even though
  the link closes farther out. Real terrain fills these nulls at all but grazing angles. Pass a
  realistic sigma_h (crops ~0.1-0.3 m, rough land 0.5-1 m+, calm sea ~0.1 m) whenever an output
  carries `lobing_note`.
- Check: sigma_h sin psi = lambda / (2 pi) gives rho_s = e^-2
- Source: Ament, "Toward a theory of reflection by a rough surface", Proc. IRE 41 (1953); Beckmann and
  Spizzichino, *The Scattering of Electromagnetic Waves from Rough Surfaces* (1963); Skolnik, 3rd ed., ch. 8

## Fresnel zone clearance at an obstacle
- Line-of-sight height at the obstacle: h_los = h_tx + (h_rx - h_tx) d1 / d (all heights on one datum)
- Earth bulge: b = d1 d2 / (2 k Re); in km and metres, b = d1 d2 / (12.74 k)
- F1 radius: r1 = sqrt(lambda d1 d2 / d)
- Clearance c = h_los - (h_obs + b); criterion c >= 0.6 r1 at k = 4/3. It is also checked at `--kmin`
  (default 2/3, sub-refraction), where the bulge is twice as large
- Diffraction parameter v = -sqrt(2) c / r1; loss J(v) = 6.9 + 20 log(sqrt((v-0.1)^2+1) + v - 0.1)
  for v > -0.78, otherwise 0
- `budget --obstacle D1 HEIGHT` puts one knife edge on the antennas' ground datum and adds J(v) at k to
  the path loss. It also reports clearance and loss at k_min. For several obstacles, use `profile`
  (Deygout).
- Checks: 10 km at 2.4 GHz, midpoint F1 = 17.68 m and bulge 1.47 m; grazing obstacle (c = 0) = 6.0 dB
- Source: ITU-R P.526 (Fresnel ellipsoid, single knife edge); ITU-R P.530 (clearance criteria,
  k-factor); Freeman, *Radio System Design for Telecommunications*, 3rd ed. (earth bulge)

## Rain in the budget
- `--rain-p` with `--rain-r001` plus `--rain-k`/`--rain-alpha` (or `--rain-lat`/`--rain-lon` with itur)
  calls the P.530 rain model (`rain` command) for A_p, the fade exceeded p % of the year
- Rain outage at the actual link margin M inverts A_p(p) = M over 0.001-1 % (bisection on log p).
  `rain_outage_bound` says whether it is exact, "at most" (0.001 %) or "at least" (1 %, outside the
  P.530 scaling range).
- With rain, max range is scanned so the rain fade is recomputed for each distance (A_p grows with d).
- The required margin is max(fading margin, A_p). Fading and rain outages are both reported; adding them
  gives a conservative total outage.
- Source: ITU-R P.530 sec. 2.4 (rain), P.838 (k, alpha), P.837 (R0.01)

## Radio horizon
- d = sqrt(2 k Re h) per end; k = 4/3 gives d_km ~= 4.12 sqrt(h_m). Sum both ends for the max LOS.
- Source: ITU-R P.834 / P.453 (effective earth radius)

## Radar detection range
- Radar equation: R^4 = Pt G^2 lambda^2 sigma N_coh / ((4 pi)^3 k T0 B F L SNR_req)
- Required per-pulse SNR (`--target`, `--noncoh N`):
  - `steady` uses Albersheim: A = ln(0.62 / Pfa), B = ln(Pd / (1 - Pd)),
    SNR = -5 log10 N + (6.2 + 4.54 / sqrt(N + 0.44)) log10(A + 0.12 A B + 1.7 B).
    It was fitted to a linear envelope detector, so against an exact square-law detector it reads about
    0.1 dB low at N = 1 and about 0.3 dB low at N = 10.
  - `swerling0`..`swerling4` use Shnidman: K = inf / 1 / N / 2 / 2N, alpha = 0 (N < 40) or 1/4,
    eta = sqrt(-0.8 ln(4 Pfa (1-Pfa))) + sign(Pd - 0.5) sqrt(-0.8 ln(4 Pd (1-Pd))),
    X_inf = eta (eta + 2 sqrt(N/2 + alpha - 1/4)),
    C1 = (((17.7006 Pd - 18.4496) Pd + 14.5339) Pd - 3.525) / K,
    C2 = (exp(27.31 Pd - 25.14) + (Pd - 0.8)(0.7 ln(1e-5 / Pfa) + (2N - 20) / 80)) / K,
    C_dB = C1 (Pd <= 0.872) or C1 + C2, SNR = 10 log10(10^(C_dB/10) X_inf / N).
    Fitted for Pfa 1e-9..1e-3, Pd 0.1..0.99, N 1..100, with about 0.5 dB stated accuracy. Independent checks
  find errors up to about 0.6 dB for Swerling 2/3 at Pd 0.99 and large N.
  - `swerling1` with N = 1 uses the exact Pd = Pfa^(1 / (1 + SNR))
- Checks at Pd 0.9 / Pfa 1e-6: the exact square-law steady target, computed in the test from the Poisson
  series, is 13.18 dB (N = 1) and 5.27 dB (N = 10). Shnidman is within 0.1 dB of it, also at N = 50
  (the alpha = 1/4 branch) and Pd 0.95, and Albersheim within 0.35 dB. Exact Swerling 1 is 21.14 dB, and
  Shnidman is within 0.25 dB at that point. The fluctuating-target C2 branch (Pd > 0.872) has no
  exact-reference test. Swerling 1 = 2 and 3 = 4 at N = 1.
  Range scales with sigma^(1/4).
- Coherent integration (`--pulses`) divides the required SNR by N_coh. Noncoherent integration (`--noncoh`)
  goes into the detection statistics above.
- Source: Skolnik, *Introduction to Radar Systems*, 3rd ed., ch. 2; Richards, *Fundamentals of Radar
  Signal Processing*, 2nd ed., ch. 6; Albersheim, Proc. IEEE 69(7), 1981; Shnidman, "Determination of
  required SNR values", IEEE Trans. AES 38(3), 2002

### Ground multipath (`--multipath`)
- The one-way pattern propagation factor F is the same reflection sum as two-ray, with the radar and the
  target as the two ends. It is two-way on both legs, so SNR(R) = SNR_req (R0 F(R) / R)^4 and the target
  is detected while R <= R0 F(R)
- With Gamma = -1 on flat earth, F = 2 |sin(2 pi h_r h_t / (lambda R))|. Lobe peaks (F = 2) double the
  free-space range, and nulls (F = 0) are blind spots. Lobe peak elevations are
  sin e = (2n - 1) lambda / (4 h_r) and nulls are n lambda / (2 h_r).
- The output gives the continuous range to the first null (`multipath_range_km`) and the farthest
  lobe (`multipath_last_lobe_km`). Coverage is scanned outward from the range where the target is
  `--max-elev` (default 10 deg) above the radar, so nulls almost overhead, outside a surveillance
  beam, do not end it. The test compares slant range with R0 F.
- Check: with the target height chosen to put the first lobe peak at 2 R0, the last lobe lands at
  2.00 R0 (within 1 %)
- Assumes the same antenna gain toward the direct and reflected rays (a broad beam) and smooth ground
- Source: Skolnik, 3rd ed., ch. 8 (propagation, lobing); Blake, *Radar Range-Performance Analysis*, ch. 6

### Small-aircraft (drone) targets
- Published RCS measurements of small multirotors mostly fall between about -20 and -10 dBsm (0.01-0.1 m^2).
  They swing by 10 dB or more with aspect angle, frequency and polarization, so pass several values to
  `--rcs` and present a range band. Treat the target as fluctuating (`swerling1` or `swerling3`), not steady.
- For low, slow targets, clutter, multipath, terrain masking and Doppler processing set the practical
  range more often than thermal noise does. The output is an upper bound.
- Source: Patel, Fioranelli and Anderson, "Review of radar classification and RCS characterisation
  techniques for small UAVs or drones", IET Radar, Sonar & Navigation 12(9), 2018

## Passive RF detection range
- Allowed loss = emitter EIRP + Gsensor - Lsensor - Lmisc - sensitivity(B, NF, SNR)
- Range = the largest d with PL(d) <= allowed loss, under free space and two-ray (curved earth by
  default), capped by the radio horizon
- Match the sensor bandwidth to the emitter's occupied bandwidth. A wider bandwidth raises the noise
  floor by 10 log(B_sensor / B_signal).
- Frequency-hopping and bursty emitters also need dwell time and revisit rate, which this module
  does not model.
