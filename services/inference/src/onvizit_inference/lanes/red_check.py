"""Red check lane: which signed red-flag questions should be asked first.

The lane reads what the patient told in their own words and answers with ids of signed red-flag
items, each with a verbatim quote found in the text. That is all it does:

* It never sets or clears red. Red is latched by the rules engine over confirmed answers only; this
  lane's answer only moves signed questions to the front, where the patient answers them.
* It carries no level, score or wording: an id and where the quote is.
* An id outside the red-flag items it was given, a quote that is not in the text or touches a removed
  identifier, and a relative's symptom (unless the visit is a child's, told by a parent) are dropped.
* The text is scrubbed with the lookup identifiers first; the model never sees the TC or the name.
* Rules run first and nobody waits: without consent, a model or an answer in time the list is empty
  (``degraded``) and the interview goes on as planned.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from onvizit_inference.lanes.catalogue import CatalogueItem
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome
from onvizit_inference.lanes.guards import is_pediatric, other_person
from onvizit_inference.lanes.sweep import id_quote_schema, pick, run_sweep
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import Prompt, load_prompt

JOB = "red_check"
MAX_ITEMS = 20


class RedCheckRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=20000)
    department: str | None = Field(default=None, max_length=64)
    # The compiled catalogue (or only its red-flag items): every item not marked red_flag is ignored.
    catalogue: list[CatalogueItem] = Field(max_length=500)
    # Transient identifiers of the lookup (name tokens, TC, protocol no). Never stored or logged.
    identifiers: list[str] = Field(default_factory=list, max_length=10, repr=False)
    ai_processing_cross_border: bool = False
    language: Literal["tr", "en", "ar", "ru"] = "tr"
    deadline_ms: int | None = Field(default=None, ge=50, le=60000)


async def red_check(deps: LaneDeps, req: RedCheckRequest, prompt: Prompt | None = None) -> LaneOutcome:
    prompt = prompt or load_prompt(JOB)
    scrubbed = scrub(req.text[: deps.settings.extract_max_chars], req.identifiers)
    deps.metrics.pii_redactions.inc(scrubbed.redaction_count)
    red = list({c.item_id: c for c in req.catalogue if c.red_flag}.values())
    ids = [c.item_id for c in red]
    pediatric = is_pediatric(req.department)
    user: dict[str, object] = {
        "maddeler": [{"item_id": c.item_id, "label_tr": c.label_tr} for c in red],
        "metin": scrubbed.text,
    }
    if req.language != "tr":
        user["dil"] = req.language

    def about_someone_else(_: str, found: tuple[int, int]) -> str | None:
        return "other_person" if other_person(scrubbed.text, *found, pediatric) else None

    return await run_sweep(
        deps,
        job=JOB,
        session_id=req.session_id,
        prompt=prompt,
        input_obj={"text": scrubbed.text, "items": ids, "language": req.language},
        list_key="items",
        consent=req.ai_processing_cross_border,
        nothing_to_ask=not ids,
        user=user,
        schema=id_quote_schema("items", "item_id", ids, MAX_ITEMS),
        deadline_ms=req.deadline_ms,
        validate=lambda parsed: pick(
            parsed,
            list_key="items",
            id_key="item_id",
            allowed=ids,
            scrubbed=scrubbed,
            max_items=MAX_ITEMS,
            reject=about_someone_else,
        ),
    )
