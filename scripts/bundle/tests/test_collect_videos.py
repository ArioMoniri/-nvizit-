"""collect_videos.py: the lip-synced line videos travel only verified, with the booth's index.

Run: uv run pytest -q -o addopts="" scripts/bundle/tests/test_collect_videos.py
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[1]
REPO = BUNDLE.parents[1]
spec = importlib.util.spec_from_file_location("collect_videos", BUNDLE / "collect_videos.py")
cv = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules["collect_videos"] = cv
spec.loader.exec_module(cv)

TEXT = "a" * 64
AUDIO = "b" * 64


def _setup(tmp_path: Path, body: bytes = b"video") -> tuple[Path, Path, Path]:
    videos = tmp_path / "videos"
    videos.mkdir()
    (videos / f"{TEXT}.mp4").write_bytes(body)
    index = tmp_path / "index.json"
    entry = {
        "bytes": 5,
        "video_sha256": hashlib.sha256(b"video").hexdigest(),
        "duration_ms": 2100,
        "audio_sha256": AUDIO,
    }
    index.write_text(json.dumps({"schema": 1, "lines": {TEXT: entry}}))
    clips = tmp_path / "clips.json"
    clips.write_text(json.dumps({TEXT: {"audio_sha256": AUDIO}}))
    return index, clips, videos


def test_installs_videos_and_the_booth_index(tmp_path: Path) -> None:
    index, clips, videos = _setup(tmp_path)
    assert cv.install(index, clips, videos, tmp_path / "out") == 0
    assert (tmp_path / "out" / "lines" / f"{TEXT}.mp4").read_bytes() == b"video"
    booth = json.loads((tmp_path / "out" / "lines" / "index.json").read_text())
    # The audio a video was lip-synced to: a voice regenerated on the pod retires it (owner decision 110).
    assert booth == {"schema": 1, "lines": {TEXT: {"duration_ms": 2100, "audio_sha256": AUDIO}}}


def test_a_changed_video_writes_nothing(tmp_path: Path) -> None:
    index, clips, videos = _setup(tmp_path, b"other")
    assert cv.install(index, clips, videos, tmp_path / "out") == 1
    assert not (tmp_path / "out").exists()


def test_a_video_whose_voice_changed_is_refused(tmp_path: Path) -> None:
    index, clips, videos = _setup(tmp_path)
    clips.write_text(json.dumps({TEXT: {"audio_sha256": "c" * 64}}))
    assert cv.problems(json.loads(index.read_text()), json.loads(clips.read_text()), videos) == [
        f"{TEXT[:12]}: its voice clip is not the one in the clip manifest"
    ]


def test_the_shipped_index_matches_the_clip_manifest() -> None:
    index = json.loads((REPO / "assets" / "mascot" / "line_videos.json").read_text())
    clips = json.loads((REPO / "content" / "clips" / "manifest.json").read_text())
    assert index["format"]["audio"] == "none"
    for sha, entry in index["lines"].items():
        assert clips[sha]["audio_sha256"] == entry["audio_sha256"], sha[:12]
