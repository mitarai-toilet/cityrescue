"""Verify the formal scenarios through the same HTTP endpoints as the frontend."""
import json
import math
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.c_hazard import CProvider
from backend.networkx_dispatch import NetworkXDispatchProvider

DATA = Path(__file__).resolve().parents[1] / "data/campuses/seu_sipailou"
RUNS = "/api/v1/simulation/runs"
HAZARD = "SEU-SPL-R00141-T001"
MANUAL = "SEU-SPL-R00141-T005"
RETURN = "SEU-SPL-R00141-T006"
POSITION = "SEU-SPL-N01244"


def fetch(client, path, body=None):
    response = client.get(path) if body is None else client.post(path, json=body)
    response.raise_for_status()
    return response.json()


def audit_result(snapshot, result, roads):
    assert result["run_id"] == snapshot["run_id"]
    assert result["state_version"] == snapshot["state_version"]
    blocked = {r["road_id"] for r in snapshot["roads"] if r["status"] == "closed"}
    for assignment in result["assignments"]:
        ids = assignment["road_ids"]
        assert blocked.isdisjoint(ids)
        if assignment["outcome"] == "unreachable":
            assert not ids and assignment["eta_min"] is None and assignment["reason"]
        else:
            minutes = sum(0.06 * roads[i]["length_m"] / roads[i]["speed_kmh"] for i in ids)
            assert math.isclose(assignment["eta_min"], minutes, abs_tol=1e-8)


def exercise(client, scenario, inputs, roads):
    info = fetch(client, RUNS, {"scenario_id": scenario["scenario_id"]})
    path = RUNS + "/" + info["run_id"]
    vehicle = next(v for v in inputs["vehicles"] if v["vehicle_id"] == "D-SPL-V1")
    event = next(e for e in inputs["events"] if e["event_id"] == "D-SPL-E1")
    timeline = fetch(client, path + "/timeline")
    flood = scenario["hazard_type"] == "flood"
    assert timeline["times_min"] == (list(range(0, 61, 10)) if flood else [60])
    previews = [fetch(client, path + f"/timeline/{t}") for t in timeline["times_min"]]
    assert fetch(client, path + "/timeline") == timeline
    snapshot = fetch(client, path + "/state")
    assert snapshot["time_min"] == 60 and snapshot["state_version"] == 0
    multi = fetch(client, "/api/v1/dispatch", dict(inputs, run_id=info["run_id"], state_version=0))
    audit_result(snapshot, multi["result"], roads)
    assert {item["vehicle_id"] for item in multi["result"]["assignments"]} == {"D-SPL-V1", "D-SPL-V2"}
    assert all(item["outcome"] == "assigned" for item in multi["result"]["assignments"])
    assert multi["result"]["unassigned_events"] == ["D-SPL-E3"]
    records = []

    def dispatch(current, stage, *, previous=None, moving=False):
        index = len(records) + 1  # The two-vehicle trial occupies history index zero.
        version = current["state_version"]
        body = dict(run_id=info["run_id"], state_version=version,
                    vehicles=[dict(vehicle, node_id=POSITION) if moving else vehicle], events=[event])
        endpoint = "/api/v1/dispatch"
        if previous is not None:
            body.update(previous_dispatch_index=previous,
                        events=[dict(event, status="in_progress" if moving else "assigned")])
            endpoint += "/replan"
        result = fetch(client, endpoint, body)["result"]
        audit_result(current, result, roads)
        assignment, = result["assignments"]
        assert assignment["vehicle_id"] == vehicle["vehicle_id"] and assignment["event_id"] == event["event_id"]
        explanation = fetch(client, path + f"/dispatches/{index}/explanation")
        assert explanation["state_version"] == version
        expected = [index] if previous is None else [index, previous]
        assert explanation["evidence_ids"] == [f"{info['run_id']}-dispatch-{i}" for i in expected]
        evidence = fetch(client, path + "/evidence/" + explanation["evidence_ids"][0])
        assert evidence["dispatch"]["result"] == result and evidence["previous_dispatch_index"] == previous
        assert evidence["vehicles"] == body["vehicles"]
        records.append(dict(stage=stage, time_min=current["time_min"], version=version,
                            history_index=index, previous_index=previous, node_id=body["vehicles"][0]["node_id"],
                            **assignment))
        return assignment["road_ids"]

    def change(current, road, action):
        result = fetch(client, f"{path}/roads/{road}/{action}", {"state_version": current["state_version"]})
        assert result["changed"] and result["state_version"] == current["state_version"] + 1
        return fetch(client, path + "/state")

    frames = []
    for preview in previews:
        minute = preview["time_min"]
        snapshot = fetch(client, path + "/timeline", dict(state_version=snapshot["state_version"], time_min=minute))
        states = {r["road_id"]: r for r in snapshot["roads"]}
        assert [{k: v for k, v in r.items() if k != "state_version"}
                for r in snapshot["roads"]] == preview["roads"]
        assert snapshot["buildings"] == preview["buildings"]
        assert all(s["state_version"] == snapshot["state_version"] for s in states.values())
        counts = Counter(s["status"] for s in states.values() if s["source"] == "hazard")
        route = dispatch(snapshot, "timeline")
        assert route
        frames.append(dict(minute=minute, depth_m=states[HAZARD]["depth_m"], status=states[HAZARD]["status"],
                           open=counts["open"], caution=counts["caution"], closed=counts["closed"],
                           buildings=dict(Counter(b["risk_level"] for b in snapshot["buildings"]))))
    if flood:
        assert HAZARD in records[0]["road_ids"] and HAZARD not in records[2]["road_ids"]
        assert records[2]["road_ids"] != records[3]["road_ids"]
        snapshot = fetch(client, path + "/timeline", dict(state_version=snapshot["state_version"], time_min=50))
        route = dispatch(snapshot, "departure_replan", previous=1)
    assert route[:2] == [RETURN, MANUAL] and HAZARD not in route
    assert next(r for r in snapshot["roads"] if r["road_id"] == HAZARD)["status"] == "closed"
    assert {roads[RETURN]["from_node"], roads[RETURN]["to_node"]} == {vehicle["node_id"], POSITION}
    stale = snapshot["state_version"]
    snapshot = change(snapshot, MANUAL, "close")
    response = client.post(path + "/timeline", json={"time_min": 60, "state_version": stale})
    assert response.status_code == 409 and response.json()["detail"]["code"] == "state_version_conflict"
    assert fetch(client, path + "/state") == snapshot
    detour = dispatch(snapshot, "in_progress", previous=len(records), moving=True)
    assert detour and MANUAL not in detour
    snapshot = change(snapshot, RETURN, "close")
    blocked = dispatch(snapshot, "unreachable", previous=len(records), moving=True)
    assert not blocked and records[-1]["outcome"] == "unreachable"
    snapshot = change(snapshot, RETURN, "open")
    restored = dispatch(snapshot, "restored", previous=len(records), moving=True)
    assert restored == detour
    # Revoking an operator overlay must not reopen an underlying hazard closure.
    snapshot = change(snapshot, HAZARD, "close")
    snapshot = change(snapshot, HAZARD, "open")
    base = next(r for r in snapshot["roads"] if r["road_id"] == HAZARD)
    assert base["status"] == "closed" and base["source"] == "hazard"
    assert len(fetch(client, path + "/history")["dispatches"]) == len(records) + 1
    return dict(frames=frames, assignments=multi["result"]["assignments"],
                waiting=multi["result"]["unassigned_events"], routes=records)


def verify():
    if not __debug__:
        raise RuntimeError("Run verification without -O so assertions are enabled")
    app = create_app(DATA, CProvider(DATA), NetworkXDispatchProvider())
    with TestClient(app) as client:
        graph = fetch(client, "/api/v1/campus/graph")
        assert graph["campus"]["campus_id"] == "SEU-SPL-01"
        roads = {r["road_id"]: r for r in graph["roads"]}
        inputs = fetch(client, "/api/v1/campus/dispatch-inputs")
        scenarios = fetch(client, "/api/v1/scenarios")
        assert {s["scenario_id"] for s in scenarios} == {"SPL-flood", "SPL-earthquake"}
        report = {s["hazard_type"]: exercise(client, s, inputs, roads) for s in scenarios}
        # Keep full precision for the audit, then stabilize the portable JSON record.
        for trial in report.values():
            for row in trial["assignments"] + trial["routes"]:
                if row["eta_min"] is not None:
                    row["eta_min"] = round(row["eta_min"], 8)
        return report


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
