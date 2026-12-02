import json
import sys

import pytest

CSV = "id,name,age\n1,Ana,30\n2,Bo,41\n3,Cy,29\n"


@pytest.fixture
def f(write):
    return write("people.csv", CSV)


def test_profile_text(cli, f):
    r = cli("profile", f)
    assert r.returncode == 0
    for needle in ("FILE people.csv", "TABLE people: 3 rows, 3 columns", "stats: statistics cover all 3 rows",
                   "likely primary key: id", "COLUMNS", "numeric: min 29"):
        assert needle in r.stdout


def test_profile_json_is_valid_and_ascii(cli_json, f, write):
    data = cli_json("profile", f, "--json")
    assert data["tool"] == "data-file-profiler" and data["tables"][0]["rows"] == 3
    r = json.dumps(data)
    assert r.isascii()


def test_profile_markdown(cli, f):
    r = cli("profile", f, "--markdown")
    assert r.returncode == 0 and r.stdout.startswith("# Profile: `people.csv`")
    assert "| column | type |" in r.stdout


def test_json_and_markdown_are_exclusive(cli, f):
    assert cli("profile", f, "--json", "--markdown").returncode == 2


def test_output_file(cli, f, tmp_path):
    out = tmp_path / "report.md"
    r = cli("profile", f, "--markdown", "--output", out)
    assert r.returncode == 0 and out.read_text(encoding="utf-8").startswith("# Profile")


def test_sample_banner_is_loud(cli, write):
    p = write("big.csv", "n\n" + "".join(f"{i}\n" for i in range(500)))
    assert "SAMPLED:" in cli("profile", p, "--sample", "50").stdout
    assert "first 20 rows" in cli("profile", p, "--max-rows", "20").stdout


def test_max_columns_limits_text_output(cli, write):
    p = write("w.csv", ",".join(f"c{i}" for i in range(10)) + "\n" + ",".join("1" * 10) + "\n")
    out = cli("profile", p, "--max-columns", "3").stdout
    assert "c2  " in out and "c3  " not in out and "7 more columns" in out


def test_schema_commands(cli, f):
    assert json.loads(cli("schema", f).stdout)["properties"]["id"] == {"type": "integer"}
    assert "CREATE TABLE" in cli("schema", f, "--to", "sql", "--dialect", "sqlite").stdout
    assert "@dataclass" in cli("schema", f, "--to", "dataclass").stdout
    assert "BaseModel" in cli("schema", f, "--to", "pydantic").stdout


def test_diff_command_and_exit_code(cli, f, write):
    other = write("other.csv", "id,name,age,extra\n1,Ana,30,x\n")
    r = cli("diff", f, other)
    assert r.returncode == 0 and "column added" in r.stdout
    assert cli("diff", f, other, "--exit-code").returncode == 1
    assert cli("diff", f, f, "--exit-code").returncode == 0
    assert json.loads(cli("diff", f, other, "--json").stdout)["schema_changed"] is True


def test_head_command(cli, f):
    r = cli("head", f, "-n", "2")
    assert r.returncode == 0 and "Ana" in r.stdout and "Cy" not in r.stdout
    assert cli("head", f, "--columns", "name", "--json").returncode == 0


def test_source_options_pass_through(cli, write):
    p = write("x.txt", "a|b\n1|2\n")
    out = json.loads(cli("profile", p, "--json", "--delimiter", "pipe", "--encoding", "utf-8").stdout)
    assert out["tables"][0]["meta"]["delimiter"] == "|"
    out = json.loads(cli("profile", p, "--json", "--input-format", "csv", "--no-header").stdout)
    assert out["tables"][0]["rows"] == 2


def test_errors_exit_with_code_2_and_no_traceback(cli, tmp_path):
    r = cli("profile", tmp_path / "missing.csv")
    assert r.returncode == 2 and r.stderr.startswith("error:") and "Traceback" not in r.stderr
    assert cli("profile").returncode == 2                      # argparse usage error
    assert cli("profile", "x.csv", "--sample", "0").returncode == 2


def test_unicode_output_does_not_crash_the_console_encoding(cli, write):
    p = write("u.csv", "name\ncaf\u00e9 \u2603\nna\u00efve\n")
    r = cli("profile", p)
    assert r.returncode == 0 and "caf" in r.stdout


def test_runs_under_isolated_mode_from_another_directory(skill_dir, write, tmp_path):
    import subprocess
    p = write("sub.csv", CSV)
    r = subprocess.run([sys.executable, "-I", str(skill_dir / "scripts" / "dfp.py"), "profile", p],
                       capture_output=True, text=True, cwd=str(tmp_path))
    assert r.returncode == 0


def test_a_planted_module_next_to_the_data_is_not_imported(skill_dir, tmp_path):
    import subprocess
    (tmp_path / "json.py").write_text("raise SystemExit('planted module imported')\n")
    (tmp_path / "d.csv").write_text(CSV)
    r = subprocess.run([sys.executable, "-I", str(skill_dir / "scripts" / "dfp.py"), "profile", "d.csv"],
                       capture_output=True, text=True, cwd=str(tmp_path))
    assert r.returncode == 0 and "planted" not in r.stdout + r.stderr


def test_version_flag(cli):
    assert "data-file-profiler 1.0.0" in cli("--version").stdout


def test_head_json_has_no_raw_secrets_when_masked(cli, write):
    p = write("p.csv", "email\nana@example.com\n")
    assert "ana@example.com" not in cli("head", p, "--mask-pii", "--json").stdout
