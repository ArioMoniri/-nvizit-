# ruff: noqa: S603, S607  (git, run on refs the reviewer names)
import subprocess
import sys

import yaml

REPO = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()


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
        its = d["items"]
        its = its if isinstance(its, list) else [dict(id=k, **v) for k, v in its.items()]
        for i in its:
            if i.get("red_flag"):
                res[(d["pack_id"], i["id"])] = (
                    i.get("tier"),
                    i.get("text_tr"),
                    i.get("kind") or i.get("type"),
                )
        for t in d.get("tier_overrides") or []:
            res[(d["pack_id"], "override:" + t["item"])] = (t.get("tier"), t.get("ask_always"), None)
        res[(d["pack_id"], "scripts")] = tuple(
            sorted((s["id"], s.get("text_tr")) for s in d.get("red_scripts") or [])
        )
    return res


A, B, C = (load(r) for r in sys.argv[1:4])
for k in sorted(set(A) | set(B)):
    for side, S in (("A", A), ("B", B)):
        if k in S and C.get(k) != S[k]:
            print(side, k, "\n   was:", str(S[k])[:300], "\n   now:", str(C.get(k))[:300])
