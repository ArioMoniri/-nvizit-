"""Sim review r23 C5: the booth's estimate for a cold GPU is the warm-up observed, never a fixed 510 s
(live: the booth said about 8.5 minutes, the controller then about 23). No GPU is started or kept
running by any of this: the module only reads the status and asks for a warm-up as before."""

from __future__ import annotations

from typing import Any

from onvizit_api.ai_readiness import WARMING, AiReadiness, cold_start_estimate, readiness_of


class Controller:
    """The inference client's GPU surface: a status to read, warm requests counted."""

    def __init__(self, **status: Any) -> None:
        self.status: dict[str, Any] | None = {"enabled": True, "state": "cold", **status}
        self.warms = 0

    async def gpu_status(self) -> dict[str, Any] | None:
        return self.status

    async def gpu_warm(self) -> bool:
        self.warms += 1
        return True


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def readiness(controller: Controller, clock: Clock, **kw: Any) -> AiReadiness:
    return AiReadiness(controller, cache_s=0.0, warm_interval_s=0.0, typical_eta_s=510, clock=clock, **kw)  # type: ignore[arg-type]


def test_the_estimate_prefers_the_controllers_observed_cold_start() -> None:
    assert cold_start_estimate({"state": "cold", "cold_start_s": 1418}, None, 510) == 1418
    assert cold_start_estimate({"state": "cold", "cold_start_s": 1418.4}, 600, 510) == 1418
    assert cold_start_estimate({"state": "cold"}, 600, 510) == 600  # what this process observed
    assert cold_start_estimate({"state": "cold"}, None, 510) == 510  # nothing observed yet
    assert cold_start_estimate({"state": "cold", "cold_start_s": True}, None, 510) == 510
    assert cold_start_estimate({"state": "cold", "cold_start_s": -5}, None, 510) == 510
    assert cold_start_estimate(None, None, 510) == 510


async def test_a_cold_gpu_shows_the_controllers_observed_cold_start() -> None:
    controller, clock = Controller(cold_start_s=1418), Clock()
    found = await readiness(controller, clock).current()
    assert (found.state, found.eta_s) == (WARMING, 1418)  # live: 510
    assert controller.warms == 1  # warmed as before, nothing else is asked of the controller


async def test_without_any_observation_the_typical_figure_stands() -> None:
    found = await readiness(Controller(), Clock()).current()
    assert (found.state, found.eta_s) == (WARMING, 510)


async def test_a_warm_up_met_under_way_raises_the_estimate_for_the_next_cold_start() -> None:
    controller, clock = Controller(state="launching", eta_s=1392), Clock()
    ai = readiness(controller, clock)
    assert (await ai.current()).eta_s == 1392  # the controller's own countdown is shown as it is
    controller.status = {"enabled": True, "state": "cold", "eta_s": None}
    found = await ai.current()
    assert (found.state, found.eta_s) == (WARMING, 1392)  # live: back to 510


async def test_a_short_remainder_never_makes_a_cold_start_look_short() -> None:
    controller, clock = Controller(state="loading", eta_s=30), Clock()
    ai = readiness(controller, clock)
    assert (await ai.current()).eta_s == 30
    controller.status = {"enabled": True, "state": "cold"}
    assert (await ai.current()).eta_s == 510  # 30 s was the rest of a warm-up, not a whole one


async def test_a_warm_up_asked_from_cold_and_seen_through_is_the_estimate() -> None:
    controller, clock = Controller(), Clock()
    ai = readiness(controller, clock)
    assert (await ai.current()).eta_s == 510  # cold: warmed from here
    controller.status = {"enabled": True, "state": "launching", "eta_s": 500}
    clock.now += 10
    assert (await ai.current()).eta_s == 500
    controller.status = {"enabled": True, "state": "ready", "eta_s": 0}
    clock.now += 1390
    assert (await ai.current()).state == "ready"
    assert ai.observed_s == 1400
    controller.status = {"enabled": True, "state": "cold"}
    assert (await ai.current()).eta_s == 1400


async def test_a_failed_launch_teaches_nothing() -> None:
    controller, clock = Controller(), Clock()
    ai = readiness(controller, clock)
    await ai.current()
    clock.now += 40
    controller.status = {"enabled": True, "state": "cold", "last_error": "no_capacity"}
    assert (await ai.current()).state == "unavailable"
    controller.status = {"enabled": True, "state": "ready"}
    clock.now += 5
    await ai.current()
    assert ai.observed_s is None
    controller.status = None
    assert (await ai.current()).state == "unavailable"


def test_readiness_of_is_unchanged_for_the_other_states() -> None:
    assert readiness_of({"state": "ready"}, 510).as_dict() == {"state": "ready", "eta_s": 0}
    assert readiness_of({"enabled": False}, 510).as_dict() == {"state": "ready", "eta_s": 0}
    assert readiness_of({"state": "cold", "cap_reached": True}, 510).as_dict() == {
        "state": "unavailable",
        "eta_s": None,
    }
    assert readiness_of({"state": "launching", "eta_s": 120}, 510).as_dict() == {
        "state": "warming",
        "eta_s": 120,
    }
