"""P12: no numeral reaches TTS; the expander rewrites digits and units into Turkish words."""

from __future__ import annotations

import re

from hypothesis import given, settings
from hypothesis import strategies as st

from onvizit_protocols import to_spoken_tr
from onvizit_protocols.compiler import normalise_clip_text
from properties.machine import REGISTRY

DIGIT = re.compile(r"[0-9]")
UNITS = ["mg", "ml", "mmHg", "°C", "kg", "cm", "dk", "saat", "gün", "%", "mcg", "g"]


@settings(max_examples=1000)
@given(st.text())
def test_p12_arbitrary_text(text: str) -> None:
    assert not DIGIT.search(to_spoken_tr(text))


@settings(max_examples=500)
@given(
    st.lists(
        st.one_of(
            st.integers(-(10**30), 10**30).map(str),
            st.floats(allow_nan=False, allow_infinity=False).map(lambda f: repr(f).replace(".", ",")),
            st.dates().map(lambda d: d.strftime("%d.%m.%Y")),
            st.dates().map(lambda d: d.strftime("%d/%m/%Y")),
            st.times().map(lambda t: t.strftime("%H:%M")),
            st.tuples(st.integers(0, 999), st.integers(0, 999)).map(lambda t: f"{t[0]}-{t[1]}"),
            st.tuples(st.integers(0, 300), st.integers(0, 300)).map(lambda t: f"{t[0]}/{t[1]}"),
            st.sampled_from(UNITS),
            st.sampled_from([" ", "", ", ", " ve ", "%"]),
        ),
        max_size=12,
    )
)
def test_p12_clinical_mixtures(parts: list[str]) -> None:
    assert not DIGIT.search(to_spoken_tr("".join(parts)))


def test_p12_every_pack_clip_text_is_digit_free() -> None:
    for d in REGISTRY.departments():
        for clip in REGISTRY.pack(d.code).clips.values():
            assert not DIGIT.search(clip.spoken_tr)
            assert clip.spoken_tr == normalise_clip_text(clip.text_tr)
