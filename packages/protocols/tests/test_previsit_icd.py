"""ICD-10 and ICD-11 suggestions in the row (docs/contracts/onprem-v1.md, sections 10.4 and 11): the
block under ``_onvizit.icd_suggestions`` is checked before a write. It stays in the JSON (and the admin
panel's record view); the doctor's hover card (owner decision 115) does not show it.

Made-up codes and titles of the synthetic table shape; no real table is read here."""

from __future__ import annotations

import copy
import re
from typing import Any

from previsit_synthetic import SHA, VISIT, Output, Page

from onvizit_protocols import previsit, previsit_html
from onvizit_protocols.icd_import import WHO_CITATION, WHO_LICENCE_URL

URI = "http://id.who.int/icd/release/11/mms/1069360837"
PAIRED = {
    "icd10": {"code": "R07.4", "title": "Göğüs ağrısı <tanımlanmamış>"},
    "icd11": {"code": "MD30.Z", "title": "Göğüs ağrısı, tanımlanmamış", "uri": URI},
    "mapped": True,
    "group": "symptom",
    "level": "leaf",
    "side": "Sol",
    "fact_ids": ["chief_complaint"],
}
ONLY_TEN = {
    "icd10": {"code": "I10", "title": "Esansiyel hipertansiyon"},
    "icd11": None,
    "mapped": False,
    "group": "stated_condition",
    "level": "category",
    "side": "",
    "fact_ids": ["hypertension"],
}
ONLY_ELEVEN = PAIRED | {"icd10": None, "mapped": False, "side": ""}
COUNCIL = {
    "seats": 3,
    "answered": 3,
    "quorum": 2,
    "run_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0f",
    "tally": [],
}


def block(*items: dict[str, Any], tables: dict[str, str] | None = None) -> dict[str, Any]:
    return {
        "status": "ok",
        "kind": "suggestion",
        "tables": tables or {"icd10": "ICD-10 deneme", "icd11": "ICD-11 deneme"},
        "council": COUNCIL,
        "items": [copy.deepcopy(item) for item in items],
    }


def page_of(icd: dict[str, Any] | None) -> tuple[str, Output]:
    run = Output("dahiliye", "neg")
    content = copy.deepcopy(run.content)
    if icd is not None:
        content["_onvizit"]["icd_suggestions"] = icd
    assert previsit.problems(content, run.map, visit_date=VISIT, pack=run.pack) == []
    return previsit_html.render(content, run.map, content_sha256=SHA), run


def test_the_card_never_shows_the_suggestions_they_stay_in_the_json() -> None:
    without, _ = page_of(None)
    for icd in (
        block(PAIRED, ONLY_TEN),
        block(ONLY_ELEVEN, tables={"icd11": "ICD-11 deneme"}),
        {"status": "disabled", "kind": "suggestion", "items": []},
        {"status": "unavailable", "kind": "suggestion", "items": []},
        block(),
    ):
        html, run = page_of(icd)
        assert html == without  # the suggestions change nothing on the card
        for gone in ("ICD", "data-icd", "data-system", "data-code", "R07.4", "MD30.Z", "Öneri: hekim"):
            assert gone not in html, gone
        assert WHO_CITATION not in html and WHO_LICENCE_URL not in html
    content = copy.deepcopy(run.content)
    content["_onvizit"]["icd_suggestions"] = block(PAIRED)
    previsit_html.render(content, run.map, content_sha256=SHA)
    assert content["_onvizit"]["icd_suggestions"] == block(PAIRED)  # rendering leaves the JSON as it is


def test_the_page_with_suggestions_loads_and_links_nothing() -> None:
    html, _ = page_of(block(PAIRED, ONLY_TEN))
    page = Page(html)
    assert {"a", "link", "script", "img", "iframe", "form"}.isdisjoint(page.tags)
    assert not {name for _, name, _ in page.attrs} & {"href", "src", "style", "action"}
    # The only url( is the card's own embedded font and mark (data: URLs): nothing is loaded or followed.
    urls = re.findall(r"url\([^)]*\)", html)
    assert all(u.startswith(previsit_html.DATA_URL_PREFIXES) for u in urls), urls
    rest = re.sub(r"url\(data:[a-z0-9/+.-]+;base64,[A-Za-z0-9+/=]+\)", "", html)
    assert "url(" not in rest and "@import" not in rest and "://" not in rest


def test_the_same_content_gives_the_same_page() -> None:
    assert page_of(block(PAIRED, ONLY_TEN))[0] == page_of(block(PAIRED, ONLY_TEN))[0]


def problems_with(change: Any) -> list[str]:
    run = Output("dahiliye", "neg")
    content = copy.deepcopy(run.content)
    icd = block(PAIRED, ONLY_TEN)
    change(icd)
    content["_onvizit"]["icd_suggestions"] = icd
    return [p.code for p in previsit.problems(content, run.map, visit_date=VISIT, pack=run.pack)]


def test_a_block_that_breaks_the_contract_is_refused_at_the_write() -> None:
    assert problems_with(lambda d: None) == []
    # An ICD-11 code is never stored without its WHO URI (licence), or with another address.
    assert problems_with(lambda d: d["items"][0]["icd11"].pop("uri")) == ["bad_icd"]
    assert problems_with(lambda d: d["items"][0]["icd11"].update(uri="http://127.0.0.1/x")) == ["bad_icd"]
    assert problems_with(lambda d: d.update(kind="diagnosis")) == ["bad_icd"]
    assert problems_with(lambda d: d.update(status="disabled")) == ["bad_icd"]  # items with a closed status
    assert problems_with(lambda d: d["items"][1].update(icd10=None)) == ["bad_icd"]  # an item with no code
    assert problems_with(lambda d: d["items"][0].update(mapped=False)) == ["bad_icd"]
    assert problems_with(lambda d: d["items"][0].update(confidence=0.9)) == ["bad_icd"]
    assert problems_with(lambda d: d["items"][0].update(fact_ids=[])) == ["bad_icd"]
    assert problems_with(lambda d: d["items"][0].update(side="orta")) == ["bad_icd"]
    assert problems_with(lambda d: d["items"][0]["icd10"].update(title="")) == ["bad_icd"]


def test_the_diagnosis_block_of_the_form_stays_empty_with_suggestions() -> None:
    run = Output("dahiliye", "neg")
    diagnosis = run.map.diagnosis
    block_ = run.content[diagnosis.part]
    assert block_[diagnosis.rows_field] == [] and block_[diagnosis.code_field] == ""
