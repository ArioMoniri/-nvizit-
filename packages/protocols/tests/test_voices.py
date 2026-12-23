"""Voice identity (owner decision 103): who speaks a line, and with which voice, is decided once."""

from __future__ import annotations

import pytest

from onvizit_protocols import voices


def test_speakers_and_their_providers():
    assert voices.SPEAKERS == ("viva", "vida", "vela")
    assert voices.provider_of("viva") == "cloud"
    assert voices.provider_of("vida") == "cloud"
    assert voices.provider_of("vela") == "on_prem"
    assert voices.speaker_for_role("host") == "viva"
    assert voices.speaker_for_role("colleague") == "vida"
    with pytest.raises(ValueError):
        voices.speaker_for_role("narrator")


def test_entry_problems_catch_a_cloud_speaker_with_an_on_prem_clip_and_back():
    good = {"speaker": "viva", "provider": "cloud", "voice_id": "v1", "settings_sha": "f1"}
    assert voices.entry_problems(good) == []
    assert voices.entry_problems({**good, "provider": "on_prem"}) == ["viva_clip_not_cloud"]
    vela = {"speaker": "vela", "provider": "on_prem", "fingerprint": "n1"}
    assert voices.entry_problems(vela) == []
    # Owner decision 181: Vela's cloud voice for her shipped clips, named like any cloud clip.
    assert voices.entry_problems({**vela, "provider": "cloud", "voice_id": "v3"}) == []
    assert voices.entry_problems({**vela, "provider": "cloud", "fingerprint": ""}) == ["no_voice_fingerprint"]
    assert voices.entry_problems({"provider": "cloud"}) == ["unknown_speaker"]
    assert voices.entry_problems({"speaker": "viva", "provider": "lab"}) == ["unknown_provider"]
    assert voices.entry_problems({"speaker": "viva", "provider": "cloud"}) == ["no_voice_fingerprint"]


def test_one_voice_per_cloud_speaker():
    a = {"speaker": "viva", "provider": "cloud", "voice_id": "v1", "settings_sha": "f1"}
    b = {**a, "voice_id": "v2"}
    c = {"speaker": "vida", "provider": "cloud", "voice_id": "v1", "settings_sha": "f1"}
    assert voices.manifest_problems({"k1": a, "k2": a}) == []
    assert voices.manifest_problems({"k1": a, "k2": b}) == ["viva has 2 cloud voices"]
    # Two characters never share one voice.
    assert voices.manifest_problems({"k1": a, "k3": c}) == ["viva and vida share voice v1"]


def test_resolve_a_line():
    pin = voices.Pin(
        viva=voices.Voice("cloud", "f1"),
        vida=None,
        vela=voices.Voice("on_prem", "n1"),
        live="vela",
    )
    viva_clip = voices.Provenance("viva", "cloud", "f1")
    # The intended character's own cloud clip: hers.
    assert pin.resolve("viva", viva_clip) == voices.Line("viva", True)
    # A clip rendered with other voice settings than those pinned at the session's start: not hers.
    assert pin.resolve("viva", voices.Provenance("viva", "cloud", "f2")) == voices.Line("vela", False)
    # No clip: whoever voices live lines in this session (on the pod: Vela).
    assert pin.resolve("viva", None) == voices.Line("vela", False)
    # Vida has no cloud voice here: Vela, never Viva's clip in Vida's place.
    assert pin.resolve("vida", viva_clip) == voices.Line("vela", False)
    # An on-prem clip is Vela's when it was made with her pinned voice, else she speaks it live.
    assert pin.resolve("viva", voices.Provenance("vela", "on_prem", "n1")) == voices.Line("vela", True)
    assert pin.resolve("viva", voices.Provenance("vela", "on_prem", "n0")) == voices.Line("vela", False)
    # A line the model phrased is Vela's unless a cloud clip of that exact text exists.
    assert pin.resolve("viva", None, model_phrased=True) == voices.Line("vela", False)
    assert pin.resolve("viva", viva_clip, model_phrased=True) == voices.Line("viva", True)


def test_cloud_profile_live_lines_stay_with_viva_and_model_lines_go_to_vela():
    pin = voices.Pin(
        viva=voices.Voice("cloud", "f1"), vida=None, vela=voices.Voice("on_prem", ""), live="viva"
    )
    assert pin.resolve("viva", None) == voices.Line("viva", False)
    assert pin.resolve("vida", None) == voices.Line("vela", False)
    assert pin.resolve("viva", None, model_phrased=True) == voices.Line("vela", False)


def test_pin_round_trips_through_an_event_payload():
    pin = voices.Pin(
        viva=voices.Voice("cloud", "f1", "v1"), vida=None, vela=voices.Voice("on_prem", "n1"), live="vela"
    )
    assert voices.Pin.from_payload(pin.payload()) == pin
    assert voices.Pin.from_payload({"bad": 1}) is None


def test_provenance_of_a_manifest_entry_and_of_an_asset():
    entry = {"speaker": "viva", "provider": "cloud", "voice_id": "v1", "settings_sha": "f1"}
    assert voices.Provenance.of_entry(entry) == voices.Provenance("viva", "cloud", "f1")
    # An entry from before provenance was recorded is a cloud clip of the host's voice.
    assert voices.Provenance.of_entry({"voice_id": "v1", "settings_sha": "f1"}) == voices.Provenance(
        "viva", "cloud", "f1"
    )
    assert voices.Provenance.of_asset("on_prem", "n1") == voices.Provenance("vela", "on_prem", "n1")
    assert voices.Provenance.of_asset("cloud", "f1") == voices.Provenance("viva", "cloud", "f1")
