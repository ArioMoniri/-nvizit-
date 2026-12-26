"""v1.0.0: a pack's body-place question (``pain_sites``, ``skin_sites``) carries the body map's signed control
words, so the stage opens the body map for it (the pack's own codes and labels are the regions)."""

from __future__ import annotations

from typing import Any

import pytest

from onvizit_api import localise_booth

WORDS = {"map_label": "Vücut resmi", "front": "Ön"}


class _Svc:
    def __init__(self, lang: str = "tr") -> None:
        self.lang = lang

    def language_of(self, loaded: Any) -> str:
        return self.lang

    async def optional(self, db: Any, loaded: Any, step: str, default: Any, fn: Any, *args: Any) -> Any:
        return await fn(*args)


async def _no_place(*_: Any) -> None:
    return None


async def _words(*_: Any) -> dict[str, str]:
    return WORDS


async def _off(*_: Any) -> None:
    return None


@pytest.mark.parametrize("item", ["pain_sites", "skin_sites"])
async def test_a_body_place_question_carries_the_map_words(monkeypatch, item: str) -> None:
    monkeypatch.setattr(localise_booth, "view", _no_place)
    monkeypatch.setattr(localise_booth, "body_map_words", _words)
    out: dict[str, Any] = {
        "question": {"item_id": item, "kind": "multi_choice", "options": []},
        "site_ask": None,
    }
    await localise_booth.overlay(_Svc(), None, None, out)  # type: ignore[arg-type]
    assert out["localise"] is None
    assert out["question"]["body_map"] == {"ui": WORDS}
    # v1.0.1: the spot step is offered with its signed words (Turkish).
    assert out["question"]["spot_step"]["ui"]["heading"] == "{region} · Tam olarak neresi?"
    words = set(out["question"]["spot_step"]["ui"])
    assert words >= {"heading", "skip", "outside", "outside_yes", "outside_no"}


async def test_no_spot_step_without_signed_words_in_the_language(monkeypatch) -> None:
    monkeypatch.setattr(localise_booth, "view", _no_place)
    monkeypatch.setattr(localise_booth, "body_map_words", _words)
    out: dict[str, Any] = {"question": {"item_id": "pain_sites", "kind": "multi_choice"}, "site_ask": None}
    await localise_booth.overlay(_Svc("ar"), None, None, out)  # type: ignore[arg-type]
    assert out["question"]["body_map"] == {"ui": WORDS} and "spot_step" not in out["question"]


async def test_other_questions_and_a_map_switched_off_stay_as_they_were(monkeypatch) -> None:
    monkeypatch.setattr(localise_booth, "view", _no_place)
    monkeypatch.setattr(localise_booth, "body_map_words", _words)
    other: dict[str, Any] = {"question": {"item_id": "onset_unit", "kind": "single_choice"}}
    await localise_booth.overlay(_Svc(), None, None, other)  # type: ignore[arg-type]
    assert "body_map" not in other["question"]
    monkeypatch.setattr(localise_booth, "body_map_words", _off)
    off: dict[str, Any] = {"question": {"item_id": "pain_sites", "kind": "multi_choice"}}
    await localise_booth.overlay(_Svc(), None, None, off)  # type: ignore[arg-type]
    assert "body_map" not in off["question"] and "spot_step" not in off["question"]


async def test_the_place_question_still_comes_first(monkeypatch) -> None:
    async def place(*_: Any) -> dict[str, Any]:
        return {"kind": "place", "map": True}

    monkeypatch.setattr(localise_booth, "view", place)
    monkeypatch.setattr(localise_booth, "body_map_words", _words)
    out: dict[str, Any] = {"question": {"item_id": "pain_sites", "kind": "multi_choice"}, "site_ask": {}}
    await localise_booth.overlay(_Svc(), None, None, out)  # type: ignore[arg-type]
    assert out["question"] is None and out["site_ask"] is None
