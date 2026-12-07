"""Check D dispatch against a running local integration backend."""

import argparse
import json
from math import isclose
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener


def check_dispatch(port, campus_id, scenarios, origin, destination, hazard_closed, manual_road,
                   *, replan=False, exercise_inputs=False, check_flood_timeline=False,
                   restricted_road=None):
    opener = build_opener(ProxyHandler({}))

    def request(path, body=None, expected=200):
        url = f'http://127.0.0.1:{port}/api/v1{path}'
        req = Request(url, None if body is None else json.dumps(body).encode(),
                      headers={'Content-Type': 'application/json'})
        try:
            with opener.open(req, timeout=15) as response:
                status, result = response.status, json.load(response)
        except HTTPError as response:
            status, result = response.code, json.load(response)
        if status != expected:
            raise RuntimeError(f'{path}: expected {expected}, got {status}: {result}')
        return result

    def require(condition, message):
        if not condition:
            raise RuntimeError(message)

    graph = request('/campus/graph')
    campus = graph['campus']
    require(campus['campus_id'] == campus_id, f'Wrong campus: {campus["campus_id"]}')
    nodes = {node['node_id'] for node in graph['nodes']}
    require(origin != destination and {origin, destination} <= nodes, 'Invalid distinct route endpoints')
    road_map = {road['road_id']: road for road in graph['roads']}
    report = {'campus': campus, 'node_count': len(nodes), 'road_count': len(road_map),
              'from_node': origin, 'to_node': destination, 'scenarios': {}}

    def dispatch(body, endpoint='/dispatch'):
        wrapped = request(endpoint, body)
        require(wrapped['provider'] == 'networkx_dispatch_v1', 'Wrong dispatch provider')
        result = wrapped['result']
        require(result['run_id'] == body['run_id']
                and result['state_version'] == body['state_version'],
                'Dispatch returned a different run or version')
        return result

    def next_node(node, road):
        if road['from_node'] == node:
            return road['to_node']
        if not road['one_way'] and road['to_node'] == node:
            return road['from_node']
        return None

    def check_binding(assignment, vehicle, event):
        require(assignment['vehicle_id'] == vehicle['vehicle_id']
                and assignment['event_id'] == event['event_id'], 'Wrong assignment')

    def check_route(assignment, vehicle, event, states):
        check_binding(assignment, vehicle, event)
        require(assignment['outcome'] == 'assigned', 'Expected a reachable assignment')
        node, travel = vehicle['node_id'], 0.0
        for rid in assignment['road_ids']:
            require(rid in road_map and states.get(rid) in ('open', 'caution'),
                    f'Invalid or banned road: {rid}')
            road = road_map[rid]
            node = next_node(node, road)
            require(node is not None, f'Broken or reversed route at {rid}')
            travel += road['length_m'] / road['speed_kmh'] * .06
        require(node == event['node_id'] and isclose(travel, assignment['eta_min'], rel_tol=1e-9),
                'Wrong destination or ETA')

    def ride(result, states, vehicle, event):
        require(result['outcome'] == 'complete' and not result['unassigned_events']
                and len(result['assignments']) == 1, 'Expected one complete assignment')
        assignment = result['assignments'][0]
        check_route(assignment, vehicle, event, states)
        return assignment

    for scenario in scenarios:
        run = request('/simulation/runs', {'scenario_id': scenario}, 201)
        require(run['mode'] == 'simulation', f'{scenario}: expected a calculated C snapshot')
        run_id, version = run['run_id'], run['state_version']
        root = f'/simulation/runs/{run_id}'
        vehicle = {'vehicle_id': 'D-VERIFY-V1', 'node_id': origin, 'capability': ['general'],
                   'available_at_min': 0}
        event = {'event_id': 'D-VERIFY-E1', 'node_id': destination, 'priority': 1, 'demand': 1,
                 'status': 'pending'}
        body = {'run_id': run_id, 'state_version': version, 'vehicles': [vehicle], 'events': [event]}

        def road_states():
            return {row['road_id']: row['status'] for row in request(root + '/roads')}

        states = road_states()
        require(states.keys() == road_map.keys(), 'RoadState and Road IDs differ')
        if hazard_closed:
            require(states.get(hazard_closed) == 'closed', f'C did not close {hazard_closed}')
        before = ride(dispatch(body), states, vehicle, event)
        closed = manual_road or before['road_ids'][0]
        require(closed in before['road_ids'], 'Manual closure must target the original route')

        def close(rid):
            path = f'{root}/roads/{quote(rid, safe="")}/close'
            change = request(path, {'state_version': body['state_version']})
            require(change['state_version'] == body['state_version'] + 1
                    and change['road']['status'] == 'closed', 'Closure did not advance the version')
            body['state_version'] = change['state_version']

        close(closed)
        stale = request('/dispatch', dict(body, state_version=version), 409)
        require(stale['detail']['code'] == 'state_version_conflict', 'Unexpected version error')
        after_states = road_states()
        after = ride(dispatch(body), after_states, vehicle, event)
        require(closed not in after['road_ids'], 'Detour used the manually closed road')

        if replan:
            first_road = before['road_ids'][0]
            confirmed_node = origin if first_road == closed else next_node(origin, road_map[first_road])
            moving_vehicle = dict(vehicle, node_id=confirmed_node)
            active_event = dict(event, status='in_progress')
            replan_body = dict(body, previous_dispatch_index=0,
                               vehicles=[moving_vehicle], events=[active_event])
            revised = ride(dispatch(replan_body, '/dispatch/replan'), after_states,
                           moving_vehicle, active_event)
            require(closed not in revised['road_ids']
                    and revised['road_ids'] != before['road_ids'],
                    'Active replanning used the manually closed road')

        # Shared demo endpoints keep this check independent of additional campus IDs.
        body['vehicles'] = [vehicle, dict(vehicle, vehicle_id='D-VERIFY-V2')]
        body['events'] = [event, dict(event, event_id='D-VERIFY-E2', priority=2),
                          dict(event, event_id='D-VERIFY-E3', priority=3)]
        batch = dispatch(body)
        require(batch['outcome'] == 'partial'
                and [a['event_id'] for a in batch['assignments']] == ['D-VERIFY-E1', 'D-VERIFY-E2']
                and {a['vehicle_id'] for a in batch['assignments']} == {'D-VERIFY-V1', 'D-VERIFY-V2'}
                and batch['unassigned_events'] == ['D-VERIFY-E3'], 'Invalid two-vehicle assignment')
        body['events'] = [event]

        def unassigned():
            result = dispatch(body)
            require(result['outcome'] == 'unreachable' and not result['assignments']
                    and result['unassigned_events'] == [event['event_id']], 'Expected an unassigned event')

        body['vehicles'] = [dict(vehicle, available_at_min=run['time_min'] + 1)]
        unassigned()
        body['vehicles'] = [vehicle]
        for rid, road in sorted(road_map.items()):
            if next_node(origin, road) is not None and after_states[rid] != 'closed':
                close(rid)
        unassigned()
        scenario_report = {
            'time_min': run['time_min'], 'mode': run['mode'], 'manual_closed_road': closed,
            'before': before, 'after': after, 'stale_version_http': 409,
            'two_vehicle_three_event_dispatch': batch,
            'no_available_vehicle': 'unassigned', 'no_path_after_closing_exits': 'unassigned',
        }
        report['scenarios'][scenario] = scenario_report
        if replan:
            blocked_states = road_states()
            for rid, road in sorted(road_map.items()):
                if next_node(confirmed_node, road) is not None and blocked_states[rid] != 'closed':
                    close(rid)
            replan_body['state_version'] = body['state_version']
            blocked = dispatch(replan_body, '/dispatch/replan')
            require(blocked['outcome'] == 'unreachable' and not blocked['unassigned_events']
                    and len(blocked['assignments']) == 1, 'Expected an unreachable active assignment')
            assignment = blocked['assignments'][0]
            check_binding(assignment, moving_vehicle, active_event)
            require(assignment['outcome'] == 'unreachable' and not assignment['road_ids']
                    and assignment['eta_min'] is None, 'Invalid unreachable active assignment')
            scenario_report['active_replan'] = {
                'confirmed_node': confirmed_node, 'after': revised, 'unreachable': assignment,
            }

        audit_timeline = check_flood_timeline and run['scenario']['hazard_type'] == 'flood'
        if exercise_inputs or restricted_road or audit_timeline:
            exercise_run = request('/simulation/runs', {'scenario_id': scenario}, 201)
            exercise_root = '/simulation/runs/' + exercise_run['run_id']
            if exercise_inputs:
                inputs = request('/campus/dispatch-inputs')
                vehicles = {v['vehicle_id']: v for v in inputs['vehicles']}
                events = sorted(inputs['events'], key=lambda event: event['priority'])
                require(len(vehicles) == len(inputs['vehicles']) == 2 and len(events) == 3
                        and len({event['event_id'] for event in events}) == len(events)
                        and len({event['priority'] for event in events}) == len(events)
                        and all(row['node_id'] in nodes for row in [*vehicles.values(), *events]),
                        'Expected valid exercise inputs with two vehicles and three prioritized tasks')
                result = dispatch(dict(inputs, run_id=exercise_run['run_id'],
                                       state_version=exercise_run['state_version']))
                require(result['outcome'] == 'partial'
                        and [a['event_id'] for a in result['assignments']]
                        == [event['event_id'] for event in events[:2]]
                        and {a['vehicle_id'] for a in result['assignments']} == vehicles.keys()
                        and result['unassigned_events'] == [events[2]['event_id']],
                        'Exercise dispatch must use both vehicles on the two highest-priority tasks')
                exercise_states = {row['road_id']: row['status']
                                   for row in request(exercise_root + '/roads')}
                for assignment, event in zip(result['assignments'], events):
                    check_route(assignment, vehicles[assignment['vehicle_id']], event, exercise_states)
                scenario_report['exercise_inputs_dispatch'] = result
            if restricted_road:
                scenario_report['restricted_road_open_attempt'] = _check_restricted_road(
                    request, require, exercise_root, exercise_run, restricted_road)
            if audit_timeline:
                scenario_report['flood_timeline'] = _check_flood_timeline(
                    request, require, exercise_root, exercise_run, road_map.keys())
    return report


def _check_flood_timeline(request, require, root, run, road_ids):
    timeline_path = root + '/timeline'
    timeline = request(timeline_path)
    times = list(range(0, run['scenario']['duration_min'] + 1, run['scenario']['step_min']))
    version = run['state_version']
    require(timeline['times_min'] == times and timeline['time_min'] == run['time_min']
            and timeline['state_version'] == version and len(times) > 1
            and times[0] != run['time_min'], 'Expected multiple flood frames starting with the final frame active')
    earliest = times[0]
    preview = request(f'{timeline_path}/{earliest}')
    require(preview['time_min'] == earliest and 'state_version' not in preview
            and {row['road_id'] for row in preview['roads']} == road_ids
            and request(timeline_path) == timeline, 'Flood preview mutated the run or returned wrong IDs')
    switched = request(timeline_path, {'time_min': earliest, 'state_version': version})
    require(switched['time_min'] == earliest and switched['state_version'] == version + 1,
            'Flood frame switch failed to advance the state version')
    original_time = run['time_min']
    stale = request(timeline_path, {'time_min': original_time, 'state_version': version}, 409)
    require(stale['detail']['code'] == 'state_version_conflict', 'Unexpected timeline conflict')
    restored = request(timeline_path, {'time_min': original_time, 'state_version': version + 1})
    require(restored['time_min'] == original_time and restored['state_version'] == version + 2,
            'Flood frame could not be restored')
    return {'times_min': times, 'preview_version': version, 'first_switch_version': version + 1,
            'restored_version': restored['state_version'], 'stale_version_http': 409}


def _check_restricted_road(request, require, root, run, road_id):
    states = {row['road_id']: row['status'] for row in request(root + '/roads')}
    require(states.get(road_id) == 'closed', f'Expected exercise access restriction on {road_id}')
    path = f'{root}/roads/{quote(road_id, safe="")}/open'
    attempted = request(path, {'state_version': run['state_version']})
    require(attempted['road']['status'] == 'closed'
            and attempted['state_version'] == run['state_version'],
            f'Run-level open unexpectedly removed the exercise access restriction on {road_id}')
    return {'road_id': road_id, 'effective_status': attempted['road']['status'],
            'state_version': attempted['state_version']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--campus-id', required=True)
    parser.add_argument('--scenario', action='append', required=True)
    parser.add_argument('--from-node', required=True)
    parser.add_argument('--to-node', required=True)
    parser.add_argument('--hazard-closed')
    parser.add_argument('--manual-road')
    parser.add_argument('--replan', action='store_true', help='Check active assignments across closures')
    parser.add_argument('--exercise-inputs', action='store_true',
                        help='Check the campus exercise-inputs endpoint and dispatch its two vehicles')
    parser.add_argument('--check-flood-timeline', action='store_true',
                        help='Check read-only preview and versioned switches of flood frames')
    parser.add_argument('--restricted-road',
                        help='Check that run-level opening leaves this exercise road restricted')
    args = parser.parse_args()
    report = check_dispatch(args.port, args.campus_id, args.scenario, args.from_node, args.to_node,
                            args.hazard_closed, args.manual_road, replan=args.replan,
                            exercise_inputs=args.exercise_inputs,
                            check_flood_timeline=args.check_flood_timeline,
                            restricted_road=args.restricted_road)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
