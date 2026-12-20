#!/usr/bin/env bash
# Önvizit pod probe 4: read-only. Prints the published request formats (OpenAPI) of the local speech,
# model and de-identification services: endpoint paths, methods and field names only. Sends no audio or text.
# Run:   bash pod-probe4.sh <port> [<port> ...] > pod-probe4.txt 2>&1   (the local service ports from pod-probe3)
set -u
for p in "$@"; do
  echo "== port $p"
  curl -s -m 5 "http://127.0.0.1:$p/openapi.json" -o /tmp/.p4 2>/dev/null || { echo "no openapi"; continue; }
  python3 - "$p" <<'EOF'
import json, sys
try:
    d = json.load(open("/tmp/.p4"))
except Exception:
    print("no openapi (not JSON)"); sys.exit()
comps = d.get("components", {}).get("schemas", {})
def fields(ref):
    name = ref.split("/")[-1]
    s = comps.get(name, {})
    req = set(s.get("required", []))
    out = []
    for k, v in s.get("properties", {}).items():
        t = v.get("type") or v.get("$ref", "").split("/")[-1] or "/".join(x.get("type", "?") for x in v.get("anyOf", []))
        default = f"={v['default']!r}" if "default" in v and not isinstance(v["default"], (dict, list)) else ""
        enum = f" one of {v['enum']}" if "enum" in v else ""
        out.append(f"{k}{'*' if k in req else ''}:{t}{default}{enum}")
    return name + "(" + ", ".join(out) + ")"
for path, ops in d.get("paths", {}).items():
    for method, op in ops.items():
        if method not in ("get", "post", "put"):
            continue
        body = op.get("requestBody", {}).get("content", {})
        shapes = []
        for ctype, c in body.items():
            ref = c.get("schema", {}).get("$ref")
            shapes.append(ctype + ": " + (fields(ref) if ref else json.dumps(c.get("schema", {}))[:200]))
        params = [p.get("name") for p in op.get("parameters", [])]
        resp = op.get("responses", {}).get("200", {}).get("content", {})
        rtypes = list(resp.keys())
        rref = next((c.get("schema", {}).get("$ref") for c in resp.values() if c.get("schema", {}).get("$ref")), None)
        print(f"  {method.upper()} {path}  params={params}  body=[{'; '.join(shapes)}]  returns={rtypes} {fields(rref) if rref else ''}")
EOF
done
rm -f /tmp/.p4
for p in "$@"; do echo "== port $p models"; curl -s -m 5 "http://127.0.0.1:$p/v1/models" | head -c 400; echo; done
