# BepInEx and MelonLoader (Unity games)

From the loaders' general conventions; not re-verified online here.

## BepInEx

- A plugin is a class with `[BepInPlugin(GUID, Name, Version)]`. GUID should be globally unique, reverse-domain (`com.author.mod`); the skill warns on short or dotless GUIDs.
- Manual install layout: `BepInEx/plugins/<Mod>/<Mod>.dll` (+ assets, config defaults under `BepInEx/config/` only if intended).
- Thunderstore layout: the same tree without the `BepInEx/` prefix, so `plugins/<Mod>.dll`. Add a dependency on the BepInExPack package (the skill warns if absent).
- The version in the attribute usually points at a constant; `bump` rewrites a `const string PluginVersion`/`ModVersion`/`VERSION` style constant, a literal in the attribute, and csproj `<Version>`/`<AssemblyVersion>`.

## MelonLoader

- Entry: `[assembly: MelonInfo(typeof(MyMod), "Name", "1.0.0", "Author")]` and `[assembly: MelonGame("Developer", "Game")]`. Without `MelonGame` the mod loads in any game; the skill warns.
- Layout: DLLs in `Mods/`, native/libs in `UserLibs/`, plugins (loader-level) in `Plugins/`.

## Build hygiene

- Ship the Release build. Debug DLLs and `.pdb` files embed the build machine's source path (often `C:\Users\<name>\...`); the skill scans DLLs/PDBs for that and warns. Fix with deterministic builds or `PathMap`, or leave the pdb out (default).
- Do not ship the game's own DLLs (references to `Assembly-CSharp.dll`, `UnityEngine*.dll`, `BepInEx.dll`); mark references `Private=false` / `CopyLocal=false`.

## Uncertain

Whether `MelonGame` is strictly optional in current MelonLoader versions, and MelonLoader's newer folder names.
