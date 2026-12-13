import json
import shutil

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.campus import DEFAULT_DATA, read_json


def test_dispatch_inputs_returns_dataset_and_validates_references(tmp_path):
    dataset = tmp_path / "campus"
    shutil.copytree(DEFAULT_DATA, dataset)
    with TestClient(create_app(data_directory=dataset)) as client:
        path = "/api/v1/campus/dispatch-inputs"
        response = client.get(path)
        vehicles = read_json(dataset / "vehicles.json")
        events = read_json(dataset / "events.json")
        assert response.status_code == 200
        assert response.json() == {"vehicles": vehicles, "events": events}
        events[0]["node_id"] = "missing-node"
        (dataset / "events.json").write_text(json.dumps(events), encoding="utf-8")
        invalid = client.get(path)
        assert invalid.status_code == 503
        assert invalid.json()["detail"]["code"] == "invalid_dispatch_data"
        (dataset / "events.json").unlink()
        assert client.get(path).status_code == 503
