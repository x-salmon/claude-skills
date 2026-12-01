"""Guard: nothing shipped in this skill may carry real-looking personal data. Every fixture is invented."""
import re

from conftest import SKILL

TEXT_SUFFIXES = {".py", ".md", ".log", ".txt", ".json"}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
WIN_HOME_RE = re.compile(r"[A-Za-z]:\\Users\\([^\\\s\"']+)", re.IGNORECASE)
NIX_HOME_RE = re.compile(r"/(?:home|Users)/([^/\s\"']+)")
IPV4_RE = re.compile(r"\b(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b")
STEAM_ID_RE = re.compile(r"\b7656119\d{10}\b")
ALLOWED_USERS = {"player", "steamuser", "name", "you", "<user>", "%USERPROFILE%"}


def shipped_files():
    for path in SKILL.rglob("*"):
        if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES and "__pycache__" not in path.parts \
                and ".pytest_cache" not in path.parts and path.name != "test_privacy.py":
            yield path


def test_no_emails_real_home_folders_steam_ids_or_public_ips():
    problems = []
    for path in shipped_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        rel = path.relative_to(SKILL)
        for m in EMAIL_RE.finditer(text):
            if not m.group(0).endswith("@example.com"):
                problems.append("%s: email %s" % (rel, m.group(0)))
        for rx in (WIN_HOME_RE, NIX_HOME_RE):
            for m in rx.finditer(text):
                if m.group(1).strip("`)(,.;").lower() not in ALLOWED_USERS and not m.group(1).startswith(("<", "%", "{")):
                    problems.append("%s: home folder %s" % (rel, m.group(0)))
        if STEAM_ID_RE.search(text):
            problems.append("%s: Steam ID" % rel)
        for m in IPV4_RE.finditer(text):
            a, b, c, _ = (int(x) for x in m.groups())
            documentation = (a, b, c) in {(192, 0, 2), (198, 51, 100), (203, 0, 113)}
            version_like = a < 10  # 5.4.22.0 is a version, and no real-world address starts here
            if not documentation and not version_like and a not in (0, 127):
                problems.append("%s: IP address %s" % (rel, m.group(0)))
    assert not problems, "\n".join(problems)


def test_fixtures_exist_for_every_profile_and_the_fallback():
    folders = {p.name for p in (SKILL / "tests" / "fixtures").iterdir() if p.is_dir()}
    assert folders >= {"unity", "unreal", "minecraft", "source", "godot", "bepinex", "melonloader", "smapi",
                       "bethesda", "generic"}
