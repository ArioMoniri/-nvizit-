import sys, os, json
from PIL import Image, ImageChops
g, g2, n = sys.argv[1:4]
rows = []
for f in sorted(os.listdir(n)):
    if not f.endswith(".png"): continue
    def cnt(a, b):
        if not os.path.exists(a) or not os.path.exists(b): return None
        A, B = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
        if A.size != B.size: return -1
        d = ImageChops.difference(A, B).convert("L").point(lambda v: 255 if v else 0)
        return sum(1 for v in d.getdata() if v)
    rows.append({"shot": f, "new_vs_gate": cnt(os.path.join(g, f), os.path.join(n, f)), "gate2_vs_gate": cnt(os.path.join(g, f), os.path.join(g2, f))})
for r in rows: print("PDCMP " + json.dumps(r))
