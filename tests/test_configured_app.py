from fastapi.testclient import TestClient

from backend.app import app as fixture_app
from backend.campus import DEFAULT_DATA, read_json
from backend.configured_app import create_configured_app


def test_configured_dispatch_and_legacy_mode(monkeypatch):
    monkeypatch.delenv("CITYRESCUE_DATA_DIR", raising=False)
    for app, provider in ((create_configured_app(), "networkx_dispatch_v1"),
                          (fixture_app, "fixture_dispatch")):
        with TestClient(app) as client:
            response = client.post("/api/v1/simulation/runs", json={"scenario_id": "SIM-FLOOD-01"})
            assert response.status_code == 201, response.text
            run = response.json()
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
