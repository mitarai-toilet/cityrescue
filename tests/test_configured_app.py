import pytest
from fastapi.testclient import TestClient

from backend import configured_app
from backend.app import app as fixture_app
from backend.c_hazard import CProvider
from backend.campus import DEFAULT_DATA, read_json
from backend.configured_app import create_configured_app
from backend.providers import ProviderError


def test_configured_dispatch_and_legacy_mode(monkeypatch):
    monkeypatch.delenv("CITYRESCUE_DATA_DIR", raising=False)
    for app, provider, mode in ((create_configured_app(), "networkx_dispatch_v1", "simulation"),
                                (fixture_app, "fixture_dispatch", "fixture_replay")):
        with TestClient(app) as client:
            response = client.post("/api/v1/simulation/runs", json={"scenario_id": "SIM-FLOOD-01"})
            assert response.status_code == 201, response.text
            run = response.json()
            assert run["mode"] == mode
            assert run["data_origin"] == "synthetic"
            response = client.post("/api/v1/dispatch", json={
                "run_id": run["run_id"],
                "state_version": run["state_version"],
                "vehicles": read_json(DEFAULT_DATA / "vehicles.json")[:1],
                "events": read_json(DEFAULT_DATA / "events.json")[:1],
            })
            assert response.status_code == 200, response.text
            assert response.json()["provider"] == provider
            assert response.json()["result"]["outcome"] == "complete"


def test_configured_directory_errors_do_not_fall_back(monkeypatch, tmp_path):
    monkeypatch.setenv("CITYRESCUE_DATA_DIR", str(tmp_path))
    with TestClient(create_configured_app()) as client:
        for path in ("/api/v1/campus", "/api/v1/scenarios"):
            response = client.get(path)
            assert response.status_code == 503, response.text
            assert response.json()["detail"]["code"] == "data_file_missing"


@pytest.mark.parametrize("failure, expected_code", [
    ("exception", "provider_unavailable"),
    ("invalid_output", "invalid_simulation_data"),
])
def test_configured_simulation_failure_preserves_existing_runs(monkeypatch, failure, expected_code):
    monkeypatch.delenv("CITYRESCUE_DATA_DIR", raising=False)

    class FailingEarthquakeProvider(CProvider):
        def replay(self, scenario):
            if scenario["hazard_type"] == "earthquake" and failure == "exception":
                raise ProviderError("test_failure")
            replay = super().replay(scenario)
            if scenario["hazard_type"] == "earthquake":
                replay.roads.pop()
            return replay

    monkeypatch.setattr(configured_app, "CProvider", FailingEarthquakeProvider)
    app = create_configured_app()
    with TestClient(app) as client:
        start = "/api/v1/simulation/runs"
        flood = client.post(start, json={"scenario_id": "SIM-FLOOD-01"})
        assert flood.status_code == 201, flood.text
        run_id = flood.json()["run_id"]
        path = f"{start}/{run_id}/state"
        initial = client.get(path).json()
        failed = client.post(start, json={"scenario_id": "SIM-EARTHQUAKE-01"})
        assert failed.status_code == 503, failed.text
        assert failed.json()["detail"]["code"] == expected_code
        assert client.get(path).json() == initial
        assert set(app.state.simulation_runs._runs) == {run_id}
