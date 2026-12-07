"""Verify dispatch, active replanning and explanations on an integration service."""

import argparse
import json
from math import isclose
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener

from jsonschema import Draft202012Validator

from backend.campus import entity_schema
from scripts.check_dispatch_integration import check_dispatch


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def local_request(port):
    opener = build_opener(ProxyHandler({}))

    def request(path, body=None, expected=200):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(f'http://127.0.0.1:{port}/api/v1{path}', data,
                      headers={'Content-Type': 'application/json'})
        try:
            with opener.open(req, timeout=15) as response:
                status, result = response.status, json.load(response)
        except HTTPError as response:
            status, result = response.code, json.load(response)
        require(status == expected, f'{path}: expected {expected}, got {status}: {result}')
        return result

    return request


def read_explanation(request, root, run_id, index, dispatches, validator, prior=None):
    explanation = request(f'{root}/dispatches/{index}/explanation')
    validator.validate(explanation)
    dispatch = dispatches[index]
    version = dispatch['result']['state_version']
    ids = explanation['evidence_ids']
    require(explanation['run_id'] == run_id and explanation['state_version'] == version,
            'Explanation did not identify the exact dispatch run and version')
    require(len(ids) == (1 if prior is None else 2) and len(set(ids)) == len(ids),
            'Explanation has missing or duplicate evidence references')

    def read(evidence_id):
        return request(f'{root}/evidence/{quote(evidence_id, safe="")}')

    evidence = read(ids[0])
    require(evidence['evidence_id'] == ids[0] and evidence['dispatch_index'] == index
            and evidence['dispatch'] == dispatch and evidence['run_id'] == run_id
            and evidence['state_version'] == version
            and evidence['snapshot']['run_id'] == run_id
            and evidence['snapshot']['state_version'] == version,
            'Evidence did not match the exact historical dispatch and snapshot')
    if prior is None:
        require(evidence['previous_dispatch_index'] is None, 'Normal dispatch linked to a prior dispatch')
    else:
        require(ids[1] == prior['evidence_id'] and read(ids[1]) == prior
                and evidence['previous_dispatch_index'] == prior['dispatch_index']
                and version > prior['state_version'],
                'Replan did not link to the unchanged original evidence')
    return explanation, evidence


def check_assignment_evidence(explanation, evidence, assignment, road_ids):
    vehicle, = evidence['vehicles']
    event, = evidence['events']
    require(vehicle['vehicle_id'] == assignment['vehicle_id']
            and event['event_id'] == assignment['event_id'],
            'Evidence did not preserve the assigned vehicle and task inputs')
    states = {road['road_id']: road for road in evidence['snapshot']['roads']}
    require(states.keys() == road_ids and {road['road_id'] for road in evidence['roads']} == road_ids
            and all(road['state_version'] == evidence['state_version'] for road in states.values()),
            'Evidence road references or versions do not match the campus snapshot')
    summary = explanation['summary']
    require(assignment['event_id'] in summary and assignment['vehicle_id'] in summary,
            'Explanation omitted the assignment identifiers')
    if assignment['outcome'] == 'assigned':
        route = assignment['road_ids']
        require(all(states[rid]['status'] in ('open', 'caution') for rid in route)
                and (' → '.join(route) or '无路段') in summary
                and f"ETA {assignment['eta_min']:.2f}" in summary,
                'Explanation omitted the drivable route or its ETA')
    else:
        require(not assignment['road_ids'] and assignment['eta_min'] is None
                and 'outcome=unreachable' in summary and '无 ETA' in summary
                and assignment['reason'] in summary,
                'Unreachable explanation omitted the outcome, empty ETA or provider reason')
    return states


def check_release_evidence(request, report):
    """Audit the exact runs produced by check_dispatch with replan enabled."""
    explanation_schema = Draft202012Validator(entity_schema('explain_result'))
    result_schema = Draft202012Validator(entity_schema('dispatch_result'))
    road_ids = {road['road_id'] for road in request('/campus/graph')['roads']}
    checked = {}
    for scenario, case in report['scenarios'].items():
        active = case['active_replan']
        run_id = case['two_vehicle_three_event_dispatch']['run_id']
        root = f'/simulation/runs/{quote(run_id, safe="")}'
        history = request(root + '/history')
        current = request(root + '/state')
        dispatches = history['dispatches']
        first = dispatches[0]['result']
        require(first['assignments'] == [case['before']]
                and dispatches[1]['result']['assignments'] == [case['after']],
                'History lost the normal dispatches before and after closure')
        # The check saves both normal dispatches first. When the manually
        # closed road is the first segment, the normal detour and the active
        # replan can have an identical route and version.
        replans = list(enumerate(dispatches[2:], start=2))
        revised_index, = (index for index, item in replans
                          if item['result']['assignments'] == [active['after']])
        blocked_index, = (index for index, item in replans
                          if item['result']['assignments'] == [active['unreachable']])
        require(0 < revised_index < blocked_index, 'Wrong order for saved replan results')

        before, original = read_explanation(request, root, run_id, 0, dispatches, explanation_schema)
        first_states = check_assignment_evidence(before, original, case['before'], road_ids)
        require(original['vehicles'][0]['node_id'] == report['from_node']
                and original['events'][0]['node_id'] == report['to_node']
                and original['events'][0]['status'] == 'pending', 'Lost the original route inputs')

        closure = case['manual_closed_road']
        require(first_states[closure]['status'] in ('open', 'caution'),
                'Original evidence contains a later manual closure')
        receipts = {'original': original['evidence_id']}
        for label, index in (('replanned', revised_index), ('unreachable', blocked_index)):
            result = dispatches[index]['result']
            result_schema.validate(result)
            evidence_explanation, evidence = read_explanation(
                request, root, run_id, index, dispatches, explanation_schema, original)
            assignment, = result['assignments']
            states = check_assignment_evidence(evidence_explanation, evidence, assignment, road_ids)
            require(evidence['vehicles'][0]['node_id'] == active['confirmed_node']
                    and evidence['events'][0]['node_id'] == report['to_node']
                    and evidence['events'][0]['status'] == 'in_progress'
                    and assignment['vehicle_id'] == case['before']['vehicle_id']
                    and assignment['event_id'] == case['before']['event_id'],
                    'Replan evidence lost the active binding or confirmed position')
            summary = evidence_explanation['summary']
            require(states[closure]['status'] == 'closed' and states[closure]['source'] == 'manual'
                    and f'{closure}（manual）' in summary
                    and ' → '.join(case['before']['road_ids']) in summary
                    and f"ETA {case['before']['eta_min']:.2f}" in summary,
                    'Replan explanation omitted the old route, old ETA or manual closure')
            if label == 'replanned':
                delta = assignment['eta_min'] - case['before']['eta_min']
                require(f'ETA 变化 {delta:+.2f}' in summary, 'Replan explanation reported the wrong ETA change')
            else:
                require(evidence['snapshot'] == current, 'Latest blocked evidence differs from the current state')
            receipts[label] = evidence['evidence_id']

        result_schema.validate(first)
        require(request(root + '/dispatches/0/explanation') == before
                and request(root + '/history') == history and request(root + '/state') == current,
                'Reading explanations changed the run or its historical evidence')
        checked[scenario] = {
            'run_id': run_id,
            'dispatch_indexes': [0, revised_index, blocked_index],
            'state_versions': [dispatches[index]['result']['state_version']
                               for index in (0, revised_index, blocked_index)],
            'evidence_ids': receipts,
            'manual_closed_road': closure,
            'before_eta_min': case['before']['eta_min'],
            'replanned_eta_min': active['after']['eta_min'],
            'unreachable_eta_min': active['unreachable']['eta_min'],
        }
    return checked


def check_mid_segment(request, report):
    """Verify pausing on an occupied closed segment and resuming from a confirmed node."""
    explanation_schema = Draft202012Validator(entity_schema('explain_result'))
    result_schema = Draft202012Validator(entity_schema('dispatch_result'))
    road_map = {road['road_id']: road for road in request('/campus/graph')['roads']}
    checked = {}
    for scenario, case in report['scenarios'].items():
        run = request('/simulation/runs', {'scenario_id': scenario}, 201)
        run_id, version = run['run_id'], run['state_version']
        root = f'/simulation/runs/{quote(run_id, safe="")}'
        vehicle = {'vehicle_id': case['before']['vehicle_id'], 'node_id': report['from_node'],
                   'capability': ['general'], 'available_at_min': 0}
        event = {'event_id': case['before']['event_id'], 'node_id': report['to_node'],
                 'priority': 1, 'demand': 1, 'status': 'pending'}
        body = {'run_id': run_id, 'state_version': version, 'vehicles': [vehicle], 'events': [event]}
        baseline = request('/dispatch', body)
        first, = baseline['result']['assignments']
        occupied = case['manual_closed_road']
        require(first == case['before'] and occupied in first['road_ids'],
                'The observed segment is missing from the vehicle’s original route')

        def close(road_id):
            path = f'{root}/roads/{quote(road_id, safe="")}/close'
            change = request(path, {'state_version': body['state_version']})
            require(change['state_version'] == body['state_version'] + 1
                    and change['road']['status'] == 'closed' and change['road']['source'] == 'manual',
                    f'Expected a fresh manual closure and version for {road_id}')
            body['state_version'] = change['state_version']

        close(occupied)
        event['status'] = 'in_progress'
        paused = request('/dispatch/replan', dict(body, previous_dispatch_index=0,
                          current_road_by_vehicle={vehicle['vehicle_id']: occupied}))
        stopped, = paused['result']['assignments']
        require(stopped['outcome'] == 'unreachable' and stopped['eta_min'] is None
                and not stopped['road_ids'] and occupied in stopped['reason']
                and '暂停行驶，等待人工确认安全节点' in stopped['reason'],
                'The vehicle did not pause and wait for confirmation on the closed segment')

        # Confirm the safe node and keep using the original successful
        # assignment at the older road-state version.
        resumed = request('/dispatch/replan', dict(body, previous_dispatch_index=0))
        route, = resumed['result']['assignments']
        require(route['outcome'] == 'assigned' and occupied not in route['road_ids'],
                'Replan from the confirmed node failed to restore the valid detour')
        node, travel = vehicle['node_id'], 0.0
        for road_id in route['road_ids']:
            road = road_map[road_id]
            if road['from_node'] == node:
                node = road['to_node']
            else:
                require(not road['one_way'] and road['to_node'] == node, f'Invalid route at {road_id}')
                node = road['from_node']
            travel += road['length_m'] / road['speed_kmh'] * .06
        require(node == event['node_id'] and isclose(travel, route['eta_min'], rel_tol=1e-9),
                'Resumed route or ETA does not match the confirmed node and task')

        dispatches = request(root + '/history')['dispatches']
        require(dispatches == [baseline, paused, resumed], 'Pause or resume was not recorded correctly')
        require([item['result']['state_version'] for item in dispatches]
                == [version, version + 1, version + 1], 'Confirming the safe node changed the road version')
        evidence_ids = []
        original = None
        for index, assignment in enumerate((first, stopped, route)):
            result_schema.validate(dispatches[index]['result'])
            explanation, evidence = read_explanation(
                request, root, run_id, index, dispatches, explanation_schema, original)
            states = check_assignment_evidence(explanation, evidence, assignment, road_map.keys())
            require(assignment['vehicle_id'] == vehicle['vehicle_id']
                    and assignment['event_id'] == event['event_id']
                    and evidence['vehicles'] == [vehicle]
                    and evidence['events'][0]['node_id'] == event['node_id'],
                    'Historical evidence changed the vehicle, confirmed node or task binding')
            if original is None:
                original = evidence
            else:
                require(states[occupied]['status'] == 'closed'
                        and f"从版本 {original['state_version']} 到 {evidence['state_version']}"
                        in explanation['summary'], 'Explanation omitted the closure or version transition')
            if index == 1:
                require(f'{occupied}（manual）' in explanation['summary'],
                        'Pause explanation omitted the occupied road’s manual closure')
            evidence_ids.append(evidence['evidence_id'])
        checked[scenario] = {
            'run_id': run_id,
            'closed_occupied_road': occupied,
            'state_versions': [item['result']['state_version'] for item in dispatches],
            'evidence_ids': evidence_ids,
            'paused_eta_min': stopped['eta_min'],
            'pause_reason': stopped['reason'],
            'confirmed_safe_node': vehicle['node_id'],
            'resumed_road_ids': route['road_ids'],
            'resumed_eta_min': route['eta_min'],
        }
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--campus-id', required=True)
    parser.add_argument('--scenario', action='append', required=True)
    parser.add_argument('--from-node', required=True)
    parser.add_argument('--to-node', required=True)
    parser.add_argument('--hazard-closed')
    parser.add_argument('--manual-road')
    parser.add_argument('--exercise-inputs', action='store_true')
    parser.add_argument('--check-flood-timeline', action='store_true')
    parser.add_argument('--restricted-road')
    parser.add_argument('--check-mid-segment', action='store_true',
                        help='Check pausing on a closed occupied segment and resuming from a confirmed node')
    args = parser.parse_args()
    try:
        report = check_dispatch(
            args.port, args.campus_id, args.scenario, args.from_node, args.to_node,
            args.hazard_closed, args.manual_road, replan=True, exercise_inputs=args.exercise_inputs,
            check_flood_timeline=args.check_flood_timeline, restricted_road=args.restricted_road)
        request = local_request(args.port)
        release = {'campus_id': args.campus_id, 'dispatch_checks': 'passed',
                   'explanation_checks': check_release_evidence(request, report)}
        if args.check_mid_segment:
            release['mid_segment_checks'] = check_mid_segment(request, report)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(release, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
