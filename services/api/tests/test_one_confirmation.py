"""Owner decision 203 (2026-12-23): one confirmation per fact. A fact the patient has confirmed once is not
confirmed again in the same visit: no second told check ("Anlattığınıza göre: …. Doğru mu?") and no end-check
line for the same fact, and no generic check on top of a specific one. A red flag still gets exactly one
explicit confirmation, and the red projection is unchanged.

Ten typical visits on the pod's booth API (the real engine, the signed packs, the rules reading of the story;
no model), driven by the go-live client with the booth page's own replies: "Evet" (typed, the words sent with
the told value, as the page does) to a question put as the told check, a scripted answer otherwise, and every
fact of the end check confirmed. Each time the patient is asked to confirm a fact (item and value) is counted
by path: ``told_check`` (the question put as the check of a told value), ``told_reask`` (a told red flag asked
again as its own question, the "Önemli olduğu için bir kez daha soruyorum" lead-in) and ``end_check`` (the
told facts' screen, ``POST /sessions/{id}/confirmations``)."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from collections import Counter
from typing import Any

import pytest
from onvizit_ctl import acceptance
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import PackRegistry

from tests.pod import PACKS, PodInference, case, safe_value
from tests.test_site_safety import AsgiBooth, body_of, projection

pytestmark = pytest.mark.integration

REGISTRY = PackRegistry.load(PACKS)


@dataclasses.dataclass(frozen=True)
class Visit:
    id: str
    department: str
    complaint: str
    age: int = 52
    sex: str = "M"
    #: Items the patient answers "yes" (a told value is confirmed "Evet" whatever it is).
    yes: frozenset[str] = frozenset()
    #: Whether the visit ends red (the projection, unchanged by decision 203).
    red: bool = False
    #: Confirmations the visit asked for before decision 203 (claude/kit-hotfix-3b@94202ab3, the same
    #: replies); never more now.
    before: int = 0


VISITS = (
    Visit(
        "chest_pain_told",
        "kardiyoloji",
        "Dün akşamdan beri göğsümde baskı tarzında ağrı var, sol koluma yayılıyor, terleme oldu.",
        age=58,
        red=True,
        before=9,
    ),
    Visit(
        "chest_pain_at_rest_red",
        "kardiyoloji",
        "Yarım saattir dinlenirken göğsümde ezici bir ağrı var, geçmiyor.",
        age=61,
        red=True,
        before=7,
    ),
    Visit(
        "child_dehydration",
        "pediatri",
        "Çocuğum iki gündür kusuyor ve ishali var, çok az çiş yapıyor, ağzı kuru.",
        age=3,
        sex="F",
        before=2,
    ),
    Visit(
        "pregnancy_bleeding_told",
        "kadin_dogum",
        "Sekiz haftalık hamileyim, dünden beri kanamam var ve karnım ağrıyor.",
        age=29,
        sex="F",
        red=True,
        before=12,
    ),
    Visit(
        "back_pain_leg_numbness",
        "noroloji",
        "Bir haftadır belim ağrıyor, sol bacağıma vuruyor ve bacağımda uyuşma var.",
        age=47,
        before=7,
    ),
    Visit(
        "back_pain_leg_numbness_ortho",
        "ortopedi",
        "İki haftadır belim ağrıyor, sağ bacağımda uyuşma ve karıncalanma var.",
        age=50,
        before=9,
    ),
    Visit(
        "thunderclap_headache",
        "noroloji",
        "Bugün aniden hayatımın en şiddetli baş ağrısı başladı, bir anda patladı gibi oldu.",
        age=44,
        sex="F",
        before=8,
    ),
    Visit(
        "cough_blood_told",
        "dahiliye",
        "Bir haftadır öksürüyorum, balgamımda kan var.",
        age=61,
        red=True,
        before=6,
    ),
    Visit(
        "fever_abdominal_pain",
        "gastroenteroloji",
        "Üç gündür karnım ağrıyor, ateşim var, ishal oldum.",
        age=38,
        sex="F",
        before=8,
    ),
    Visit(
        "non_red_rash",
        "dermatoloji",
        "İki haftadır kollarımda kaşıntılı kızarıklık var, ateşim yok.",
        age=33,
        sex="F",
        before=8,
    ),
)


def _key(item_id: str, value: Any) -> str:
    return f"{item_id}={json.dumps(value, ensure_ascii=False, sort_keys=True)}"


@dataclasses.dataclass
class Ledger:
    """Every confirmation the patient was asked for, by fact and by path."""

    by_fact: Counter[str] = dataclasses.field(default_factory=Counter)
    by_item: Counter[str] = dataclasses.field(default_factory=Counter)
    paths: list[tuple[str, str]] = dataclasses.field(default_factory=list)
    asked: list[str] = dataclasses.field(default_factory=list)

    def add(self, item_id: str, value: Any, path: str) -> None:
        key = _key(item_id, value)
        self.by_fact[key] += 1
        self.by_item[item_id] += 1
        self.paths.append((key, path))


@dataclasses.dataclass
class CountingBooth(AsgiBooth):
    """The go-live client; the end check's facts are counted from the state that showed them."""

    ledger: Ledger = dataclasses.field(default_factory=Ledger)
    last: dict[str, Any] = dataclasses.field(default_factory=dict)

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        if method == "POST" and path.endswith("/confirmations"):
            for f in self.last.get("pending_confirmations") or []:
                self.ledger.add(str(f["item_id"]), f.get("value"), "end_check")
        status, out = super().call(method, path, body)
        if isinstance(out, dict) and "screen" in out:
            self.last = out
        return status, out


def booth_page(visit: Visit, ledger: Ledger) -> acceptance.Answer:
    """The patient page's replies: "Evet" to a told check, else the scripted answer."""

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        ledger.asked.append(q["item_id"])
        if skip:
            return {**body_of(q, None), "skipped": True}
        told = q.get("told") if isinstance(q.get("told"), dict) else None
        if told is not None and q.get("confirm_tr") and told.get("value") is not None:
            ledger.add(q["item_id"], told["value"], "told_check")
            return body_of(q, told["value"], "Evet")  # said "evet": the page sends the told value
        if told is not None and told.get("value") is not None:
            # A told red flag asked again as itself ("Önemli olduğu için bir kez daha soruyorum").
            ledger.add(q["item_id"], told["value"], "told_reask")
            return body_of(q, told["value"])
        if q["kind"] == "yes_no":
            return body_of(q, "yes" if q["item_id"] in visit.yes else "no")
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    return answer


async def run_visit(pod_factory: Any, visit: Visit, seed: int) -> tuple[Ledger, dict[str, Any], str]:
    one = case(IdentityGenerator(seed=seed), visit.department, age=visit.age, sex=visit.sex)
    pod = pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503))
    booth = CountingBooth(base="", pod=pod, loop=asyncio.get_running_loop())
    sid, code = await asyncio.to_thread(
        acceptance.interview, booth, one.person.tc, booth_page(visit, booth.ledger), visit.complaint
    )
    await pod.settle()
    assert code == "done" and sid is not None, (visit.id, code)
    return booth.ledger, await projection(pod, sid), sid


def _red_flags(department: str) -> set[str]:
    pack = REGISTRY.pack(department)
    return {i for i, item in pack.items.items() if item.red_flag}


@pytest.mark.parametrize("n", range(len(VISITS)), ids=[v.id for v in VISITS])
async def test_one_confirmation_per_fact(pod_factory, n: int) -> None:
    visit = VISITS[n]
    ledger, seen, _ = await run_visit(pod_factory, visit, 20300 + n)
    print(f"\nCONFIRMATIONS {visit.id}: {sum(ledger.by_fact.values())} {ledger.paths}")
    repeated = {k: c for k, c in ledger.by_fact.items() if c > 1}
    assert not repeated, (visit.id, repeated, ledger.paths)
    # A red flag told in the story: exactly one explicit confirmation, whatever its path.
    for item_id in _red_flags(visit.department) & set(ledger.by_item):
        assert ledger.by_item[item_id] == 1, (visit.id, item_id, ledger.paths)
    assert seen["red"] is visit.red, (visit.id, seen)
    assert sum(ledger.by_fact.values()) <= visit.before, (visit.id, ledger.paths)
