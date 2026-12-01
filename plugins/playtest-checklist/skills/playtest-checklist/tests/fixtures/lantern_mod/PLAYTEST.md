# Playtest: LanternMod v1.2.0

Adds placeable oil lanterns that burn for ten minutes.

**Status:** 2 passed · 1 failed · 1 blocked · 2 not run (of 6)
**Script:** written 2026-11-30 from README.md and `src/Plugin.cs` at v1.2.0 · **Last run:** 2026-11-30

**Quick pass (about 15 min):** LM-01, LM-02, LM-03. These cover the riskiest parts.

## Before you start

- [ ] Back up the save you will use: copy `C:\Users\player\AppData\LocalLow\Example\Lanterns\save1` to a backup folder.
- [ ] The installed copy is current: `BepInEx/plugins/LanternMod.dll` matches v1.2.0.

## 1. Loads

### LM-01 · Plugin loads with the right version
- [x] **Result:** PASS (run 1): BepInEx log showed "LanternMod 1.2.0 loaded, 2 patches applied"
- **Setup:** Fresh launch of the game with only LanternMod and its dependency installed.
- **Do:**
  1. Start the game and reach the main menu.
  2. Open `BepInEx/LogOutput.log`.
- **Expect:** One line reports the plugin loaded at version 1.2.0 with 2 patches.
- **Confirm:** Log file.
- **Log:** expect `LanternMod 1.2.0 loaded, 2 patches applied`

## 2. Main path

### LM-02 · Debug button places a lantern
- [x] **Result:** PASS (run 1): toast read "Lantern placed. Oil lasts 10 minutes." and the lantern was visible
- **Setup:** Load the save in a quiet area. Debug menu entry "Lantern: spawn lantern at feet".
- **Do:**
  1. Open the debug menu.
  2. Press "Lantern: spawn lantern at feet".
- **Expect:** A toast reads "Lantern placed. Oil lasts 10 minutes." and a lit lantern stands at the player's feet.
- **Confirm:** Screen.
- **Log:** expect `Spawned lantern at player position`

### LM-03 · Refill with no lanterns does nothing
- [ ] **Result:** FAIL (run 1): the game froze for two seconds -> BUG-1
- **Setup:** No lanterns in range. Debug menu entry "Lantern: refill all oil".
- **Do:**
  1. Press "Lantern: refill all oil".
- **Expect:** Nothing visible happens and the game does not stutter.
- **Confirm:** Screen.
- **Log:** expect `Refill skipped: no lanterns in range`

## 3. Persistence

### LM-04 · Lantern survives save and reload
- [ ] **Result:** BLOCKED (run 1): needs LM-02 lantern to be refilled first
- **Setup:** One placed lantern from LM-02.
- **Do:**
  1. Save, quit to the desktop, relaunch and load the same save.
- **Expect:** The lantern is still there with the same oil level.
- **Confirm:** Screen.

## 4. Removal

### LM-05 · Save loads with the mod removed
- [ ] **Result:** not run
- **Setup:** Backup save from "Before you start". Delete `LanternMod.dll` from the plugins folder.
- **Do:**
  1. Launch the game and load the save that held a lantern.
- **Expect:** The save loads and the lantern is simply gone. No error screen.
- **Confirm:** Screen and log.

### LM-06 · Flicker option off stops flicker
- [ ] **Result:** not run
- **Setup:** Set `Flicker = false` in `com.example.lanternmod.cfg`. Restore to true afterwards.
- **Do:**
  1. Place a lantern in windy weather.
- **Expect:** The light is steady.
- **Confirm:** Screen.

## Not covered here

- Oil burn maths: unit tests cover it.

## Bugs

### BUG-1 · Refill button stutters the game
**Status:** Open · **Severity:** Minor · **Test:** LM-03 (run 1)
- **Seen:** "froze for a second or two when I pressed refill"
- **Expected:** No stutter.
- **Evidence:** nothing in the log.
- **Likely cause (a guess until fixed):** `src/Plugin.cs:34`: the refill path may scan every object.

## Run history

| Run | Date | Version | Tested | Result |
|---|---|---|---|---|
| 1 | 2026-11-30 | 1.2.0 | LM-01 to LM-04 | 2 pass, 1 fail, 1 blocked |
