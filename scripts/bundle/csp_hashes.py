#!/usr/bin/env python3
"""Hash list for the Content-Security-Policy of a static export.

The Node server sets a per-request nonce (apps/*/src/proxy.ts). A static export has no request, so the
gateway allows the framework's inline bootstrap scripts by hash instead:

    script-src 'self' 'sha256-…' …

    python3 scripts/bundle/csp_hashes.py apps/patient-web/out          # writes out/csp.json
    python3 scripts/bundle/csp_hashes.py apps/patient-web/out --check  # exit 1 if csp.json is stale

`csp.json` is `{"script-src": [...], "style-src": [...]}` with quoted `'sha256-<base64>'` sources, sorted.
Standard library only: it runs from the bundle build without the workspace.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from html.parser import HTMLParser
from pathlib import Path

# Data blocks are not executed, so the policy does not need their hashes.
_EXECUTABLE_TYPES = {"", "module", "text/javascript", "application/javascript"}
_DIRECTIVE = {"script": "script-src", "style": "style-src"}


class _Inline(HTMLParser):
    """Collects the text of inline <script> and <style> elements exactly as the browser hashes it."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.found: list[tuple[str, str]] = []
        self._tag: str | None = None
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _DIRECTIVE:
            return
        a = dict(attrs)
        if tag == "script" and ("src" in a or (a.get("type") or "").strip().lower() not in _EXECUTABLE_TYPES):
            return
        self._tag, self._buf = tag, []

    def handle_data(self, data: str) -> None:
        if self._tag:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._tag == tag:
            self.found.append((_DIRECTIVE[tag], "".join(self._buf)))
            self._tag = None


def source(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode("ascii") + "'"


def collect(out: Path) -> dict[str, list[str]]:
    found: dict[str, set[str]] = {"script-src": set(), "style-src": set()}
    for page in sorted(out.rglob("*.html")):
        parser = _Inline()
        parser.feed(page.read_text(encoding="utf-8"))
        parser.close()
        for directive, text in parser.found:
            if text:
                found[directive].add(source(text))
    return {k: sorted(v) for k, v in found.items()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path, help="static export directory (contains index.html)")
    ap.add_argument("--check", action="store_true", help="do not write; fail if csp.json differs")
    args = ap.parse_args(argv)
    if not (args.out / "index.html").is_file():
        raise SystemExit(f"{args.out}: no index.html (run the static build first)")
    text = json.dumps(collect(args.out), indent=2) + "\n"
    target = args.out / "csp.json"
    if args.check:
        if not target.is_file() or target.read_text(encoding="utf-8") != text:
            print(f"{target}: stale or missing", file=sys.stderr)
            return 1
        return 0
    target.write_text(text, encoding="utf-8")
    print(f"{target}: {sum(len(v) for v in json.loads(text).values())} hashes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
