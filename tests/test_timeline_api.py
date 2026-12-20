from concurrent.futures import ThreadPoolExecutor
import json
import shutil

from fastapi import HTTPException
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from backend.campus import DEFAULT_DATA, entity_schema, read_json
from backend.configured_app import create_configured_app
from test_explain_api import explanation, start


def configure_evolution_dataset(directory):
    """Isolate a stronger catchment on one synthetic road for the detour case."""
    shutil.copytree(DEFAULT_DATA, directory)
    path = directory / 'flood_scenario.json'
    scenario = read_json(path)
    scenario['params']['catchment_factor'] = {'SIM-R01': 5}
    scenario['params']['building_road'] = {
        read_json(directory / 'buildings.geojson')['features'][0]['properties']['building_id']: 'SIM-R01'
    }
    path.write_text(json.dumps(scenario), encoding='utf-8')


def test_default_timeline_matches_every_c_frame_and_is_read_only():
    app = create_configured_app()
    with TestClient(app) as client:
        root, _ = start(client)
        other, _ = start(client)
        meta = client.get(root + '/timeline').json()
        assert meta['times_min'] == list(range(0, 61, 10))
        assert meta['time_min'] == 60 and meta['state_version'] == 0
        current = client.get(root + '/state').json()
        replay = app.state.simulation_runs.provider.replay(current['scenario'])
        graph = client.get('/api/v1/campus/graph').json()
        buildings = client.get('/api/v1/campus/buildings').json()
        for frame in (*replay.earlier_frames, replay):
            suffix = f'/timeline/{frame.time_min}'
            preview = client.get(root + suffix).json()
            assert preview['roads'] == frame.roads and preview['buildings'] == frame.buildings
            assert preview['scenario']['seed'] == current['scenario']['seed']
            for entity, states in [('road_state', preview['roads']), ('building_state', preview['buildings'])]:
                validator = Draft202012Validator(entity_schema(entity))
                for state in states:
                    validator.validate(state)
                    assert state['time_min'] == frame.time_min
            assert {r['road_id'] for r in preview['roads']} == {r['road_id'] for r in graph['roads']}
            assert {b['building_id'] for b in preview['buildings']} == {b['building_id'] for b in buildings}
            assert 'state_version' not in preview
            assert preview == {**client.get(other + suffix).json(), 'run_id': preview['run_id']}
        assert client.get(root + '/state').json() == current
        assert client.get(root + '/timeline/1').status_code == 404
        assert client.get('/api/v1/simulation/runs/bad/timeline').status_code == 404
        assert client.post(root + '/timeline', json={'time_min': 11, 'state_version': 0}).status_code == 404
        assert client.post(root + '/timeline', json={'time_min': True, 'state_version': 0}).status_code == 422
        assert client.get(root + '/timeline').json() == meta
        earthquake = client.post('/api/v1/simulation/runs', json={'scenario_id': 'SIM-EARTHQUAKE-01'}).json()
        quake_root = '/api/v1/simulation/runs/' + earthquake['run_id']
        assert client.get(quake_root + '/timeline').json()['times_min'] == [earthquake['time_min']]


def verify_evolution(client):
    root, body = start(client)
    other, _ = start(client)
    body['vehicles'] = body['vehicles'][:1]
    body['events'] = body['events'][:1]

    def post(path, content, status=200):
        response = client.post(path, json=content)
        assert response.status_code == status, response.text
        return response.json()

    early = post(root + '/timeline', {'time_min': 0, 'state_version': 0})
    assert early['time_min'] == 0 and early['state_version'] == 1
    assert post(root + '/timeline', {'time_min': 0, 'state_version': 1}) == early
    body['state_version'] = 1
    first = post('/api/v1/dispatch', body)
    assert first['result']['assignments'][0]['road_ids'] == ['SIM-R01', 'SIM-R02']
    original, original_records = explanation(client, root, 0)
    manual = next(r['road_id'] for r in early['roads'] if r['road_id'] not in
                  ('SIM-R01', 'SIM-R02', 'SIM-R13', 'SIM-R15'))
    post(root + f'/roads/{manual}/close', {'state_version': 1})
    post(root + '/roads/SIM-R01/close', {'state_version': 2})
    late = post(root + '/timeline', {'time_min': 60, 'state_version': 3})
    assert late['state_version'] == 4 and late['time_min'] == 60
    roads = {r['road_id']: r for r in late['roads']}
    assert roads[manual]['status'] == 'closed' and roads[manual]['source'] == 'manual'
    assert roads['SIM-R01']['status'] == 'closed' and roads['SIM-R01']['source'] == 'hazard'
    opened = post(root + '/roads/SIM-R01/open', {'state_version': 4})
    assert opened['road']['status'] == 'closed' and opened['road']['source'] == 'hazard'
    assert post(root + '/timeline', {'time_min': 20, 'state_version': 4}, 409)['detail'] == {
        'code': 'state_version_conflict', 'current_state_version': 5,
    }
    assert post('/api/v1/dispatch', body, 409)['detail']['current_state_version'] == 5
    body['events'][0]['status'] = 'in_progress'
    body.update(state_version=5, previous_dispatch_index=0)
    second = post('/api/v1/dispatch/replan', body)
    original_assignment, = first['result']['assignments']
    updated_assignment, = second['result']['assignments']
    assert (updated_assignment['vehicle_id'], updated_assignment['event_id']) == (
        original_assignment['vehicle_id'], original_assignment['event_id'])
    assert updated_assignment['road_ids'] == ['SIM-R13', 'SIM-R15']
    revised, records = explanation(client, root, 1)
    assert '从第 0 分钟切换到第 60 分钟' in revised['summary']
    assert 'SIM-R01（hazard）' in revised['summary'] and 'ETA 变化 +0.42' in revised['summary']
    assert records[0]['snapshot']['time_min'] == 60 and records[1] == original_records[0]
    assert explanation(client, root, 0)[0] == original
    assert client.get(root + '/timeline/60').json()['roads'] != late['roads']
    history = client.get(root + '/history').json()
    assert history['state_version'] == 5 and len(history['changes']) == 3
    assert history['dispatches'] == [first, second]
    assert client.get(other + '/timeline').json()['state_version'] == 0
    return {'timeline': client.get(root + '/timeline').json(), 'before': first, 'after': second,
            'explanation': revised, 'original_explanation': original, 'late_preview': client.get(root + '/timeline/60').json()}


def test_hazard_evolution_replan_and_manual_overlay(tmp_path, monkeypatch):
    directory = tmp_path / 'synthetic'
    configure_evolution_dataset(directory)
    monkeypatch.setenv('CITYRESCUE_DATA_DIR', str(directory))
    with TestClient(create_configured_app()) as client:
        verify_evolution(client)


def test_concurrent_timeline_and_closure_from_same_version():
    store = create_configured_app().state.simulation_runs
    run = store.create('SIM-FLOOD-01')
    run_id = run['run_id']

    def status(action):
        try:
            action()
        except HTTPException as exc:
            return exc.status_code
        return 200

    with ThreadPoolExecutor(max_workers=2) as pool:
        time = pool.submit(status, lambda: store.switch_time(run_id, 0, 0))
        closure = pool.submit(status, lambda: store.set_manual_closure(run_id, 'SIM-R01', 0, True))
    assert sorted([time.result(), closure.result()]) == [200, 409]
    assert store.get(run_id)['state_version'] == 1
