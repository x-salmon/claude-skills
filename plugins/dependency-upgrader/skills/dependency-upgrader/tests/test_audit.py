from pathlib import Path

import pytest

import du_audit as a
import du_common as common

FIX = Path(__file__).parent / "fixtures"


def test_npm_v7_audit():
    out = a.load(FIX / "npm_audit_v7.json")
    assert out["npm"]["acme-ui"] == {"severity": "high", "fixes": ["1.2.5"]}
    assert out["npm"]["mini-log"]["severity"] == "low"


def test_npm_v6_and_pnpm_advisories_shape():
    out = a.parse_audit('{"advisories": {"1": {"module_name": "left-pad", "severity": "critical"}, '
                        '"2": {"module_name": "left-pad", "severity": "low"}}}')
    assert out["npm"]["left-pad"]["severity"] == "critical"


def test_pip_audit_dict_and_list_shapes():
    out = a.load(FIX / "pip_audit.json")
    assert list(out["pip"]) == ["requests"] and out["pip"]["requests"]["fixes"] == ["2.31.0"]
    old = a.parse_audit('[{"name": "Flask_Cors", "version": "1", "vulns": [{"id": "x", "fix_versions": []}]}]')
    assert "flask-cors" in old["pip"]


def test_cargo_audit():
    out = a.load(FIX / "cargo_audit.json")
    assert out["cargo"]["rand"]["fixes"] == ["0.8.6"]


@pytest.mark.parametrize("text", ["", "not json", "{}", "[]", '{"vulnerabilities": 3}'])
def test_unrecognised_is_empty(text):
    assert a.parse_audit(text) == {}


def test_load_errors(tmp_path):
    with pytest.raises(common.DuError):
        a.load(tmp_path / "missing.json")
    (tmp_path / "x.json").write_text("{}", encoding="utf-8")
    with pytest.raises(common.DuError):
        a.load(tmp_path / "x.json")


def test_lookup_normalises_pip_names():
    audit = {"pip": {"flask-cors": {"severity": "high", "fixes": []}}}
    assert a.lookup(audit, "pip", "Flask_Cors")
    assert a.lookup(audit, "npm", "Flask_Cors") is None
    assert a.lookup(None, "npm", "x") is None


def test_run_audits_uses_tools_when_present(npm_project, fake):
    import json
    from conftest import bad
    fake.on(["npm", "audit"], result=bad((FIX / "npm_audit_v7.json").read_text(encoding="utf-8")))  # exits 1 with findings
    from du_detect import detect
    warnings = []
    out = a.run_audits(npm_project, detect(npm_project), warnings)
    assert "acme-ui" in out["npm"] and warnings == []


def test_run_audits_warns_when_tool_missing(tmp_path, fake):
    from conftest import write
    from du_detect import detect
    write(tmp_path / "requirements.txt", "requests==2.28.0\n")
    fake.present.discard("pip-audit")
    warnings = []
    assert a.run_audits(tmp_path, detect(tmp_path), warnings) == {}
    assert "pip-audit" in warnings[0]
