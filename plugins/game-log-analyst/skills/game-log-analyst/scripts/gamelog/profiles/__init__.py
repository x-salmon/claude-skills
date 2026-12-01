"""Profile registry. To add a game: write profiles/<name>.py with a GameProfile subclass and list it here."""
from typing import List

from gamelog.profiles.base import GameProfile
from gamelog.profiles.bepinex import BepInExProfile
from gamelog.profiles.bethesda import BethesdaProfile
from gamelog.profiles.generic import GenericProfile
from gamelog.profiles.godot import GodotProfile
from gamelog.profiles.melonloader import MelonLoaderProfile
from gamelog.profiles.minecraft import MinecraftProfile
from gamelog.profiles.smapi import SmapiProfile
from gamelog.profiles.source import SourceProfile
from gamelog.profiles.unity import UnityProfile
from gamelog.profiles.unreal import UnrealProfile

SPECIFIC = (UnityProfile, UnrealProfile, MinecraftProfile, SourceProfile, GodotProfile, BepInExProfile,
            MelonLoaderProfile, SmapiProfile, BethesdaProfile)
PROFILES = {cls.name: cls for cls in SPECIFIC + (GenericProfile,)}
AUTO = "auto"


def get_profile(name: str) -> GameProfile:
    try:
        return PROFILES[name]()
    except KeyError:
        known = ", ".join(sorted(PROFILES) + [AUTO])
        raise ValueError("unknown profile '%s' (known: %s)" % (name, known)) from None


def list_profiles() -> list:
    return [(name, cls.title) for name, cls in sorted(PROFILES.items())]


def detect_profile(filename: str, head_lines: List[str]) -> GameProfile:
    """The best-scoring profile for a file; the generic fallback when nothing recognizes it."""
    head_lines = [ln.lstrip("﻿") for ln in head_lines]  # Unreal and others start with a BOM
    best, best_score = GenericProfile(), 0
    for cls in SPECIFIC:
        profile = cls()
        score = profile.sniff(filename, head_lines)
        if score > best_score:
            best, best_score = profile, score
    return best
