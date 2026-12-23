"""RB-64: word timings of the research read-aloud, from STT word times or a proportional alignment."""

from __future__ import annotations

from onvizit_api import research_timing as rt

SENTENCE = "Şikâyetiniz 3 gün önce başladı."


def test_words_are_split_on_white_space_with_punctuation_kept():
    assert rt.words(SENTENCE) == ["Şikâyetiniz", "3", "gün", "önce", "başladı."]
    assert rt.normal("Şikâyetiniz,") == "sikayetiniz" and rt.normal("İLAÇ") == "ilac"
    assert rt.normal("IŞIK") == "ısık"


def test_without_stt_words_the_take_is_shared_out_by_word_length():
    source, read, words = rt.align(rt.words(SENTENCE), 3000)
    assert source == "proportional" and read == 5
    assert [w["word_index"] for w in words] == [0, 1, 2, 3, 4]
    assert words[0]["start_ms"] == 0 and words[-1]["end_ms"] == 3000
    assert all(a["end_ms"] <= b["start_ms"] + 1 for a, b in zip(words, words[1:], strict=False))
    # The long first word takes longer than the number.
    assert words[0]["end_ms"] - words[0]["start_ms"] > words[1]["end_ms"] - words[1]["start_ms"]


def test_stt_word_times_are_used_and_a_missed_word_is_placed_between_its_neighbours():
    stt = [
        {"w": "şikayetiniz", "start_ms": 100, "end_ms": 700},
        {"w": "üç", "start_ms": 750, "end_ms": 900},  # said as a word: not matched to "3"
        {"w": "gün", "start_ms": 950, "end_ms": 1200},
        {"w": "önce", "start_ms": 1250, "end_ms": 1500},
        {"w": "başladı", "start_ms": 1600, "end_ms": 2100},
    ]
    source, read, words = rt.align(rt.words(SENTENCE), 2500, stt)
    assert source == "stt" and read == 5
    assert words[0] == {"word_index": 0, "start_ms": 100, "end_ms": 700}
    assert words[2] == {"word_index": 2, "start_ms": 950, "end_ms": 1200}
    assert 700 <= words[1]["start_ms"] <= words[1]["end_ms"] <= 950
    assert words[4]["end_ms"] == 2100


def test_a_take_stopped_mid_sentence_times_the_words_read_only():
    stt = [{"w": "Şikâyetiniz", "start_ms": 0, "end_ms": 600}, {"w": "3", "start_ms": 650, "end_ms": 800}]
    source, read, words = rt.align(rt.words(SENTENCE), 1000, stt)
    assert source == "stt" and read == 2 and len(words) == 2
    source, read, words = rt.align(rt.words(SENTENCE), 1000, None, words_read=3)
    assert source == "proportional" and read == 3 and words[-1]["end_ms"] == 1000
    assert rt.align(rt.words(SENTENCE), 1000, None, words_read=0) == ("proportional", 0, [])


def test_bad_stt_words_are_passed_over_and_times_stay_inside_the_take():
    stt = [
        "x",
        {"w": 3, "start_ms": 0, "end_ms": 1},
        {"w": "gün", "start_ms": True, "end_ms": 9},
        {"w": "gün", "start_ms": 900, "end_ms": 99_000},
        {"w": "...", "start_ms": 10, "end_ms": 20},
    ]
    source, read, words = rt.align(rt.words(SENTENCE), 1000, stt, words_read=5)
    assert source == "stt" and read == 5
    assert all(0 <= w["start_ms"] <= w["end_ms"] <= 1000 for w in words)
    assert [w["start_ms"] for w in words] == sorted(w["start_ms"] for w in words)
    assert rt.align([], 1000, stt) == ("proportional", 0, [])


def test_the_proportional_share_is_by_syllables_and_pauses_as_the_booth_guide():
    # The same weights as apps/patient-web/src/stage/readAlong.ts (tests/unit/readAlong.test.ts).
    tokens = rt.words("Üç gündür, başım ağrıyor. 2 kez kustum!")
    assert [rt.syllables(t) for t in tokens] == [1, 2, 2, 3, 2, 1, 2]
    assert [rt.pause_after(t) for t in tokens] == [0, 1, 0, 2, 0, 0, 2]
    assert rt.syllables("—") == 1 and rt.pause_after("dedi.”") == 2
    _, _, words = rt.align(tokens, 1600)
    # Weights 1, 3, 2, 5, 2, 1, 4 (18) over 1600 ms.
    assert [(w["start_ms"], w["end_ms"]) for w in words] == [
        (0, 89),
        (89, 356),
        (356, 533),
        (533, 978),
        (978, 1156),
        (1156, 1244),
        (1244, 1600),
    ]
