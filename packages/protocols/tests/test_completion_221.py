"""Owner decision 221 (2026-12-26, as amended): unanswered items empty, one completion status, always filled.

The status (complete / ended_early / abandoned) is one row on the staff card and one field of the query
answer; the per-item ids are machine data, never rendered. Both the decision-221 block and RB-63's
``incomplete`` block are read.
"""

from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_previsit import SHA, WRITTEN, run

from onvizit_protocols import PackRegistry, completion, form_map, previsit, previsit_html
from onvizit_protocols.form_map import Field, Source


@pytest.mark.parametrize(
    ("block", "row", "want"),
    [
        ({"status": "complete"}, "complete", "complete"),
        ({"status": "ended_early", "reason": "finish_early"}, "incomplete", "ended_early"),
        ({"status": "abandoned", "reason": "timeout"}, "incomplete", "abandoned"),
        ({"status": "incomplete", "reason": "finish_early"}, "incomplete", "ended_early"),
        ({"status": "incomplete", "reason": "abandoned"}, "incomplete", "abandoned"),
        ({"status": "incomplete", "reason": "timeout"}, "incomplete", "abandoned"),
        ({"status": "incomplete"}, "incomplete", "abandoned"),
        (None, "complete", "complete"),
        (None, None, "abandoned"),  # a row from before RB-63 may be an early finish: never "complete"
        (None, "incomplete", "abandoned"),
        # C-MED: a block that is there but broken or unexpected is never a false "complete".
        ({"status": "done"}, "complete", "abandoned"),
        ({"status": None}, None, "abandoned"),
        ({}, "complete", "abandoned"),
        ("complete", "complete", "abandoned"),
    ],
)
def test_the_status_is_always_one_of_three(block, row, want) -> None:
    extras = {} if block is None else {"completion": block}
    if block == {}:
        extras = {"completion": {}}
    assert completion.status_of(extras, row) == want


def _content(block):
    out = run()
    content = previsit.content(out.build, pack=out.pack, language="tr", written_at=WRITTEN, completion=block)
    return out, content


def test_a_complete_visit_with_its_lists_is_valid_and_shows_one_plain_row_and_no_item() -> None:
    block = {
        "status": "complete",
        "presented_unanswered": [],
        "not_reached": [],
        "skipped_by_patient": [],
        "not_asked_by_design": ["pregnancy"],
        "covered_by": {"chest_pain_character": "chest_pain"},
    }
    out, content = _content(block)
    assert not [p for p in previsit.problems(content, out.map) if p.code == "bad_completion"]
    html = previsit_html.render(content, out.map, content_sha256=SHA)
    assert '<p class="cmp" data-completion="complete">Tamamlanma durumu: Tamamlandı</p>' in html
    for never in ("pregnancy", "chest_pain_character", "Sorulmadı", "Tamamlanmadı"):
        assert never not in html, never


def test_an_ended_early_visit_with_an_unanswered_red_flag_shows_only_the_status() -> None:
    block = {
        "status": "ended_early",
        "reason": "finish_early",
        "presented_unanswered": ["chest_pain_exertion"],
        "not_reached": ["syncope", "dyspnea"],
    }
    out, content = _content(block)
    assert not [p for p in previsit.problems(content, out.map) if p.code == "bad_completion"]
    html = previsit_html.render(content, out.map, content_sha256=SHA)
    assert 'data-completion="ended_early">Tamamlanma durumu: Erken bitirildi</p>' in html
    for never in ("chest_pain_exertion", "syncope", "dyspnea", "Yanıtlanmadı"):
        assert never not in html, never


@pytest.mark.parametrize(
    "broken",
    [
        {"status": "complete", "reason": "timeout"},
        {"status": "done"},
        {"status": "abandoned", "reason": "tired"},
        {"status": "abandoned", "not_reached": "syncope"},
        {"status": "abandoned", "not_reached": ["syncope", "syncope"]},
        {"status": "abandoned", "covered_by": {"a": ""}},
        {"reason": "timeout"},
    ],
)
def test_a_broken_block_is_a_problem(broken) -> None:
    out, content = _content({"status": "complete"})
    bad = copy.deepcopy(content)
    bad["_onvizit"]["completion"] = broken
    assert "bad_completion" in [p.code for p in previsit.problems(bad, out.map)], broken


# ------------------------------------------------ C-MED condition 1: «Bilmiyorum» is an answer


def _text_field(**source) -> Field:
    return Field(
        id="x", label="X", kind="text", fill="always", source=Source(rule="text", item="it", **source)
    )


@pytest.mark.parametrize(
    ("source", "answer", "want"),
    [
        ({"free_text": True}, "unknown", "Bilmiyor"),
        ({"free_text": True}, "ağrı kesici", "ağrı kesici"),
        ({"values": {"yes": "Var", "no": "Yok"}}, "unknown", "Bilmiyor"),
        ({"values": {"yes": "Var", "no": "Yok", "unknown": "Bilinmiyor"}}, "unknown", "Bilinmiyor"),
        ({"values": {"yes": "Var", "no": "Yok"}}, "no", "Yok"),
        ({"values": {"yes": "Var", "no": "Yok"}}, None, ""),  # unasked: empty
    ],
)
def test_a_text_field_says_bilmiyor_and_an_unasked_one_is_empty(source, answer, want) -> None:
    field = _text_field(**source)
    assert form_map._fill_text(field, field.source, answer).value == want


def _choice(values: dict[str, str]) -> Field:
    return Field(
        id="c",
        label="C",
        kind="single",
        fill="always",
        options=[form_map.Option(value=v, label=v) for v in values.values()],
        source=Source(rule="choice", item="it", values=values),
    )


@pytest.mark.parametrize(
    ("values", "answer", "want"),
    [
        ({"yes": "1", "no": "2", "unknown": "3"}, "unknown", "3"),  # the form's own "Bilinmiyor" option
        ({"yes": "1", "no": "2"}, "unknown", ""),  # no such option: the Öykü and the query carry it
        ({"yes": "1", "no": "2"}, None, ""),
        ({"yes": "1", "no": "2"}, "no", "2"),
    ],
)
def test_an_option_field_takes_its_own_unknown_option_only(values, answer, want) -> None:
    field = _choice(values)
    ctx = SimpleNamespace(answers={} if answer is None else {"it": answer})
    assert form_map._fill(field, ctx).value == want


def _multi(options: dict[str, str]) -> Field:
    return Field(
        id="m",
        label="M",
        kind="multi",
        fill="always",
        options=[form_map.Option(value=v, label=v) for v in options.values()],
        source=Source(rule="multi", item="it", options={k: {"value": v} for k, v in options.items()}),
    )


@pytest.mark.parametrize(
    ("options", "answer", "want"),
    [
        ({"a": "1", "b": "2", "unknown": "9"}, "unknown", ["9"]),  # the form's own "Bilinmiyor" option
        ({"a": "1", "b": "2", "unknown": "9"}, ["unknown"], ["9"]),
        ({"a": "1", "b": "2"}, "unknown", []),  # no such option: the Öykü and the query carry it
        ({"a": "1", "b": "2", "unknown": "9"}, None, []),  # unasked: empty
        ({"a": "1", "b": "2", "unknown": "9"}, ["b"], ["2"]),
    ],
)
def test_a_multi_field_takes_its_own_unknown_option_only(options, answer, want) -> None:
    field = _multi(options)
    ctx = SimpleNamespace(answers={} if answer is None else {"it": answer}, regions={}, other_texts={})
    assert form_map._fill(field, ctx).value == want


# ------------------------------------------------ the "Yanıtlanmadı" staff line: «Bilmiyorum» only


@pytest.mark.parametrize("status", ["unknown", "skipped", "not_asked"])
def test_only_a_red_flag_answered_bilmiyorum_has_its_staff_line(status) -> None:
    """Owner decision 221 (ruling of 2026-12-26): a red flag answered «Bilmiyorum» gets its signed
    "Yanıtlanmadı" line, once; one skipped or never asked is empty and named nowhere."""
    pack = PackRegistry.load(Path(__file__).resolve().parents[3] / "content" / "packs").pack("kadin_dogum")
    item = "preg_vaginal_bleeding"
    values = {item: "unknown"} if status == "unknown" else {}
    rows = [{"item_id": item, "label_tr": pack.items[item].label_tr, "status": status}]
    lines = previsit.row_staff_lines(pack, values, rows=rows)
    want = [f"Yanıtlanmadı: {pack.items[item].label_tr} (bilinmiyor)"] if status == "unknown" else []
    assert [x["text_tr"] for x in lines if x["text_tr"].startswith("Yanıtlanmadı: ")] == want
    if want:
        assert [x["item_ids"] for x in lines if x["text_tr"] == want[0]] == [[item]]
