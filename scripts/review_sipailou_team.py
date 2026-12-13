"""Read-only checks for the SEU-SPL-*-01 exercise in integration/v0.2."""
import argparse
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from backend.c_hazard import CProvider
from backend.campus import load_campus, read_json
from backend.networkx_dispatch import NetworkXDispatchProvider
from backend.road_access import load_access
from backend.simulation import RunStore
from member_c.hazard import simulate


FLOOD = "SEU-SPL-R00143-T003"
QUAKE = "SEU-SPL-R00142-T003"
BUILDING = "SEU-SPL-B00067"


def review(directory):
    if not __debug__:
        raise RuntimeError("Run without -O to enable the review checks.")
    provider = CProvider(directory)
    scenarios = {s["scenario_id"]: s for s in provider.scenarios()}
    if not {"SEU-SPL-FLOOD-01", "SEU-SPL-EARTHQUAKE-01"} <= scenarios.keys():
        raise ValueError("Expected integration/v0.2 team scenarios. For SPL-flood use scripts.review_c_assumptions.")
    flood = scenarios["SEU-SPL-FLOOD-01"]
    quake = scenarios["SEU-SPL-EARTHQUAKE-01"]
    spatial = load_campus(directory)
    restricted = load_access(directory, spatial).restricted
    assert len(restricted) == 99 and {FLOOD, QUAKE}.isdisjoint(restricted)
    assert flood["params"]["catchment_factor"] == {FLOOD: 5}
    assert flood["params"]["building_road"] == {BUILDING: FLOOD}
    assert quake["params"]["affected_road_ids"] == [QUAKE]
    assert quake["params"]["building_risk"] == {BUILDING: "high"}
    vehicle = next(v for v in read_json(directory / "vehicles.json") if v["vehicle_id"] == "SEU-SPL-EX-V01")
    event = next(e for e in read_json(directory / "events.json") if e["event_id"] == "SEU-SPL-EX-E01")

    def route(frame):
        snapshot = RunStore.effective_snapshot({"run_id": "review"}, frame, set(), 0, restricted)
        blocked = {s["road_id"] for s in snapshot["roads"] if s["status"] == "closed"}
        result = NetworkXDispatchProvider().dispatch(snapshot, spatial, [vehicle], [event])
        assignment, = result["assignments"]
        assert assignment["outcome"] == "assigned" and blocked.isdisjoint(assignment["road_ids"])
        return {"roads": assignment["road_ids"], "eta_min": round(assignment["eta_min"], 8)}

    last = provider.replay(flood)
    timeline = []
    frames = [*last.earlier_frames, last]
    assert [f.time_min for f in frames] == list(range(0, 61, 10))
    for i, frame in enumerate(frames):
        water = next(r for r in frame.roads if r["road_id"] == FLOOD)
        risk = next(b for b in frame.buildings if b["building_id"] == BUILDING)
        expected = ("open", "open", "caution", "caution", "caution", "closed", "closed")[i]
        assert water["depth_m"] == 65 * i / 1000 and water["status"] == expected
        assert risk["risk_level"] == {"open": "low", "caution": "medium", "closed": "high"}[expected]
        assert sum(b["risk_level"] == "unknown" for b in frame.buildings) == 112
        assert all(r["status"] == "open" for r in frame.roads if r["road_id"] != FLOOD)
        timeline.append([frame.time_min, water["depth_m"], water["status"], risk["risk_level"]])

    def trial(**params):
        scenario = deepcopy(flood)
        scenario["params"].update(params)
        states = simulate(scenario, spatial["roads"], spatial["buildings"])
        samples = [next(r for r in f["road_states"] if r["road_id"] == FLOOD) for f in states]
        return [samples[-1]["depth_m"], samples[-1]["status"],
                next((s["time_min"] for s in samples if s["status"] == "closed"), None)]

    boundary = {mm: trial(rainfall_mm_h=mm, catchment_factor={}, drain_mm_h=0)[1]
                for mm in (99, 100, 101, 299, 300, 301)}
    assert list(boundary.values()) == ["open", "caution", "caution", "caution", "closed", "closed"]
    fixed = provider.replay(quake)
    assert all(r["depth_m"] is None for r in fixed.roads)
    assert {r["road_id"] for r in fixed.roads if r["status"] == "closed"} == {QUAKE}
    assert Counter(b["risk_level"] for b in fixed.buildings) == {"high": 1, "unknown": 112}
    buildings_only = deepcopy(quake)
    buildings_only["params"]["affected_road_ids"] = []
    roads_only = deepcopy(quake)
    roads_only["params"]["building_risk"] = {}
    buildings_frame, roads_frame = provider.replay(buildings_only), provider.replay(roads_only)
    assert buildings_frame.buildings == fixed.buildings and roads_frame.roads == fixed.roads
    assert all(b["risk_level"] == "unknown" for b in roads_frame.buildings)
    paths = {"flood_0": route(frames[0]), "flood_60": route(last), "buildings_only": route(buildings_frame),
             "roads_only": route(roads_frame), "earthquake": route(fixed)}
    assert paths["roads_only"] == paths["earthquake"]
    assert QUAKE in paths["buildings_only"]["roads"] and QUAKE not in paths["earthquake"]["roads"]
    return {"timeline": timeline, "threshold_mm": boundary,
            "rain": {i: trial(rainfall_mm_h=i) for i in (60, 61, 62, 63, 80)},
            "factor": {k: trial(catchment_factor={FLOOD: k}) for k in (1, 4, 5, 6)},
            "drain": {q: trial(drain_mm_h=q) for q in (0, 10, 20, 30)}, "routes": paths}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/campuses/seu_sipailou"))
    print(json.dumps(review(parser.parse_args().data_dir), indent=2))
