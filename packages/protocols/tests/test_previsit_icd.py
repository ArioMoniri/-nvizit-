"""ICD-10 and ICD-11 suggestions in the row (docs/contracts/onprem-v1.md, sections 10.4 and 11): the
block under ``_onvizit.icd_suggestions`` is checked before a write, and the page shows it in a section
of its own, marked as suggestions, with the WHO citation the ICD-11 licence asks for.

Made-up codes and titles of the synthetic table shape; no real table is read here."""

from __future__ import annotations

import copy
import re
from typing import Any

from previsit_synthetic import HEADER, SHA, VISIT, Output, Page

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
    return previsit_html.render(content, run.map, HEADER, content_sha256=SHA), run


def section(html: str) -> str:
    found = re.findall(r'<section[^>]*data-block="icd".*?</section>', html, flags=re.S)
    assert len(found) == 1
    return found[0]


def test_the_page_shows_the_suggestions_in_their_own_section_side_by_side() -> None:
    html, _ = page_of(block(PAIRED, ONLY_TEN))
    part = section(html)
    assert "<h2>Tanı kodu önerileri (ICD-10 ve ICD-11)</h2>" in part
    # Marked as a suggestion at the top and on every item: never a diagnosis.
    assert 'data-icd="notice"' in part and "tanı değildir" in part.lower()
    assert part.count("Öneri: hekim onayı gerekir") == 3
    items = re.findall(r"<li data-icd-item.*?</li>", part, flags=re.S)
    assert len(items) == 2
    first, second = items
    assert 'data-mapped="true"' in first and 'data-group="symptom"' in first
    assert first.index('data-system="icd10"') < first.index('data-system="icd11"')
    assert 'data-code="R07.4"' in first and 'data-code="MD30.Z"' in first
    assert URI in first and "Sol" in first
    assert "Göğüs ağrısı &lt;tanımlanmamış&gt;" in first and "<tanımlanmamış>" not in html
    assert 'data-mapped="false"' in second and 'data-system="icd11"' not in second
    assert "Hastanın bildirdiği hastalık" in second and "üst kategori" in second
    assert "ICD-10 deneme" in part and "ICD-11 deneme" in part
    # It comes after the form parts and the lists, before the footer.
    assert html.index('data-block="icd"') > html.index("data-part=")
    assert html.index('data-block="icd"') < html.index("<footer>")


def test_icd11_content_carries_the_who_citation_and_the_licence_address() -> None:
    part = section(page_of(block(PAIRED))[0])
    assert 'data-icd="citation"' in part and WHO_CITATION in part and WHO_LICENCE_URL in part
    # ICD-10 alone is not WHO ICD-11 content: no citation is owed.
    assert "World Health Organization" not in section(page_of(block(ONLY_TEN))[0])


def test_with_icd11_only_tables_the_page_shows_icd11_entries_only() -> None:
    part = section(page_of(block(ONLY_ELEVEN, tables={"icd11": "ICD-11 deneme"}))[0])
    assert 'data-system="icd10"' not in part and "ICD-10 deneme" not in part
    assert 'data-system="icd11"' in part and URI in part and WHO_CITATION in part


def test_no_section_when_icd_is_off_unavailable_or_has_nothing_to_suggest() -> None:
    for icd in (
        None,
        {"status": "disabled", "kind": "suggestion", "items": []},
        {"status": "unavailable", "kind": "suggestion", "items": []},
        block(),
    ):
        html, _ = page_of(icd)
        assert 'data-block="icd"' not in html and "ICD" not in html


def test_the_page_with_suggestions_loads_and_links_nothing() -> None:
    html, _ = page_of(block(PAIRED, ONLY_TEN))
    page = Page(html)
    assert {"a", "link", "script", "img", "iframe", "form"}.isdisjoint(page.tags)
    assert not {name for _, name, _ in page.attrs} & {"href", "src", "style", "action"}
    assert "url(" not in html and "@import" not in html
    # The only addresses on the page are WHO's, printed as text inside the suggestions section.
    outside = html.replace(section(html), "")
    assert "://" not in outside
    for address in re.findall(r"https?://[^\s<)]+", html):
        assert address.startswith(("http://id.who.int/", "https://icd.who.int/")), address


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
