"""The API image carries every content folder the API reads at runtime.

Staging served a single-turn narrative for weeks because ``content/interview`` (the signed narrative
limits) was never copied into the image: the API falls back silently when the file is missing.
Pack revision 11 repeated it: ``content/ddx`` (the signed DDx weights) was not copied, so the hidden
differential stayed off in production behind a warning.
Sim review r25 repeated it a third time: ``content/overlays`` (the signed open and RB-22 follow prompts, the
child and parent wordings) and ``content/forms`` (the pre-visit form maps) were not copied, so no follow
prompt was ever offered by the image.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RUNTIME_CONTENT = ("packs", "phrases", "decision", "interview", "lexicon", "ddx", "overlays", "forms")


def copied_content() -> set[str]:
    dockerfile = (ROOT / "services" / "api" / "Dockerfile").read_text(encoding="utf-8")
    return set(re.findall(r"^COPY\s+(?:--\S+\s+)*content/(\S+)\s+/app/content/\1\s*$", dockerfile, re.M))


def test_api_image_copies_every_runtime_content_folder() -> None:
    assert set(RUNTIME_CONTENT) <= copied_content()


def test_narrative_policy_sits_where_the_api_looks_for_it() -> None:
    # Default path: beside ONVIZIT_PACKS_DIR (/app/content/packs) → /app/content/interview/narrative.yaml.
    assert (ROOT / "content" / "interview" / "narrative.yaml").is_file()
    assert (ROOT / "content" / "interview" / "SIGNOFF.md").is_file()


def test_ddx_weights_sit_where_the_api_looks_for_them() -> None:
    # Default path: beside ONVIZIT_PACKS_DIR (/app/content/packs) → /app/content/ddx/weights.yaml.
    assert (ROOT / "content" / "ddx" / "weights.yaml").is_file()


def test_body_site_table_sits_in_the_copied_lexicon_folder() -> None:
    assert (ROOT / "content" / "lexicon" / "body_sites_tr.yaml").is_file()


def test_follow_prompts_sit_where_the_registry_looks_for_them() -> None:
    # PackRegistry.load reads content/overlays beside the packs folder (/app/content/overlays).
    assert (ROOT / "content" / "overlays" / "open_prompts_follow_tr.yaml").is_file()
    assert (ROOT / "content" / "overlays" / "open_prompts_tr.yaml").is_file()
