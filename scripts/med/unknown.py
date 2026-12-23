# ruff: noqa: S603, S607  (git, run on refs the reviewer names)
import json
import subprocess
import sys

import yaml

REPO = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()


def walk(w, acc):
    if isinstance(w, dict):
        if "item" in w:
            acc.add((w["item"], json.dumps({k: v for k, v in w.items() if k != "item"}, sort_keys=True)))
        for v in w.values():
            walk(v, acc)
    elif isinstance(w, list):
        for v in w:
            walk(v, acc)
    return acc


def load(ref):
    out = subprocess.run(
        ["git", "-C", REPO, "ls-tree", "--name-only", ref, "content/packs/"],
        capture_output=True,
        text=True,
    ).stdout.split()
    res = {}
    for f in out:
        if not f.endswith(".yaml"):
            continue
        d = yaml.safe_load(
            subprocess.run(["git", "-C", REPO, "show", f"{ref}:{f}"], capture_output=True, text=True).stdout
        )
        if not isinstance(d, dict) or "items" not in d:
            continue
        for r in d.get("yellow_rules") or []:
            if "unknown" in r["id"]:
                res[(d["pack_id"], r["id"])] = walk(r["when"], set())
        for r in d.get("red_rules") or []:
            res[(d["pack_id"], r["id"])] = walk(r["when"], set())
    return res


A, B, C = (load(r) for r in sys.argv[1:4])
for k in sorted(set(A) | set(B)):
    c = C.get(k)
    if c is None:
        print("missing", k)
        continue
    for side, S in (("A", A), ("B", B)):
        if k in S and S[k] - c:
            print(k, side, "leaves lost:", sorted(S[k] - c), "| C adds:", sorted(c - S[k])[:6])
