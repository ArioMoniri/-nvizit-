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
    assert voices.entry_problems({**vela, "provider": "cloud"}) == ["vela_clip_not_on_prem"]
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


# --- owner decision 164: each character's voice by the character's sex ----------------------------------

DERYA = "NNn9dv8zq2kUo7d3JSGG"


def test_each_character_has_a_sex():
    # Owner decision 164 (Viva female, Vida male) and 172 (Vela female).
    assert voices.CHARACTER_SEX == {"viva": "female", "vida": "male", "vela": "female"}


def test_the_shipped_catalogue_knows_viva_s_voice_as_female():
    cat = voices.catalogue()
    assert cat.sex_of("cloud", DERYA) == "female"
    assert cat.sex_of("on_prem", DERYA) is None
    assert all(sex in voices.SEXES for sex in [*cat.cloud.values(), *cat.on_prem.values()])


def test_a_voice_of_the_other_sex_is_refused_with_a_clear_message():
    found = voices.check_voice("vida", "cloud", DERYA)
    assert found is not None and (found.code, found.severity) == ("voice_sex_mismatch", "error")
    assert (
        found.message == f"Vida is male; the cloud voice '{DERYA}' is female. Choose a male voice for Vida."
    )
    assert "Vida erkek bir karakter" in found.message_tr and "erkek bir ses seçin" in found.message_tr
    with pytest.raises(voices.VoiceSexError, match="Choose a male voice for Vida"):
        voices.choose_voice("vida", "cloud", DERYA)
    assert voices.check_voice("viva", "cloud", DERYA) is None
    assert voices.choose_voice("viva", "cloud", DERYA) == DERYA


def test_unknown_voices_are_warnings_and_vela_is_checked_like_the_others():
    unknown = voices.check_voice("vida", "cloud", "someMaleVoice")
    assert unknown is not None and (unknown.code, unknown.severity) == ("voice_sex_unknown", "warning")
    assert voices.choose_voice("vida", "cloud", "someMaleVoice") == "someMaleVoice"
    vela = voices.check_voice("vela", "on_prem", "default")
    assert vela is not None and (vela.code, vela.severity) == ("voice_sex_unknown", "warning")
    male = voices.Catalogue(on_prem={"tr-erkek": "male", "tr-kadin": "female"})
    refused = voices.check_voice("vela", "on_prem", "tr-erkek", male)
    assert refused is not None and refused.severity == "error"
    assert (
        refused.message
        == "Vela is female; the on_prem voice 'tr-erkek' is male. Choose a female voice for Vela."
    )
    assert voices.check_voice("vela", "on_prem", "tr-kadin", male) is None
    assert voices.check_voice("vida", "cloud", "") is None  # no voice: Vela says his lines
    with pytest.raises(ValueError):
        voices.check_voice("narrator", "cloud", DERYA)


def test_a_pod_names_its_on_prem_voices_and_the_catalogue_is_checked_on_load():
    cat = voices.catalogue().with_on_prem({"tr-kadin": "female", "tr-erkek": "male", "bad": "other"})
    assert cat.sex_of("on_prem", "tr-erkek") == "male" and cat.sex_of("on_prem", "bad") is None
    assert cat.sex_of("cloud", DERYA) == "female"
    assert voices.parse_catalogue({"cloud": {"v": "male"}}).sex_of("cloud", "v") == "male"
    with pytest.raises(ValueError):
        voices.parse_catalogue({"on_prem": {"v": {"sex": "unknown"}}})


def test_a_manifest_is_checked_once_per_character_voice():
    viva = {"speaker": "viva", "provider": "cloud", "voice_id": DERYA, "settings_sha": "f1"}
    vida = {**viva, "speaker": "vida"}
    assert voices.sex_problems({"a": viva, "b": viva}) == []
    found = voices.sex_problems({"a": viva, "b": vida, "c": vida})
    assert [(c.character, c.code) for c in found] == [("vida", "voice_sex_mismatch")]
    male = voices.Catalogue(cloud={"m1": "male"})
    assert [c.code for c in voices.sex_problems({"a": {**viva, "voice_id": "m1"}}, male)] == [
        "voice_sex_mismatch"
    ]


def test_vidas_approved_voice_is_listed_male_and_accepted_for_him() -> None:
    """Owner decision 176: Vida's cloud voice is the male "Ozzano" voice, known to the catalogue."""
    from onvizit_protocols import voices as v

    assert v.catalogue().sex_of("cloud", "2PwDxni9MpXdYqgALrBh") == "male"
    assert v.check_voice("vida", "cloud", "2PwDxni9MpXdYqgALrBh") is None
    assert v.check_voice("viva", "cloud", "2PwDxni9MpXdYqgALrBh").code == "voice_sex_mismatch"


def test_velas_approved_cloud_voice_is_listed_female() -> None:
    """Owner decision 181: Vela's cloud voice is "Meloxia", known to the catalogue as female."""
    from onvizit_protocols import voices as v

    assert v.catalogue().sex_of("cloud", "9Hlhs8vhmiUvbP4rTY7C") == "female"
    assert v.check_voice("vela", "cloud", "9Hlhs8vhmiUvbP4rTY7C") is None
    assert v.check_voice("vida", "cloud", "9Hlhs8vhmiUvbP4rTY7C").code == "voice_sex_mismatch"
