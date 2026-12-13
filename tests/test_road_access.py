import csv
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.campus import CampusDataError, load_campus
from backend.configured_app import create_configured_app
from backend.road_access import OVERRIDES, TABLE, load_access
from test_explain_api import explanation, start
from test_timeline_api import configure_evolution_dataset

SIPAILOU = Path(__file__).resolve().parents[1] / 'data' / 'campuses' / 'seu_sipailou'


@pytest.fixture
def access_dataset(tmp_path):
    directory = tmp_path / 'campus'
    configure_evolution_dataset(directory)
    spatial = load_campus(directory)
    table = directory / TABLE
    table.parent.mkdir()
    rows = [{'road_id': r['road_id'], 'access': ' Permit ' if r['road_id'] == 'SIM-R01' else '',
             'access_review_status': 'pending', 'access_review_note': 'Synthetic access exercise'}
            for r in spatial['roads']]
    write_table(table, rows)
    return directory, spatial, rows


def write_table(table, rows):
    with table.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_official_side_table():
    spatial = load_campus(SIPAILOU)
    policy = load_access(SIPAILOU, spatial)
    assert policy.counts == {'': 618, 'private': 16, 'permit': 17, 'permissive': 66}
    assert len(policy.restricted) == 99 and not policy.overrides
    assert all(row['access'] for row in policy.restricted.values())


@pytest.mark.parametrize('damage', ['duplicate', 'missing', 'unknown', 'invalid', 'absent'])
def test_bad_access_table_fails_closed(access_dataset, damage):
    directory, spatial, rows = access_dataset
    table = directory / TABLE
    if damage == 'duplicate':
        write_table(table, rows + rows[:1])
    elif damage == 'missing':
        write_table(table, rows[:-1])
    elif damage == 'unknown':
        write_table(table, rows + [{**rows[0], 'road_id': 'MISSING'}])
    elif damage == 'invalid':
        table.write_text('road_id,access\nSIM-R01,permit', encoding='utf-8')
    else:
        table.unlink()
        spatial['campus']['campus_id'] = 'SEU-SPL-01'
    with pytest.raises(CampusDataError, match='Cannot load'):
        load_access(directory, spatial)


def test_unknown_value_and_documented_override(access_dataset):
    directory, spatial, rows = access_dataset
    rows[1]['access'] = 'unrecognized'
    write_table(directory / TABLE, rows)
    assert rows[1]['road_id'] in load_access(directory, spatial).restricted
    file = directory / OVERRIDES
    file.write_text('{"MISSING":{"reason":"exercise","source":"test"}}')
    with pytest.raises(CampusDataError, match='Invalid access exception'):
        load_access(directory, spatial)
    file.write_text('{"SIM-R01":{"reason":"exercise","source":"test"}}')
    policy = load_access(directory, spatial)
    assert 'SIM-R01' not in policy.restricted and policy.overrides['SIM-R01']['source'] == 'test'


def verify_access_workflow(client, directory):
    root, body = start(client)
    original = client.get(root + '/state').json()
    assert original['state_version'] == 0 and not client.get(root + '/history').json()['changes']
    assert next(r for r in original['roads'] if r['road_id'] == 'SIM-R01')['source'] == 'hazard'
    early = client.post(root + '/timeline', json={'state_version': 0, 'time_min': 0}).json()
    assert early['state_version'] == 1
    road = next(r for r in early['roads'] if r['road_id'] == 'SIM-R01')
    assert road['status'] == 'closed' and road['source'] == 'baseline'
    assert any(r['status'] == 'open' for r in early['roads'] if r['road_id'] != 'SIM-R01')
    body.update(state_version=1, vehicles=body['vehicles'][:1], events=body['events'][:1])
    dispatch = client.post('/api/v1/dispatch', json=body)
    assert dispatch.status_code == 200, dispatch.text
    assert dispatch.json()['result']['assignments'][0]['road_ids'] == ['SIM-R13', 'SIM-R15']
    result, records = explanation(client, root, 0)
    assert records[0]['closure_sources']['SIM-R01'] == ['access']
    assert records[0]['access_restrictions']['SIM-R01']['access'] == 'permit'
    assert '演练权限策略' in result['summary']
    close = client.post(root + '/roads/SIM-R01/close', json={'state_version': 1}).json()
    assert close['state_version'] == 2 and close['manual_closed']
    late = client.post(root + '/timeline', json={'state_version': 2, 'time_min': 60}).json()
    assert late['state_version'] == 3
    assert client.post('/api/v1/dispatch', json={**body, 'state_version': 3}).status_code == 200
    assert set(explanation(client, root, 1)[1][0]['closure_sources']['SIM-R01']) == {'access', 'manual', 'hazard'}
    opened = client.post(root + '/roads/SIM-R01/open', json={'state_version': 3}).json()
    assert opened['road']['status'] == 'closed' and opened['road']['source'] == 'hazard'
    start_again = client.post(root + '/timeline', json={'state_version': 4, 'time_min': 0}).json()
    assert next(r for r in start_again['roads'] if r['road_id'] == 'SIM-R01')['source'] == 'baseline'
    (directory / OVERRIDES).write_text(json.dumps({'SIM-R01': {'reason': 'Independent exercise',
                                                               'source': 'Synthetic test'}}))
    other, _ = start(client)
    next_run = client.post(other + '/timeline', json={'state_version': 0, 'time_min': 0}).json()
    assert next(r for r in next_run['roads'] if r['road_id'] == 'SIM-R01')['status'] == 'open'
    assert not client.get(other + '/history').json()['changes']
    assert explanation(client, root, 0) == (result, records)


def test_access_dispatch_layers_and_frozen_evidence(access_dataset, monkeypatch):
    directory, _, _ = access_dataset
    monkeypatch.setenv('CITYRESCUE_DATA_DIR', str(directory))
    with TestClient(create_configured_app()) as client:
        verify_access_workflow(client, directory)
