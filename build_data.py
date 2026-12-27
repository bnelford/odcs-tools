#!/usr/bin/env python3
"""Build data/odcs.js from the release tags of bitol-io/open-data-contract-standard.

    python3 build_data.py --spec ../open-data-contract-standard
    python3 build_data.py --spec ... --check     # exit 1 if data/odcs.js is stale
    python3 build_data.py --spec ... --review    # list pattern changes no ruling settles

The clone is read with `git show`; nothing is checked out. Standard library only.
"""
import argparse, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "odcs.js"
CUR = json.loads((ROOT / "curation.json").read_text())
VERSIONS = [v["v"] for v in CUR["versions"]]
# Blocks reused all over the contract. Each is listed once, not at every place it appears.
SHARED = {"customProperties", "authoritativeDefinitions", "synonyms", "quality", "context"}
NUMERIC = {"minimum": 1, "exclusiveMinimum": 1, "minLength": 1, "minItems": 1, "maximum": -1, "maxLength": -1, "maxItems": -1}


class Flattener:
    """Turns one JSON Schema into {path as a contract author writes it: facets}."""

    def __init__(self, schema):
        self.defs = schema.get("$defs", {})
        self.fields = {}
        self.emit("", schema, False)
        self.expand("", schema, (), "")

    def ref(self, r):
        node = self.defs
        for part in r.split("/")[2:]:
            node = node[part]
        return node

    def chain(self, node):
        """The node and everything it directly points at with $ref."""
        nodes, names = [node], []
        while "$ref" in nodes[-1]:
            names.append(nodes[-1]["$ref"].split("/")[-1])
            nodes.append(self.ref(nodes[-1]["$ref"]))
        return nodes, names

    # -- facets of a single value -------------------------------------------------
    def facets(self, node):
        nodes, names = self.chain(node)
        f = {"types": set(), "enum": None, "alt": 0}
        for n in nodes:
            t = n.get("type")
            f["types"] |= set(t if isinstance(t, list) else [t] if t else [])
            if "enum" in n: f["enum"] = sorted(map(str, n["enum"]))
            for k in ("pattern", "format", "default", "uniqueItems", *NUMERIC):
                if k in n and k not in f: f[k] = n[k]
            if "pattern" in n and "patdef" not in f: f["patdef"] = names[nodes.index(n) - 1] if nodes.index(n) else ""
            if n.get("deprecated") or re.search(r"\bdeprecated\b", n.get("description", ""), re.I): f["deprecated"] = True
            if "desc" not in f and n.get("description"): f["desc"] = re.sub(r"\s+", " ", n["description"]).strip()
            if n.get("additionalProperties") is False or n.get("unevaluatedProperties") is False: f["closed"] = True
            for b in (n.get("oneOf") or []) + (n.get("anyOf") or []):
                g = self.facets(b)
                f["types"] |= g["types"]
                if g.get("closed"): f["closed"] = True
        return f

    def emit(self, path, node, required):
        f = self.facets(node)
        if required: f["required"] = True
        items = self.item(node)
        if items is not None:
            g = self.facets(items)
            f["items"] = g["types"]
            for k in ("enum", "pattern", "patdef", "closed"):
                if g.get(k) and not f.get(k): f[k] = g[k]
        old = self.fields.get(path)
        if old:  # the same shared block reached twice: keep what is true everywhere
            if not f.get("required"): old.pop("required", None)
            if not f.get("closed"): old.pop("closed", None)
            old["types"] |= f["types"]
            return
        self.fields[path] = f

    def item(self, node):
        for n in self.chain(node)[0]:
            if isinstance(n.get("items"), dict): return n["items"]
            for b in (n.get("oneOf") or []) + (n.get("anyOf") or []):
                if self.item(b) is not None: return self.item(b)
        return None

    # -- objects ------------------------------------------------------------------
    def members(self, node, label="", loose=False, out=None):
        """Collect properties through $ref, allOf, if/then, and oneOf/anyOf branches."""
        out = out if out is not None else {"props": [], "required": set(), "choice": {}, "forbid": set()}
        for n in self.chain(node)[0]:
            for name, sub in (n.get("properties") or {}).items(): out["props"].append((label, name, sub))
            if not loose: out["required"] |= {(label, r) for r in n.get("required", [])}
            if "required" in (n.get("not") or {}): out["forbid"] |= set(n["not"]["required"])
            for b in n.get("allOf") or []:
                if "if" in b:
                    for lab in self.labels(b): self.members(b["then"], lab, loose, out)
                else: self.members(b, label, loose, out)
            for kind in ("oneOf", "anyOf"):
                branches = n.get(kind) or []
                names = [b["required"][0] for b in branches if b.get("required") and "type" not in b]
                if names and len(names) == len(branches): out["choice"][label] = [kind, sorted(names)]
                for b in branches:
                    if self.facets(b)["types"] <= {"array"} and self.item(b) is not None: continue
                    self.members(b, label, loose or "type" not in self.chain(b)[0][-1], out)
        return out

    def labels(self, rule):
        """'type=postgres' style conditions. Server rules use the server definition's name,
        so adding a synonym for a type does not look like a new set of fields."""
        r = rule["then"].get("$ref", "")
        if "/ServerSource/" in r: return [r.split("/")[-1].removesuffix("Server")]
        found = []
        for c in rule["if"].get("anyOf") or [rule["if"]]:
            for k, v in (c.get("properties") or {}).items():
                found += [f"{k}={x}" for x in ([v["const"]] if "const" in v else v.get("enum", []))]
        if not found: raise SystemExit(f"cannot read condition {rule['if']}")
        return found

    def expand(self, path, node, stack, field):
        names = self.chain(node)[1]
        if set(names) & set(stack): return  # recursive (properties inside properties)
        stack = stack + tuple(names)
        m = self.members(node)
        if m["choice"]: self.fields[field].setdefault("choice", {}).update(m["choice"])
        for label, name, sub in m["props"]:
            if name in m["forbid"]: continue
            required = (label, name) in m["required"]
            at = path + (f"{{{label}}}" if label else "")
            full = f"{at}.{name}" if at else name
            if name in SHARED and not label:
                self.emit(full, sub, required)
                self.fields[full].pop("closed", None)  # reported once, on the shared block
                base = name
                self.emit(base + " (shared block)", sub, False)
                self.descend(base + " (shared block)", base, sub, stack)
                continue
            self.emit(full, sub, required)
            self.descend(full, full, sub, stack)

    def descend(self, field, path, sub, stack):
        """Expand what a field holds: an object's fields, and the fields of an array's items."""
        if self.members(sub)["props"]: self.expand(path, sub, stack, field)
        it = self.item(sub)
        if it is not None and self.members(it)["props"]:
            self.expand(path + "[]", it, stack + tuple(self.chain(sub)[1]), field)


# -- comparing two versions of one field ---------------------------------------------
def tset(ts):
    return set(ts) | ({"integer"} if "number" in ts else set())


def show(ts): return " or ".join(sorted(ts)) or "any"


def compare(a, b):
    """List of [effect, text]. Effects: T tighter, L looser, D deprecated, N neutral, U unsettled, W wording."""
    out = []
    ta, tb = tset(a["types"]), tset(b["types"])
    for k, x, y in (("Type", ta, tb), ("Item type", tset(a.get("items", ())), tset(b.get("items", ())))):
        if x == y: continue
        sa, sb = (a["types"], b["types"]) if k == "Type" else (a.get("items", ()), b.get("items", ()))
        breaks = bool(sb) and (not sa or not x <= y)
        out.append(["T" if breaks else "L", f"{k}: {show(sa)} → {show(sb)}"])
    ea, eb = a.get("enum"), b.get("enum")
    if ea != eb:
        if ea is None: out.append(["T", "Now limited to: " + ", ".join(eb)])
        elif eb is None: out.append(["L", "No longer limited to: " + ", ".join(ea)])
        else:
            gone, new = [x for x in ea if x not in eb], [x for x in eb if x not in ea]
            if gone: out.append(["T", "Values removed: " + ", ".join(gone)])
            if new: out.append(["L", "Values added: " + ", ".join(new)])
    if a.get("pattern") != b.get("pattern"):
        pa, pb = a.get("pattern"), b.get("pattern")
        rule = next((r for r in CUR["pattern_rulings"] if r["def"] == b.get("patdef") == a.get("patdef")), None)
        eff = "T" if not pa else "L" if not pb else {"looser": "L", "tighter": "T"}[rule["effect"]] if rule else "U"
        out.append([eff, f"Pattern: {pa or 'none'} → {pb or 'none'}"] + ([rule["reason"]] if pa and pb and rule else []))
    if a.get("required") != b.get("required"):
        out.append(["T", "Now required"] if b.get("required") else ["L", "No longer required"])
    if a.get("closed") != b.get("closed"):
        out.append(["T", "Unknown fields are now rejected here"] if b.get("closed") else ["L", "Unknown fields are now allowed here"])
    ca, cb = a.get("choice", {}), b.get("choice", {})
    word = {"oneOf": "exactly one", "anyOf": "at least one"}
    for lab in sorted(set(ca) | set(cb)):
        x, y = ca.get(lab), cb.get(lab)
        if x == y: continue
        if not x: out.append(["T", f"{lab}: needs {word[y[0]]} of {', '.join(y[1])}"])
        elif not y: out.append(["L", f"{lab}: no longer needs {word[x[0]]} of {', '.join(x[1])}"])
        elif x[1] == y[1]: out.append(["L" if y[0] == "anyOf" else "T", f"{lab}: {word[x[0]]} operator → {word[y[0]]} operator"])
        else: out.append(["U", f"{lab}: choices changed"])
    for k, sign in NUMERIC.items():
        x, y = a.get(k), b.get(k)
        if x == y: continue
        eff = "T" if x is None else "L" if y is None else "T" if (y - x) * sign > 0 else "L"
        out.append([eff, f"{k}: {'none' if x is None else x} → {'none' if y is None else y}"])
    if bool(a.get("uniqueItems")) != bool(b.get("uniqueItems")):
        out.append(["T", "Items must now be unique"] if b.get("uniqueItems") else ["L", "Items may now repeat"])
    if bool(a.get("deprecated")) != bool(b.get("deprecated")):
        out.append(["D", "Marked deprecated"] if b.get("deprecated") else ["N", "No longer marked deprecated"])
    for k in ("format", "default"):
        if a.get(k) != b.get(k): out.append(["N", f"{k.capitalize()}: {json.dumps(a[k]) if k in a else 'none'} → {json.dumps(b[k]) if k in b else 'none'}"])
    if a.get("desc", "") != b.get("desc", ""): out.append(["W", "Description reworded"])
    return out


def verdict(changes):
    effects = {c[0] for c in changes}
    for e, name in (("T", "tighter"), ("U", "review"), ("D", "deprecated"), ("L", "looser"), ("N", "note"), ("W", "reworded")):
        if e in effects: return name
    return "same"


def parent(path):
    p = re.sub(r"\{[^}]*\}$", "", path.rpartition(".")[0]) if "." in path else ""
    return p


def field_of(path, fields):
    """The field entry that describes the object holding `path` (arrays keep it on the array field)."""
    p = re.sub(r"\[\]$", "", parent(path))
    return p + " (shared block)" if p in SHARED else p


def rename(path, inverse=False):
    r = CUR["renames"]
    pairs = [(b, a) for a, b in r["prefixes"]] if inverse else r["prefixes"]
    fields = {b: a for a, b in r["fields"].items()} if inverse else r["fields"]
    if path in fields: return fields[path]
    for a, b in pairs:
        if path.startswith(a + "."): return b + path[len(a):]
    return path


def pair(old, new, crosses):
    """Every field between two versions, keyed by its newest path."""
    rows, used = {}, set()
    for path, f in old.items():
        to = rename(path) if crosses else path
        if to in new and to not in used:
            used.add(to)
            ch = compare(f, new[to])
            leaf = lambda p: re.sub(r".*\.", "", p)
            moved = to != path and (leaf(to) != leaf(path) or "." not in path)
            if moved:
                ch.insert(0, ["T", f"Renamed from {path}"])
                rows[to] = {"c": "renamed", "x": ch, "was": path, "b": 1}
            else:
                v = verdict(ch)
                rows[to] = {"c": v, "x": ch, "b": int(v == "tighter")}
                if to != path: rows[to]["was"] = path
        else:
            home = field_of(to, new)
            closed = bool(new.get(home, {}).get("closed"))
            alive = home in new
            text = ("Field removed. Contracts that still use it are rejected." if closed else
                    "Field removed. It is not rejected, but nothing in the schema checks it any more." if alive else
                    "Removed with the block that held it.")
            rows[path] = {"c": "removed", "x": [["T" if closed else "N", text]], "b": int(closed)}
    for path, f in new.items():
        if path in used: continue
        home = field_of(path, old)
        source = rename(home, True) if crosses else home
        block = path.rpartition(".")[0] + "."
        used_before = any(p.startswith(block) for p in old) if "{" in path else source in old or source == ""
        needed = bool(f.get("required") and used_before)
        rows[path] = {"c": "newreq" if needed else "new", "b": int(needed),
                      "x": [["T", "New and required"] if needed else ["N", "New" + (", required where its block is used" if f.get("required") else ", optional")]]}
    return rows


# -- assembling the page data ----------------------------------------------------------
def git(spec, *args):
    r = subprocess.run(["git", "-C", spec, *args], capture_output=True, text=True)
    if r.returncode: raise SystemExit(r.stderr)
    return r.stdout


def section(path):
    p = path.replace(" (shared block)", "")
    top = re.split(r"[.\[{]", p)[0]
    if path.startswith(("dataset[].columns[]", "schema[].properties[]")): return "Schema: properties"
    if top in ("dataset", "schema"): return "Schema: objects"
    if top == "quality": return "Data quality"
    if top in ("customProperties", "authoritativeDefinitions", "synonyms", "context") and (p != path or p != top): return "Shared blocks"
    return {"servers": "Servers", "team": "Team and roles", "stakeholders": "Team and roles", "roles": "Team and roles",
            "slaProperties": "Service levels", "slaDefaultElement": "Service levels", "slaDefaultColumn": "Service levels",
            "support": "Support and price", "price": "Support and price"}.get(top, "Fundamentals")


def pack(rows): return {k: v for k, v in sorted(rows.items()) if v["c"] != "same"}


def build(spec):
    snaps = {v["v"]: Flattener(json.loads(git(spec, "show", f"v{v['v']}:{v['file']}"))).fields for v in CUR["versions"]}
    at = CUR["renames"]["at"]
    pairs = {}
    for i, a in enumerate(VERSIONS):
        for b in VERSIONS[i + 1:]:
            pairs[f"{a}>{b}"] = pack(pair(snaps[a], snaps[b], VERSIONS.index(a) < VERSIONS.index(at) <= VERSIONS.index(b)))
    # Follow each field through its renames, newest path first.
    lineage = {}
    for v in reversed(VERSIONS):
        for path in snaps[v]:
            key = rename(path) if VERSIONS.index(v) < VERSIONS.index(at) else path
            if key not in lineage: key = key if key in snaps[at] else path
            lineage.setdefault(key, {})[v] = path
    texts, fields = [], []
    tid = {}
    def text(s):
        if s not in tid: tid[s] = len(texts); texts.append(s)
        return tid[s]
    for key, seen in sorted(lineage.items()):
        by = {}
        for v, path in seen.items():
            f = snaps[v][path]
            by[v] = {"t": show(f["types"]) + (f" of {show(f['items'])}" if f.get("items") else ""), "d": text(f.get("desc", ""))}
            if f.get("required"): by[v]["r"] = 1
            if f.get("deprecated"): by[v]["x"] = 1
            if path != key: by[v]["p"] = path
        fields.append({"k": key, "s": section(key), "by": by})
    # Changes made to a release's schema after it was released.
    drift = []
    head = git(spec, "ls-tree", "--name-only", "HEAD", "schema/").split()
    for v in CUR["versions"]:
        name = v["file"].removesuffix(".json")
        dated = sorted(f for f in head if re.fullmatch(re.escape(name) + r"-\d{8}\.json", f) and f[-13:-5] > v["date"].replace("-", ""))
        prev = snaps[v["v"]]
        for f in dated:
            cur = Flattener(json.loads(git(spec, "show", f"HEAD:{f}"))).fields
            groups = {}
            for path, row in pack(pair(prev, cur, False)).items():
                for c in row["x"]:
                    groups.setdefault(json.dumps(c), []).append(path)
            stamp = f"{f[-13:-9]}-{f[-9:-7]}-{f[-7:-5]}"
            drift.append({"v": v["v"], "date": stamp, "changes": [{"c": json.loads(k), "f": p} for k, p in groups.items()]})
            prev = cur
        v["sync"] = compare_all(prev, Flattener(json.loads(git(spec, "show", f"HEAD:{v['file']}"))).fields) if v["file"] in head else None
    return {"versions": [{"v": v["v"], "date": v["date"], "n": sum(1 for k in snaps[v["v"]] if k and "(shared" not in k)} for v in CUR["versions"]],
            "commit": git(spec, "log", "-1", "--format=%h %cs").strip(), "texts": texts, "fields": fields, "pairs": pairs,
            "drift": drift, "notes": CUR["renames"]["notes"]}, snaps, {v["v"]: v["sync"] for v in CUR["versions"]}


def compare_all(a, b): return len(pack(pair(a, b, False)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True); ap.add_argument("--check", action="store_true"); ap.add_argument("--review", action="store_true")
    o = ap.parse_args()
    data, snaps, sync = build(o.spec)
    body = ("// Generated by build_data.py from bitol-io/open-data-contract-standard. Do not edit by hand.\n"
            "// Field descriptions are quoted from ODCS, Copyright The Bitol Contributors, Apache License 2.0.\n"
            "window.ODCS = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    if o.check:
        ok = OUT.exists() and OUT.read_text() == body
        print("data/odcs.js is current" if ok else "data/odcs.js is stale"); sys.exit(not ok)
    OUT.write_text(body)
    print(f"{OUT.name}: {len(body) // 1024} KB, {len(data['fields'])} fields; unsynced rolling files: {sync}")
    for a, b in zip(VERSIONS, VERSIONS[1:]):
        rows = data["pairs"][f"{a}>{b}"]; n = {}
        for r in rows.values(): n[r["c"]] = n.get(r["c"], 0) + 1
        print(f"  {a} > {b}: {n}, can break {sum(r['b'] for r in rows.values())}")
    if o.review:
        for k, rows in data["pairs"].items():
            for p, r in rows.items():
                if any(c[0] == "U" for c in r["x"]): print("  review", k, p, r["x"])


if __name__ == "__main__": main()
