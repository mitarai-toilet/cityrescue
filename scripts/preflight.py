"""Read-only preflight for a configured campus exercise."""

import argparse
import json
import os
from pathlib import Path

import networkx as nx
from fastapi import HTTPException

from backend.c_hazard import CProvider
from backend.campus import DEFAULT_DATA, CampusDataError, load_campus, read_json
from backend.dispatching import validate_inputs
from backend.networkx_dispatch import NetworkXDispatchProvider
from backend.providers import ProviderError
from backend.road_access import OFFICIAL_CAMPUS, TABLE, load_access
from backend.simulation import RunStore, validate


def apply_check(report, name, operation, directory, required=()):
    missing = [filename for filename in required if not (directory / filename).exists()]
    if missing:
        report['missing_files'].extend(missing)
        report['checks'][name] = {'status': 'BLOCKED', 'missing': missing}
        return None
    try:
        result = operation()
    except (CampusDataError, HTTPException, ProviderError, ValueError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
        report['checks'][name] = {'status': 'FAIL', 'error': detail}
        return None
    report['checks'][name] = {'status': 'PASS'}
    return result


def check_scenario(directory, spatial, hazard):
    scenario = read_json(directory / f'{hazard}_scenario.json')
    validate('scenario', [scenario])
    if scenario['hazard_type'] != hazard or scenario['campus_id'] != spatial['campus']['campus_id']:
        raise ValueError('Scenario hazard_type or campus_id does not match')
    replay, frames = RunStore(CProvider(directory)).prepare_frames(scenario, spatial)
    if hazard == 'flood' and len(frames) < 6:
        raise ValueError(f'Expected at least 6 calculated flood time slices, got {len(frames)}')
    return scenario, replay, frames


def check_inputs(directory, spatial):
    vehicles = read_json(directory / 'vehicles.json')
    events = read_json(directory / 'events.json')
    if not isinstance(vehicles, list) or not isinstance(events, list):
        raise ValueError('Vehicles and events must be arrays')
    validate_inputs(spatial, vehicles, events)
    if len(vehicles) < 2 or len(events) < 3:
        raise ValueError('Exercise needs at least two vehicles and three events')
    if any(not any(code.strip() for code in v['capability']) for v in vehicles):
        raise ValueError('Every exercise vehicle needs a nonblank capability')
    if any(event['status'] != 'pending' for event in events):
        raise ValueError('Initial exercise events must be pending')
    expected = []
    config = directory / 'preflight_expectations.json'
    if config.exists():
        value = read_json(config)
        if not isinstance(value, dict) or set(value) != {'expected_unreachable_event_ids'}:
            raise ValueError('Expected only expected_unreachable_event_ids in preflight_expectations.json')
        expected = value['expected_unreachable_event_ids']
        if (not isinstance(expected, list) or any(not isinstance(e, str) for e in expected)
                or len(set(expected)) != len(expected) or not set(expected) <= {e['event_id'] for e in events}):
            raise ValueError('Invalid expected unreachable event IDs')
    return vehicles, events, set(expected)


def check_routes(spatial, access, frame, inputs, diagnostics):
    vehicles, events, expected_unreachable = inputs
    snapshot = RunStore.effective_snapshot({'run_id': 'preflight'}, frame, set(), 0, access.restricted)
    provider = NetworkXDispatchProvider()
    graph = provider.build_graph(snapshot, spatial, vehicles, events)
    reachable = {v['vehicle_id']: nx.descendants(graph, v['node_id']) | {v['node_id']} for v in vehicles}
    diagnostics['time_min'] = frame.time_min
    diagnostics['effective_edges'] = graph.number_of_edges()
    diagnostics['effective_nodes'] = sum(bool(degree) for _, degree in graph.degree)
    diagnostics['pairs'] = [{'vehicle_id': v['vehicle_id'], 'vehicle_node': v['node_id'],
                             'event_id': e['event_id'], 'event_node': e['node_id'],
                             'reachable': e['node_id'] in reachable[v['vehicle_id']]}
                            for v in vehicles for e in events]
    detached = [{'id': item.get('vehicle_id', item.get('event_id')), 'node_id': item['node_id']}
                for item in [*vehicles, *events] if not graph.degree(item['node_id'])]
    diagnostics['detached'] = detached
    unreachable = {e['event_id'] for e in events if not any(e['node_id'] in reached for reached in reachable.values())}
    diagnostics['unexpected_unreachable'] = sorted(unreachable - expected_unreachable)
    diagnostics['expected_unreachable'] = sorted(expected_unreachable)
    diagnostics['unexpected_reachable'] = sorted(expected_unreachable - unreachable)
    if unreachable and access.restricted:
        baseline = RunStore.effective_snapshot({'run_id': 'preflight'}, frame, set(), 0, {})
        graph_without_access = provider.build_graph(baseline, spatial, vehicles, events)
        diagnostics['reachable_without_access'] = sorted(
            e['event_id'] for e in events if e['event_id'] in unreachable
            and any(nx.has_path(graph_without_access, v['node_id'], e['node_id']) for v in vehicles)
        )
    if detached or unreachable != expected_unreachable:
        raise ValueError('Vehicle/event nodes or directed reachability failed; see routing diagnostics')
    result = provider.dispatch(snapshot, spatial, vehicles, events)
    diagnostics['assigned_events'] = [assignment['event_id'] for assignment in result['assignments']]
    if not result['assignments']:
        raise ValueError('No normal dispatch case available in the checked flood frame')
    for assignment in result['assignments']:
        vehicle = next(v for v in vehicles if v['vehicle_id'] == assignment['vehicle_id'])
        event = next(e for e in events if e['event_id'] == assignment['event_id'])
        for road_id in assignment['road_ids']:
            detour = nx.subgraph_view(graph, filter_edge=lambda _u, _v, key: key != road_id)
            if nx.has_path(detour, vehicle['node_id'], event['node_id']):
                diagnostics['detour_example'] = {'vehicle_id': vehicle['vehicle_id'], 'event_id': event['event_id'],
                                                 'closed_road_id': road_id}
                return
    raise ValueError('No affected assigned route has an alternate directed path after one road closure')


def preflight(directory):
    directory = Path(directory).resolve()
    report = {'directory': str(directory), 'campus_id': None, 'counts': {}, 'checks': {},
              'missing_files': [], 'warnings': [], 'routing_diagnostics': {}}
    spatial = apply_check(report, 'spatial', lambda: load_campus(directory), directory,
                          ('campus.json', 'nodes.geojson', 'roads.geojson', 'buildings.geojson'))
    if spatial is not None:
        campus = spatial['campus']
        report['campus_id'] = campus['campus_id']
        report['counts'] = {'campus': 1, **{key: len(spatial[key]) for key in ('nodes', 'roads', 'buildings')}}
        if not campus['verified']:
            report['warnings'].append('campus.verified=false')
        if campus['campus_id'] == OFFICIAL_CAMPUS:
            report['warnings'].extend(['天津路门内侧连接不完整', '部分建筑高度缺失或为估算值',
                                       '道路车速为推定值', '灾害情景、车辆和任务用于模拟演练'])
            if not (directory / TABLE).exists():
                report['missing_files'].append(TABLE.as_posix())
        access = apply_check(report, 'access', lambda: load_access(directory, spatial), directory)
        if access is not None:
            report['counts']['restricted_roads'] = len(access.restricted)
            report['counts']['access_attributes'] = access.counts
            if access.restricted:
                report['warnings'].append(f'{len(access.restricted)} 条道路按演练权限策略限制通行')
        scenarios = {}
        for hazard in ('flood', 'earthquake'):
            scenario = apply_check(report, hazard, lambda: check_scenario(directory, spatial, hazard),
                                   directory, (f'{hazard}_scenario.json',))
            if scenario is not None:
                scenarios[hazard] = scenario
                report['checks'][hazard]['times_min'] = sorted(scenario[2])
        if len(scenarios) == 2 and scenarios['flood'][0]['scenario_id'] == scenarios['earthquake'][0]['scenario_id']:
            report['checks']['earthquake'] = {'status': 'FAIL', 'error': 'Duplicate scenario ID'}
        inputs = apply_check(report, 'dispatch_inputs', lambda: check_inputs(directory, spatial),
                             directory, ('vehicles.json', 'events.json'))
        if inputs is not None:
            report['counts'].update(vehicles=len(inputs[0]), events=len(inputs[1]))
        if access is not None and inputs is not None and 'flood' in scenarios:
            apply_check(report, 'routing', lambda: check_routes(spatial, access, scenarios['flood'][1], inputs,
                        report['routing_diagnostics']), directory)
    for name in ('access', 'flood', 'earthquake', 'dispatch_inputs', 'routing'):
        report['checks'].setdefault(name, {'status': 'BLOCKED', 'reason': 'Prerequisite check unavailable'})
    statuses = {check['status'] for check in report['checks'].values()}
    report['errors'] = {name: check['error'] for name, check in report['checks'].items()
                        if check['status'] == 'FAIL'}
    report['status'] = next((state for state in ('FAIL', 'BLOCKED') if state in statuses),
                            'WARNING' if report['warnings'] else 'PASS')
    report['ready'] = report['status'] in ('PASS', 'WARNING')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=Path(os.environ.get('CITYRESCUE_DATA_DIR') or DEFAULT_DATA))
    report = preflight(parser.parse_args().data_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return {'PASS': 0, 'WARNING': 0, 'BLOCKED': 2, 'FAIL': 1}[report['status']]


if __name__ == '__main__':
    raise SystemExit(main())
