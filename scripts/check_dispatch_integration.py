"""Check D dispatch against a running local integration backend."""

import argparse
import json
from math import isclose
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener


def check_dispatch(port, campus_id, scenarios, origin, destination, hazard_closed, manual_road):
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
    outgoing = [rid for rid, road in road_map.items()
                if road['from_node'] == origin or (not road['one_way'] and road['to_node'] == origin)]
    report = {'campus': campus, 'node_count': len(nodes), 'road_count': len(road_map),
              'from_node': origin, 'to_node': destination, 'scenarios': {}}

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

        def dispatch():
            wrapped = request('/dispatch', body)
            require(wrapped['provider'] == 'networkx_dispatch_v1', 'Wrong dispatch provider')
            result = wrapped['result']
            require(result['run_id'] == run_id and result['state_version'] == body['state_version'],
                    'Dispatch returned a different run or version')
            return result

        def ride(result, states):
            require(result['outcome'] == 'complete' and not result['unassigned_events']
                    and len(result['assignments']) == 1, 'Expected one complete assignment')
            assignment = result['assignments'][0]
            require(assignment['vehicle_id'] == vehicle['vehicle_id']
                    and assignment['event_id'] == event['event_id']
                    and assignment['outcome'] == 'assigned', 'Wrong assignment')
            node, travel = origin, 0.0
            for rid in assignment['road_ids']:
                require(rid in road_map and states.get(rid) in ('open', 'caution'),
                        f'Invalid or banned road: {rid}')
                road = road_map[rid]
                if road['from_node'] == node:
                    node = road['to_node']
                elif not road['one_way'] and road['to_node'] == node:
                    node = road['from_node']
                else:
                    raise RuntimeError(f'Broken or reversed route at {rid}')
                travel += road['length_m'] / road['speed_kmh'] * .06
            require(node == destination and isclose(travel, assignment['eta_min'], rel_tol=1e-9),
                    'Wrong destination or ETA')
            return assignment

        def road_states():
            return {row['road_id']: row['status'] for row in request(root + '/roads')}

        states = road_states()
        require(states.keys() == road_map.keys(), 'RoadState and Road IDs differ')
        if hazard_closed:
            require(states.get(hazard_closed) == 'closed', f'C did not close {hazard_closed}')
        before = ride(dispatch(), states)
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
        after = ride(dispatch(), after_states)
        require(closed not in after['road_ids'], 'Detour used the manually closed road')

        # Shared demo endpoints keep this check independent of additional campus IDs.
        body['vehicles'] = [vehicle, dict(vehicle, vehicle_id='D-VERIFY-V2')]
        body['events'] = [event, dict(event, event_id='D-VERIFY-E2', priority=2),
                          dict(event, event_id='D-VERIFY-E3', priority=3)]
        batch = dispatch()
        require(batch['outcome'] == 'partial'
                and [a['event_id'] for a in batch['assignments']] == ['D-VERIFY-E1', 'D-VERIFY-E2']
                and {a['vehicle_id'] for a in batch['assignments']} == {'D-VERIFY-V1', 'D-VERIFY-V2'}
                and batch['unassigned_events'] == ['D-VERIFY-E3'], 'Invalid two-vehicle assignment')
        body['events'] = [event]

        def unassigned():
            result = dispatch()
            require(result['outcome'] == 'unreachable' and not result['assignments']
                    and result['unassigned_events'] == [event['event_id']], 'Expected an unassigned event')

        body['vehicles'] = [dict(vehicle, available_at_min=run['time_min'] + 1)]
        unassigned()
        body['vehicles'] = [vehicle]
        for rid in sorted(outgoing):
            if after_states[rid] != 'closed':
                close(rid)
        unassigned()
        report['scenarios'][scenario] = {
            'time_min': run['time_min'], 'mode': run['mode'], 'manual_closed_road': closed,
            'before': before, 'after': after, 'stale_version_http': 409,
            'two_vehicle_three_event_dispatch': batch,
            'no_available_vehicle': 'unassigned', 'no_path_after_closing_exits': 'unassigned',
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--campus-id', required=True)
    parser.add_argument('--scenario', action='append', required=True)
    parser.add_argument('--from-node', required=True)
    parser.add_argument('--to-node', required=True)
    parser.add_argument('--hazard-closed')
    parser.add_argument('--manual-road')
    args = parser.parse_args()
    report = check_dispatch(args.port, args.campus_id, args.scenario, args.from_node, args.to_node,
                            args.hazard_closed, args.manual_road)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
