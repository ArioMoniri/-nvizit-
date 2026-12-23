#!/usr/bin/env python3
"""Build-machine helpers of ``build_bundle.sh``. Standard library only.

    bundle_tools.py glibc     --wheels DIR [--runtime DIR ...]   oldest glibc every compiled part runs on
    bundle_tools.py reqs      --wheels DIR --out FILE        hashed requirements for an offline install
    bundle_tools.py scan      DIR                            forbidden-content scan of a staging tree
    bundle_tools.py sums      DIR                            SHA256SUMS of every file in DIR
    bundle_tools.py info      DIR --version V --glibc X.Y --schema-head R --python P --clips N [--postgres V]

The glibc minimum is read with the rules of ``onvizitctl preflight``
(``packages/ctl/src/onvizit_ctl/libc.py``, loaded from the checkout: it needs only the standard library): a
compiled wheel names its baseline in its platform tag (``manylinux_2_17_x86_64`` runs on glibc 2.17 or
newer); a wheel with several tags runs on the oldest of them, and the bundle needs the newest of those
per-wheel minimums. The relocatable Python runtime and the bundled PostgreSQL have no tag, so their
shared objects and programs are read for the newest ``GLIBC_2.x`` symbol version they ask for.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import ipaddress
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

Version = tuple[int, int]
_SYMBOL = re.compile(rb"GLIBC_2\.(\d+)(?:\.\d+)?\x00")
_WHEEL = re.compile(r"^(?P<name>[^-]+)-(?P<version>[^-]+)(-\d[^-]*)?-[^-]+-[^-]+-(?P<platform>[^-]+)\.whl$")
SUMS = "SHA256SUMS"

# Forbidden content: what may never travel to the hospital in a bundle.
_KEY = re.compile(rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")
_ENV_NAME = re.compile(r"(^|/)(\.env(\..*)?|secrets\.env|.*\.pem|.*\.key|id_rsa.*|id_ed25519.*|.*\.p12)$")
_WEIGHTS = re.compile(r"\.(safetensors|gguf|ggml|onnx|pt|pth|ckpt)$", re.IGNORECASE)
_RAW_FORM = re.compile(r"muayene[-_ ]?form[^/]*\.json$", re.IGNORECASE)
_IPV4 = re.compile(rb"(?<![\d.])(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?![\d.])")
#: Parts of the tree whose text is ours (configuration, knowledge, installer); the address scan reads
#: these. Wheels and the runtime are third-party binaries and are only checked for keys and names.
_TEXT_ROOTS = ("knowledge/", "installer/", "config/", "install.sh", "BUNDLE.json", "BUNDLE.env")
#: Third-party builds carried as they are: the Python runtime, the dependency wheels, PostgreSQL.
_BINARY_ROOTS = ("runtime/", "wheels/", "postgres/")
_TEXT_SUFFIXES = {".toml", ".json", ".yaml", ".yml", ".md", ".txt", ".tsv", ".csv", ".sh", ".py", ".env"}


def _dotted(version: Version) -> str:
    return f"{version[0]}.{version[1]}"


def _ctl_libc() -> Any:
    """``onvizit_ctl.libc`` of this checkout, without installing the package."""
    path = Path(__file__).resolve().parents[2] / "packages" / "ctl" / "src" / "onvizit_ctl" / "libc.py"
    spec = importlib.util.spec_from_file_location("_onvizit_ctl_libc", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"bundle_tools: {path} is missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up while the file runs
    spec.loader.exec_module(module)
    return module


_LIBC = _ctl_libc()


def wheel_minimum(platform: str) -> Version | None:
    """The glibc a wheel's platform part needs; None for a pure or a non-glibc wheel."""
    found: Version | None = _LIBC.need([platform.split(".")]).minimum.get("glibc")
    return found


def wheels_minimum(wheels: Path) -> tuple[Version | None, list[str]]:
    """The newest per-wheel minimum, and the compiled wheels that name no glibc (they cannot be judged)."""
    need: Version | None = None
    unjudged: list[str] = []
    for path in sorted(wheels.glob("*.whl")):
        match = _WHEEL.match(path.name)
        if not match:
            unjudged.append(path.name)
            continue
        platform = match["platform"]
        if platform == "any":
            continue
        found = wheel_minimum(platform)
        if found is None:
            unjudged.append(path.name)
            continue
        need = found if need is None else max(need, found)
    return need, unjudged


def runtime_minimum(runtime: Path) -> Version | None:
    """The newest ``GLIBC_2.x`` symbol version any shared object or executable of the runtime asks for."""
    need: Version | None = None
    for path in runtime.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        with path.open("rb") as handle:
            if handle.read(4) != b"\x7fELF":
                continue
            data = handle.read()
        for match in _SYMBOL.finditer(data):
            found = (2, int(match[1]))
            need = found if need is None else max(need, found)
    return need


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def requirements(wheels: Path) -> str:
    """``name==version --hash=sha256:...`` for every wheel: pip refuses anything else (--require-hashes)."""
    lines = []
    for path in sorted(wheels.glob("*.whl")):
        match = _WHEEL.match(path.name)
        if not match:
            raise SystemExit(f"bundle_tools: not a wheel file name: {path.name}")
        name = match["name"].replace("_", "-").lower()
        lines.append(f"{name}=={match['version']} --hash=sha256:{sha256(path)}")
    return "\n".join(lines) + "\n"


def write_sums(root: Path) -> int:
    files = sorted(
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if (p.is_file() or p.is_symlink())
        and p.name not in (SUMS, SUMS + ".sig")
        and "__pycache__" not in p.parts  # rewritten by the interpreter on the server
    )
    lines = []
    for rel in files:
        path = root / rel
        if path.is_symlink():
            continue  # symlinks inside the runtime point at files that are listed themselves
        lines.append(f"{sha256(path)}  {rel}\n")
    (root / SUMS).write_text("".join(lines), encoding="utf-8")
    return len(lines)


def _is_text(rel: str) -> bool:
    return rel.startswith(_TEXT_ROOTS) and (Path(rel).suffix in _TEXT_SUFFIXES or "." not in Path(rel).name)


def _bad_address(text: str) -> bool:
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return False  # a version number such as 1.2.300.4
    # Loopback, the unspecified bind address and the documentation ranges are examples, not places.
    allowed = (
        address.is_loopback
        or address.is_unspecified
        or any(
            address in ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
        )
    )
    return not allowed


def scan(root: Path) -> list[tuple[str, str]]:
    """(relative path, rule) for every forbidden item; content is never part of a finding."""
    findings: list[tuple[str, str]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(root).as_posix()
        if _ENV_NAME.search(rel) and not rel.startswith(_BINARY_ROOTS):
            findings.append((rel, "secret-file-name"))
        if _WEIGHTS.search(rel):
            findings.append((rel, "model-weights"))
        if _RAW_FORM.search(rel):
            findings.append((rel, "raw-form-name"))
        if rel.startswith(("knowledge/", "web/", "installer/")) and "/tests/" in f"/{rel}":
            findings.append((rel, "test-path"))
        if path.suffix == ".whl":
            with zipfile.ZipFile(path) as archive:
                for member in archive.namelist():
                    if not _ENV_NAME.search(member):
                        continue
                    # Public certificate lists (certifi, botocore) are .pem files without a private key.
                    public = member.endswith((".pem", ".key")) and not _KEY.search(archive.read(member))
                    if not public:
                        findings.append((f"{rel}!{member}", "secret-file-name"))
            continue
        if rel.startswith(_BINARY_ROOTS) or path.stat().st_size > 64 * 1024 * 1024:
            continue
        data = path.read_bytes()
        if _KEY.search(data):
            findings.append((rel, "private-key"))
        if _is_text(rel):
            for match in _IPV4.finditer(data):
                if _bad_address(match[1].decode()):
                    findings.append((rel, "non-loopback-address"))
                    break
    return findings


#: The patient languages besides Turkish a booth may offer (``[booth] languages``).
PATIENT_LANGUAGES = ("en", "ar", "ru")


def languages(root: Path) -> tuple[list[str], list[str]]:
    """(installed, missing) for the patient languages of a bundle tree: a language is installed when every
    question pack has its translation (``knowledge/content/packs/i18n/<lang>/<pack>.yaml``) and the booth's
    own texts are there (``knowledge/content/phrases/ui_phrases_<lang>.yaml``). ``missing``: what is not,
    as relative paths (site N6: a language offered at the booth must be in the bundle)."""
    content = root / "knowledge" / "content"
    packs = sorted(p.name for p in (content / "packs").glob("*.yaml"))
    installed: list[str] = ["tr"]
    missing: list[str] = []
    for lang in PATIENT_LANGUAGES:
        wanted = [f"packs/i18n/{lang}/{name}" for name in packs] + [f"phrases/ui_phrases_{lang}.yaml"]
        gaps = [w for w in wanted if not (content / w).is_file()]
        missing += [f"knowledge/content/{g}" for g in gaps]
        if not gaps and packs:
            installed.append(lang)
    return installed, missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bundle_tools")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("glibc")
    p.add_argument("--wheels", type=Path, required=True)
    p.add_argument("--runtime", type=Path, action="append", default=[])
    p = sub.add_parser("reqs")
    p.add_argument("--wheels", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    sub.add_parser("scan").add_argument("dir", type=Path)
    sub.add_parser("sums").add_argument("dir", type=Path)
    sub.add_parser("languages").add_argument("dir", type=Path)
    p = sub.add_parser("info")
    p.add_argument("dir", type=Path)
    for name in ("--version", "--glibc", "--schema-head", "--python", "--clips", "--knowledge-hash"):
        p.add_argument(name, required=True)
    p.add_argument("--with-stubs", action="store_true")
    p.add_argument("--postgres", default="none", help="version of the bundled PostgreSQL, or none")
    # The media a pack must match (onvizitctl media import), recorded even when the bundle carries none.
    p.add_argument("--clip-manifest-sha256", default="")
    p.add_argument("--line-videos-sha256", default="")
    args = parser.parse_args(argv)

    if args.command == "glibc":
        need, unjudged = wheels_minimum(args.wheels)
        for folder in args.runtime:
            if (runtime := runtime_minimum(folder)) is not None:
                need = runtime if need is None else max(need, runtime)
        for name in unjudged:
            sys.stderr.write(f"bundle_tools: compiled wheel names no glibc baseline: {name}\n")
        if unjudged:
            return 1
        print(_dotted(need) if need else "none")
        return 0
    if args.command == "languages":
        installed, missing = languages(args.dir)
        for rel in missing:
            sys.stderr.write(f"bundle_tools: patient language file missing: {rel}\n")
        print(",".join(installed))
        return 1 if missing else 0
    if args.command == "reqs":
        args.out.write_text(requirements(args.wheels), encoding="utf-8")
        return 0
    if args.command == "scan":
        findings = scan(args.dir)
        for rel, rule in findings:
            sys.stderr.write(f"forbidden: {rule}: {rel}\n")
        print(f"scan: {'FAILED' if findings else 'ok'} ({len(findings)} findings)")
        return 1 if findings else 0
    if args.command == "sums":
        print(f"{write_sums(args.dir)} files")
        return 0
    info = {
        "name": "onvizit",
        "version": args.version,
        "arch": "x86_64",
        "min_glibc": args.glibc,
        "python": args.python,
        "schema_head": args.schema_head,
        "clips": int(args.clips),
        "knowledge_hash": args.knowledge_hash,
        "stand_ins": bool(args.with_stubs),
        "postgres": args.postgres,
        "clip_manifest_sha256": args.clip_manifest_sha256,
        "line_videos_sha256": args.line_videos_sha256,
    }
    (args.dir / "BUNDLE.json").write_text(json.dumps(info, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    # The installer reads these before any Python is there: plain KEY=value lines, never sourced.
    env = "".join(
        f"{k.upper()}={str(v).lower() if isinstance(v, bool) else v}\n" for k, v in sorted(info.items())
    )
    (args.dir / "BUNDLE.env").write_text(env, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
