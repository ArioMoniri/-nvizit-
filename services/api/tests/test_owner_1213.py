"""Owner report 2026-12 over the API: a number outside the item's own signed min / max ("age 567") is
refused on every path: the answer (422 ``value_out_of_range`` with the bounds, so the booth asks again
with its signed "between {min} and {max}" message), the RED core's age, the deterministic and the
model interpret candidates; nothing is recorded."""

from __future__ import annotations

import pytest

from onvizit_api.booth_service import out_of_range, value_fits
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_interpret import app_and_inference, interpret, to_item  # noqa: F401 - fixture

make_app = redflag.make_app
AGE = {"item_id": "age_years", "kind": "number", "min": 0, "max": 120}


def test_owner_range_value_fits_keeps_to_the_bounds() -> None:
    assert out_of_range(AGE, 567) and out_of_range(AGE, -1) and out_of_range(AGE, 120.5)
    assert not out_of_range(AGE, 0) and not out_of_range(AGE, 120) and not out_of_range(AGE, "unknown")
    assert not value_fits(AGE, 567) and value_fits(AGE, 56) and value_fits(AGE, "unknown")
    assert value_fits({"kind": "number"}, 567)  # an item without bounds keeps any number
    assert not value_fits({"kind": "scale", "min": 0, "max": 10}, 11)


def _refused(r) -> None:
    assert r.status_code == 422, r.text
    err = r.json()["error"]
    assert err["code"] == "value_out_of_range"
    assert (err["min"], err["max"]) == ("0", "120")


@pytest.mark.integration
async def test_owner_range_an_age_out_of_range_is_refused_and_asked_again(app_and_inference, staff_headers):  # noqa: F811
    app, inference = app_and_inference
    async with client_for(app) as client:
        sid, state = await to_item(client, staff_headers, "age_years")
        body = {"item_id": "age_years", "mode": "typed", "skipped": False}
        _refused(
            await client.post(
                f"/api/v1/sessions/{sid}/answers", json={**body, "value": 567, "client_ts": "a1"}
            )
        )
        after = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert after["question"]["item_id"] == "age_years"  # nothing recorded: the same question
        # The readers never offer it: neither the deterministic one nor the model lane.
        assert (await interpret(client, sid, "age_years", "yaşım 567"))["candidates"] == []
        assert (await interpret(client, sid, "age_years", "150"))["candidates"] == []
        inference.interpret_out = {"candidates": [{"value": 567, "quote": "x", "confirm_explicitly": False}]}
        assert (await interpret(client, sid, "age_years", "epey yaşlıyım"))["candidates"] == []
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers", json={**body, "value": 56, "client_ts": "a2"}
        )
        assert r.status_code == 200, r.text
        assert r.json()["question"]["item_id"] != "age_years"


@pytest.mark.integration
async def test_owner_range_the_red_core_age_is_refused_out_of_range(make_app, staff_headers, inference):
    from tests.test_red_core import bleeding_to_red

    async with client_for(make_app()) as client:
        sid, state = await bleeding_to_red(client, staff_headers, inference)
        assert state["screen"] == "red_core"
        assert state["question"]["item_id"] == "age_years"
        body = {"item_id": "age_years", "mode": "typed"}
        _refused(
            await client.post(
                f"/api/v1/sessions/{sid}/answers", json={**body, "value": 567, "client_ts": "c1"}
            )
        )
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers", json={**body, "value": 50, "client_ts": "c2"}
        )
        assert r.status_code == 200, r.text


def test_owner_brief_fallback_never_reads_the_raw_story() -> None:
    """Owner report 2026-12 (read-back too long and raw): the deterministic read-back never reads the
    chief complaint's free text (the raw story, a grandson's name in it); the brief's fallback reads only
    the onset, the medicines and the allergies."""
    from onvizit_api.booth_service import BRIEF_ROWS, deterministic_readback

    row = lambda i, label, value: {"item_id": i, "label_tr": label, "value_tr": value, "status": "answered"}  # noqa: E731
    summary = {
        "sections": [
            {
                "items": [
                    row("chief_complaint", "Ana şikâyet", "torunum Emre getirdi beni, karnım yanıyor"),
                    row("onset", "Başlangıç", "3 hafta önce"),
                    row("diabetes", "Diyabet", "Evet"),
                    row("medicine_list", "Kullanılan ilaçlar", "Aspirin, zırtapozin"),
                ]
            }
        ]
    }
    full, brief = deterministic_readback(summary), deterministic_readback(summary, BRIEF_ROWS)
    assert "Emre" not in full and "Emre" not in brief
    assert brief == "Başlangıç: 3 hafta önce. Kullanılan ilaçlar: Aspirin, zırtapozin."
