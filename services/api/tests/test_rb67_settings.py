"""RB-67: every endpoint and tunable is set in the admin panel. The speech and model endpoints' remaining
request settings, the booth's timers and switches, and "what we heard" (``voice.confirm_heard``): the text
the model reads is exactly the text the booth sends, which is the text the patient confirmed.

No patient data is involved: the replies are made-up phrases.
"""

from __future__ import annotations

from contextlib import aclosing
from typing import Any

import pytest

from onvizit_api import settings_registry as reg
from tests.conftest import INFERENCE_TOKEN, client_for
from tests.test_interpret import interpret, to_item
from tests.test_settings_api import _operator, _put

pytestmark = pytest.mark.integration
INFERENCE = {"Authorization": f"Bearer {INFERENCE_TOKEN}"}
ENDPOINT_KEYS = ("stt.model", "stt.language", "stt.response_format", "tts.model", "tts.language", "tts.speed")
BOOTH_KEYS = ("voice.confirm_heard", "booth.idle_s", "booth.idle_warn_s", "booth.done_reset_s")


def _refused(key: str, value: Any, **kwargs: Any) -> str:
    with pytest.raises(reg.SettingRefused) as refused:
        reg.validate(key, value, **kwargs)
    return refused.value.code


# --- the registry -------------------------------------------------------------------------------------


def test_new_endpoint_settings_are_blank_so_nothing_new_is_sent():
    d = reg.defaults()
    assert [d[k] for k in ENDPOINT_KEYS] == ["", "", "", "", "", 0]
    assert d["model.auth_header"] == "Authorization"
    for key in (*ENDPOINT_KEYS, "model.auth_header"):
        spec = reg.REGISTRY[key]
        assert spec.applied_by == reg.INFERENCE and spec.takes_effect == reg.LIVE, key
        assert key not in reg.URL_KEYS, "no address: nothing for the egress check to admit"


def test_endpoint_settings_are_checked():
    for key, good, bad in (
        ("stt.model", ["", "whisper-large", "org/model-1.5"], ["two words", "a{b}", "m" * 129]),
        ("stt.language", ["", "tr", "en-GB", "ar"], ["Turkish", "TR", "tr_TR", "t"]),
        ("stt.response_format", ["", "json", "verbose_json", "text"], ["json text", "x" * 33]),
        ("tts.model", ["", "tts-1"], ["a b"]),
        ("tts.language", ["", "tr"], ["türkçe"]),
        ("tts.speed", [0, 0.25, 1, 1.15, 4], [-0.1, 4.01, 0.1, True, "1.0", None]),
        ("model.auth_header", ["Authorization", "X-Api-Key", "api-key"], ["", "X Api", "a:b"]),
    ):
        for value in good:
            assert reg.validate(key, value) == value, (key, value)
        for value in bad:
            assert _refused(key, value) == "out_of_bounds", (key, value)


def test_booth_timers_and_switches():
    d = reg.defaults()
    # The values the booth has used so far: nothing changes until the administrator sets one.
    assert (d["booth.idle_s"], d["booth.idle_warn_s"], d["booth.done_reset_s"]) == (120, 30, 45)
    assert d["voice.confirm_heard"] is True, "signed, on at install (owner decision 127)"
    assert d["readback.lean_confirm"] is False and d["options.icons"] is True
    for key in (*BOOTH_KEYS, "readback.lean_confirm", "options.icons"):
        assert reg.REGISTRY[key].applied_by == reg.BOOTH and reg.REGISTRY[key].takes_effect == reg.LIVE
    assert _refused("booth.idle_warn_s", 120, current=d) == "out_of_bounds"  # the whole wait is a warning
    assert _refused("booth.idle_s", 30, current=d) == "out_of_bounds"
    assert reg.validate("booth.idle_s", 300, current=d) == 300
    assert _refused("booth.done_reset_s", 5) == "out_of_bounds"


def test_the_booth_reads_its_new_settings_and_no_endpoint_setting():
    values = reg.defaults() | {"booth.idle_s": 300, "voice.confirm_heard": False, "options.icons": False}
    shown = reg.presentation(values)
    assert shown["booth"] == {"idle_s": 300, "idle_warn_s": 30, "done_reset_s": 45}
    assert shown["voice"]["confirm_heard"] is False
    assert shown["readback"] == {"lean_confirm": False} and shown["options"] == {"icons": False}
    assert not set(ENDPOINT_KEYS) & reg.BOOTH_KEYS and "model.auth_header" not in reg.BOOTH_KEYS


# --- through the panel ----------------------------------------------------------------------------------


@pytest.fixture
def pod(app_factory):
    from tests.test_local_auth import _onprem_app

    return _onprem_app(app_factory)


async def test_set_in_the_panel_read_by_inference_and_the_booth(pod):
    c, h = await _operator(pod)
    async with aclosing(c):
        for n, (key, value) in enumerate(
            (
                ("stt.model", "stt-model"),
                ("tts.speed", 1.1),
                ("model.auth_header", "X-Api-Key"),
                ("booth.idle_s", 240),
                ("voice.confirm_heard", False),
            )
        ):
            r = await _put(c, h, key, value, n)
            assert r.status_code == 200, r.text
        assert (await _put(c, h, "tts.speed", 0.1, 5)).status_code == 422
    app, _ = pod
    async with client_for(app) as other:
        pulled = (await other.get("/internal/settings", headers=INFERENCE)).json()
        booth = (await other.get("/api/v1/booth/presentation")).json()
    assert set(pulled["changed"]) == {
        "stt.model",
        "tts.speed",
        "model.auth_header",
        "booth.idle_s",
        "voice.confirm_heard",
    }
    assert pulled["values"]["stt.model"] == "stt-model" and pulled["values"]["tts.speed"] == 1.1
    assert booth["booth"]["idle_s"] == 240 and booth["voice"]["confirm_heard"] is False
    assert "stt-model" not in str(booth) and "X-Api-Key" not in str(booth)


# --- what we heard ----------------------------------------------------------------------------------------


@pytest.fixture
async def interpreting(db_url, tmp_path, issuer, inference):
    from tests.test_languages import ALL, _app

    app, net = await _app(
        db_url, tmp_path, issuer, inference, booth_languages=ALL, allow_unreviewed_translations=True
    )
    inference.rank_status = 500
    yield app, inference
    await app.state.services.db_engine.dispose()
    await net.aclose()


async def test_the_model_reads_exactly_the_text_the_patient_confirmed(interpreting, staff_headers):
    """The booth sends the field's content after the patient corrected or confirmed what was heard; the
    interpret lane is given that text, unchanged, never a transcript of its own."""
    app, inference = interpreting
    async with client_for(app) as client:
        sid, _ = await to_item(client, staff_headers, "onset")
        inference.calls.clear()
        confirmed = "epeydir  sürüyor"  # two spaces: the text is passed as it is
        await interpret(client, sid, "onset", confirmed)
        sent = [body for path, body in inference.calls if path == "/internal/interpret"]
        assert len(sent) == 1 and sent[0]["text"] == confirmed
