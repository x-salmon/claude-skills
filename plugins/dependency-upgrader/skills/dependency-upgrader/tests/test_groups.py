import du_groups as g


def item(eco, name, project=None):
    return {"ecosystem": eco, "name": name, "project": project, "group": None}


def groups_of(items):
    return {i["name"]: i["group"] for i in items}


def test_react_family_groups_together():
    items = [item("npm", n) for n in ("react", "react-dom", "@types/react", "lodash")]
    out = groups_of(g.assign_groups(items))
    assert out["react"] == out["react-dom"] == out["@types/react"] is not None
    assert out["lodash"] is None


def test_types_package_joins_its_base_only_when_both_outdated():
    out = groups_of(g.assign_groups([item("npm", "@types/express"), item("npm", "express")]))
    assert out["express"] == out["@types/express"] and out["express"]
    assert groups_of(g.assign_groups([item("npm", "@types/express")]))["@types/express"] is None


def test_scoped_types_naming():
    assert g.types_base("npm", "@types/babel__core") == "@babel/core"
    out = groups_of(g.assign_groups([item("npm", "@types/babel__core"), item("npm", "@babel/core")]))
    assert out["@babel/core"] == out["@types/babel__core"] and out["@babel/core"]


def test_prefix_family_needs_two_members():
    assert groups_of(g.assign_groups([item("npm", "@babel/core")]))["@babel/core"] is None
    out = groups_of(g.assign_groups([item("npm", "@babel/core"), item("npm", "@babel/preset-env")]))
    assert out["@babel/core"] == out["@babel/preset-env"]


def test_pip_stubs_and_family():
    out = groups_of(g.assign_groups([item("pip", "types-requests"), item("pip", "requests"),
                                     item("pip", "boto3"), item("pip", "botocore")]))
    assert out["types-requests"] == out["requests"]
    assert out["boto3"] == out["botocore"] != out["requests"]


def test_pip_names_compared_case_insensitively():
    out = groups_of(g.assign_groups([item("pip", "types-PyYAML"), item("pip", "pyyaml")]))
    assert out["pyyaml"] == out["types-PyYAML"] and out["pyyaml"]


def test_other_ecosystems():
    assert g.family_key("cargo", "serde_derive") == g.family_key("cargo", "serde")
    assert g.family_key("go", "k8s.io/client-go") == g.family_key("go", "k8s.io/api")
    assert g.family_key("dotnet", "Microsoft.EntityFrameworkCore.Design") == g.family_key("dotnet", "Microsoft.EntityFrameworkCore")
    assert g.family_key("npm", "serde") is None


def test_custom_groups_merge_and_ignore_missing():
    items = [item("npm", "a"), item("npm", "b"), item("npm", "c")]
    out = groups_of(g.assign_groups(items, ["a, c, not-outdated"]))
    assert out["a"] == out["c"] and out["a"] and out["b"] is None


def test_custom_group_joins_two_families():
    items = [item("npm", "react"), item("npm", "react-dom"), item("npm", "acme-ui")]
    out = groups_of(g.assign_groups(items, ["react,acme-ui"]))
    assert out["react"] == out["react-dom"] == out["acme-ui"]


def test_same_package_in_two_dotnet_projects_stays_separate():
    items = [item("dotnet", "Newtonsoft.Json", "a/A.csproj"), item("dotnet", "Newtonsoft.Json", "b/B.csproj")]
    assert groups_of(g.assign_groups(items))["Newtonsoft.Json"] is None
