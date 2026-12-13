"""Contract and route regression for the two published SEU-SPL-01 scenarios."""
import json
from collections import Counter

import pytest

from backend.c_hazard import CProvider
from backend.campus import load_campus
from scripts.prepare_c_sipailou import DATA, spatial_parameters
from scripts.review_c_assumptions import audit
from scripts.sipailou_proximity import nearest_roads
from scripts.verify_c_sipailou import HAZARD, verify


@pytest.fixture(scope="module")
def campus():
    return load_campus(DATA)


def test_access_and_building_maps(campus):
    blocked, links = spatial_parameters(DATA, campus)
    assert len(blocked) == 350 and len(links) == 88
    assert "SEU-SPL-B00019" not in links
    assert links["SEU-SPL-B00080"] == "SEU-SPL-R00152"
    assert links["SEU-SPL-B00058"] == "SEU-SPL-R00140-T004"
    for scenario in CProvider(DATA).scenarios():
        params = scenario["params"]
        assert scenario["campus_id"] == "SEU-SPL-01"
        assert params["manual_closed_from_min"] == blocked
        assert blocked.keys().isdisjoint(params.get("catchment_factor", {}))
        assert blocked.keys().isdisjoint(params.get("road_status", {}))
        if scenario["hazard_type"] == "flood":
            assert params["building_road"] == links


def test_nearest_uses_segment_interior_and_checks_intersections():
    ring = [[118.789, 32.058], [118.7891, 32.058], [118.7891, 32.0581],
            [118.789, 32.0581], [118.789, 32.058]]
    building = dict(building_id="B", geometry=dict(type="MultiPolygon", coordinates=[[ring]]))
    roads = [dict(road_id=key, geometry=dict(type="LineString", coordinates=[[118.788, y], [118.790, y]]))
             for key, y in [("cross", 32.05805), ("near", 32.05795), ("far", 32.057)]]
    spatial = dict(roads=roads, buildings=[building])
    assert nearest_roads(spatial, {"cross", "near"})["B"] == ("cross", 0.0)
    assert 5 < nearest_roads(spatial, {"near"})["B"][1] < 6
    assert not nearest_roads(spatial, {"far"})


@pytest.mark.parametrize("hazard", ["flood", "earthquake"])
def test_consistent_frames_and_replay(campus, hazard):
    provider = CProvider(DATA)
    scenario = next(s for s in provider.scenarios() if s["hazard_type"] == hazard)
    last = provider.replay(scenario)
    assert last == provider.replay(scenario)
    frames = [*last.earlier_frames, last]
    assert [f.time_min for f in frames] == (list(range(0, 61, 10)) if hazard == "flood" else [60])
    for frame in frames:
        assert len(frame.roads) == 717 and len(frame.buildings) == 113
        assert {b["building_id"] for b in frame.buildings} == {b["building_id"] for b in campus["buildings"]}
        assert all(s["time_min"] == frame.time_min for s in frame.roads + frame.buildings)
        assert {r["road_id"] for r in frame.roads if r["source"] == "manual" and r["status"] == "closed"} == set(
            scenario["params"]["manual_closed_from_min"])
        statuses = Counter(r["status"] for r in frame.roads if r["source"] == "hazard")
        risks = Counter(b["risk_level"] for b in frame.buildings)
        if hazard == "earthquake":
            assert all(r["depth_m"] is None for r in frame.roads)
            assert statuses == {"open": 362, "caution": 3, "closed": 2}
            assert risks == {"low": 1, "medium": 2, "high": 1, "unknown": 109}
        else:
            index = frame.time_min // 10
            key = next(r for r in frame.roads if r["road_id"] == HAZARD)
            assert key["depth_m"] == pytest.approx(0.065 * index)
            assert key["status"] == ("open", "open", "caution", "caution", "caution", "closed", "closed")[index]
            assert statuses["closed"] == (0, 0, 0, 1, 2, 3, 4)[index]
            assert statuses["caution"] == (0, 1, 4, 7, 8, 7, 6)[index]
            assert risks["high"] == (0, 0, 0, 4, 7, 7, 12)[index]
            assert risks["unknown"] == 25


def test_formal_api_matches_reviewed_exercise():
    record = DATA.parents[2] / "docs" / "C_SIPAILOU_TEST.json"
    assert verify() == json.loads(record.read_text(encoding="utf-8"))


def test_assumptions_match_reviewed_controls():
    record = DATA.parents[2] / "docs" / "C_ASSUMPTIONS.json"
    # JSON uses strings for numeric keys such as rainfall and depth.
    actual = json.loads(json.dumps(audit(), allow_nan=False))
    assert actual == json.loads(record.read_text(encoding="utf-8"))
