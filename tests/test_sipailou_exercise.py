from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from backend.campus import entity_schema, load_campus
from backend.configured_app import create_configured_app
from backend.road_access import load_access
from test_road_access import SIPAILOU


def verify_exercise(client):
    def request(path, *, body=None, status=200):
        response = client.get(path) if body is None else client.post(path, json=body)
        assert response.status_code == status, (path, response.text)
        return response.json()

    def run(scenario):
        info = request('/api/v1/simulation/runs', body={'scenario_id': scenario}, status=201)
        return info, '/api/v1/simulation/runs/' + info['run_id']

    def explain(root, index):
        result = request(f'{root}/dispatches/{index}/explanation')
        Draft202012Validator(entity_schema('explain_result')).validate(result)
        evidence = [request(f'{root}/evidence/{key}') for key in result['evidence_ids']]
        assert evidence and evidence[0]['state_version'] == result['state_version']
        assert all(record['run_id'] == result['run_id'] for record in evidence)
        return result, evidence

    campus = request('/api/v1/campus')
    assert campus['campus_id'] == 'SEU-SPL-01' and not campus['verified']
    graph = request('/api/v1/campus/graph')
    assert len(graph['nodes']) == 1616 and len(graph['roads']) == 717
    inputs = request('/api/v1/campus/dispatch-inputs')
    info, root = run('SEU-SPL-FLOOD-01')
    assert info['data_origin'] == 'synthetic'
    times = request(root + '/timeline')['times_min']
    assert times == list(range(0, 61, 10))
    version = 0
    flood_road = 'SEU-SPL-R00143-T003'
    for minute in times:
        state = request(root + '/timeline', body={'state_version': version, 'time_min': minute})
        version += 1
        assert (state['time_min'], state['state_version']) == (minute, version)
        assert len(state['roads']) == 717 and len(state['buildings']) == 113
    late = {r['road_id']: r for r in state['roads']}
    assert late[flood_road]['status'] == 'closed' and late[flood_road]['depth_m'] == 0.39
    assert any(b['building_id'] == 'SEU-SPL-B00067' and b['risk_level'] == 'high' for b in state['buildings'])
    quake_info, quake = run('SEU-SPL-EARTHQUAKE-01')
    closed_road = 'SEU-SPL-R00142-T003'
    quake_state = request(quake + '/state')
    assert quake_info['data_origin'] == 'synthetic'
    assert any(r['road_id'] == closed_road and r['status'] == 'closed' and r['source'] == 'hazard'
               for r in quake_state['roads'])

    body = {'run_id': info['run_id'], 'state_version': version, **inputs}
    dispatched = request('/api/v1/dispatch', body=body)
    first, second = dispatched['result']['assignments']
    waiting, = dispatched['result']['unassigned_events']
    assert (first['vehicle_id'], first['event_id']) == ('SEU-SPL-EX-V01', 'SEU-SPL-EX-E01')
    assert (second['vehicle_id'], second['event_id'], waiting) == ('SEU-SPL-EX-V02', 'SEU-SPL-EX-E02', 'SEU-SPL-EX-E03')
    assert dispatched['unassigned_reasons'][waiting] == 'insufficient_vehicles'
    original, original_evidence = explain(root, 0)
    restricted = set(load_access(SIPAILOU, load_campus(SIPAILOU)).restricted)
    assert len(restricted) == 99 and restricted == set(original_evidence[0]['access_restrictions'])
    assert all(late[r]['status'] == 'closed' for r in restricted)

    def close(road):
        nonlocal version
        state = request(f'{root}/roads/{road}/close', body={'state_version': version})
        version = state['state_version']
        assert state['road']['status'] == 'closed'

    assert closed_road in first['road_ids'] and closed_road not in second['road_ids']
    close(closed_road)
    active = dict(inputs['events'][0], status='in_progress')
    original_car, other_car = inputs['vehicles']
    replanned = request('/api/v1/dispatch/replan', body={
        **body, 'state_version': version, 'previous_dispatch_index': 0, 'events': [active],
    })
    detour, = replanned['result']['assignments']
    assert detour['vehicle_id'] == first['vehicle_id'] and detour['event_id'] == first['event_id']
    assert detour['road_ids'] and closed_road not in detour['road_ids'] and detour['eta_min'] > first['eta_min']
    revised, evidence = explain(root, 1)
    assert evidence[1] == original_evidence[0] and 'manual' in evidence[0]['closure_sources'][closed_road]
    assert 'ETA 变化' in revised['summary'] and explain(root, 0)[0] == original

    # Model the UI's completion update: move the released vehicle to its task's
    # node and keep the second vehicle reserved for its active task.
    released = request('/api/v1/dispatch', body={
        **body, 'state_version': version,
        'vehicles': [dict(original_car, node_id=active['node_id']), dict(other_car, available_at_min=61)],
        'events': [inputs['events'][2]],
    })['result']['assignments'][0]
    assert (released['vehicle_id'], released['event_id']) == (first['vehicle_id'], waiting)
    for assignment in (first, second, detour, released):
        assert not restricted.intersection(assignment['road_ids'])

    # Independent run for the no-route exercise, leaving the completion flow intact.
    isolation, root = run('SEU-SPL-FLOOD-01')
    version = 0
    isolated_body = {**body, 'run_id': isolation['run_id'], 'state_version': 0,
                     'vehicles': [original_car], 'events': [inputs['events'][0]]}
    assert request('/api/v1/dispatch', body=isolated_body)['result']['outcome'] == 'complete'
    origin = original_car['node_id']
    for road in graph['roads']:
        if road['from_node'] == origin or (not road['one_way'] and road['to_node'] == origin):
            if late[road['road_id']]['status'] != 'closed':
                close(road['road_id'])
    unavailable = request('/api/v1/dispatch/replan', body={
        **isolated_body, 'events': [active], 'state_version': version, 'previous_dispatch_index': 0,
    })['result']['assignments'][0]
    assert unavailable['outcome'] == 'unreachable' and not unavailable['road_ids']
    assert unavailable['eta_min'] is None and unavailable['reason']
    assert '不可达' in explain(root, 1)[0]['summary']
    return {'campus': campus, 'times_min': times, 'initial': [first, second], 'waiting': waiting,
            'detour': detour, 'released': released, 'unreachable': unavailable,
            'restricted': len(restricted), 'explanation': revised}


def test_real_campus_exercise(monkeypatch):
    monkeypatch.setenv('CITYRESCUE_DATA_DIR', str(SIPAILOU))
    with TestClient(create_configured_app()) as client:
        verify_exercise(client)
