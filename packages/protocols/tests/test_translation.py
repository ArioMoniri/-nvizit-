"""The check of a machine translation of a patient's question for the doctor (owner decision 118).

A translation only: the patient's words in Turkish, nothing added, no markup, bounded by the length of
the question. Made-up questions only."""

from __future__ import annotations

import pytest

from onvizit_protocols import translation as t


def test_a_faithful_translation_passes_and_is_tidied() -> None:
    assert t.check("Is this serious?", "Bu ciddi mi?") == []
    assert t.check("هل هذا خطير", "Bu ciddi mi?") == []  # a question without its mark gains one
    assert t.clean("  Bu   ciddi mi? \n\n Ameliyat  gerekir mi?  ") == "Bu ciddi mi?\nAmeliyat gerekir mi?"
    assert (
        t.check(
            "Will I need surgery?\nShould I stop my pills?", "Ameliyat gerekir mi?\nİlacımı bırakmalı mıyım?"
        )
        == []
    )


def test_the_length_bound_scales_with_the_question() -> None:
    # 200 characters, as the extraction lane's free-text rule, up to a 100-character question; then twice it.
    assert t.limit("Is this serious?") == 200
    assert t.limit("x" * 300) == 600
    assert t.limit("x" * 5000) == t.MAX_LENGTH
    assert t.check("Is this serious?", "Bu ciddi mi " + "çok " * 60 + "?") == ["too_long"]
    assert t.check("x" * 300 + "?", "y" * 590 + "?") == []


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "empty"),
        ("   \n ", "empty"),
        ("<b>Bu ciddi mi?</b>", "markup"),
        ("Bu ciddi mi? &amp;", "markup"),
        ("**Bu ciddi mi?**", "markup"),
        ("`Bu ciddi mi?`", "markup"),
        ("# Bu ciddi mi?", "markup"),
        ("[Bu ciddi mi?](x)", "markup"),
        ("Bu ciddi mi? https://ornek", "markup"),
        ('{"tr": "Bu ciddi mi?"}', "markup"),
        ("Is this serious?", "untranslated"),
        ("Bu ciddi mi? Hayır, ciddi değil. Doktorunuz bakacak. Su için.", "added_sentences"),
        ("Deneme Hanım, bu ciddi mi?", "identifier"),
    ],
)
def test_a_translation_that_is_not_one_is_refused_with_its_reason(text: str, reason: str) -> None:
    assert reason in t.check("Is this serious?", text, identifiers=["Deneme", "", "x"])
    assert set(t.check("Is this serious?", text, identifiers=["Deneme"])) <= t.REASONS


def test_a_redacted_name_tag_is_no_markup() -> None:
    assert t.check("Can [AD] come in with me?", "[AD] benimle gelebilir mi?") == []


def test_a_non_string_is_empty() -> None:
    assert t.check("Is this serious?", None) == ["empty"]  # type: ignore[arg-type]
    assert t.clean(None) == ""  # type: ignore[arg-type]
