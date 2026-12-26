"""RB-11: the runtime settings registry. Every changeable value is one typed key with bounds, a default,
the process that applies it and its admin page; the contract document, its schema and this registry agree."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest

from onvizit_api import settings_registry as reg

REPO = Path(__file__).resolve().parents[3]
CONTRACT = REPO / "docs" / "contracts" / "onprem-v1.md"
SCHEMA = REPO / "docs" / "contracts" / "schemas" / "runtime-settings.schema.json"
INFERENCE_CONFIG = REPO / "services" / "inference" / "src" / "onvizit_inference" / "config.py"
_ROW = re.compile(r"^\| `(?P<key>[a-z0-9_.]+)` \|(?P<rest>.*)\|$", re.M)


def _contract_rows() -> dict[str, list[str]]:
    doc = CONTRACT.read_text(encoding="utf-8")
    section = doc[doc.index("## 8 Runtime settings") : doc.index("## 9 Secrets")]
    return {m["key"]: [c.strip() for c in m["rest"].split("|")] for m in _ROW.finditer(section)}


def _refused(key: str, value: Any, **kwargs: Any) -> str:
    with pytest.raises(reg.SettingRefused) as refused:
        reg.validate(key, value, **kwargs)
    return refused.value.code


# --- the registry is the contract ---------------------------------------------------------------------


def test_registry_schema_and_contract_table_agree():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))["properties"]
    rows = _contract_rows()
    assert set(reg.REGISTRY) == set(schema) == set(rows)
    for key, spec in reg.REGISTRY.items():
        assert spec.schema == schema[key], key
        type_, bounds, default, page, takes_effect = rows[key]
        assert (spec.type, spec.bounds, spec.page, spec.takes_effect) == (type_, bounds, page, takes_effect)
        assert spec.default == json.loads(default.strip("`")) == schema[key]["default"], key


def test_every_key_names_what_applies_it_and_when():
    for key, spec in reg.REGISTRY.items():
        assert spec.applied_by in reg.PROCESSES, key
        assert spec.takes_effect in reg.TAKES_EFFECT, key
        assert spec.page and spec.bounds, key
        assert spec.public()["key"] == key
        assert set(spec.public()) == {
            "key",
            "type",
            "bounds",
            "default",
            "page",
            "takes_effect",
            "applied_by",
        }


def test_defaults_are_valid_and_form_a_valid_whole():
    values = reg.defaults()
    for key, value in values.items():
        assert reg.validate(key, value, current=values) == value
    reg.check_rules(values)


def test_no_secret_is_a_setting():
    assert not [k for k in reg.REGISTRY if re.search(r"password|api_key|secret|token|_key$", k)]
    assert not set(reg.SECRET_NAMES) & set(reg.REGISTRY)


# --- bounds -------------------------------------------------------------------------------------------


def test_unknown_key_is_refused():
    assert _refused("model.temperature", 1) == "unknown_key"
    assert _refused("", 1) == "unknown_key"


@pytest.mark.parametrize("key", [k for k, s in reg.REGISTRY.items() if "minimum" in s.schema])
def test_numeric_bounds_per_key(key: str):
    schema = reg.REGISTRY[key].schema
    low, high = schema["minimum"], schema["maximum"]
    step = 1 if reg.REGISTRY[key].type.startswith("integer") else 0.01
    assert _refused(key, low - step, rules=False) == "out_of_bounds"
    assert _refused(key, high + step, rules=False) == "out_of_bounds"
    assert reg.validate(key, low, rules=False) == low
    assert reg.validate(key, high, rules=False) == high
    assert _refused(key, str(low), rules=False) == "out_of_bounds"
    assert _refused(key, True, rules=False) == "out_of_bounds"  # a boolean is never a number


@pytest.mark.parametrize("key", [k for k, s in reg.REGISTRY.items() if "enum" in s.schema])
def test_enum_per_key(key: str):
    for option in reg.REGISTRY[key].schema["enum"]:
        assert reg.validate(key, option, rules=False) == option
    assert _refused(key, "something-else", rules=False) == "out_of_bounds"
    assert _refused(key, None, rules=False) == "out_of_bounds"


@pytest.mark.parametrize("key", [k for k, s in reg.REGISTRY.items() if s.type == "boolean"])
def test_boolean_per_key(key: str):
    for bad in (0, 1, "true", None):
        assert _refused(key, bad, rules=False) == "out_of_bounds"
    assert reg.validate(key, False, rules=False) is False


def test_integer_keys_refuse_fractions_and_number_keys_take_whole_numbers():
    assert _refused("model.max_parallel", 8.5) == "out_of_bounds"
    assert reg.validate("voice.rate_default", 1) == 1
    assert reg.validate("model.max_parallel", 256) == 256
    assert _refused("model.max_parallel", 257) == "out_of_bounds"
    assert _refused("model.max_parallel", 0) == "out_of_bounds"


def test_nullable_keys():
    assert reg.validate("previsit.retention_days", None) is None
    assert reg.validate("previsit.retention_days", 30) == 30
    assert _refused("previsit.retention_days", 29) == "out_of_bounds"
    assert _refused("model.max_parallel", None) == "out_of_bounds"


def test_research_recordings_are_kept_ten_years_and_capture_stays_off():
    """Owner decision 69: research recordings are kept for 10 years. The period is the default and can be
    shortened in the panel; capture itself stays off until the hospital states the legal basis."""
    spec = reg.REGISTRY["research.retention_days"]
    assert spec.default == 3650
    assert spec.page == "Settings › Features" and spec.takes_effect == reg.LIVE
    assert reg.validate("research.retention_days", 365) == 365
    assert reg.validate("research.retention_days", 3650) == 3650
    assert _refused("research.retention_days", 3651) == "out_of_bounds"
    assert _refused("research.retention_days", 0) == "out_of_bounds"
    assert reg.validate("research.retention_days", None) is None  # while capture is off
    assert reg.defaults()["research.enabled"] is False


def test_partial_saves_are_on_at_install():
    """Owner decision 126: the card's "Tamamlanmadı" mark is signed, so stopped pre-visits are saved."""
    assert reg.REGISTRY["previsit.save_incomplete"].default is True
    assert reg.defaults()["previsit.save_incomplete"] is True
    assert reg.validate("previsit.save_incomplete", False) is False


def test_strings_lists_and_objects():
    assert reg.validate("model.name", "") == ""  # no built-in name: empty = no model call at all
    assert _refused("model.name", "m" * 129) == "out_of_bounds"
    assert _refused("model.name", "two words") == "out_of_bounds"
    assert _refused("database.name", "drop table;") == "out_of_bounds"
    assert reg.validate("appointments.field_map", {"patient.first_name": "a.b"}) == {
        "patient.first_name": "a.b"
    }
    assert _refused("appointments.field_map", {"patient.first_name": 3}) == "out_of_bounds"
    assert _refused("appointments.field_map", {f"k{i}": "v" for i in range(65)}) == "out_of_bounds"
    assert _refused("host.intro_lines", []) == "out_of_bounds"
    assert _refused("host.intro_lines", ["a"] * 7) == "out_of_bounds"
    assert _refused("host.intro_lines", ["ok", ""]) == "out_of_bounds"
    assert _refused("host.intro_lines", "one line") == "out_of_bounds"
    assert _refused("host.intro_lines", ["<b>x</b>"]) == "out_of_bounds"


def test_rules_that_span_keys():
    values = reg.defaults()
    assert _refused("voice.rate_default", 1.7, current=values) == "out_of_bounds"  # above rate_max 1.6
    assert _refused("voice.rate_min", 1.3, current=values) == "out_of_bounds"
    assert _refused("voice.rate_max", 1.1, current=values) == "out_of_bounds"
    assert _refused("model.background_reserve", 64, current=values) == "out_of_bounds"
    assert _refused("model.max_parallel", 16, current=values) == "out_of_bounds"  # reserve is 16
    assert _refused("icd.quorum", 4, current=values) == "out_of_bounds"
    assert _refused("access.admin_port", values["access.booth_port"], current=values) == "out_of_bounds"
    undecided = values | {"research.retention_days": None}
    assert _refused("research.enabled", True, current=undecided) == "out_of_bounds"  # no retention decided
    assert reg.validate("research.enabled", True, current=values | {"research.retention_days": 365})
    assert (
        _refused("research.retention_days", None, current=values | {"research.enabled": True})
        == "out_of_bounds"
    )
    # An unknown placeholder in a spoken line would be read out as it stands.
    assert _refused("host.intro_lines", ["Merhaba {hasta_adi}"], current=values) == "out_of_bounds"
    assert reg.validate("host.intro_lines", ["Bu da {colleague_name}."], current=values)


@pytest.mark.parametrize("key", sorted(reg.URL_KEYS))
def test_endpoint_addresses_stay_on_the_pod_network(key: str):
    for good in (
        "http://127.0.0.1:8790",
        "https://10.0.0.7:9000/v1",
        "http://localhost:1234",
        "http://[::1]:9",
    ):
        assert reg.validate(key, good, rules=False) == good
    for bad in ("http://8.8.8.8:80", "https://api.example.com/v1", "ftp://127.0.0.1", "127.0.0.1:8790"):
        assert _refused(key, bad, rules=False) == "out_of_bounds"
    assert _refused(key, "http://user:pw@127.0.0.1:1/", rules=False) == "out_of_bounds"  # no credentials


@pytest.mark.parametrize("key", sorted(reg.URL_KEYS))
def test_an_address_may_name_a_host_that_resolves_to_the_pod_network_only(key: str):
    """The hospital's services are HTTPS names (a public wildcard certificate, a private address behind
    it): a name is taken when every address it resolves to is loopback or private."""
    from onvizit_obs import onnet

    for good in (
        "https://stt.pod.test/v1/audio/transcriptions",
        "https://appointments.pod.test:8443/api",
        "http://model.pod.test:8790",
    ):
        assert reg.validate(key, good, rules=False) == good
        assert onnet.GUARD.required(good.split("/")[2].split(":")[0]), "its connections are checked"
    for bad in (
        "https://public.pod.test/v1",  # a public address
        "https://moved.pod.test/v1",  # one private, one public: refused
        "https://meta.pod.test/latest",  # link-local (a metadata service)
        "https://unknown.pod.test/v1",  # does not resolve
        "https://user:pw@stt.pod.test/v1",
    ):
        assert _refused(key, bad, rules=False) == "out_of_bounds", bad


def test_a_stored_name_is_read_back_without_a_lookup_and_checked_when_connecting():
    from onvizit_obs import onnet

    assert reg.validate("stt.url", "https://public.pod.test/v1", rules=False, resolve=False)
    assert onnet.GUARD.required("public.pod.test")
    assert _refused("stt.url", "https://8.8.8.8/v1", rules=False, resolve=False) == "out_of_bounds"


def test_network_allowed_hosts_takes_only_the_names_listed():
    from onvizit_obs import onnet

    onnet.GUARD.configure(allowed_hosts=["stt.pod.test", "meta.pod.test"])
    assert reg.validate("stt.url", "https://STT.pod.test/v1", rules=False)
    assert _refused("appointments.url", "https://appointments.pod.test/api", rules=False) == "out_of_bounds"
    assert reg.validate("stt.url", "https://meta.pod.test/v1", rules=False), "listed: may be link-local"
    onnet.GUARD.configure(allowed_hosts=["public.pod.test"])
    assert _refused("stt.url", "https://public.pod.test/v1", rules=False) == "out_of_bounds", "never public"


async def test_the_api_client_refuses_a_name_dns_moved_off_the_pod():
    """The api's own outbound client (the appointment service, the de-identifier) checks a panel name on
    every connection: a public answer is refused before anything is sent."""
    from onvizit_obs import onnet

    assert reg.validate("appointments.url", "https://appointments.pod.test/api", rules=False)
    onnet.GUARD.configure(resolver=lambda host: ["203.0.113.7"])
    async with httpx.AsyncClient(transport=onnet.OnNetTransport()) as client:
        with pytest.raises(onnet.OffNetError):
            await client.get("https://appointments.pod.test/api")


def test_an_address_is_audited_by_host_only():
    assert reg.audit_value("model.base_url", "http://127.0.0.1:8790/v1/x?y=1") == "127.0.0.1:8790"
    assert reg.audit_value("stt.url", "") == ""
    assert reg.audit_value("model.max_parallel", 12) == 12
    assert reg.audit_value("colleague.mode", "off") == "off"


# --- owner decisions of 2026-12-19 --------------------------------------------------------------------


def test_host_and_colleague_keys_and_their_defaults():
    d = reg.defaults()
    # Owner request 2026-12-23: video and voice for Viva and Vida (his figure only while he speaks).
    assert d["colleague.mode"] == "video"
    assert reg.REGISTRY["colleague.mode"].schema["enum"] == ["video", "voice_only", "off"]
    assert d["voice.rate_default"] == 1.2
    assert d["mascot.clips_enabled"] is True
    assert d["pen_sound.enabled"] is True
    assert 0 < d["pen_sound.volume"] <= 0.25  # low
    assert len(d["host.intro_lines"]) == 3 and "Viva" in d["host.intro_lines"][0]
    assert d["colleague.name"] == "Vida"  # owner decision 62
    assert d["colleague.handover_line"] and d["colleague.return_line"]
    for key in ("host.intro_lines", "colleague.name", "colleague.mode", "pen_sound.volume"):
        assert reg.REGISTRY[key].applied_by == "booth"
        assert reg.REGISTRY[key].takes_effect == "live"


def test_presentation_resolves_the_colleague_in_the_intro():
    values = reg.defaults() | {"colleague.name": ""}
    # Not named: the line that introduces the colleague is left out, never spoken with a gap.
    shown = reg.presentation(values)
    assert reg.presentation(reg.defaults())["host"]["intro_lines"][2].startswith("Bu da ekip arkadaşım Vida.")
    assert shown["host"]["intro_lines"] == values["host.intro_lines"][:2]
    assert shown["colleague"] == {
        "mode": "video",
        "name": "",
        "handover_line": values["colleague.handover_line"],
        "return_line": values["colleague.return_line"],
    }
    named = reg.presentation(values | {"colleague.name": "Deniz"})
    assert named["host"]["intro_lines"][2].startswith("Bu da ekip arkadaşım Deniz.")
    off = reg.presentation(values | {"colleague.name": "Deniz", "colleague.mode": "off"})
    assert len(off["host"]["intro_lines"]) == 2
    assert shown["voice"] == {
        "rate_default": 1.2,
        "rate_min": 0.8,
        "rate_max": 1.6,
        "rate_step": 0.1,
        "barge_in": True,
        "confirm_heard": True,  # RB-67: signed, on at install (owner decision 127)
        "answer_max_s": 20,  # the safety net: no sound holds a spoken answer open longer
        "heard_pick_ms": 1500,  # #429: a spoken option shown pressed before it is sent (owner decision 208)
        "barge_level": 0.12,  # #443: the level at which the patient's voice stops hers (decision 210)
        "bless_sneeze": True,  # v1.0.1 owner feature: «Çok yaşayın!» on a sneeze, on at install
    }
    assert shown["mascot"] == {"enabled": True, "clips_enabled": True}
    assert shown["pen_sound"] == {"enabled": True, "volume": values["pen_sound.volume"]}
    # Nothing but presentation leaves through this view.
    # The booth view: the stage with the host, or the earlier chat view (owner decision 71).
    assert shown["ui"] == {"mode": "stage"}
    assert reg.presentation(values | {"ui.mode": "chat"})["ui"] == {"mode": "chat"}
    with pytest.raises(reg.SettingRefused):
        reg.validate("ui.mode", "dark")
    # Small rewards on the stage (owner decision 78): quiet by default, off or full by setting.
    assert shown["celebrations"] == {"level": "subtle"}
    assert reg.presentation(values | {"celebrations.level": "off"})["celebrations"] == {"level": "off"}
    with pytest.raises(reg.SettingRefused):
        reg.validate("celebrations.level", "loud")
    # Answer-tile picture movements: on by default (v1.0.0, the owner asked for them).
    sizes = {"text_size_default": "normal", "icon_size_default": "normal"}
    assert shown["stage"] == {"icon_animations": True} | sizes
    animated = reg.presentation(values | {"stage.icon_animations": False})["stage"]
    assert animated == {"icon_animations": False} | sizes
    # The patient's sizes (RB-68): the booth's starting point; one control moves the text and the pictures.
    larger = reg.presentation(values | {"stage.text_size_default": "larger"})["stage"]
    assert larger["text_size_default"] == "larger"
    with pytest.raises(reg.SettingRefused):
        reg.validate("stage.text_size_default", "huge")
    assert "stage.icon_size_control" not in reg.REGISTRY
    with pytest.raises(reg.SettingRefused):
        reg.validate("stage.icon_animations", "yes")
    # Research capture: the switch only (owner decision 86 item 5), off by default.
    assert shown["research"] == {"enabled": False}
    assert reg.presentation(values | {"research.enabled": True})["research"] == {"enabled": True}
    # RB-57: the booth's "report a problem" control; its texts are signed (owner decision 121), on by default.
    assert shown["reports"] == {"enabled": True}
    assert reg.presentation(values | {"reports.enabled": False})["reports"] == {"enabled": False}
    # Owner decisions 103, 104: the off-screen character's name for the booth's caption.
    assert shown["vela"] == {"name": "Vela"}
    # The hearing hint and lines: signed (owner decision 162), on by default; the pod may turn them off.
    assert shown["hearing"] == {"prompts": True}
    assert reg.presentation(values | {"hearing.prompts": False})["hearing"] == {"prompts": False}
    assert set(shown) == {
        "hearing",
        "reports",
        "host",
        "languages",
        "colleague",
        "voice",
        "vela",
        "mascot",
        "pen_sound",
        "ui",
        "celebrations",
        "stage",
        "research",
        "booth",
        "readback",
        "options",
    }


# --- coverage: nothing changeable lives only in a file or an environment variable ----------------------


def test_every_configuration_field_marked_changeable_has_a_registry_key():
    marked = set(re.findall(r"#\s*\[([a-z0-9_.]+)\]", INFERENCE_CONFIG.read_text(encoding="utf-8")))
    assert len(marked) >= 10
    assert not marked - set(reg.REGISTRY) - set(reg.SECRET_NAMES)
    assert reg.unregistered({"stt.adapter", "tts.api_key"}) == set()
    assert reg.unregistered({"stt.adapter", "stt.beam_width"}) == {"stt.beam_width"}


def test_context_question_keys_and_their_defaults():
    """Owner decisions 73 and 74: all kinds, items named, no small fixed count."""
    values = reg.defaults()
    assert values["context.questions_mode"] == "all" and values["context.disclosure"] == "named"
    assert values["context.max_questions"] == 12 and values["context.time_budget_s"] == 180
    for key, good, bad in (
        ("context.questions_mode", ["off", "medicines_only", "all"], ["named", "", None, 1]),
        ("context.disclosure", ["named", "open"], ["all", "masked", None]),
        ("context.max_questions", [0, 1, 30], [-1, 31, 2.5, "5", None]),
        ("context.time_budget_s", [15, 180, 900], [0, 14, 901, 1.5, None]),
    ):
        for value in good:
            assert reg.validate(key, value) == value
        for value in bad:
            with pytest.raises(reg.SettingRefused):
                reg.validate(key, value)
        assert reg.REGISTRY[key].applied_by == reg.API and reg.REGISTRY[key].takes_effect == reg.LIVE


def test_panel_fixture_is_the_document_the_api_returns():
    """The admin panel's tests build their settings page from this file; it must be what a fresh
    install answers on ``GET /admin/v1/settings``. Regenerate it when a key is added."""
    from onvizit_api.routes_admin import registry_document

    fixture = Path(__file__).resolve().parents[3] / "apps/ops-web/tests/fixtures/onprem/settings.json"
    want = {"version": 0, "values": reg.defaults(), "changed": [], **registry_document()}
    assert json.loads(fixture.read_text(encoding="utf-8")) == json.loads(json.dumps(want))


# --- the hospital's own speech services (decision 102) -------------------------------------------------


def test_speech_shape_settings_are_checked():
    for key, good, bad in (
        ("stt.wire", ["contract", "multipart", "raw"], ["soap", ""]),
        ("stt.file_field", ["file", "audio", "upload_file"], ["", "two words", "1st"]),
        (
            "stt.form_fields",
            [{}, {"task": "transcribe"}],
            [{"n": 1}, ["task"], {f"k{i}": "v" for i in range(17)}],
        ),
        ("stt.content_type", ["", "audio/wav", "application/octet-stream"], ["wav", "audio wav"]),
        ("stt.audio_format", ["wav16k", "flac", "ogg"], ["aiff"]),
        ("stt.auth_header", ["Authorization", "X-Api-Key"], ["", "X Api", "a:b"]),
        (
            "stt.text_path",
            ["", "text", "result.text", "segments[].text", "outputs.0.text"],
            ["a..b", ".text", "a b"],
        ),
        ("tts.response", ["auto", "audio", "base64", "url", "file"], ["json"]),
        ("tts.audio_path", ["", "audio", "result.wav"], ["$.audio"]),
        ("tts.file_root", ["", "/srv/speech-out"], ["relative/dir", "/a\nb"]),
        ("tts.wire", ["contract", "audio_speech", "template"], ["custom"]),
    ):
        for value in good:
            assert reg.validate(key, value) == value, (key, value)
        for value in bad:
            assert _refused(key, value) == "out_of_bounds", (key, value)
        assert reg.REGISTRY[key].applied_by == reg.INFERENCE and reg.REGISTRY[key].takes_effect == reg.LIVE


def test_a_body_template_says_where_the_line_goes():
    good = {"text": "{text}", "speaker": "{voice}", "speed": 1.1, "denoise": True}
    assert reg.validate("tts.body_template", good) == good
    assert _refused("tts.body_template", {"speed": 1.0}) == "out_of_bounds", (
        "no {text}: the line is never sent"
    )
    assert _refused("tts.body_template", {}) == "out_of_bounds"
    assert _refused("tts.body_template", {"text": "{text}", "nested": {"a": 1}}) == "out_of_bounds"
    assert reg.validate("tts.secondary_body_template", {}) == {}, "empty: the first endpoint's template"
    assert _refused("tts.secondary_body_template", {"voice": "b"}) == "out_of_bounds"


def test_the_second_speech_endpoint_and_the_deid_service_stay_on_the_pod():
    for key in ("tts.secondary_url", "research.deid_url"):
        assert key in reg.URL_KEYS
        assert reg.validate(key, "http://127.0.0.1:9000/x") == "http://127.0.0.1:9000/x"
        assert _refused(key, "https://deid.example.com/api") == "out_of_bounds"
        assert reg.audit_value(key, "http://10.0.0.4:9000/x") == "10.0.0.4:9000"


def test_deid_is_off_by_default_and_needs_an_address():
    assert reg.defaults()["research.deid_mode"] == "off" and reg.defaults()["research.deid_url"] == ""
    assert _refused("research.deid_mode", "json") == "out_of_bounds"
    current = {"research.deid_url": "http://127.0.0.1:9100/deidentify"}
    assert reg.validate("research.deid_mode", "text", current=current) == "text"
    assert (
        _refused("research.deid_url", "", current={**current, "research.deid_mode": "json"})
        == "out_of_bounds"
    )


def test_the_cloud_video_inputs_are_live_settings_with_two_different_names():
    """Owner decision 112: the cloud lip-sync model's input names and sync mode are set in the panel."""
    assert reg.validate("media.video.cloud_video_input", "input_video") == "input_video"
    assert reg.validate("media.video.cloud_sync_mode", "remap") == "remap"
    for key, value in (
        ("media.video.cloud_video_input", "Input Video"),
        ("media.video.cloud_audio_input", ""),
        ("media.video.cloud_sync_mode", "sideways"),
        ("media.video.cloud_audio_input", "video_url"),  # the video input's name: one input sent twice
    ):
        assert _refused(key, value) == "out_of_bounds", (key, value)
    for key in (
        "media.video.cloud_video_input",
        "media.video.cloud_audio_input",
        "media.video.cloud_sync_mode",
    ):
        assert reg.REGISTRY[key].applied_by == reg.INFERENCE and reg.REGISTRY[key].takes_effect == reg.LIVE


# --- owner decision 164: each character's voice by the character's sex ----------------------------------


def test_each_character_has_a_voice_setting_that_names_its_sex():
    values = reg.defaults()
    assert values["voices.viva.cloud_voice_id"] == "NNn9dv8zq2kUo7d3JSGG"
    assert values["voices.vida.cloud_voice_id"] == "" and values["voices.vela.on_prem_voice"] == ""
    assert values["voices.on_prem_sexes"] == {}
    assert "female" in reg.REGISTRY["voices.viva.cloud_voice_id"].bounds
    assert "male" in reg.REGISTRY["voices.vida.cloud_voice_id"].bounds
    assert "female" in reg.REGISTRY["voices.vela.on_prem_voice"].bounds
    for key, _, _ in reg.VOICE_KEYS:
        assert reg.REGISTRY[key].page == "Settings › Voice" and reg.REGISTRY[key].takes_effect == reg.LIVE
    # The defaults: Viva's voice is the female one; Vela's `tts.voice` ("default") has no known sex yet.
    assert [(k, c.code) for k, c in reg.voice_checks(values)] == [("tts.voice", "voice_sex_unknown")]


def test_a_male_on_prem_voice_for_viva_is_refused():
    """Owner decisions 164 and 183: Viva's on-prem voice on the pod is checked by her sex, like her cloud
    voice: a voice the pod lists as male (``voices.on_prem_sexes``) is refused when it is saved."""
    current = reg.defaults() | {"voices.on_prem_sexes": {"erkek-1": "male", "kadin-1": "female"}}
    with pytest.raises(reg.SettingRefused) as refused:
        reg.validate("voices.viva.on_prem_voice", "erkek-1", current=current)
    assert (refused.value.code, refused.value.key) == ("out_of_bounds", "voices.viva.on_prem_voice")
    assert refused.value.message_tr.startswith("Viva kadın bir karakter")
    assert reg.validate("voices.viva.on_prem_voice", "kadin-1", current=current) == "kadin-1"
    assert reg.validate("voices.viva.on_prem_voice", "", current=current) == ""


def test_a_voice_of_the_other_sex_is_refused_with_its_reason():
    with pytest.raises(reg.SettingRefused) as refused:
        reg.validate("voices.vida.cloud_voice_id", "NNn9dv8zq2kUo7d3JSGG")
    assert (refused.value.code, refused.value.key) == ("out_of_bounds", "voices.vida.cloud_voice_id")
    assert refused.value.message_tr.startswith("Vida erkek bir karakter")
    assert reg.validate("voices.vida.cloud_voice_id", "unlistedMaleVoice") == "unlistedMaleVoice"
    assert reg.validate("voices.vida.cloud_voice_id", "") == ""
    # Vela is female (decision 172): a pod list that names her voice male is refused; a female one is kept.
    current = {**reg.defaults(), "voices.vela.on_prem_voice": "tr-erkek"}
    with pytest.raises(reg.SettingRefused) as vela:
        reg.validate("voices.on_prem_sexes", {"tr-erkek": "male"}, current=current)
    assert vela.value.message_tr.startswith("Vela kadın bir karakter")
    assert reg.validate("voices.on_prem_sexes", {"tr-erkek": "female"}, current=current) == {
        "tr-erkek": "female"
    }
    current = {**reg.defaults(), "voices.on_prem_sexes": {"tr-erkek": "male"}}
    assert _refused("voices.vela.on_prem_voice", "tr-erkek", current=current) == "out_of_bounds"
    assert (
        _refused("tts.voice", "tr-erkek", current=current) == "out_of_bounds"
    )  # Vela's voice while hers is empty
    for bad in ({"x": "other"}, {"x": 1}, {f"v{i}": "male" for i in range(17)}, ["male"]):
        assert _refused("voices.on_prem_sexes", bad) == "out_of_bounds"
    assert _refused("voices.viva.cloud_voice_id", "has space") == "out_of_bounds"


def test_the_rule_spans_keys_and_names_the_key_of_the_wrong_voice(monkeypatch):
    from onvizit_protocols import voices

    male = voices.Catalogue(cloud={"NNn9dv8zq2kUo7d3JSGG": "female", "m1": "male"})
    monkeypatch.setattr(voices, "catalogue", lambda: male)
    with pytest.raises(reg.SettingRefused) as refused:
        reg.validate("voices.viva.cloud_voice_id", "m1")
    assert "Viva kadın bir karakter" in refused.value.message_tr
    values = {**reg.defaults(), "voices.viva.cloud_voice_id": "m1"}
    with pytest.raises(reg.SettingRefused) as whole:
        reg.check_rules(values)
    assert whole.value.key == "voices.viva.cloud_voice_id" and whole.value.message_tr


# --- the model guard (site P0 2026-12-23) ---------------------------------------------------------------


def test_no_model_name_is_built_in_and_the_allow_list_is_optional():
    values = reg.defaults()
    assert values["model.name"] == "" and values["model.allowed_names"] == []
    assert values["model.thinking"] == "off" and values["model.thinking_lanes"] == {}
    assert values["model.extra_body"] == {}
    assert values["model.interactive_budget_ms"] == 3500
    # No list: any name may be saved.
    assert reg.validate("model.name", "test-model-a", current=values) == "test-model-a"


def test_with_an_allow_list_set_a_name_off_it_is_refused_with_its_own_code():
    allowed = reg.defaults() | {"model.allowed_names": ["test-model-a"]}
    assert reg.validate("model.name", "test-model-a", current=allowed) == "test-model-a"
    assert _refused("model.name", "test-model-b", current=allowed) == "model_not_allowed"
    assert reg.validate("model.name", "", current=allowed) == ""
    # Narrowing the list below the name in use is allowed: the service then refuses to call it.
    in_use = allowed | {"model.name": "test-model-a"}
    assert reg.validate("model.allowed_names", ["test-model-b"], current=in_use) == ["test-model-b"]
    assert _refused("model.allowed_names", ["two words"]) == "out_of_bounds"
    assert _refused("model.allowed_names", [f"m{i}" for i in range(17)]) == "out_of_bounds"


def test_thinking_lanes_and_output_budgets_name_lanes_only():
    assert reg.validate("model.thinking", "on") == "on"
    assert _refused("model.thinking", "maybe") == "out_of_bounds"
    assert reg.validate("model.thinking_lanes", {"note": "on", "story": "on"}) == {
        "note": "on",
        "story": "on",
    }
    assert _refused("model.thinking_lanes", {"note": "yes"}) == "out_of_bounds"
    assert _refused("model.thinking_lanes", {"nope": "on"}) == "out_of_bounds"
    assert reg.validate("model.max_output", {"note": 3000}) == {"note": 3000}
    assert _refused("model.max_output", {"note": 4}) == "out_of_bounds"
    assert _refused("model.max_output", {"note": 1.5}) == "out_of_bounds"
    assert _refused("model.max_output", {"nope": 100}) == "out_of_bounds"
    assert set(reg.REGISTRY["model.max_output"].default) <= reg.MODEL_JOBS


def test_the_extra_body_is_json_small_and_never_sets_the_model():
    body = {"chat_template_kwargs": {"enable_thinking": False}, "top_k": 20}
    assert reg.validate("model.extra_body", body) == body
    for reserved in ("model", "messages", "instructions", "input", "stream", "prompt"):
        assert _refused("model.extra_body", {reserved: "x"}) == "out_of_bounds", reserved
    assert _refused("model.extra_body", {"pad": "x" * 5000}) == "out_of_bounds"
    assert _refused("model.extra_body", {"bad": float("nan")}) == "out_of_bounds"
    assert _refused("model.extra_body", ["not", "an", "object"]) == "out_of_bounds"


def test_the_extra_body_is_audited_with_its_secrets_hidden():
    body = {"api_key": "s3cr3t", "nested": {"Auth-Token": "t0k3n", "top_k": 20}, "top_p": 0.9}
    shown = reg.audit_value("model.extra_body", body)
    assert shown == {"api_key": "***", "nested": {"Auth-Token": "***", "top_k": 20}, "top_p": 0.9}
    assert "s3cr3t" not in json.dumps(shown) and "t0k3n" not in json.dumps(shown)


def test_the_output_budgets_and_lane_names_are_the_speech_services_own():
    """``model.max_output`` is empty by default (each lane keeps its own sizing) and names the lanes of
    services/inference ``model/base.py``."""
    import ast

    src = REPO / "services" / "inference" / "src" / "onvizit_inference" / "model"
    guard = ast.parse((src / "guard.py").read_text(encoding="utf-8"))
    base = ast.parse((src / "base.py").read_text(encoding="utf-8"))

    def assigned(tree: ast.Module, name: str) -> Any:
        for node in tree.body:
            target = getattr(node, "target", None) or (getattr(node, "targets", None) or [None])[0]
            if isinstance(target, ast.Name) and target.id == name:
                return node.value
        raise AssertionError(name)

    assert reg.REGISTRY["model.max_output"].default == {}
    assert "DEFAULT_MAX_TOKENS" not in {
        getattr(t, "id", None) for n in guard.body for t in getattr(n, "targets", [])
    }
    jobs = ast.literal_eval(assigned(base, "JOBS").args[0])
    assert set(jobs) - {"probe", "other"} == reg.MODEL_JOBS
