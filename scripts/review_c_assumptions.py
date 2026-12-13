"""Review SEU-SPL-01 assumptions without editing the published scenario files."""
import json
from collections import Counter
from copy import deepcopy

from member_c.hazard import simulate
from scripts.prepare_c_sipailou import DATA, spatial_parameters
from scripts.sipailou_proximity import nearest_roads

MAIN = "SEU-SPL-R00141-T001"


def read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8-sig"))


def entities(kind):
    return [dict(f["properties"], geometry=f["geometry"]) for f in read(kind + ".geojson")["features"]]


def summarize(frames):
    last = frames[-1]
    counts = Counter(s["status"] for s in last["road_states"] if s["source"] == "hazard")
    risks = Counter(b["risk_level"] for b in last["building_states"])
    main = [next(r for r in f["road_states"] if r["road_id"] == MAIN) for f in frames]
    return {
        "T001_depth_m": main[-1]["depth_m"],
        "T001_first_caution_min": next((s["time_min"] for s in main if s["status"] == "caution"), None),
        "T001_first_closed_min": next((s["time_min"] for s in main if s["status"] == "closed"), None),
        "open": counts["open"], "caution": counts["caution"], "closed": counts["closed"],
        "high": risks["high"], "unknown": risks["unknown"],
    }


def dispatch_check(spatial, scenario):
    """Use D's own graph and weights to test isolated earthquake effects."""
    from backend.networkx_dispatch import NetworkXDispatchProvider

    vehicle = next(v for v in read("vehicles.json") if v["vehicle_id"] == "D-SPL-V1")
    event = next(e for e in read("events.json") if e["event_id"] == "D-SPL-E1")
    frame = simulate(scenario, spatial["roads"], spatial["buildings"])[-1]
    snapshot = dict(run_id="review", time_min=frame["time_min"], state_version=frame["state_version"],
                    roads=frame["road_states"], buildings=frame["building_states"])
    result = NetworkXDispatchProvider().dispatch(snapshot, spatial, [vehicle], [event])
    assignment, = result["assignments"]
    assert assignment["outcome"] == "assigned"
    blocked = {r["road_id"] for r in frame["road_states"] if r["status"] == "closed"}
    assert blocked.isdisjoint(assignment["road_ids"])
    return {"road_ids": assignment["road_ids"], "eta_min": round(assignment["eta_min"], 8)}


def audit():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled for the audit")
    spatial = {key: entities(key) for key in ("roads", "buildings")}
    flood = read("flood_scenario.json")
    quake = read("earthquake_scenario.json")
    restricted, links = spatial_parameters(DATA, spatial)
    eligible = {r["road_id"] for r in spatial["roads"]} - restricted.keys()
    assert len(eligible) == 367 and len(restricted) == 350
    for scenario in (flood, quake):
        assert scenario["campus_id"] == read("campus.json")["campus_id"] == "SEU-SPL-01"
        assert scenario["params"]["manual_closed_from_min"] == restricted
    p = flood["params"]
    assert p["building_road"] == links and p["catchment_factor"].keys() <= eligible

    def trial(**updates):
        scenario = deepcopy(flood)
        scenario["params"].update(updates)
        return summarize(simulate(scenario, **spatial))

    base = simulate(flood, **spatial)
    assert [frame["time_min"] for frame in base] == list(range(0, 61, 10))
    milestones = {rid: {} for rid in p["catchment_factor"]}
    rates = {rid: max(0, p["rainfall_mm_h"] * p["catchment_factor"].get(rid, 1) - p["drain_mm_h"])
             for rid in eligible}
    for frame in base:
        by_id = {r["road_id"]: r for r in frame["road_states"]}
        assert len(by_id) == 717 and len(frame["building_states"]) == 113
        for rid, rate in rates.items():
            road = by_id[rid]
            expected = round((rate / 1000) * (frame["time_min"] / 60), 6)
            assert road["depth_m"] == expected
            assert road["status"] == ("closed" if expected >= p["closure_depth_m"] else
                                      "caution" if expected >= p["caution_depth_m"] else "open")
            if rid in milestones and road["status"] != "open":
                milestones[rid].setdefault(road["status"], frame["time_min"])
        for state in frame["building_states"]:
            rid = links.get(state["building_id"])
            risk = {"open": "low", "caution": "medium", "closed": "high"}
            assert state["risk_level"] == (risk[by_id[rid]["status"]] if rid else "unknown")

    # One hour, unit multiplier and no drainage: one millimetre of rain equals one mm of water.
    edges = {}
    for mm, expected in [(99, "open"), (100, "caution"), (101, "caution"),
                         (299, "caution"), (300, "closed"), (301, "closed")]:
        result = trial(rainfall_mm_h=mm, drain_mm_h=0, catchment_factor={})
        assert result[expected] == len(eligible)
        edges[mm] = expected

    proximity = {}
    for distance in (10, 15, 20, 25, 30):
        pairs = nearest_roads(spatial, eligible, distance)
        mapping = {bid: road for bid, (road, gap) in pairs.items() if gap > 0}
        proximity[distance] = {"linked": len(mapping), "distinct_roads": len(set(mapping.values())),
                               **trial(building_road=mapping)}
    high = Counter(links[b["building_id"]] for b in base[-1]["building_states"] if b["risk_level"] == "high")
    all_matches = nearest_roads(spatial, eligible | restricted.keys())
    all_links = {bid: rid for bid, (rid, gap) in all_matches.items() if gap > 0}
    alternate = deepcopy(flood)
    alternate["params"]["building_road"] = all_links
    alternative_frames = simulate(alternate, **spatial)
    old_levels = {b["building_id"]: b["risk_level"] for b in base[-1]["building_states"]}
    changes = {b["building_id"]: [old_levels[b["building_id"]], b["risk_level"]]
               for b in alternative_frames[-1]["building_states"] if b["risk_level"] != old_levels[b["building_id"]]}
    near_limit = {bid: round(gap, 3) for bid, (_, gap) in nearest_roads(spatial, eligible, 21).items()
                  if abs(gap - 20) <= 0.5}
    q = quake["params"]
    assert q["road_status"].keys() <= eligible
    assert q["building_risk"].keys() <= {b["building_id"] for b in spatial["buildings"]}
    earthquake = simulate(quake, **spatial)
    for frame in earthquake:
        assert all(r["depth_m"] is None for r in frame["road_states"])
        assert {r["road_id"]: r["status"] for r in frame["road_states"]
                if r["source"] == "hazard" and r["status"] != "open"} == q["road_status"]
        assert {b["building_id"]: b["risk_level"] for b in frame["building_states"]
                if b["risk_level"] != "unknown"} == q["building_risk"]
    control = deepcopy(quake)
    control["params"]["building_risk"] = {}
    roads_only = simulate(control, **spatial)
    assert roads_only[-1]["road_states"] == earthquake[-1]["road_states"]
    assert summarize(roads_only)["unknown"] == len(spatial["buildings"])
    control = deepcopy(quake)
    control["params"]["road_status"] = {}
    buildings_only = simulate(control, **spatial)
    assert buildings_only[-1]["building_states"] == earthquake[-1]["building_states"]
    assert summarize(buildings_only)["closed"] == 0

    graph = dict(spatial, nodes=[dict(f["properties"], position=f["geometry"])
                                 for f in read("nodes.geojson")["features"]])
    routes = {}
    for name, statuses in {
        "buildings_only": {},
        "T001_only": {MAIN: "closed"},
        "other_roads_only": {k: v for k, v in q["road_status"].items() if k != MAIN},
        "fixed": q["road_status"],
    }.items():
        trial_quake = deepcopy(quake)
        trial_quake["params"]["road_status"] = statuses
        routes[name] = dispatch_check(graph, trial_quake)
    assert MAIN in routes["buildings_only"]["road_ids"]
    assert MAIN not in routes["T001_only"]["road_ids"] and MAIN not in routes["fixed"]["road_ids"]
    affected = nearest_roads(spatial, set(q["road_status"]), 100)
    distances = {bid: {"road": affected[bid][0], "distance_m": round(affected[bid][1], 2)}
                 for bid in q["building_risk"]}
    assert not nearest_roads(spatial, {MAIN}, 20)
    assert routes["buildings_only"] == routes["other_roads_only"]
    assert routes["T001_only"]["road_ids"] != routes["fixed"]["road_ids"]

    return {
        "campus": flood["campus_id"],
        "flood_inputs": {key: p[key] for key in ("rainfall_mm_h", "drain_mm_h", "catchment_factor",
                                                 "caution_depth_m", "closure_depth_m")},
        "earthquake_inputs": {key: q[key] for key in ("road_status", "building_risk")},
        "first_sample_min_by_road": milestones,
        "base_at_60_min": summarize(base),
        "rain_mm_h": {i: trial(rainfall_mm_h=i) for i in (0, 40, 60, 61, 62, 63, 80, 100, 110, 120)},
        "drain_mm_h": {i: trial(drain_mm_h=i) for i in (0, 10, 20, 30)},
        "ten_special_factors_scale": {k: trial(catchment_factor={r: f*k for r, f in p["catchment_factor"].items()})
                                      for k in (0.8, 1.0, 1.2)},
        "uniform_unit_factor": trial(catchment_factor={}),
        "caution_depth_m": {h: trial(caution_depth_m=h) for h in (.05, .1, .15)},
        "closure_depth_m": {h: trial(closure_depth_m=h) for h in (.2, .25, .3, .35, .4)},
        "threshold_checks_mm": edges, "proximity_m": proximity,
        "high_by_adjacent_road": dict(high),
        "near_20m_boundary_m": near_limit,
        "all_roads_comparison": {"summary": summarize(alternative_frames), "linked": len(all_links),
                                 "changed_levels": changes},
        "nearest_earthquake_road": distances,
        "earthquake_routes": routes,
        "earthquake": {"fixed": summarize(earthquake), "roads_only": summarize(roads_only),
                       "buildings_only": summarize(buildings_only)},
    }


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
