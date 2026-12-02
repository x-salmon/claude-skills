# Unity games with a built-in mod API (interface entry point)

Some Unity games load mods through their own API instead of BepInEx or MelonLoader.
The mod class implements an interface such as `IMod` (also `IUserMod`, `IModApi`,
`KSPAddon`) and a manifest file sits beside the DLL.

## Recognise it

- A `manifest.xml` with an ID, name, version and a list of assemblies, or none at all.
- An entry class with `Init`, `OnEnable` and `OnDisable`, and event hooks assigned in `OnEnable`.
- Debug buttons added with a call that takes the mod ID, a category and a label.
- Options created with `config.Define("key", default, section, label, ...)`. The label is
  usually a localization key, so the scaffold shows the on-screen text beside the key.

## What to confirm

- **Log**: usually the engine `Player.log` under the game's LocalLow folder. It is replaced on the
  next launch, so read it before relaunching.
- **Load line**: the loader prints it, not the mod. Copy it from a real log and tag the span `(loader)`.
- **Missing text**: loaders warn about missing localization keys and sprites. These lines are the
  usual `bad:` spans, tagged `(game)`.
- **Install check**: the game's mods folder holds the DLL and a manifest with the version under test.
- **Manifest**: game versions, prerequisites and capabilities. A wrong version can show a warning
  at activation; capabilities can show a permission prompt.
- **Activation**: usually a mods screen and a restart.
- **Removal**: check what the mod saves. If it adds items, say what happens to them when removed.

Confirm names and paths against the game version in front of you.
