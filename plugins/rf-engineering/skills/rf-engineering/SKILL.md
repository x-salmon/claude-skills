---
name: rf-engineering
description: RF and radio engineering calculator with cited references. Use for any RF math or radio-system question - dBm/W/uV conversion, link budgets (EIRP, sensitivity, Rayleigh/Rician fade margin, rain outage, max range), path loss (free space, Hata, two-ray over curved ground), terrain profiles (SRTM or CSV) with delta-Bullington diffraction and Fresnel clearance at k = 4/3 and 2/3, radar and passive-RF drone detection range (Swerling, multipath), ITU-R rain and gas loss, radio horizon, BER/Eb/N0/Shannon, satellite look angles, G/T and Doppler, noise figure and IP3 cascades, IMD, mixer spurs, phase noise to jitter, filters (LC, Bessel, elliptic), matching (L/Pi/T/stub), VSWR and return loss, coax loss, microstrip, antennas and arrays, RF exposure (MPE), aviation VHF 8.33 kHz channels, Touchstone .s1p/.s2p sweeps, VISA instrument control, Smith and profile plots, and install/test checklists (grounding, torque, sweep acceptance, FAT/SAT).
---

# RF engineering

Run the math, don't estimate it. Every number in an answer should come from a script, with the command
shown so the user can rerun it. Python 3.10+ standard library only. Scripts live in `scripts/` next to this file.

## Calculator: `scripts/rfcalc.py`

Quantities take suffixes: `2.4GHz 118.5MHz 25kHz 10km 300m 3mi 100ft 4.7pF 10nH`. Add `--json` before the
command for structured output. `rfcalc.py <cmd> -h` lists every option.

| Task | Command |
|---|---|
| Unit conversion | `convert -30 dbm` / `convert 1 uv` / `convert 5 w` (`--z0 75`) |
| Sum signal levels | `dbsum -50 -53 -60` |
| Wavelength, antenna cut | `wavelength 146MHz --vf 0.66` |
| Free-space loss | `fspl 121.5MHz 50km` |
| Link budget | `link --f 125MHz --d 100km --ptx 40 --gtx 2 --grx 0 --ltx 2 --lrx 2 --sens -107 --bw 25kHz --nf 8` |
| Noise floor / sensitivity | `noise 25kHz --nf 8 --snr 10` |
| NF <-> temperature | `nftemp --nf 1.5` / `nftemp --te 75` |
| RX chain cascade | `cascade -1:1 20:0.8:30 -6:6:20 --bw 25kHz` (stage = gain:NF[:OIP3]) |
| IMD level / products | `imd --pin -20 --iip3 10` / `imd --f1 120MHz --f2 121MHz --order 3` |
| VSWR / RL / gamma | `vswr --vswr 1.5` / `vswr --rl 14` / `vswr --zl 30-20j` |
| Mismatch uncertainty | `uncertainty 1.3 1.5` |
| Coax loss | `cable lmr-400 1GHz 30m` (lmr-195/240/400/600/900, rg-58, rg-8x, rg-213, or `--k1 --k2`) |
| Skin depth | `skin 100MHz` |
| Coax / microstrip Z0 | `coax 7.24 2.26 --er 1.38` / `microstrip --h 1.6 --er 4.4 --z0 50` |
| Line input impedance | `zin --zl 100 --len 0.5m --f 150MHz --vf 0.66` |
| Quarter-wave transformer | `qwt 50 200` |
| L-match | `lmatch 50 12.5 145MHz` |
| Reactance / resonance | `reactance 100MHz --L 100nH --C 10pF` |
| LC filter | `filter 5 30MHz --kind chebyshev --ripple 0.1` / `filter 3 118MHz --f2 137MHz --resp bandpass` |
| Filter order | `filterorder 100MHz 200MHz 40` |
| Fresnel / clearance | `fresnel 2.4GHz 3km 7km` |
| Radio horizon | `horizon 30m 10000ft` |
| Two-ray ground | `tworay 900MHz 2km 30m 1.5m` |
| Hata / COST-231 | `hata 450MHz 5km 40m 1.5m --env suburban` |
| Field strength | `field --eirp 50 --d 1km` / `field --prx -60 --f 125MHz --g 2` |
| Antenna | `antenna 10GHz --dia 1.2m` / `antenna 1GHz --gain 15` |
| Doppler | `doppler 1090MHz 250 --angle 30` |
| RF exposure | `mpe 125MHz 50 --d 2m` (EIRP in W; `--occupational`) |
| ATC channel | `atc 118.010` / `atc 132.0916667 --freq` |

### Propagation (rfpath)
| Task | Command |
|---|---|
| Knife-edge diffraction (P.526) | `knife 1GHz 5km 5km 10m` (h = edge height above LOS) |
| Terrain profile (delta-Bullington, k = 4/3 and 2/3) | `profile 6GHz --fetch LAT1 LON1 LAT2 LON2 --htx 30m --hrx 30m --save p.csv`, or `--csv p.csv` |
| Rain fade (P.530/P.838/P.837) | `rain 23GHz 15km --p 0.01 --lat 40 --lon -105`, or `--r001 42 --k .. --alpha ..` |
| Gas absorption (P.676) | `gas 60GHz 1km` |

`--fetch` sends coordinates to opentopodata.org. **Ask before fetching private site coordinates.**
`rain --lat/--lon` and `gas` need `pip install itur`.

### Comms, satellite, radar (rfcomms)
| Task | Command |
|---|---|
| BER / required Eb/N0 / bandwidth | `ber 64qam --target 1e-6 --rb 10M --rolloff 0.2` (bpsk qpsk dbpsk bfsk ncfsk ook Npsk Nqam) |
| Shannon | `shannon 20MHz --snr 15` / `shannon 20MHz --rate 100M` |
| Satellite look angles | `look 39.74 -104.99 --sat-lon -101` (GEO default; `--sat-lat --sat-alt` otherwise) |
| Satellite link | `satlink --eirp 52 --f 12GHz --range 38000km --gt 18 --losses 1 --rb 20M` |
| System temperature | `tsys 50 75 --feed-loss 0.3` |
| Orbit / Doppler | `orbit 550km --f 12GHz --min-el 25` |
| Polarization loss | `polloss 0 40 --tilt 0` (axial ratios in dB; `--opposite` for opposite sense) |
| Radar | `radar --pt 1M --g 33 --f 2.8GHz --rcs 1 --bw 1MHz --nf 4 --prf 1k --pulse 1us --pulses 10` |
| Phase noise to jitter | `jitter 100MHz 1k:-120 10k:-140 1M:-155 --from 12k --to 1M` |
| Reciprocal mixing | `recipmix -30 -125 25kHz --sens -110 --snr 10` |
| Mixer plan | `mixer 88MHz 108MHz 10.7MHz --side low --order 5` |

### Design (rfdesign)
| Task | Command |
|---|---|
| Bessel prototype | `bessel 4` (or `filter 5 50MHz --kind bessel`) |
| Elliptic order + notches | `elliptic 10MHz 13MHz --ripple 0.5 --atten 60` (scipy) |
| Pi / T match | `pimatch 12.5 50 145MHz --q 5` / `tmatch 50 10 100MHz --q 4` |
| Stub match | `stub 30+40j` / `stub 25-30j --double 0.125 --open` |
| Standard values | `eseries 3.3k --series E12`, or `--snap E24` before any command |
| Array | `array 8 0.5 --steer 30` |
| Antenna isolation | `isolation 150MHz 4m --mode vertical` |
| Helix / patch | `helix 1.2GHz 10` / `patch 2.45GHz --er 4.4 --h 1.6mm` |

### Link budget and detection (rflink, rfdetect)
| Task | Command |
|---|---|
| EIRP / ERP | `eirp 37 --gtx 3 --ltx 1.5` |
| Sensitivity | `sens 25kHz --nf 8 --snr 10` |
| Fade margin | `fademargin --reliability 99.9` (Rayleigh) / `fademargin --reliability 99.9 --kfactor 10` (Rician) / `--margin 15` |
| Free space vs two-ray over ground | `pathloss 900MHz 3km 30m 1.5m --ground average --pol v --earth curved --rough 0.3m` (sea fresh-water wet average dry pec; `--earth flat`) |
| Obstacle Fresnel clearance | `clearance 6GHz 20km 8km --htx 140m --hrx 120m --hobs 110m` (heights on one datum, e.g. ASL; also checks `--kmin`, default 2/3) |
| Link budget + max range | `budget --f 900MHz --d 5km --ptx 30 --gtx 6 --grx 3 --bw 200kHz --nf 7 --snr 9 --reliability 99 --model tworay --ht 30m --hr 1.5m` |
| Radar detection range vs RCS | `detect-radar --pt 10 --g 30 --f 10GHz --rcs 0.01 0.1 --bw 1MHz --nf 5 --losses 6 --pulses 64 --hradar 5m --htarget 100m` |
| ...fluctuating target + multipath | add `--target swerling1 --noncoh 4 --multipath` |
| Microwave hop with rain + tree line | `budget --f 18GHz --d 12km --ptx 20 --gtx 38 --grx 38 --ltx 1 --lrx 1 --sens -75 --model fspl --ht 40m --hr 30m --obstacle 5km 25m --reliability 99.99 --kfactor 10 --rain-p 0.01 --rain-r001 42 --rain-k 0.07078 --rain-alpha 1.0818` |
| Microwave hop over a terrain profile | `budget --f 6GHz --ptx 30 --gtx 30 --grx 30 --sens -78 --ht 35m --hr 35m --profile p.csv --reliability 99.99 --kfactor 6` |
| Passive RF detection range | `detect-rf --eirp 20 --f 2.44GHz --bw 10MHz --nf 6 --g 10 --hsensor 10m --htarget 100m` |

`budget` takes `--sens` directly, or computes it from `--bw --nf --snr`. Required margin is the larger of
the fading margin (`--fade`, or `--reliability` with Rayleigh, or Rician with `--kfactor`) and the rain fade
(`--rain-*`, P.530). `--obstacle D1 HEIGHT` adds knife-edge loss for one sharp obstacle. `--profile p.csv`
or `--fetch LAT1 LON1 LAT2 LON2` adds delta-Bullington terrain diffraction instead (free-space model only;
`--d` defaults to the profile length) and reports `link_margin_db_at_k_min`, the margin left at k = 2/3.
`diffraction_note` means the loss is over 100 dB: say the path is blocked rather than quoting the figure. Two-ray uses curved earth unless `--earth flat`. Two-ray range is scanned: `max_range_km` is continuous coverage up to the first null, and `last_lobe_km` is the farthest lobe that closes again (intermittent, so never quote it as coverage).
`detect-radar` gets the required SNR from Albersheim (`--target steady`) or Shnidman (`--target swerling0..4`,
`--noncoh N`), exact for Swerling 1 at one pulse. `--pulses` adds coherent gain. `--multipath` adds two-way
ground lobing: quote `multipath_range_km` (continuous), not the lobe peaks.

Two-ray, budget and detect outputs can carry two notes. `lobing_note` means the smooth-ground nulls set
the continuous range, so rerun with a realistic `--rough` (crops 0.1-0.3 m, rough land 0.5-1 m, calm
sea 0.1 m) and report both runs. `lobe_note` means the path closes inside a lobe beyond the first null.
Say so in one plain sentence ("closes at 12 km, but there are gaps nearer in, from about X km") rather
than listing max range, last lobe and closes side by side.

## Plots: `scripts/rfplot.py` (matplotlib)
`smith f.s1p`, `sweep f.s2p`, `filter 5 --kind chebyshev`, `profile p.csv --f 6GHz --htx 30 --hrx 30`,
`array 8 0.5 --steer 20`, each with `--out file.png`. Show the PNG to the user with the Read tool.

## Sweep files: `scripts/touchstone.py`
`touchstone.py file.s1p --rl 14 --at 118MHz 137MHz --csv out.csv` reports best match, the band that meets
the RL threshold, IL / -3 dB passband / group delay for .s2p, and values at chosen frequencies.

## Instruments: `scripts/instrument.py`
`list`, `idn`, `query`, `peak`, `trace --csv`, and `write --allow-write`. Read-only unless you pass
`--allow-write`. **Ask the user before any write that keys a transmitter or sig-gen output.**

## References (load on demand)
- `references/formulas.md`: every equation used, for showing working
- `references/link-budget.md`: rflink/rfdetect formulas, check values and sources (ITU-R, Rappaport, Blake, Skolnik, Richards, Shnidman)
- `references/bands.md`: aviation, maritime, LMR, ISM, amateur allocations; 8.33 kHz naming
- `references/standards-checklists.md`: R56 / FAA-STD-019 / MIL-STD-188-124, torque, sweep acceptance, FAT/SAT
- `references/instruments.md`: SCPI tables, VISA strings, scikit-rf/scipy/GNU Radio starters
- `references/site-local.md` (optional, git-ignored): the user's private site channel plans and radios

## Rules
1. State the assumptions with every result: k-factor, Z0, temperature, model validity range. Pass on any
   `warning` that a script returns.
2. Report a link budget as a table: EIRP, path loss, received level, floor, SNR and margin. Mark any range
   beyond the radio horizon as unreachable.
3. Cable coefficients and checklist values are typical. Tell the user to confirm them against the datasheet
   or the governing spec before sign-off.
4. MPE output is a screening estimate, not a compliance study.
5. Optional extras (scipy, itur, matplotlib, pyvisa) are listed in `requirements-optional.txt`. If one is
   missing, say so and give the install command.
6. `docs/examples.md` has 32 worked problems with real output; use them as answer templates.
7. Detection ranges are clutter-free upper bounds. Lead with one band across the RCS or EIRP values
   given (or assumed and stated), from the model the question asks for (free space unless multipath or
   fluctuation is requested). Put any extra model (multipath, rough ground, fluctuating target) in its
   own labelled row after it. Treat drones as fluctuating targets (`swerling1`/`swerling3`). When a
   fluctuating model is used, also run `--target steady` and state the SNR penalty in dB. Don't blend
   the two into one range. Say that clutter, multipath, terrain masking and target aspect usually cut
   these ranges. Use only generic, public
   engineering: no specific operator's or vendor's system parameters.
8. Every fade-margin answer names its fading model. With Rayleigh (no `--kfactor`), add that a
   line-of-sight (Rician) link needs less, and show the figure for a typical K (e.g. `--kfactor 6` or
   `10`). With Rician, say what the Rayleigh figure would be.
9. Two-ray (`--model tworay`, `--multipath`) assumes antennas with broad beams. For dishes and other
   high-gain point-to-point antennas (about 20 dBi and up, which the output flags with `beam_note`),
   use `--model fspl`. Keep clearance and rain checks in that run.
10. Don't round inputs before a calculation. Convert units with `convert` (e.g. `convert 5 w` gives 36.99 dBm)
   and pass the exact value.
11. For a real path (coordinates or an exported terrain profile), run `profile` or `budget --profile`/
    `--fetch` instead of guessing one `--obstacle`. Headline the delta-Bullington loss and give Deygout
    only as a labelled comparison. Always quote clearance and margin at k = 2/3 as well as 4/3. If the
    output has `spacing_note`, refetch with `--spacing 90m`. `--fetch` sends the site coordinates to
    opentopodata.org: for sites the user may not want to share, ask for a CSV export instead.
12. Use scikit-rf/scipy only for work the scripts don't cover, and check the current API through context7 first.
