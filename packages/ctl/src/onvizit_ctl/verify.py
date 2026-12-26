"""Check of the hash-addressed knowledge directory.

"Knowledge" is everything that decides what the booth asks, says and writes, apart from code: signed
packs, phrases and lexicons, the prompt index, the clip manifest, the field map, the code tables and
the eval datasets. The directory carries ``KNOWLEDGE.json``::

    {"knowledge_hash": "...", "pack_revision": "...", "requires_app": "...",
     "files": [{"path": "content/packs/genel.yaml", "sha256": "...", "bytes": 123}, ...]}

``knowledge_hash`` is the SHA-256 of the sorted lines ``<path>\\0<sha256>\\n``, so one changed byte
anywhere changes it, and editing a line of the index to match a changed file does too. A directory
installed as ``knowledge/<knowledge_hash>/`` must carry the hash it is named after.

A finding is a code, a relative path and a severity. File content is never part of a finding.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

MANIFEST = "KNOWLEDGE.json"
CLIP_MANIFEST = "content/clips/manifest.json"
PROMPT_INDEX = "prompts.json"
#: The sha256 of the consent texts the booth shows (12-24 review A2): an api without it takes no consent
#: (the patient is sent to staff). Owner decision 2026-12-26 (option B): a warning here, so a pod runs
#: degraded and ``onvizitctl health`` says so (check ``consent_texts``); ``install.sh --upgrade`` still
#: refuses a kit with this finding before anything stops (the running release keeps taking consent).
CONSENT_TEXTS = "content/consent/text_sha256.json"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
#: Category → path prefixes (a prefix ending in ``/`` is a folder, otherwise one file).
CATEGORIES: dict[str, tuple[str, ...]] = {
    "packs": ("content/packs/",),
    "lexicons": ("content/lexicon/",),
    "prompts": (PROMPT_INDEX,),
    "clip_manifest": (CLIP_MANIFEST,),
    "field_map": ("fieldmap/", "content/forms/"),
    "code_tables": ("codes/",),
    "evals": ("evals/",),
}
#: Missing in any phase is an error: the booth cannot ask or speak without them. The other categories
#: arrive with later bundle work: a warning while commissioning, an error in production.
ALWAYS_REQUIRED = frozenset({"packs", "lexicons", "clip_manifest"})


@dataclass(frozen=True)
class Finding:
    code: str
    path: str
    severity: str = "error"


@dataclass
class Result:
    knowledge_hash: str = ""
    pack_revision: str = ""
    findings: list[Finding] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not any(f.severity == "error" for f in self.findings)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "knowledge_hash": self.knowledge_hash,
            "pack_revision": self.pack_revision,
            "counts": dict(self.counts),
            "findings": [asdict(f) for f in self.findings],
        }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def knowledge_hash(files: dict[str, str]) -> str:
    """SHA-256 over the sorted lines ``<path>\\0<sha256>\\n``."""
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(f"{path}\0{files[path]}\n".encode())
    return digest.hexdigest()


def _walk(root: Path) -> tuple[list[str], list[str]]:
    """Relative paths of the regular files, and of everything else that is not a folder (links)."""
    regular, other = [], []
    for folder, _dirs, names in os.walk(root, followlinks=False):
        for name in names:
            path = Path(folder) / name
            rel = path.relative_to(root).as_posix()
            if rel == MANIFEST:
                continue
            (other if path.is_symlink() or not path.is_file() else regular).append(rel)
        for name in _dirs:
            if (Path(folder) / name).is_symlink():
                other.append((Path(folder) / name).relative_to(root).as_posix())
    return sorted(regular), sorted(other)


def build_manifest(root: Path, *, pack_revision: str = "", requires_app: str = "") -> dict[str, Any]:
    """The index of ``root`` as it is now (build machine only; nothing on the pod writes it)."""
    regular, _ = _walk(root)
    files = [
        {"path": rel, "sha256": sha256_file(root / rel), "bytes": (root / rel).stat().st_size}
        for rel in regular
    ]
    return {
        "knowledge_hash": knowledge_hash({f["path"]: f["sha256"] for f in files}),
        "pack_revision": pack_revision,
        "requires_app": requires_app,
        "files": files,
    }


def write_manifest(root: Path, *, pack_revision: str = "", requires_app: str = "") -> dict[str, Any]:
    doc = build_manifest(root, pack_revision=pack_revision, requires_app=requires_app)
    (root / MANIFEST).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return doc


def prompt_index(prompts_dir: Path) -> dict[str, Any]:
    """``prompts.json`` for a folder of prompt files: name and SHA-256 of each ``*.md``."""
    return {
        "prompts": [
            {"name": path.name, "sha256": sha256_file(path)} for path in sorted(prompts_dir.glob("*.md"))
        ]
    }


def installed_prompts_dir() -> Path | None:
    """The prompt folder of the installed inference package, found without importing it."""
    import importlib.util

    try:
        spec = importlib.util.find_spec("onvizit_inference")
    except (ImportError, ValueError):
        return None
    for location in (spec.submodule_search_locations or ()) if spec else ():
        folder = Path(location) / "prompts"
        if folder.is_dir():
            return folder
    return None


def _read_manifest(root: Path) -> tuple[dict[str, Any], dict[str, tuple[str, int]]] | None:
    try:
        doc = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
        listed: dict[str, tuple[str, int]] = {}
        for entry in doc["files"]:
            rel, digest, size = entry["path"], entry["sha256"], entry["bytes"]
            parts = Path(rel).parts
            if not isinstance(rel, str) or Path(rel).is_absolute() or ".." in parts or not parts:
                return None
            if not _HEX64.match(digest) or not isinstance(size, int) or rel in listed:
                return None
            listed[rel] = (digest, size)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return doc, listed


def _check_clips(manifest_path: Path, clips_dir: Path, result: Result) -> None:
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries = sorted((str(e["object_key"]), e.get("audio_sha256")) for e in manifest.values())
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        result.findings.append(Finding("clip_manifest_invalid", CLIP_MANIFEST))
        return
    count = 0
    for object_key, digest in entries:
        path = clips_dir / object_key
        if Path(object_key).name != object_key or not path.is_file():
            result.findings.append(Finding("clip_missing", object_key))
        elif not digest:
            # Nothing to compare with: the clip cannot be shown to be the signed voice line.
            result.findings.append(Finding("clip_unhashed", object_key))
        elif sha256_file(path) != digest:
            result.findings.append(Finding("clip_changed", object_key))
        else:
            count += 1
    result.counts["clips"] = count


def _check_voice_sexes(manifest_path: Path, result: Result) -> None:
    """Owner decisions 164 and 172: each character's clips are in a voice of the character's sex
    (Viva and Vela female, Vida male), by the voice catalogue of ``onvizit_protocols.voices``. The other
    sex is an error (``vida_voice_is_female_not_male``), a voice of unknown sex a warning. Nothing to
    check against (the catalogue is not installed): a warning, never a pass."""
    try:
        from onvizit_protocols import voices
    except ImportError:
        result.findings.append(Finding("voice_catalogue_unavailable", CLIP_MANIFEST, "warning"))
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries = {str(k): v for k, v in manifest.items() if isinstance(v, dict)}
    except (OSError, ValueError, AttributeError):
        return  # _check_clips reports the manifest itself
    for check in voices.sex_problems(entries):
        if check.code == "voice_sex_mismatch":
            code = f"{check.character}_voice_is_{check.voice_sex}_not_{check.character_sex}"
        else:
            code = f"{check.character}_{check.code}"
        result.findings.append(Finding(code, CLIP_MANIFEST, check.severity))


def _check_prompts(root: Path, prompts_dir: Path, result: Result) -> None:
    try:
        index = json.loads((root / PROMPT_INDEX).read_text(encoding="utf-8"))
        entries = sorted((str(e["name"]), str(e["sha256"])) for e in index["prompts"])
    except (OSError, ValueError, KeyError, TypeError):
        result.findings.append(Finding("prompt_index_invalid", PROMPT_INDEX))
        return
    for name, digest in entries:
        path = prompts_dir / name
        if Path(name).name != name or not path.is_file():
            result.findings.append(Finding("prompt_missing", name))
        elif sha256_file(path) != digest:
            result.findings.append(Finding("prompt_changed", name))


def consent_texts_problem(root: Path) -> str:
    """``""`` when ``root``'s consent texts read as the api reads them (onvizit_api.consent_texts: a terms
    version and, per deployment and language, a sha256 per consent scope), else ``missing`` or
    ``unreadable``."""
    path = root / CONSENT_TEXTS
    if not path.is_file():
        return "missing"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        texts = doc["texts"]["onprem"]["tr"]
        ok = (
            bool(str(doc["terms_version"]))
            and bool(texts)
            and all(_HEX64.match(str(h)) for h in texts.values())
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        ok = False
    return "" if ok else "unreadable"


def knowledge(
    root: Path,
    clips_dir: Path | None = None,
    *,
    phase: str = "production",
    prompts_dir: Path | None = None,
    clip_manifest: Path | None = None,
) -> Result:
    """Checks ``root`` against its index. ``clips_dir`` adds clip coverage, against ``clip_manifest``
    when given (an imported media pack, already checked against the release), else the knowledge
    directory's own; ``prompts_dir`` adds the comparison of the prompt index with the prompt files the
    installed code will use."""
    result = Result()
    root = root.resolve()  # `knowledge/current` is a link to the folder named after the hash
    if not (root / MANIFEST).is_file():
        result.findings.append(Finding("manifest_missing", MANIFEST))
        return result
    read = _read_manifest(root)
    if read is None:
        result.findings.append(Finding("manifest_invalid", MANIFEST))
        return result
    doc, listed = read
    result.knowledge_hash = str(doc.get("knowledge_hash", ""))
    result.pack_revision = str(doc.get("pack_revision", ""))

    regular, other = _walk(root)
    present = set(regular)
    for rel in sorted(listed):
        digest, size = listed[rel]
        if rel not in present:
            result.findings.append(Finding("file_missing", rel))
        elif (root / rel).stat().st_size != size or sha256_file(root / rel) != digest:
            result.findings.append(Finding("file_changed", rel))
    # Nothing may be added either: an extra pack or phrase file would be read by the services.
    result.findings += [Finding("file_unlisted", rel) for rel in sorted({*present - set(listed), *other})]
    if knowledge_hash({rel: digest for rel, (digest, _) in listed.items()}) != result.knowledge_hash:
        result.findings.append(Finding("hash_mismatch", MANIFEST))
    if _HEX64.match(root.name) and root.name != result.knowledge_hash:
        result.findings.append(Finding("dir_name_mismatch", ""))

    missing_severity = "warning" if phase == "commissioning" else "error"
    for category, prefixes in CATEGORIES.items():
        count = sum(
            1 for rel in listed if any(rel.startswith(p) if p.endswith("/") else rel == p for p in prefixes)
        )
        result.counts[category] = count
        if not count:
            severity = "error" if category in ALWAYS_REQUIRED else missing_severity
            result.findings.append(Finding("category_missing", category, severity))

    result.counts["clips"] = 0
    if clips_dir is not None and clip_manifest is not None:
        _check_clips(clip_manifest, clips_dir, result)
    elif clips_dir is not None and CLIP_MANIFEST in listed and (root / CLIP_MANIFEST).is_file():
        _check_clips(root / CLIP_MANIFEST, clips_dir, result)
    in_use = clip_manifest if clip_manifest is not None else root / CLIP_MANIFEST
    if in_use.is_file():
        _check_voice_sexes(in_use, result)
    if prompts_dir is not None and PROMPT_INDEX in listed and (root / PROMPT_INDEX).is_file():
        _check_prompts(root, prompts_dir, result)
    problem = consent_texts_problem(root)
    if problem:
        result.findings.append(Finding(f"consent_texts_{problem}", CONSENT_TEXTS, "warning"))
    return result
