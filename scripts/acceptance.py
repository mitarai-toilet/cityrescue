"""Run explicit acceptance scopes with reusable existing tests and isolated services."""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
from uuid import uuid4

from scripts.delivery import ROOT


def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def available_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def execute(output, summary, label, command, *, expected=0, env=None, timeout=180):
    print(label, flush=True)
    entry = {'step': label, 'command': subprocess.list2cmdline(command), 'started': now()}
    summary['steps'].append(entry)
    log = output / f'{label}.log'
    try:
        with log.open('wb') as stream:
            result = subprocess.run(command, cwd=ROOT, env=env, stdout=stream,
                                    stderr=subprocess.STDOUT, timeout=timeout)
        entry['exit_code'] = result.returncode
        entry['status'] = 'PASS' if result.returncode == expected else 'FAIL'
        if label == 'pytest':
            output_text = log.read_text(encoding='utf-8', errors='replace')
            entry['counts'] = {key: sum(map(int, re.findall(rf'(\d+) {key}\b', output_text.splitlines()[-1])))
                               for key in ('passed', 'failed', 'skipped')}
        if entry['status'] == 'FAIL':
            raise RuntimeError(f'{label} failed, see {log}')
    except (OSError, subprocess.SubprocessError):
        entry['status'] = 'FAIL'
        raise
    finally:
        entry['finished'] = now()
    return log


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scope', choices=('All', 'Formal', 'Demo', 'Build'), default='All')
    args = parser.parse_args()
    output = ROOT / '.cityrescue' / 'acceptance' / (datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid4().hex[:8])
    output.mkdir(parents=True)
    print(f'Acceptance evidence: {output}', flush=True)
    summary = {'started': now(), 'scope': args.scope, 'steps': [], 'instances': []}
    summary['commit'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    summary['tracked_worktree_dirty'] = bool(subprocess.check_output(
        ['git', 'status', '--porcelain', '--untracked-files=no'], cwd=ROOT, text=True).strip())
    shell = shutil.which('pwsh') or shutil.which('powershell')
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
    env.pop('CITYRESCUE_DATA_DIR', None)

    def step(label, command, **kwargs):
        return execute(output, summary, label, command, env=env, **kwargs)

    back, front = available_port(), available_port()
    while front == back:
        front = available_port()
    ports = ['-BackendPort', str(back), '-FrontendPort', str(front)]
    runtime = ['-RuntimeDir', str(output / 'services')]

    def ps(script, *arguments):
        return [shell, '-NoProfile', '-File', f'scripts/{script}.ps1', *arguments]

    def cycle(label, mode, operation):
        script = 'start' if mode == 'formal' else 'start_demo'
        try:
            log = step(label + '-start', ps(script, '-NoBrowser', *ports, *runtime))
            ready = json.loads(log.read_text(encoding='utf-8-sig').splitlines()[-1])
            config = json.loads((Path(ready['logs']) / 'preflight.json').read_text(encoding='utf-8'))
            summary['instances'].append({**ready, 'data_dir': config['directory'], 'cycle': label})
            operation(ready)
        finally:
            step(label + '-stop', ps('stop', *runtime))

    def browser(ready, mode):
        step(mode + '-edge', ['node', 'scripts/acceptance_edge.cjs', ready['frontend'], str(output), mode])

    def http(ready, label, *, full=False):
        step(label, [sys.executable, '-m', 'scripts.acceptance_http', ready['backend'],
                     str(output / f'{label}.json'), 'full' if full else ready['campus_id']])

    try:
        if args.scope in ('All', 'Build'):
            step('pytest', [sys.executable, '-m', 'pytest', '-q', 'tests', 'member_c'])
            step('vite-build', ['node', 'frontend/node_modules/typescript/bin/tsc', '--noEmit', '-p', 'frontend'])
            step('vite-bundle', ['node', 'frontend/node_modules/vite/bin/vite.js', 'build', 'frontend'])
        if args.scope in ('All', 'Formal'):
            step('formal-preflight', ps('preflight', *ports))
            step('missing-config-rejected', ps('start', '-NoBrowser', *ports, *runtime,
                 '-DataDir', str(output / 'missing-configuration')), expected=2)
            with socket.socket() as other:
                other.bind(('127.0.0.1', back))
                other.listen()
                step('occupied-port-rejected', ps('start', '-NoBrowser', *ports, *runtime), expected=1)
                with socket.create_connection(('127.0.0.1', back), timeout=2):
                    pass
            (output / 'services' / 'active').write_text('stale-record', encoding='ascii')

            def full(ready):
                step('duplicate-start-rejected', ps('start', '-NoBrowser', *ports, *runtime), expected=1)
                http(ready, 'formal-http', full=True)
                browser(ready, 'formal')

            cycle('formal-1', 'formal', full)
            cycle('formal-2', 'formal', lambda ready: (http(ready, 'restart-http'), browser(ready, 'restart')))
            cycle('formal-3', 'formal', lambda ready: http(ready, 'third-http'))
            step('repeat-stop', ps('stop', *runtime))
        if args.scope in ('All', 'Demo'):
            cycle('demo', 'demo', lambda ready: (http(ready, 'demo-http'), browser(ready, 'demo')))
        summary['status'] = 'PASS'
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        summary['status'] = 'FAIL'
        print(str(exc), file=sys.stderr)
    finally:
        summary['finished'] = now()
        (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    return 0 if summary['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
