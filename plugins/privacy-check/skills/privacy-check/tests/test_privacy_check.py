"""Tests for privacy_check.py. Every planted secret is invented and built by
string concatenation so this file never contains a complete token literal."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "privacy_check.py"
HAS_GIT = shutil.which("git") is not None

# Obviously fake, still shaped like the real thing.
FAKE_GH = "gh" + "p_" + "A1b2C3d4" * 5
FAKE_AWS = "AK" + "IA" + "QWERTY12345ABCDE"
FAKE_ANTHROPIC = "sk-" + "ant-" + "api03-" + "Zq9Xw8Er7Ty6Ui5Op4As3"
FAKE_OPENAI = "sk-" + "proj-" + "Zq9Xw8Er7Ty6Ui5Op4As3Df2Gh1Jk0Lm9N"
FAKE_SLACK = "xo" + "xb-" + "1234567890-abcdefGHIJ"
FAKE_STRIPE = "sk_" + "live_" + "Zq9Xw8Er7Ty6Ui5Op4As"
FAKE_PEM = "-----BEGIN " + "RSA PRIVATE KEY-----"
FAKE_JWT = "ey" + "JhbGciOiJIUzI1NiJ9" + "." + "ey" + "JzdWIiOiJ0ZXN0In0" + "." + "c2lnbmF0dXJl"
FAKE_ASSIGN_VALUE = "q8Zr3Kx9" + "Lm2Vb7Nc4Td6"


def run(folder, *extra):
    cmd = [sys.executable, "-I", str(SCRIPT), str(folder), "--json",
           "--no-default-denylist", *extra]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    assert proc.returncode in (0, 1), proc.stderr
    return proc.returncode, json.loads(proc.stdout)


def rules(report):
    return {f["rule"] for f in report["findings"]}


def make(tmp_path, files):
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return tmp_path


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=T",
                    "-c", "commit.gpgsign=false", *args],
                   check=True, capture_output=True)


# ---------------------------------------------------------------- clean control

def test_clean_folder_has_no_findings(tmp_path):
    make(tmp_path, {
        "README.md": "# Demo\nA tiny tool. Contact: noreply@example.com\n",
        "src/app.py": "import os\nkey = os.environ['API_KEY']\nprint('hello')\n",
    })
    code, report = run(tmp_path)
    assert code == 0
    assert report["findings"] == []


def test_placeholders_and_noreply_are_not_flagged(tmp_path):
    make(tmp_path, {
        "doc.md": "\n".join([
            "Mail noreply@example.com or someone@example.org or no-reply@mysite.dev",
            "Co-Authored-By: Bot <noreply@anthropic.com>",
            "git clone git@github.com:owner/repo.git",
            "12345+name@users.noreply.github.com",
            r"Path C:\Users\<name>\Documents and C:\Users\USERNAME\x and C:\Users\user\x",
            "Unix /home/user/project, /Users/you/code, /home/<you>/x, /Users/player/y",
            r"%USERPROFILE% C:\Users\%USERNAME%\AppData and C:\Users\Public\Docs",
            "Servers 192.168.1.10, 10.0.0.5, 127.0.0.1, 192.0.2.7, 198.51.100.4, 203.0.113.9",
            "Version 1.2.3.4 and v2.3.4.5 and pip foo==5.6.7.8",
            "Call 555-0142 or (555) 555-0123",
            "image@2x.png and pkg@1.2.3",
            'api_key = "YOUR_API_KEY_HERE_1234"',
            'token = os.environ["GITHUB_TOKEN"]',
            "password = 'changeme-changeme-1234'",
        ]),
        ".env.example": "API_KEY=your-key-here\n",
    })
    code, report = run(tmp_path)
    assert report["findings"] == [], report["findings"]
    assert code == 0


# ---------------------------------------------------------------- planted items

@pytest.mark.parametrize("token,rule", [
    (FAKE_AWS, "secret-aws-key"),
    (FAKE_GH, "secret-github-token"),
    (FAKE_ANTHROPIC, "secret-anthropic-key"),
    (FAKE_OPENAI, "secret-openai-key"),
    (FAKE_SLACK, "secret-slack-token"),
    (FAKE_STRIPE, "secret-stripe-live"),
    (FAKE_PEM, "secret-private-key"),
    (FAKE_JWT, "secret-jwt"),
])
def test_secret_patterns_are_high_and_redacted(tmp_path, token, rule):
    make(tmp_path, {"cfg.txt": "line one\nvalue: %s\n" % token})
    code, report = run(tmp_path)
    hits = [f for f in report["findings"] if f["rule"] == rule]
    assert hits, report["findings"]
    assert hits[0]["severity"] == "high" and hits[0]["line"] == 2
    assert token not in json.dumps(report)
    assert code == 1


def test_high_entropy_assignment_flagged(tmp_path):
    make(tmp_path, {"c.py": 'service_token = "%s"\n' % FAKE_ASSIGN_VALUE})
    code, report = run(tmp_path)
    assert "secret-assignment" in rules(report) and code == 1
    assert FAKE_ASSIGN_VALUE not in json.dumps(report)


def test_env_file_and_key_file_flagged(tmp_path):
    make(tmp_path, {".env": "A=1\n", ".env.local": "B=2\n", "deploy/server.pem": "x"})
    code, report = run(tmp_path)
    assert {"env-file", "key-file"} <= rules(report) and code == 1


def test_email_and_home_paths_flagged(tmp_path):
    make(tmp_path, {"notes.md": "\n".join([
        "reach me at jordan.rivers@" + "gmail.com",
        "built in C:\\Users\\" + "jrivers42\\src",
        "also /home/" + "mkelly/work and /Users/" + "dpatel/code",
    ])})
    _, report = run(tmp_path)
    found = [f for f in report["findings"] if f["rule"] in ("email", "home-path")]
    assert len(found) == 4
    text = json.dumps(report)
    for secret in ("jordan.rivers", "jrivers42", "mkelly", "dpatel"):
        assert secret not in text


def test_public_ip_flagged_private_ignored(tmp_path):
    make(tmp_path, {"n.txt": "host 8.8.8.8x\nreal 45.33." + "32.156 here\nlan 192.168.0.4\n"})
    _, report = run(tmp_path)
    ips = [f for f in report["findings"] if f["rule"] == "ip"]
    assert [f["line"] for f in ips] == [2]


def test_low_confidence_ids_and_phone(tmp_path):
    content = ("steam 7656" + "1198012345678\n"
               "discord user 1234" + "56789012345678\n"
               "call 415-" + "867-5309\n")
    make(tmp_path, {"d.txt": content})
    code, report = run(tmp_path)
    low = {f["rule"] for f in report["findings"] if f["severity"] == "low"}
    assert low == {"steam-id", "discord-id", "phone"}
    assert code == 0


def test_discord_id_needs_discord_context(tmp_path):
    make(tmp_path, {"d.txt": "order number 123456789012345678\n"})
    _, report = run(tmp_path)
    assert report["findings"] == []


def test_dense_log_flagged_and_sparse_changelog_not(tmp_path):
    log = "\n".join("2026-01-02 03:04:%02d INFO started %d" % (i % 60, i) for i in range(210))
    make(tmp_path, {"run.log": log, "CHANGELOG.md": "## 2026-01-02\n- fix\n- more\n"})
    code, report = run(tmp_path)
    logs = [f for f in report["findings"] if f["rule"] == "log"]
    assert [f["file"] for f in logs] == ["run.log"] and logs[0]["severity"] == "high"
    assert code == 1


def test_fixture_folder_and_binaries_flagged(tmp_path):
    make(tmp_path, {"evals/case1.json": "{}", "tests/fixtures/a.txt": "hi",
                    "bin/tool.dll": b"MZ\0\0", "dist/a.zip": b"PK\0\0", "run.exe": b"MZ\0"})
    _, report = run(tmp_path)
    assert {f["file"] for f in report["findings"] if f["rule"] == "fixture-dir"} == {
        "evals", "tests/fixtures"}
    assert {f["file"] for f in report["findings"] if f["rule"] == "binary"} == {
        "bin/tool.dll", "dist/a.zip", "run.exe"}


def _jpeg(with_gps, entries=1):
    tag = b"\x25\x88\x04\x00\x01\x00\x00\x00" + (26).to_bytes(4, "little") if with_gps \
        else b"\x0f\x01\x02\x00\x02\x00\x00\x00ab\x00\x00"
    ifd0 = (1).to_bytes(2, "little") + tag + b"\0\0\0\0"
    gps = entries.to_bytes(2, "little") + (b"\0" * 12 * entries)
    tiff = b"II*\0" + (8).to_bytes(4, "little") + ifd0 + gps
    body = b"Exif\0\0" + tiff
    app1 = b"\xff\xe1" + (len(body) + 2).to_bytes(2, "big") + body
    return b"\xff\xd8" + app1 + b"\xff\xd9"


def test_gps_exif_detected_and_clean_jpeg_ok(tmp_path):
    make(tmp_path, {"photos/trip.jpg": _jpeg(True), "photos/clean.jpg": _jpeg(False)})
    code, report = run(tmp_path)
    gps = [f for f in report["findings"] if f["rule"] == "gps-exif"]
    assert [f["file"] for f in gps] == ["photos/trip.jpg"] and code == 1


def test_pycache_flagged(tmp_path):
    make(tmp_path, {"__pycache__/m.cpython-313.pyc": b"\0\0"})
    _, report = run(tmp_path)
    assert "pycache" in rules(report)


# ----------------------------------------------------------------- denylist

def test_denylist_case_insensitive_never_printed(tmp_path):
    term = "Zephyrwood Labs"
    proj = make(tmp_path / "proj", {"a.md": "Made at zEPHYRwOOD lAbs for fun\n"})
    deny = tmp_path / "deny.txt"
    deny.write_text("# comment\n\n%s\n" % term)
    proc = subprocess.run([sys.executable, "-I", str(SCRIPT), str(proj), "--json",
                           "--no-default-denylist", "--denylist", str(deny)],
                          capture_output=True, text=True)
    assert proc.returncode == 1
    out = proc.stdout
    report = json.loads(out)
    assert [f["file"] for f in report["findings"] if f["rule"] == "denylist"] == ["a.md"]
    assert term.lower() not in out.lower()
    assert str(deny) not in out


def test_default_denylist_is_read(tmp_path):
    home = tmp_path / "home"
    (home / ".config" / "privacy-check").mkdir(parents=True)
    (home / ".config" / "privacy-check" / "denylist.txt").write_text("quokka\n")
    proj = make(tmp_path / "proj", {"a.md": "my quokka project\n"})
    env = {"HOME": str(home), "USERPROFILE": str(home), "SYSTEMROOT": "C:\\Windows"}
    proc = subprocess.run([sys.executable, "-I", str(SCRIPT), str(proj), "--json"],
                          capture_output=True, text=True, env=env)
    assert proc.returncode == 1 and "denylist" in proc.stdout


# -------------------------------------------------------------------- allow

def test_allow_by_fingerprint_glob_and_file(tmp_path):
    make(tmp_path, {"a.md": "mail jordan.rivers@" + "gmail.com\n",
                    "docs/b.md": "mail casey.lane@" + "gmail.com\n",
                    "docs/c.txt": "token " + FAKE_GH + "\n"})
    _, base = run(tmp_path)
    assert len(base["findings"]) == 3
    fp = [f["fingerprint"] for f in base["findings"] if f["file"] == "a.md"][0]
    code, report = run(tmp_path, "--allow", "fp:" + fp, "--allow", "docs/*.md:email")
    assert [f["file"] for f in report["findings"]] == ["docs/c.txt"]
    assert report["summary"]["accepted"] == 2 and code == 1
    (tmp_path / ".privacy-check-allow").write_text("# ok\nrule:secret-github-token\n")
    code, report = run(tmp_path, "--allow", "*.md:email")
    assert report["findings"] == [] and code == 0


# ---------------------------------------------------------- output and modes

def test_text_output_groups_by_severity(tmp_path):
    make(tmp_path, {"a.txt": "x " + FAKE_GH + "\nmail ann.lee@" + "gmail.com\n"})
    proc = subprocess.run([sys.executable, "-I", str(SCRIPT), str(tmp_path),
                           "--no-default-denylist"], capture_output=True, text=True)
    out = proc.stdout
    assert proc.returncode == 1
    assert out.index("HIGH (1)") < out.index("MEDIUM (1)") < out.index("LOW (0)")
    assert "a.txt:1" in out and "fix:" in out and "do not publish" in out


def test_missing_folder_exit_2(tmp_path):
    proc = subprocess.run([sys.executable, "-I", str(SCRIPT), str(tmp_path / "nope")],
                          capture_output=True, text=True)
    assert proc.returncode == 2


def test_dot_git_dir_skipped_when_not_a_repo(tmp_path):
    make(tmp_path, {".git/config": "mail x.y@" + "gmail.com\n", "ok.txt": "fine\n"})
    (tmp_path / ".git" / "HEAD").write_text("junk")  # not a valid repo
    _, report = run(tmp_path)
    assert all(not f["file"].startswith(".git/") for f in report["findings"])


@pytest.mark.skipif(not HAS_GIT, reason="git not installed")
def test_gitignore_respected_in_repo(tmp_path):
    make(tmp_path, {".gitignore": "secret.txt\n", "secret.txt": "k " + FAKE_GH + "\n",
                    "ok.txt": "fine\n"})
    git(tmp_path, "init", "-q")
    code, report = run(tmp_path)
    assert report["mode"] == "git" and report["findings"] == [] and code == 0


@pytest.mark.skipif(not HAS_GIT, reason="git not installed")
def test_git_history_finds_removed_secret_and_author_email(tmp_path):
    make(tmp_path, {"app.py": "token = 1\n"})
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "-c", "user.email=real.person@" + "gmail.com", "commit", "-q", "-m", "one")
    (tmp_path / "app.py").write_text("x = '%s'\n" % FAKE_GH)
    git(tmp_path, "-c", "user.email=noreply@example.com", "commit", "-qam", "two")
    (tmp_path / "app.py").write_text("x = 1\n")
    git(tmp_path, "-c", "user.email=noreply@example.com", "commit", "-qam", "three")

    code, report = run(tmp_path)
    assert code == 0 and report["findings"] == []

    code, report = run(tmp_path, "--git-history")
    assert code == 1
    assert {"secret-github-token", "git-author"} <= rules(report)
    assert "real.person" not in json.dumps(report)
    assert FAKE_GH not in json.dumps(report)
    secret = [f for f in report["findings"] if f["rule"] == "secret-github-token"][0]
    assert secret["commit"] and secret["file"] == "app.py"


@pytest.mark.skipif(not HAS_GIT, reason="git not installed")
def test_git_history_clean_repo_and_noreply_authors(tmp_path):
    make(tmp_path, {"a.txt": "hello\n"})
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "-c", "user.email=1234+me@users.noreply.github.com", "commit", "-qm", "x")
    code, report = run(tmp_path, "--git-history")
    assert code == 0 and report["findings"] == []


def test_overlapping_matches_are_fully_masked():
    """A value matched by two overlapping rules must not leak in the snippet."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import privacy_check as pc
    secret = "sk-" + "ant-" + "api03-" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"
    line = "token = " + secret + "@example.org"
    hits = pc.scan_line(line, pc.FILE_RULES, [])
    snippets = pc.build_snippets(line, hits)
    joined = " ".join(snippets.values())
    assert secret[6:-2] not in joined


def test_product_versions_are_not_ips_but_addresses_still_are(tmp_path):
    (tmp_path / "a.log").write_text(
        "[Message:   BepInEx] BepInEx 5.4.22.0 - Cool Game\n"
        "Unity 2.1.0.3 starting\n"
        "Connecting to 8.21.4.9 now\n"
        "server=9.12.30.4\n", encoding="utf-8")
    out = subprocess.run([sys.executable, "-I", str(SCRIPT), str(tmp_path), "--json", "--no-default-denylist"],
                         capture_output=True, text=True)
    ips = [f for f in json.loads(out.stdout)["findings"] if f["rule"] == "ip"]
    assert sorted(f["line"] for f in ips) == [3, 4]
