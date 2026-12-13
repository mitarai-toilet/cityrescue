"""Run from repository root with python -m scripts.verify_c_sipailou."""
from pathlib import Path

from backend.c_hazard import CProvider
from backend.campus import load_campus
from backend.networkx_dispatch import NetworkXDispatchProvider
from backend.simulation import RunStore

DATA = Path(__file__).resolve().parents[1] / "data/campuses/seu_sipailou"
HAZARD = "SEU-SPL-R00141-T001"
MANUAL = "SEU-SPL-R00141-T005"


def check_route(snapshot, result):
    assignment, = result["assignments"]
    blocked = {r["road_id"] for r in snapshot["roads"] if r["status"] == "closed"}
    route = assignment["road_ids"]
    assert route and blocked.isdisjoint(route)
    assert assignment["vehicle_id"] == "D-SPL-V1" and assignment["event_id"] == "D-SPL-E1"
    print(snapshot["time_min"], snapshot["state_version"], assignment["eta_min"], route)
    return route


def main():
    spatial = load_campus(DATA)
    provider = CProvider(DATA)
    store = RunStore(provider, lambda: spatial)
    dispatch = NetworkXDispatchProvider()
    vehicle = dict(vehicle_id="D-SPL-V1", node_id="SEU-SPL-N00671",
                   capability=["general", "medical"], available_at_min=0)
    event = dict(event_id="D-SPL-E1", node_id="SEU-SPL-N00656", priority=1, demand=1, status="pending")
    for scenario in store.scenarios():
        print(scenario["scenario_id"])
        assert provider.replay(scenario) == provider.replay(scenario)
        snap = store.create(scenario["scenario_id"])
        run = snap["run_id"]
        if scenario["hazard_type"] == "flood":
            for minute in range(0, 61, 10):
                frame = store.preview_time(run, minute)
                states = {s["road_id"]: s for s in frame["roads"]}
                assert len(states) == 717 and len(frame["buildings"]) == 113
                print(minute, states[HAZARD]["depth_m"], states[HAZARD]["status"],
                      sum(s["status"] == "caution" for s in states.values()))
            early = store.switch_time(run, 0, snap["state_version"])
            first = dispatch.dispatch(early, spatial, [vehicle], [event])
            assert HAZARD in check_route(early, first)
            snap = store.switch_time(run, 50, early["state_version"])
            plan = dispatch.replan_active(snap, spatial, [vehicle], [dict(event, status="assigned")], first)
        else:
            plan = dispatch.dispatch(snap, spatial, [vehicle], [event])
        route = check_route(snap, plan)
        assert HAZARD not in route and route[:2] == ["SEU-SPL-R00141-T006", MANUAL]
        assert next(r for r in snap["roads"] if r["road_id"] == HAZARD)["status"] == "closed"
        store.set_manual_closure(run, MANUAL, snap["state_version"], True)
        changed = store.get(run)
        moving = dict(vehicle, node_id="SEU-SPL-N01244")
        revised = dispatch.replan_active(changed, spatial, [moving], [dict(event, status="in_progress")], plan)
        assert MANUAL not in check_route(changed, revised)


if __name__ == "__main__":
    main()
