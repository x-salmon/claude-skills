"""Packages that must move together. See references/lockstep-groups.md."""
import re

# (ecosystem, group key, members). A member ending in '*' is a prefix.
FAMILIES = [
    ("npm", "react", ["react", "react-dom", "react-is", "react-test-renderer", "@types/react", "@types/react-dom"]),
    ("npm", "@babel", ["@babel/*"]),
    ("npm", "@angular", ["@angular/*", "@angular-devkit/*"]),
    ("npm", "@typescript-eslint", ["@typescript-eslint/*"]),
    ("npm", "jest", ["jest", "babel-jest", "ts-jest", "jest-environment-jsdom", "@jest/*"]),
    ("npm", "@nestjs", ["@nestjs/*"]),
    ("npm", "@aws-sdk", ["@aws-sdk/*", "@smithy/*"]),
    ("npm", "@mui", ["@mui/*"]),
    ("npm", "storybook", ["storybook", "@storybook/*"]),
    ("npm", "vue", ["vue", "@vue/compiler-sfc", "@vue/server-renderer", "vue-template-compiler"]),
    ("npm", "next", ["next", "eslint-config-next", "@next/*"]),
    ("pip", "boto", ["boto3", "botocore", "s3transfer"]),
    ("pip", "opentelemetry", ["opentelemetry-*"]),
    ("cargo", "serde", ["serde", "serde_derive"]),
    ("cargo", "clap", ["clap", "clap_derive", "clap_builder", "clap_lex"]),
    ("go", "k8s.io", ["k8s.io/*"]),
    ("go", "otel", ["go.opentelemetry.io/otel*"]),
    ("dotnet", "efcore", ["Microsoft.EntityFrameworkCore*"]),
    ("dotnet", "aspnetcore", ["Microsoft.AspNetCore.*"]),
    ("dotnet", "msext", ["Microsoft.Extensions.*"]),
    ("dotnet", "xunit", ["xunit", "xunit.*"]),
    ("dotnet", "opentelemetry", ["OpenTelemetry*"]),
]


def _matches(member, name):
    return name.startswith(member[:-1]) if member.endswith("*") else name == member


def family_key(ecosystem, name):
    for eco, key, members in FAMILIES:
        if eco == ecosystem and any(_matches(m, name) for m in members):
            return f"{ecosystem}:{key}"
    return None


def types_base(ecosystem, name):
    """Return the package a stub/types package belongs to, or None."""
    if ecosystem == "npm" and name.startswith("@types/"):
        base = name[len("@types/"):]
        return "@" + base.replace("__", "/", 1) if "__" in base else base
    if ecosystem == "pip":
        n = name.lower()
        if n.startswith("types-"):
            return n[len("types-"):]
        if n.endswith("-stubs"):
            return n[:-len("-stubs")]
    return None


def assign_groups(items, custom=()):
    """Set item['group'] (a key) for packages that must move together. Only groups with 2+
    members in the outdated list are kept. ``custom`` is a list of "a,b,c" strings."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    ids = {(i["ecosystem"], i["name"], i.get("project")): i for i in items}
    by_name = {}
    for k in ids:
        by_name.setdefault((k[0], k[1] if k[0] != "pip" else k[1].lower()), []).append(k)
    for k in ids:
        find(k)
        eco, name = k[0], k[1]
        base = types_base(eco, name)
        if base:
            for other in by_name.get((eco, base.lower() if eco == "pip" else base), []):
                union(k, other)
        fam = family_key(eco, name)
        if fam:
            union(k, ("family", fam))
    for n, spec in enumerate(custom):
        names = {s.strip().lower() for s in spec.split(",") if s.strip()}
        members = [k for k in ids if k[1].lower() in names]
        for m in members[1:]:
            union(members[0], m)
    clusters = {}
    for k in ids:
        clusters.setdefault(find(k), []).append(k)
    for root, members in clusters.items():
        if len(members) < 2:
            continue
        label = sorted(m[1] for m in members)[0]
        label = re.sub(r"^@types/", "", label)
        for m in members:
            ids[m]["group"] = f"{members[0][0]}:{label}"
    return items
