#!/usr/bin/env python3
"""Check the change map against a real JSON Schema validator.

    python3 tests/test_against_validator.py --spec ../open-data-contract-standard

Takes every example contract ODCS ships at each release, relabels it for a later release, and
validates it there. Every failure must sit on a field the change map says can break. Then it
checks the headline claims one by one. Needs jsonschema and pyyaml.
"""
import argparse, copy, re, sys
from pathlib import Path
import json, yaml
from jsonschema import Draft201909Validator as V
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build_data as B

ap = argparse.ArgumentParser(); ap.add_argument("--spec", required=True); spec = ap.parse_args().spec
data, snaps, _ = B.build(spec)
FILES = {v["v"]: v["file"] for v in B.CUR["versions"]}
schema = {v: V(json.loads(B.git(spec, "show", f"v{v}:{f}"))) for v, f in FILES.items()}
fails = []


class Loader(yaml.SafeLoader): pass
Loader.yaml_implicit_resolvers = {k: [x for x in v if x[0] != "tag:yaml.org,2002:timestamp"] for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()}


def leaves(errors):
    for e in errors:
        if e.context: yield from leaves(e.context)
        yield e


def where(e):
    """An error's place in the contract, written the way the change map writes it."""
    path = ""
    for p in e.absolute_path: path += "[]" if isinstance(p, int) else ("." if path else "") + p
    path = re.sub(r"(\.properties\[\]|\.items)(\.properties\[\]|\.items)+", ".properties[]", path).replace(".items.", ".properties[].")
    for s in B.SHARED:
        if re.search(rf"(^|\.){s}(\[\]|\.|$)", path): path = s + re.split(rf"(?:^|\.){s}(?=\[|\.|$)", path)[-1]
    if e.validator == "required":
        path = (path + "." if path else "") + re.match(r"'(.+?)'", e.message).group(1)
    return path


def plain(p): return re.sub(r"\{[^}]*\}", "", p).replace(" (shared block)", "")


def bump(doc, v): d = copy.deepcopy(doc); d["apiVersion"] = "v" + v; return d


print("Example contracts, relabelled for a later release")
for i, a in enumerate(B.VERSIONS):
    names = [n for n in B.git(spec, "ls-tree", "-r", "--name-only", "v" + a, "docs/examples").split() if n.endswith((".yaml", ".yml"))]
    docs = []
    for n in names:
        try: d = yaml.load(B.git(spec, "show", f"v{a}:{n}"), Loader)
        except yaml.YAMLError: continue
        if isinstance(d, dict) and schema[a].is_valid(d): docs.append((n, d))
    for b in B.VERSIONS[i + 1:]:
        rows = data["pairs"][f"{a}>{b}"]
        flagged = {plain(x) for p, r in rows.items() if r["b"] for x in (p, r.get("was", p))}
        bad = 0
        for n, d in docs:
            errs = list(schema[b].iter_errors(bump(d, b)))
            if not errs: continue
            bad += 1
            places = {where(e) for e in leaves(errs)}
            def covered(w): return any(w == f or w.startswith(f + ".") or w.startswith(f + "[]") or re.sub(r"\[\]$", "", w) == f for f in flagged if f) or (w == "" and "" in flagged)
            if not any(covered(w) for w in places): fails.append(f"{a}>{b} {n}: failure not on the map: {sorted(places)[:5]}")
        if not flagged and bad: fails.append(f"{a}>{b}: map says nothing breaks, {bad} examples fail")
        print(f"  {a} > {b}: {len(docs):2} valid examples, {bad:2} fail; map flags {sum(r['b'] for r in rows.values())} fields")

print("Headline claims")
base = {"version": "1.0.0", "kind": "DataContract", "apiVersion": "v3.1.0", "id": "x", "status": "active"}
dated = lambda v, d: V(json.loads(B.git(spec, "show", f"HEAD:schema/odcs-json-schema-v{v}-{d}.json")))
def quality(q): return {**base, "schema": [{"name": "t", "quality": [q]}]}
def claim(text, got, want):
    print(f"  {'ok  ' if got == want else 'FAIL'} {text}")
    if got != want: fails.append(text)
two = quality({"type": "library", "metric": "rowCount", "mustBeGreaterThan": 0, "mustBeLessThan": 100})
host = {**base, "servers": [{"server": "s", "type": "postgres"}]}
urn = {**base, "schema": [{"name": "t", "id": "fdir:ISU:TAD"}]}
rule = quality({"type": "library", "rule": "duplicateCount", "mustBe": 0})
claim("two operators: fails v3.1.0 on release day", schema["3.1.0"].is_valid(two), False)
claim("two operators: passes v3.1.0 file dated 2026-10-29", dated("3.1.0", "20261029").is_valid(two), True)
claim("two operators: fails v3.2.0 on release day", schema["3.2.0"].is_valid(bump(two, "3.2.0")), False)
claim("two operators: passes v3.2.0 file dated 2026-10-29", dated("3.2.0", "20261029").is_valid(bump(two, "3.2.0")), True)
claim("Postgres server with no host: fails on release day", schema["3.1.0"].is_valid(host), False)
claim("Postgres server with no host: passes file dated 2025-12-29", dated("3.1.0", "20251229").is_valid(host), True)
claim("Postgres server with no host: fails again from 2026-02-25", dated("3.1.0", "20260225").is_valid(host), False)
claim("id with colons: fails v3.1.0 on release day", schema["3.1.0"].is_valid(urn), False)
claim("id with colons: passes v3.1.0 file dated 2026-09-08", dated("3.1.0", "20260908").is_valid(urn), True)
claim("library check using rule: valid in v3.0.2", schema["3.0.2"].is_valid(bump(rule, "3.0.2")), True)
claim("library check using rule: fails v3.1.0", schema["3.1.0"].is_valid(rule), False)
unruled = [f"{k} {p}" for k, rows in data["pairs"].items() for p, r in rows.items() if any(c[0] == "U" for c in r["x"])]
claim("no pattern change is left without a ruling", unruled, [])
print("\n".join(fails) or "all checks pass"); sys.exit(bool(fails))
