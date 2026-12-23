"""Booth latency: prompts in an order the model server's prefix cache can use.

An OpenAI-compatible server with automatic prefix caching (vLLM ``--enable-prefix-caching``, the default of
its V1 engine) reuses the work of a prompt prefix it has seen. A lane's request is therefore built with what
is the same across calls first and the patient's words last: the system message is the lane's prompt text
as signed (no per-call text in it), and in the user JSON the patient's words are the last field. Two calls
of a lane that differ only in the patient's words then share everything up to those words.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from onvizit_inference.prompts import load_prompt

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, load_fixture
from tests.test_extract import extract_body
from tests.test_interpret import ONSET
from tests.test_interpret import body as interpret_body
from tests.test_list_name import body as list_name_body
from tests.test_plan import plan_body

ANSWERS = {
    "/internal/extract": {"facts": [], "yellow_review_candidates": []},
    "/internal/interpret": {"candidates": []},
    "/internal/list-name": {"name": None, "looks_like_name": False},
    "/internal/plan": {"add_items": []},
}

# lane path, prompt, two request bodies that differ only in the patient's words (or the context), the key
# that must come last in the user JSON
CASES: list[tuple[str, str, dict[str, Any], dict[str, Any], str]] = [
    (
        "/internal/extract",
        "extraction",
        extract_body(text="İki gündür başım ağrıyor.", identifiers=[]),
        extract_body(text="Dün akşamdan beri karnım ağrıyor.", identifiers=[]),
        "metin",
    ),
    (
        "/internal/extract",
        "extraction",
        extract_body(text="I have had a headache.", identifiers=[], language="en"),
        extract_body(text="My stomach hurts.", identifiers=[], language="en"),
        "metin",
    ),
    (
        "/internal/interpret",
        "interpret",
        interpret_body(ONSET, "bu sabah başladı", language="tr"),
        interpret_body(ONSET, "geçen hafta", language="tr"),
        "metin",
    ),
    (
        "/internal/list-name",
        "list_name",
        list_name_body("metoklioprit"),
        list_name_body("metfromin"),
        "kelime",
    ),
    (
        "/internal/plan",
        "planner",
        plan_body(context={"triage_level": "routine"}),
        plan_body(context={"triage_level": "urgent"}),
        "baglam",
    ),
]


def _sent(client: Any, router: Any, path: str, body: dict[str, Any]) -> list[dict[str, str]]:
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(json.dumps(ANSWERS[path], ensure_ascii=False))
    )
    before = len(llm_bodies(router))
    assert client.post(path, json=body, headers=AUTH).status_code == 200
    return llm_bodies(router)[before]["messages"]


@pytest.mark.parametrize(("path", "prompt", "one", "two", "last"), CASES)
def test_the_patients_words_come_last_and_the_rest_is_a_shared_prefix(
    client, router, path: str, prompt: str, one: dict[str, Any], two: dict[str, Any], last: str
) -> None:
    first = _sent(client, router, path, one)
    second = _sent(client, router, path, two)
    # The system message is the signed prompt text, the same in every call (no per-call text in it).
    assert first[0] == second[0] == {"role": "system", "content": load_prompt(prompt).text}
    user_one, user_two = (json.loads(m[1]["content"]) for m in (first, second))
    assert list(user_one)[-1] == last and list(user_two)[-1] == last
    # Everything before the last field is the same text in both calls: a prefix the server can reuse.
    raw_one, raw_two = first[1]["content"], second[1]["content"]
    cut = raw_one.index(f'"{last}"')
    assert raw_one[:cut] == raw_two[:cut]


def test_the_catalogue_is_sent_in_the_order_it_was_given(client, router) -> None:
    """The api sends the department's items in the signed pack's order; the lane keeps it, so the same
    catalogue is the same text in every call."""
    catalogue = load_fixture("catalogue_kardiyoloji.json")
    sent = _sent(client, router, "/internal/extract", extract_body(identifiers=[], catalogue=catalogue))
    shown = [c["item_id"] for c in json.loads(sent[1]["content"])["katalog"]]
    assert shown == [c["item_id"] for c in catalogue][: len(shown)]
