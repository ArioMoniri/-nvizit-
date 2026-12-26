"""Doctor-report text of the 2026-12-24 demo visits over the API (C-FORM, v1.0.1).

The allergy list answered "Bilmiyorum", then "Başka alerjiniz var mı?" answered "gluten": the list was
stored as "unknown, Gluten" and the doctor's note read "Şunlara alerjisi olduğunu söylüyor: unknown,
Gluten". The new reply is the list; the code "unknown" is never shown. Simulated replies only.
"""

from __future__ import annotations

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import reply, to_question
from tests.test_confirm_redflag import summary_items
from tests.test_signoff_r15_api import _finish, _until

make_app = redflag.make_app


@pytest.mark.integration
async def test_an_unknown_allergy_list_added_to_is_the_new_allergy(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "allergy_list")
        state = await reply(client, sid, "allergy_list", "unknown", "bilmiyorum", "u1")
        state = await _until(client, sid, state, "allergy_more", "u")
        state = await reply(client, sid, "allergy_more", "gluten", "gluten", "u2")
        await _finish(client, sid, state, "v")
        items = await summary_items(client, sid)
        shown = str(items["allergy_list"]["value_tr"])
        assert "unknown" not in shown.casefold() and "gluten" in shown.casefold(), shown
