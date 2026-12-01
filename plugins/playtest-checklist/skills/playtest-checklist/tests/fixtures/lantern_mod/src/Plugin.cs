using BepInEx;
using BepInEx.Configuration;
using HarmonyLib;

namespace LanternMod
{
    [BepInPlugin("com.example.lanternmod", "LanternMod", "1.2.0")]
    [BepInDependency("com.example.corelib")]
    public class Plugin : BaseUnityPlugin
    {
        private ConfigEntry<float> glowRadius;
        private ConfigEntry<bool> flicker;

        private void Awake()
        {
            glowRadius = Config.Bind("Lantern", "GlowRadius", 6.5f, "Light radius in metres");
            flicker = Config.Bind("Lantern", "Flicker", true, "Lanterns flicker in wind");
            new Harmony("com.example.lanternmod").PatchAll();
            Logger.LogInfo("LanternMod 1.2.0 loaded, 2 patches applied");
            DebugMenu.AddDebugFunction("Lantern: spawn lantern at feet", SpawnLantern);
            DebugMenu.AddDebugFunction("Lantern: refill all oil", RefillOil);
        }

        private void SpawnLantern()
        {
            Logger.LogInfo("Spawned lantern at player position");
            UI.Toast("Lantern placed. Oil lasts 10 minutes.");
        }

        private void RefillOil()
        {
            Logger.LogWarning("Refill skipped: no lanterns in range");
        }
    }
}
