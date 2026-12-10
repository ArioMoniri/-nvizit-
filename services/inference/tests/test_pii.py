from __future__ import annotations

import unicodedata

import pytest
from onvizit_inference.pii import scrub, tr_lower


def test_tr_lower_preserves_length():
    assert tr_lower("İSTANBUL Iğdır") == "istanbul ığdır"
    assert len(tr_lower("İİİ")) == 3


@pytest.mark.parametrize(
    ("text", "must_not_contain", "tag"),
    [
        ("Ben Mehmet Kaya, şikayetim baş ağrısı.", "Mehmet", "[KİŞİSEL BİLGİ]"),
        ("MEHMET'in babasıyım", "MEHMET", "[KİŞİSEL BİLGİ]"),
        ("kimlik numaram 10000000146", "10000000146", "[KİMLİK NO]"),
        ("beni 0532 123 45 67 den arayın", "0532", "[TELEFON]"),
        ("+90 (212) 555 12 34 numarası", "555 12 34", "[TELEFON]"),
        ("05321234567 numaram", "05321234567", "[TELEFON]"),
        ("mail adresim mehmet.k@posta.com.tr", "posta.com", "[E-POSTA]"),
        ("Atatürk Mahallesi 1453. Sokak No: 12/4 Kat: 3", "Atatürk", "[ADRES]"),
        ("Cumhuriyet Caddesi No: 8 de oturuyorum", "Cumhuriyet", "[ADRES]"),
        ("Doğum tarihim 05.11.1958, şekerim var", "1958", "[DOĞUM BİLGİSİ]"),
        ("1958 doğumluyum", "1958", "[DOĞUM BİLGİSİ]"),
        ("şikayetler 12 Mart 2024 tarihinde başladı", "2024", "[TARİH]"),
        ("2024-03-12 günü", "2024-03-12", "[TARİH]"),
        ("protokol P-778899 kayıtlı", "778899", "[KİŞİSEL BİLGİ]"),
        ("hasta dosya no 98765432", "98765432", "[NUMARA]"),
    ],
)
def test_scrub_removes_identifiers(text, must_not_contain, tag):
    result = scrub(text, ["Mehmet Kaya", "P-778899"])
    assert must_not_contain not in result.text
    assert tag in result.text
    assert result.redaction_count >= 1


@pytest.mark.parametrize(
    "text",
    [
        "Tansiyonum 140/90, ateşim 38,5 derece.",
        "3 gündür başım ağrıyor, sokakta yürürken nefesim daralıyor.",
        "Günde 2 paket sigara içiyorum, 65 yaşındayım.",
        "12 Mart'ta başladı, ilaçlarım 500 mg.",
        "Kilom 82 kilo, boyum 1.75.",
    ],
)
def test_scrub_keeps_clinical_content(text):
    result = scrub(text, ["Mehmet Kaya"])
    assert result.text == text
    assert result.redaction_count == 0


def test_offset_mapping_round_trip():
    text = "Ben Ayşe, 0532 123 45 67 arayın. Göğsüm ağrıyor."
    r = scrub(text, ["Ayşe"])
    start = r.text.index("Göğsüm")
    o_start, o_end = r.to_original(start, start + len("Göğsüm ağrıyor"))
    assert text[o_start:o_end] == "Göğsüm ağrıyor"
    tag_start = r.text.index("[TELEFON]")
    assert r.span_touches_redaction(tag_start, tag_start + 3)
    assert not r.span_touches_redaction(start, start + 5)
    # A span covering a redaction maps to the full original identifier.
    o_start, o_end = r.to_original(tag_start, tag_start + len("[TELEFON]"))
    assert text[o_start:o_end] == "0532 123 45 67"


def test_mapping_edges():
    r = scrub("", [])
    assert r.text == "" and r.to_original(0, 0) == (0, 0)
    r = scrub("abc", ["x"])
    assert r.to_original(99, 99) == (0, 3)


def test_short_identifier_tokens_are_ignored():
    assert scrub("A ağrı", ["A"]).text == "A ağrı"



@pytest.mark.parametrize(
    "text",
    [
        "adim ayse celik, gogsum agriyor",  # typed on a keyboard without Turkish letters
        "ADIM AYSE CELIK",
        "Adım Ayşe Çelik",
        "ayse'nin annesiyim, CELIK ailesi",
        unicodedata.normalize("NFD", "Adım Ayşe Çelik"),  # decomposed combining marks
    ],
)
def test_scrub_folds_diacritics_in_names(text):
    r = scrub(text, ["Ayşe Çelik"])
    folded = unicodedata.normalize("NFC", r.text).lower()
    for leaked in ("ayse", "celik", "ayşe", "çelik"):
        assert leaked not in folded, r.text
    assert r.text.count("[KİŞİSEL BİLGİ]") == 2
    # Spans map back onto the original text, combining marks included.
    start = r.text.index("[KİŞİSEL BİLGİ]")
    o_start, o_end = r.to_original(start, start + len("[KİŞİSEL BİLGİ]"))
    assert unicodedata.normalize("NFC", text[o_start:o_end]).lower() in ("ayse", "ayşe", "ayse'nin")


@pytest.mark.parametrize(
    ("text", "identifiers"),
    [
        # Folding must not widen a name into neighbouring clinical words, nor alter kept text.
        ("Çelikten protez taktırdım, göğsüm ağrıyor.", ["Ayşe Çelik"]),
        ("İlaçlarımı alıyorum, ılık su içiyorum.", ["Ali Kaya"]),
        ("Canım sıkılıyor, kanser öyküsü yok.", ["Can Ser"]),
        ("Şeker hastasıyım, günde iki kez ölçüyorum.", ["Şükrü Şen"]),
        ("ISIRIK var, İDRARDA yanma, ılık duş aldım.", ["Irmak Idris"]),
    ],
)
def test_scrub_fold_keeps_clinical_words(text, identifiers):
    r = scrub(text, identifiers)
    assert r.text == text
    assert r.redaction_count == 0
