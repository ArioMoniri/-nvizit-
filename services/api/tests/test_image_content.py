"""The API image carries every content folder the API reads at runtime.

Staging served a single-turn narrative for weeks because ``content/interview`` (the signed narrative
limits) was never copied into the image: the API falls back silently when the file is missing.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RUNTIME_CONTENT = ("packs", "phrases", "decision", "interview")


def copied_content() -> set[str]:
    dockerfile = (ROOT / "services" / "api" / "Dockerfile").read_text(encoding="utf-8")
    return set(re.findall(r"^COPY\s+(?:--\S+\s+)*content/(\S+)\s+/app/content/\1\s*$", dockerfile, re.M))


def test_api_image_copies_every_runtime_content_folder() -> None:
    assert set(RUNTIME_CONTENT) <= copied_content()


def test_narrative_policy_sits_where_the_api_looks_for_it() -> None:
    # Default path: beside ONVIZIT_PACKS_DIR (/app/content/packs) → /app/content/interview/narrative.yaml.
    assert (ROOT / "content" / "interview" / "narrative.yaml").is_file()
    assert (ROOT / "content" / "interview" / "SIGNOFF.md").is_file()
