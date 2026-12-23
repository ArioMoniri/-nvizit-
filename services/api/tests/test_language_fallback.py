"""Site N6: the booth offers only the languages installed on this server, and a start in a language that
is not offered falls back to Turkish instead of refusing after the lookup.

On the site kit a patient who chose English met ``start:language_unavailable`` after the T.C. lookup, with
no fallback and no message: the language was never configured there (``ONVIZIT_BOOTH_LANGUAGES`` unset,
Turkish only), although its pack translations and booth texts ship in the bundle."""

from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import languages
from tests.pod import case

pytestmark = pytest.mark.integration
PHRASES = Path(__file__).resolve().parents[3] / "content" / "phrases"


class Status:
    complete = reviewed = True
    problems: tuple[str, ...] = ()


class Registry:
    def language_status(self, code: str) -> Status:
        return Status()


def test_a_language_is_offered_only_with_its_booth_texts_installed(tmp_path: Path) -> None:
    phrases = tmp_path / "phrases"
    shutil.copytree(PHRASES, phrases)
    settings = SimpleNamespace(
        booth_languages="tr,en,ar,ru", allow_unreviewed_translations=False, phrases_dir=str(phrases)
    )
    assert languages.enabled(Registry(), settings) == ["tr", "en", "ar", "ru"]
    (phrases / "ui_phrases_en.yaml").unlink()
    assert languages.enabled(Registry(), settings) == ["tr", "ar", "ru"]
    assert [x["code"] for x in languages.listing(Registry(), settings)] == ["tr", "ar", "ru"]


async def test_a_start_in_a_language_not_offered_is_in_turkish_and_says_so(pod_factory) -> None:
    one = case(IdentityGenerator(seed=2212), "dahiliye", age=40, sex="M")
    pod = pod_factory(one)  # Turkish only, as on the site kit
    listed = (await pod.client.get("/api/v1/booth/languages")).json()
    assert [x["code"] for x in listed] == ["tr"]
    found = await pod.lookup(one.person.tc)
    r = await pod.session(found["lookup_id"], language="en")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["language_fallback"] == "en"
    assert body["state"]["language"] == "tr" and body["state"]["screen"] == "consent"


async def test_a_language_offered_starts_in_that_language(pod_factory) -> None:
    one = case(IdentityGenerator(seed=2213), "dahiliye", age=40, sex="F")
    pod = pod_factory(one, booth_languages="tr,en")
    found = await pod.lookup(one.person.tc)
    r = await pod.session(found["lookup_id"], language="en")
    assert r.status_code == 201, r.text
    assert r.json()["language_fallback"] is None and r.json()["state"]["language"] == "en"
