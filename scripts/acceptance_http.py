"""Verify real service responses using the existing Sipailou integration checks."""

import json
from pathlib import Path
import sys

import httpx


def main():
    url, output, scope = sys.argv[1:]
    timings = []

    def record(response):
        response.read()
        timings.append({'method': response.request.method, 'path': response.request.url.path,
                        'status': response.status_code, 'ms': response.elapsed.total_seconds() * 1000})

    with httpx.Client(base_url=url, trust_env=False, timeout=12, event_hooks={'response': [record]}) as client:
        assert client.get('/health').raise_for_status().json()['status'] == 'ok'
        if scope == 'full':
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
            from test_sipailou_exercise import verify_exercise

            result = verify_exercise(client)
            inputs = client.get('/api/v1/campus/dispatch-inputs').raise_for_status().json()
            created = client.post('/api/v1/simulation/runs', json={'scenario_id': 'SEU-SPL-FLOOD-01'})
            run = created.raise_for_status().json()
            invalid = client.post('/api/v1/dispatch', json={'run_id': run['run_id'],
                'state_version': run['state_version'], 'events': inputs['events'],
                'vehicles': [{**inputs['vehicles'][0], 'node_id': 'UNKNOWN-NODE'}]})
            assert invalid.status_code == 422
        else:
            campus = client.get('/api/v1/campus').raise_for_status().json()
            assert campus['campus_id'] == scope
            scenario = next(s for s in client.get('/api/v1/scenarios').raise_for_status().json()
                            if s['hazard_type'] == 'flood')
            response = client.post('/api/v1/simulation/runs', json={'scenario_id': scenario['scenario_id']})
            assert response.status_code == 201
            result = response.json()
            assert result['mode'] == 'simulation' and result['state_version'] == 0
    Path(output).write_text(json.dumps({'result': result, 'requests': timings}, ensure_ascii=False, indent=2),
                            encoding='utf-8')


if __name__ == '__main__':
    main()
