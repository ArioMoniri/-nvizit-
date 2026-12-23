import json
import sys

sys.path.insert(0, "packages/protocols/tests")
from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.understand import tokens, understand
from properties.machine import REGISTRY

items = json.load(open(sys.argv[1]))
out = {}
for d, i, _kind in items:
    p = REGISTRY.pack(d)
    if i not in p.items:
        continue
    t = item_terms(p, i, [REGISTRY.localized(d, "tr")])
    words = sorted({w for w in tokens(p.items[i].label_tr) if len(w) >= 3})
    for w in words:
        for s in (f"{w} yok", f"{w} mafi", f"{w} yoktur", f"hayır {w} yok"):
            u = understand(t, s)
            out[f"{d} {i} | {s}"] = [
                u.intent,
                getattr(u, "abstain", None),
                sorted({(str(c.value), c.confidence) for c in u.candidates}),
                p.items[i].label_tr,
            ]
json.dump(out, open(sys.argv[2], "w"), ensure_ascii=False)
print(len(out))
