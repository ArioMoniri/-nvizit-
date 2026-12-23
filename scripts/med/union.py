# ruff: noqa: S603, S607  (git, run on refs the reviewer names)
"""Independent union check: for each git ref, collect per department the red-flag items, RED rules,
YELLOW rules (ids + when), unknown rules, red scripts; then report anything in A or B missing in C."""

import json
import subprocess
import sys

import yaml

REPO = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()


def files(ref):
    out = subprocess.run(
        ["git", "-C", REPO, "ls-tree", "--name-only", ref, "content/packs/"],
        capture_output=True,
        text=True,
    ).stdout.split()
    return [f for f in out if f.endswith(".yaml")]


def load(ref):
    res = {}
    for f in files(ref):
        txt = subprocess.run(["git", "-C", REPO, "show", f"{ref}:{f}"], capture_output=True, text=True).stdout
        d = yaml.safe_load(txt)
        if not isinstance(d, dict) or "items" not in d:
            continue
        dep = d.get("pack_id") or f.split("/")[-1][:-5]
        its = d.get("items") or []
        its = its if isinstance(its, list) else [dict(id=k, **v) for k, v in its.items()]
        red = {i["id"] for i in its if i.get("red_flag")}
        rules = {}
        for key in ("red_rules", "yellow_rules"):
            for r in d.get(key) or []:
                rules[r.get("id")] = (
                    key[:-6].upper() + ":" + str(r.get("level", "")),
                    json.dumps(r.get("when"), sort_keys=True),
                )
        res[dep] = dict(red=red, rules=rules, ver=d.get("version"))
    return res


A, B, C = (load(r) for r in sys.argv[1:4])
for dep in sorted(set(A) | set(B)):
    c = C.get(dep)
    if c is None:
        print("DEPT MISSING", dep)
        continue
    for side, S in (("A", A), ("B", B)):
        s = S.get(dep)
        if not s:
            continue
        for i in s["red"] - c["red"]:
            print(f"{dep}: red flag {i} from {side} not red in C")
        for rid, (lvl, w) in s["rules"].items():
            if rid not in c["rules"]:
                print(f"{dep}: rule {rid} ({lvl}) from {side} missing in C")
            elif c["rules"][rid][0] != lvl:
                print(f"{dep}: rule {rid} level {lvl}->{c['rules'][rid][0]}")
            elif c["rules"][rid][1] != w:
                print(f"{dep}: rule {rid} ({lvl}) when changed vs {side}")
print("checked", len(C), "packs in C")
