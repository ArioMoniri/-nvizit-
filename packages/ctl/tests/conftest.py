"""Shared fixtures: an extracted tree in a temporary folder, built from the repository's example file."""

from __future__ import annotations

import hashlib
import json
import socket
from collections.abc import Callable
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
EXAMPLE = REPO / "config" / "onvizit.example.toml"
GOLDEN = Path(__file__).resolve().parent / "golden"

SECRETS = {
    "ONVIZIT_DATABASE_PASSWORD": "db-pass-canary",
    "ONVIZIT_INTERNAL_TOKEN_API": "api-token-canary",
    "ONVIZIT_INTERNAL_TOKEN_INFERENCE": "inference-token-canary",
}


_HANDED_OUT: set[int] = set()


def free_port() -> int:
    """A free local port that this test run has not handed out before.

    The kernel may give the same ephemeral port to two binds in a row once the first socket is
    closed, so a test asking for four ports could get a duplicate (seen in CI as "share a port").
    """
    while True:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = int(sock.getsockname()[1])
        if port not in _HANDED_OUT:
            _HANDED_OUT.add(port)
            return port


def write_secrets(path: Path, values: dict[str, str] | None = None, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{k}={v}\n" for k, v in (values or SECRETS).items()), encoding="utf-8")
    path.chmod(mode)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


REPO_ROOT = Path(__file__).resolve().parents[3]


def make_knowledge(root: Path, clips: Path) -> None:
    """A small knowledge directory with every category and two clips, then its manifest."""
    from onvizit_ctl import verify

    files = {
        "content/packs/genel.yaml": b"id: genel\nrevision: 1\n",
        "content/packs/SIGNOFF.md": b"| pack | sha |\n",
        "content/phrases/tr.yaml": b"greeting: merhaba\n",
        "fieldmap/form.json": b'{"fields": []}\n',
        "codes/icd10.csv": b"code,label\n",
        "evals/datasets/extract.jsonl": b"{}\n",
        "prompts.json": b'{"prompts": []}\n',
    }
    clip_bodies = {"aa11": b"clip-one-audio", "bb22": b"clip-two-audio"}
    manifest = {
        key: {"object_key": f"{key}.mp3", "bytes": len(body), "audio_sha256": sha(body)}
        for key, body in clip_bodies.items()
    }
    files["content/clips/manifest.json"] = json.dumps(manifest, sort_keys=True).encode()
    # The real lexicons: the services load them at start, and `health` checks that each can (content).
    for lexicon in sorted((REPO_ROOT / "content" / "lexicon").glob("*.yaml")):
        files[f"content/lexicon/{lexicon.name}"] = lexicon.read_bytes()
    # The real consent texts' sha256: the api takes no consent without them (degraded; verify warns).
    files["content/consent/text_sha256.json"] = (
        REPO_ROOT / "content" / "consent" / "text_sha256.json"
    ).read_bytes()
    for name, body in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    clips.mkdir(parents=True, exist_ok=True)
    for key, body in clip_bodies.items():
        (clips / f"{key}.mp3").write_bytes(body)
    verify.write_manifest(root, pack_revision="1")


@pytest.fixture
def tree(tmp_path: Path) -> Callable[..., Path]:
    """Builds `<tmp>/pod` from the example file and returns the path of its bootstrap file.

    Keyword arguments replace text in the example (``phase="production"``) or append sections (``extra``).
    """

    def build(
        *,
        phase: str = "commissioning",
        stubs: tuple[str, ...] = (),
        scheme: str = "https",
        extra: str = "",
        secrets: bool = True,
        knowledge: bool = True,
        ports: dict[str, int] | None = None,
        service_manager: str = "auto",
    ) -> Path:
        prefix = tmp_path / "pod"
        text = EXAMPLE.read_text(encoding="utf-8")
        text = text.replace('prefix = "/opt/onvizit"', f'prefix = "{prefix}"')
        text = text.replace('phase = "commissioning"', f'phase = "{phase}"')
        text = text.replace("stubs = []", "stubs = " + json.dumps(list(stubs)))
        text = text.replace('scheme = "https"', f'scheme = "{scheme}"')
        text = text.replace('service_manager = "auto"', f'service_manager = "{service_manager}"')
        for old, new in (ports or {}).items():
            assert old in text, old
            text = text.replace(old, str(new))
        path = prefix / "etc" / "onvizit.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n" + extra, encoding="utf-8")
        for folder in ("var/run", "var/log", "var/objects", "web/patient", "web/admin"):
            (prefix / folder).mkdir(parents=True, exist_ok=True)
        for panel in ("patient", "admin"):
            (prefix / "web" / panel / "index.html").write_text("<!doctype html><title>t</title>")
        if secrets:
            write_secrets(prefix / "etc" / "secrets.env")
        if knowledge:
            make_knowledge(prefix / "knowledge" / "current", prefix / "media" / "clips")
        return path

    return build
