"""Verify dispatch against A's Sipailou network with the team's official exercise."""

import argparse
import json
from math import isclose
from pathlib import Path
from urllib.parse import quote

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from backend.app import create_app
from backend.c_hazard import CProvider
from backend.campus import entity_schema
from backend.networkx_dispatch import NetworkXDispatchProvider
from backend.road_access import TABLE, load_access
from scripts.check_dispatch_release import require
from scripts.prepare_sipailou_dispatch import exercise_exclusions


OFFICIAL_FLOOD = 'SEU-SPL-FLOOD-01'
OFFICIAL_HAZARD_ROAD = 'SEU-SPL-R00143-T003'
OFFICIAL_MANUAL_ROAD = 'SEU-SPL-R00142-T003'


def api_request(client):
    def request(path, body=None, expected=200):
        path = '/api/v1' + path
        response = client.get(path) if body is None else client.post(path, json=body)
        if response.status_code != expected:
            raise RuntimeError(f'{path}: expected {expected}, got {response.status_code}: {response.text}')
        return response.json()
    return request


def road_states(state):
    return {row['road_id']: row for row in state['roads']}


def start(request, scenario):
    run = request('/simulation/runs', {'scenario_id': scenario}, 201)
    require(run['mode'] == 'simulation' and run['data_origin'] == 'synthetic',
            'Expected a calculated exercise rather than a field measurement')
    return run, f"/simulation/runs/{quote(run['run_id'], safe='')}"


def change_road(request, root, version, road_id, action):
    path = f'{root}/roads/{quote(road_id, safe="")}/{action}'
    change = request(path, {'state_version': version})
    require(change['state_version'] == version + 1 and change['changed'],
            f'{action} did not update the road-state version for {road_id}')
    return change


def dispatch(request, run, state, vehicles, events, previous=None):
    body = {'run_id': run['run_id'], 'state_version': state['state_version'],
            'vehicles': vehicles, 'events': events}
    endpoint = '/dispatch'
    if previous is not None:
        body['previous_dispatch_index'] = previous
        endpoint += '/replan'
    response = request(endpoint, body)
    result = response['result']
    Draft202012Validator(entity_schema('dispatch_result')).validate(result)
    require(response['provider'] == NetworkXDispatchProvider.name
            and result['run_id'] == run['run_id'] and result['state_version'] == state['state_version'],
            'Dispatch did not use the requested version and algorithm')
    return response


def check_route(assignment, vehicle, event, roads, states, excluded):
    require(assignment['vehicle_id'] == vehicle['vehicle_id']
            and assignment['event_id'] == event['event_id']
            and assignment['outcome'] == 'assigned',
            'Route did not retain its expected vehicle and task')
    node = vehicle['node_id']
    travel = 0.0
    for road_id in assignment['road_ids']:
        require(road_id in roads and road_id not in excluded
                and states[road_id]['status'] in ('open', 'caution'),
                f'Route used an unknown, restricted, unsuitable or closed segment: {road_id}')
        road = roads[road_id]
        if road['from_node'] == node:
            node = road['to_node']
        else:
            require(not road['one_way'] and road['to_node'] == node, f'Broken route at {road_id}')
            node = road['from_node']
        travel += 0.06 * road['length_m'] / road['speed_kmh']
    require(node == event['node_id'] and isclose(travel, assignment['eta_min'], rel_tol=1e-9, abs_tol=1e-9),
            'Route did not reach the task or ETA included non-travel cost')


def explanation(request, root, index, response, previous=None, previous_index=0):
    result = request(f'{root}/dispatches/{index}/explanation')
    Draft202012Validator(entity_schema('explain_result')).validate(result)
    ids = result['evidence_ids']
    require(len(ids) == (1 if previous is None else 2) and len(ids) == len(set(ids)),
            'Unexpected explanation evidence references')
    captured = [request(f'{root}/evidence/{quote(key, safe="")}') for key in ids]
    evidence = captured[0]
    dispatch_result = response['result']
    require([item['evidence_id'] for item in captured] == ids
            and result['run_id'] == evidence['run_id'] == dispatch_result['run_id']
            and result['state_version'] == evidence['state_version'] == dispatch_result['state_version']
            and evidence['dispatch_index'] == index and evidence['dispatch'] == response,
            'Explanation did not identify the exact saved dispatch')
    if previous is not None:
        require(evidence['previous_dispatch_index'] == previous_index and captured[1] == previous,
                'Historical dispatch evidence changed or refers to the wrong prior dispatch')
    return result, evidence


def verify_policy(request, inputs, restricted, roads, excluded):
    run, root = start(request, OFFICIAL_FLOOD)
    latest = request(root + '/state')
    states = road_states(latest)
    require(len(restricted) == 99 and all(states[r]['status'] == 'closed' for r in restricted),
            'All 99 unverified access segments must be excluded')
    road = sorted(restricted)[0]
    require(states[road]['source'] == 'baseline', 'Access-only closure has the wrong state source')
    closed = change_road(request, root, latest['state_version'], road, 'close')
    opened = change_road(request, root, closed['state_version'], road, 'open')
    require(opened['road']['status'] == 'closed' and not opened['manual_closed'],
            'Manual opening bypassed the access restriction')

    hazard = OFFICIAL_HAZARD_ROAD
    require(states[hazard]['status'] == 'closed' and states[hazard]['source'] == 'hazard',
            'Expected the selected segment to be closed by the late flood frame')
    combined = change_road(request, root, opened['state_version'], hazard, 'close')
    state = request(root + '/state')
    observed = dispatch(request, run, state, inputs['vehicles'], inputs['events'])
    for item in observed['result']['assignments']:
        vehicle = next(v for v in inputs['vehicles'] if v['vehicle_id'] == item['vehicle_id'])
        event = next(e for e in inputs['events'] if e['event_id'] == item['event_id'])
        check_route(item, vehicle, event, roads, road_states(state), excluded)
    described, evidence = explanation(request, root, 0, observed)
    require(set(evidence['access_restrictions']) == set(restricted)
            and evidence['closure_sources'].get(road) == ['access']
            and set(evidence['closure_sources'].get(hazard, [])) == {'manual', 'hazard'}
            and '演练权限策略' in described['summary'],
            'Evidence lost the access restriction or distinct manual/hazard closure causes')
    reopened = change_road(request, root, combined['state_version'], hazard, 'open')
    require(reopened['road']['source'] == 'hazard' and reopened['road']['status'] == 'closed',
            'Manual opening bypassed the independent hazard closure')
    require(explanation(request, root, 0, observed)[1] == evidence,
            'A later road update modified earlier access evidence')
    return {'restricted_count': len(restricted), 'access_sample': road,
            'access_sample_remained_closed': True, 'hazard_sample': hazard,
            'hazard_sources': sorted(evidence['closure_sources'][hazard]),
            'hazard_remained_closed': True, 'evidence_id': evidence['evidence_id']}


def verify_official(request, inputs, roads, restricted, excluded):
    run, root = start(request, OFFICIAL_FLOOD)
    initial = request(root + '/state')
    vehicles = inputs['vehicles']
    events = sorted(inputs['events'], key=lambda item: item['priority'])
    require(len(vehicles) == 2 and len(events) == 3, 'Expected the official two-vehicle, three-task exercise')
    first = dispatch(request, run, initial, vehicles, events)
    first_result = first['result']
    primary, secondary = first_result['assignments']
    waiting, = first_result['unassigned_events']
    expected_binding = [('SEU-SPL-EX-V01', 'SEU-SPL-EX-E01'), ('SEU-SPL-EX-V02', 'SEU-SPL-EX-E02')]
    require([(a['vehicle_id'], a['event_id']) for a in (primary, secondary)] == expected_binding
            and waiting == events[2]['event_id'] == 'SEU-SPL-EX-E03'
            and first['unassigned_reasons'][waiting] == 'insufficient_vehicles',
            'Official dispatch did not allocate both cars by priority and queue the third task')
    for item, vehicle, event in zip((primary, secondary), vehicles, events):
        check_route(item, vehicle, event, roads, road_states(initial), excluded)
    original, evidence = explanation(request, root, 0, first)

    closed = OFFICIAL_MANUAL_ROAD
    require(closed in primary['road_ids'] and closed not in secondary['road_ids'],
            'The selected manual closure must affect only the first route')
    change_road(request, root, initial['state_version'], closed, 'close')
    closed_state = request(root + '/state')
    active = dict(events[0], status='in_progress')
    replan = dispatch(request, run, closed_state, vehicles, [active], previous=0)
    revised, = replan['result']['assignments']
    closed_states = road_states(closed_state)
    check_route(revised, vehicles[0], active, roads, closed_states, excluded)
    check_route(secondary, vehicles[1], events[1], roads, closed_states, excluded)
    note, updated = explanation(request, root, 1, replan, evidence)
    require(closed not in revised['road_ids'] and revised['road_ids'] != primary['road_ids']
            and updated['closure_sources'].get(closed) == ['manual'] and 'ETA 变化' in note['summary'],
            'Replan did not document the manual closure and detour')

    origin = vehicles[0]['node_id']
    version = closed_state['state_version']
    for road_id, road in roads.items():
        outgoing = road['from_node'] == origin or (not road['one_way'] and road['to_node'] == origin)
        if outgoing and closed_states[road_id]['status'] != 'closed':
            version = change_road(request, root, version, road_id, 'close')['state_version']
    require(version > closed_state['state_version'], 'No additional route exits were closed')
    blocked = dispatch(request, run, {'state_version': version}, vehicles, [active], previous=0)
    stopped, = blocked['result']['assignments']
    stopped_note, stopped_evidence = explanation(request, root, 2, blocked, evidence)
    require(stopped['vehicle_id'] == primary['vehicle_id'] and stopped['event_id'] == primary['event_id']
            and stopped['outcome'] == 'unreachable' and not stopped['road_ids']
            and stopped['eta_min'] is None and stopped['reason'] in stopped_note['summary'],
            'Fully isolated task must retain its binding and expose an unreachable result without ETA')
    require(explanation(request, root, 0, first) == (original, evidence),
            'Original dispatch history changed after closure and replanning')
    return {'scenario_id': OFFICIAL_FLOOD, 'initial': first_result['assignments'], 'waiting': waiting,
            'manual_closed_road': closed, 'detour': revised, 'unreachable': stopped,
            'dispatch_state_versions': [initial['state_version'], closed_state['state_version'], version],
            'evidence_ids': [item['evidence_id'] for item in (evidence, updated, stopped_evidence)],
            'access_policy': verify_policy(request, inputs, restricted, roads, excluded)}


def verify_evolution(request, inputs, roads, excluded):
    run, root = start(request, OFFICIAL_FLOOD)
    vehicle = next(v for v in inputs['vehicles'] if v['vehicle_id'] == 'SEU-SPL-EX-V01')
    event = next(e for e in inputs['events'] if e['event_id'] == 'SEU-SPL-EX-E03')
    require((vehicle['node_id'], event['node_id']) == ('SEU-SPL-N00616', 'SEU-SPL-N00619'),
            'Expected the official vehicle and third-task exercise nodes')
    timeline = root + '/timeline'
    metadata = request(timeline)
    require(metadata['times_min'] == list(range(0, 61, 10)) and metadata['time_min'] == 60,
            'Expected all seven C flood frames with minute 60 active at creation')
    previews = {minute: road_states(request(f'{timeline}/{minute}'))[OFFICIAL_HAZARD_ROAD]
                for minute in (0, 20, 50)}
    require([item['status'] for item in previews.values()] == ['open', 'caution', 'closed']
            and all(item['source'] == 'hazard' for item in previews.values())
            and isclose(previews[50]['depth_m'], 0.325) and request(timeline) == metadata,
            'Flood previews must be read-only and show hazard-driven deterioration')

    early = request(timeline, {'time_min': 0, 'state_version': run['state_version']})
    before = dispatch(request, run, early, [vehicle], [event])
    original, = before['result']['assignments']
    check_route(original, vehicle, event, roads, road_states(early), excluded)
    require(OFFICIAL_HAZARD_ROAD in original['road_ids'],
            'Initial route did not include the rising-water segment')
    first_description, first_evidence = explanation(request, root, 0, before)

    late = request(timeline, {'time_min': 50, 'state_version': early['state_version']})
    late_states = road_states(late)
    require(late['state_version'] == early['state_version'] + 1
            and late_states[OFFICIAL_HAZARD_ROAD]['status'] == 'closed'
            and late_states[OFFICIAL_HAZARD_ROAD]['source'] == 'hazard',
            'The later C frame did not close the route on a newer state version')
    stale = request('/dispatch/replan', {'run_id': run['run_id'],
                    'state_version': early['state_version'], 'previous_dispatch_index': 0,
                    'vehicles': [vehicle], 'events': [dict(event, status='assigned')]}, 409)
    require(stale['detail']['code'] == 'state_version_conflict', 'An obsolete snapshot was accepted')
    revised = dispatch(request, run, late, [vehicle], [dict(event, status='assigned')], previous=0)
    detour, = revised['result']['assignments']
    check_route(detour, vehicle, event, roads, late_states, excluded)
    description, evidence = explanation(request, root, 1, revised, first_evidence)
    history = request(root + '/history')
    require(OFFICIAL_HAZARD_ROAD not in detour['road_ids'] and original['road_ids'] != detour['road_ids']
            and evidence['closure_sources'].get(OFFICIAL_HAZARD_ROAD) == ['hazard']
            and f'{OFFICIAL_HAZARD_ROAD}（hazard）' in description['summary']
            and '从第 0 分钟切换到第 50 分钟' in description['summary']
            and not history['changes'] and history['dispatches'] == [before, revised]
            and explanation(request, root, 0, before) == (first_description, first_evidence),
            'Flood-driven detour did not preserve the old route or isolate the hazard cause')
    return {'scenario_id': OFFICIAL_FLOOD, 'before': original, 'after': detour,
            'frames': [{'time_min': minute, 'state': row['status'], 'depth_m': row['depth_m']}
                       for minute, row in previews.items()],
            'closed_road': OFFICIAL_HAZARD_ROAD, 'closure_source': 'hazard',
            'dispatch_state_versions': [early['state_version'], late['state_version']],
            'stale_version_http': 409, 'manual_closures': 0,
            'evidence_ids': [first_evidence['evidence_id'], evidence['evidence_id']]}


def check_official_sipailou(directory):
    app = create_app(data_directory=directory, simulation_provider=CProvider(directory),
                     dispatch_provider=NetworkXDispatchProvider())
    with TestClient(app) as client:
        request = api_request(client)
        graph = request('/campus/graph')
        campus = graph['campus']
        building_count = len(request('/campus/buildings'))
        roads = {row['road_id']: row for row in graph['roads']}
        counts = (len(graph['nodes']), len(roads), building_count)
        require(campus['campus_id'] == 'SEU-SPL-01' and campus['data_origin'] == 'real'
                and counts == (1616, 717, 113), 'Expected A’s original Sipailou spatial dataset')
        policy = load_access(directory, graph)
        _, unsuitable = exercise_exclusions(directory / TABLE, roads.keys())
        excluded = policy.restricted.keys() | unsuitable
        inputs = request('/campus/dispatch-inputs')
        detail = verify_official(request, inputs, roads, policy.restricted, excluded)
        evolution = verify_evolution(request, inputs, roads, excluded)
        return {'campus_id': campus['campus_id'], 'campus_verified': campus['verified'],
                'node_count': counts[0], 'road_count': counts[1], 'building_count': counts[2],
                'dispatch_data_origin': 'synthetic', 'status': 'passed',
                'dispatch': detail, 'flood_evolution': evolution}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(check_official_sipailou(args.data_dir.resolve()),
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
