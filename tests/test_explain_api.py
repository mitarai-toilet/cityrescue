import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from backend.app import create_app
from backend.campus import DEFAULT_DATA, entity_schema, read_json
from backend.configured_app import create_configured_app
from backend.networkx_dispatch import NetworkXDispatchProvider


def start(client):
    response = client.post('/api/v1/simulation/runs', json={'scenario_id': 'SIM-FLOOD-01'})
    assert response.status_code == 201, response.text
    run = response.json()
    root = '/api/v1/simulation/runs/' + run['run_id']
    inputs = client.get('/api/v1/campus/dispatch-inputs').json()
    return root, {'run_id': run['run_id'], 'state_version': 0, **inputs}


def explanation(client, root, index):
    response = client.get(f'{root}/dispatches/{index}/explanation')
    assert response.status_code == 200, response.text
    result = response.json()
    Draft202012Validator(entity_schema('explain_result')).validate(result)
    records = []
    for identifier in result['evidence_ids']:
        record = client.get(f'{root}/evidence/{identifier}')
        assert record.status_code == 200
        records.append(record.json())
        assert records[-1]['run_id'] == result['run_id']
    assert records[0]['state_version'] == result['state_version']
    return result, records


@pytest.mark.parametrize('single', [False, True])
def test_normal_explanation_and_read_only_history(single):
    with TestClient(create_configured_app()) as client:
        root, body = start(client)
        if single:
            body['vehicles'] = body['vehicles'][:1]
            body['events'] = body['events'][:1]
        response = client.post('/api/v1/dispatch', json=body)
        assert response.status_code == 200, response.text
        explanation_result, records = explanation(client, root, 0)
        assert '优先级' in explanation_result['summary'] and 'ETA 0.90' in explanation_result['summary']
        if not single:
            assert 'SIM-E3' in explanation_result['summary']
            assert 'insufficient_vehicles' in explanation_result['summary']
        record, = records
        assert record['dispatch'] == response.json()
        assert record['vehicles'] == body['vehicles'] and record['events'] == body['events']
        assert record['snapshot'] == client.get(root + '/state').json()
        assert client.get(root + '/dispatches/999/explanation').status_code == 404
        assert client.get(root + '/evidence/invalid').status_code == 404
        assert client.get('/api/v1/simulation/runs/missing/dispatches/0/explanation').status_code == 404
        other, _ = start(client)
        assert client.get(other + '/evidence/' + record['evidence_id']).status_code == 404


def test_capability_reason_has_evidence():
    event = read_json(DEFAULT_DATA / 'events.json')[0]
    provider = NetworkXDispatchProvider({event['event_id']: ['unavailable_capability']})
    with TestClient(create_app(dispatch_provider=provider)) as client:
        root, body = start(client)
        body['events'] = [event]
        response = client.post('/api/v1/dispatch', json=body)
        assert response.status_code == 200
        result, _ = explanation(client, root, 0)
        assert 'capability_mismatch' in result['summary']


def test_replan_evidence_preserves_original_snapshot_and_unreachable():
    with TestClient(create_configured_app()) as client:
        root, body = start(client)
        body['events'] = body['events'][:1]
        original = client.post('/api/v1/dispatch', json=body).json()
        first, = original['result']['assignments']
        before, records = explanation(client, root, 0)
        closed = first['road_ids'][0]
        change = client.post(f'{root}/roads/{closed}/close', json={'state_version': 0})
        assert change.status_code == 200
        body['events'][0]['status'] = 'in_progress'
        body.update(state_version=1, previous_dispatch_index=0)
        response = client.post('/api/v1/dispatch/replan', json=body)
        assert response.status_code == 200, response.text
        reroute, chain = explanation(client, root, 1)
        assert chain[1] == records[0]
        assert 'ETA 变化 +0.42' in reroute['summary'] and f'{closed}（manual）' in reroute['summary']
        graph = client.get('/api/v1/campus/graph').json()
        origin = next(v['node_id'] for v in body['vehicles'] if v['vehicle_id'] == first['vehicle_id'])
        for road in graph['roads']:
            if road['road_id'] != closed and (road['from_node'] == origin or
                                            (not road['one_way'] and road['to_node'] == origin)):
                updated = client.post(f"{root}/roads/{road['road_id']}/close",
                                      json={'state_version': body['state_version']})
                assert updated.status_code == 200
                body['state_version'] = updated.json()['state_version']
        body['previous_dispatch_index'] = 1
        response = client.post('/api/v1/dispatch/replan', json=body)
        assert response.status_code == 200, response.text
        unreachable, _ = explanation(client, root, 2)
        assert 'outcome=unreachable' in unreachable['summary'] and '无 ETA' in unreachable['summary']
        assert explanation(client, root, 0)[0] == before
