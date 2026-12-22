from tests.test_latency_sim import _pod, _narrative
from onvizit_api.booth_service import BoothService, Loaded
from onvizit_api.engine_adapter import get, to_plain
import uuid, pytest
pytestmark = pytest.mark.integration

async def test_dbg(pod_factory):
    pod, ids = _pod(pod_factory, 5131, ("dahiliye",), narrative_extraction="wait")
    pod.inference.call_s = 0.0
    sid, _ = await pod.begin(ids["dahiliye"]["tc"])
    state = (await _narrative(pod, sid, "Birkaç gündür halsizim.", done=True)).json()
    for n in range(3):
        q = state["question"]
        svc = BoothService(pod.services)
        async with pod.services.sessionmaker() as db:
            loaded = await svc.load(db, uuid.UUID(sid))
            for ev in svc._futures(loaded):
                st = svc.replay(ev)
                qq = to_plain(get(st, "question")) or {}
                print("on", q["item_id"], "future", ev[-1].payload.get("value"), "->", get(st,"screen"), qq.get("item_id"), qq.get("clip_sha256") is not None, "static", svc.s.engine.static_next(st))
        body = {"item_id": q["item_id"], "value": "no" if q["kind"]=="yes_no" else (q["options"][0]["code"] if q["options"] else "unknown"), "mode":"typed","client_ts":f"x{n}"}
        state = (await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
        print("actual next", state["question"]["item_id"], state["question"]["clip_url"])
