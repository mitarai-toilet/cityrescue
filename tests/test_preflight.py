import hashlib
import json
import shutil

import pytest

from backend.campus import DEFAULT_DATA, read_json
from backend.road_access import TABLE
from scripts.preflight import preflight
from test_road_access import SIPAILOU, access_dataset, write_table


def digest(directory):
    return {p.relative_to(directory): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob('*') if p.is_file()}


def test_configured_synthetic_readiness():
    files = digest(DEFAULT_DATA)
    synthetic = preflight(DEFAULT_DATA)
    assert synthetic['ready'] and all(c['status'] == 'PASS' for c in synthetic['checks'].values())
    assert synthetic['warnings'] and synthetic['routing_diagnostics']['detour_example']
    assert digest(DEFAULT_DATA) == files


def test_sipailou_exercise_ready_with_explicit_warnings():
    files = digest(SIPAILOU)
    official = preflight(SIPAILOU)
    assert official['status'] == 'WARNING' and official['ready']
    assert not official['missing_files'] and not official['errors']
    assert all(check['status'] == 'PASS' for check in official['checks'].values())
    assert official['counts']['restricted_roads'] == 99
    assert official['checks']['flood']['times_min'] == list(range(0, 61, 10))
    assert official['checks']['earthquake']['times_min'] == [60]
    assert official['routing_diagnostics']['detour_example']
    assert {'campus.verified=false', '天津路门内侧连接不完整'} <= set(official['warnings'])
    assert digest(SIPAILOU) == files


def test_sipailou_spatial_only_stays_blocked(tmp_path):
    missing = {'flood_scenario.json', 'earthquake_scenario.json', 'vehicles.json', 'events.json'}
    directory = tmp_path / 'spatial_only'
    shutil.copytree(SIPAILOU, directory, ignore=shutil.ignore_patterns(*missing))
    files = digest(directory)
    official = preflight(directory)
    assert official['status'] == 'BLOCKED' and not official['ready']
    assert official['checks']['spatial']['status'] == official['checks']['access']['status'] == 'PASS'
    assert official['counts']['restricted_roads'] == 99
    assert set(official['missing_files']) == missing
    assert {'campus.verified=false', '天津路门内侧连接不完整'} <= set(official['warnings'])
    assert digest(directory) == files


@pytest.mark.parametrize('error,check', [('campus','flood'), ('road','earthquake'), ('node','dispatch_inputs'),
                                         ('building','flood'), ('shape_point','routing'), ('invalid','flood')])
def test_bad_configuration_reports_fail(tmp_path, error, check):
    directory = tmp_path / 'campus'
    shutil.copytree(DEFAULT_DATA, directory)
    if error in ('campus', 'building', 'invalid'):
        file = directory / 'flood_scenario.json'
        data = read_json(file)
        if error == 'campus':
            data['campus_id'] = 'WRONG'
        elif error == 'building':
            data['params']['building_road'] = {'MISSING': 'SIM-R01'}
    elif error == 'road':
        file = directory / 'earthquake_scenario.json'
        data = read_json(file)
        data['params']['affected_road_ids'] = ['MISSING']
    else:
        file = directory / 'events.json'
        data = read_json(file)
        data[0]['node_id'] = 'MISSING'
        if error == 'shape_point':
            nodes = read_json(directory / 'nodes.geojson')
            clone = {**nodes['features'][0], 'properties': {'node_id': 'MISSING'}}
            nodes['features'].append(clone)
            (directory / 'nodes.geojson').write_text(json.dumps(nodes))
    file.write_text('{' if error == 'invalid' else json.dumps(data), encoding='utf-8')
    result = preflight(directory)
    assert result['status'] == result['checks'][check]['status'] == 'FAIL'
    assert not result['ready']
    if error == 'shape_point':
        assert {'id': 'SIM-E1', 'node_id': 'MISSING'} in result['routing_diagnostics']['detached']


def test_access_policy_causes_unreachable(access_dataset):
    directory, spatial, rows = access_dataset
    at_event = next(e['node_id'] for e in read_json(directory / 'events.json') if e['event_id'] == 'SIM-E3')
    incident = {r['road_id'] for r in spatial['roads'] if at_event in (r['from_node'], r['to_node'])}
    for row in rows:
        if row['road_id'] in incident:
            row['access'] = 'permit'
    write_table(directory / TABLE, rows)
    result = preflight(directory)
    assert result['status'] == 'FAIL'
    routing = result['routing_diagnostics']
    assert 'SIM-E3' in routing['unexpected_unreachable']
    assert 'SIM-E3' in routing['reachable_without_access']
    assert all(not pair['reachable'] for pair in routing['pairs'] if pair['event_id'] == 'SIM-E3')
