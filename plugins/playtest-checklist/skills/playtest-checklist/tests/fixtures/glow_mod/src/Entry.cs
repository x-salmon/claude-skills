public sealed class GlowEntry : IMod
{
    public void Init(ModManifest manifest)
    {
        ModConfig config = ModHelper.GetConfig(Mod.Id);
        Radius = config.Define("radius", 100, "glow", () => Mod.L("option_radius"), 0, 300);
        Hush = config.Define("hush", false, "glow", () => Mod.L("option_hush"));
    }

    public void OnEnable()
    {
        ModHelper.AddDebugFunction(Mod.Id, ModHelper.DEBUG_CATEGORY_MODDING, "Glow: lamp now", () => Lamp.Spawn());
        ModHelper.AddDebugFunction(Mod.Id, ModHelper.DEBUG_CATEGORY_MODDING, "Glow: dim all", DimAll);
    }

    static void Fail(string what, System.Exception e)
    {
        Debug.LogError("[GlowMod] " + what + " failed: " + e);
        Mod.Log.Warning("Lamp table missing, using defaults: " + e.Message);
    }

    static void Guarded() { Mod.Guard("lamp tick", Tick); }
}
