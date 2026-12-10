#!/usr/bin/env python3
"""Every OpenBao transit call the api makes must be allowed by the onvizit-api policy in init.sh.

A missing path only fails at runtime with "permission denied" (it broke every booth session start),
so each hvac transit method the api calls is mapped to the policy path it needs and checked here.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
API = ROOT / "services/api/src/onvizit_api"
INIT = ROOT / "infra/openbao/init.sh"

# hvac method -> transit path (``{key}`` is the key the calling module uses). Unknown methods fail.
PATHS = {
    "generate_data_key": "transit/datakey/plaintext/{key}",
    "decrypt_data": "transit/decrypt/{key}",
    "encrypt_data": "transit/encrypt/{key}",
    "generate_hmac": "transit/hmac/{key}",
    "sign_data": "transit/sign/{key}",
    "verify_signed_data": "transit/verify/{key}",
    "read_key": "transit/keys/{key}",
}
# Which transit key each module works with (crypto: patient identifiers, signing: summary documents).
KEYS = {"crypto.py": "pii-data", "signing.py": "doc-signing"}


def main() -> int:
    m = re.search(r"bao policy write onvizit-api - <<'HCL'\n(.*?)\nHCL", INIT.read_text(), re.S)
    if not m:
        sys.exit("check_openbao_policy: onvizit-api policy not found in init.sh")
    allowed = set(re.findall(r'^path "([^"]+)"', m.group(1), re.M))
    errors, needed = [], set()
    for src in sorted(API.glob("*.py")):
        for method in sorted(set(re.findall(r"secrets\.transit\.(\w+)", src.read_text()))):
            if method not in PATHS:
                errors.append(f"{src.name}: transit.{method} has no policy mapping here")
            elif src.name not in KEYS:
                errors.append(f"{src.name}: transit.{method} in a module with no known key")
            else:
                needed.add(path := PATHS[method].format(key=KEYS[src.name]))
                if path not in allowed:
                    errors.append(f"{src.name}: transit.{method} needs {path} in the onvizit-api policy")
    for e in errors:
        print(f"check_openbao_policy: {e}", file=sys.stderr)
    if not errors:
        print(f"check_openbao_policy: ok ({len(needed)} transit paths)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
