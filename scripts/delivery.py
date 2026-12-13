"""Windows lifecycle for the local Cityrescue demo services."""

import argparse
from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as wt
import json
import msvcrt
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from uuid import uuid4

import httpx

from scripts.preflight import preflight

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
FRONTEND = ROOT / 'frontend'
VITE = FRONTEND / 'node_modules/vite/bin/vite.js'


class DeliveryError(RuntimeError):
    pass


class BasicLimits(ct.Structure):
    _fields_ = [('process_time', ct.c_longlong), ('job_time', ct.c_longlong),
                ('flags', wt.DWORD), ('working_min', ct.c_size_t), ('working_max', ct.c_size_t),
                ('process_limit', wt.DWORD), ('affinity', ct.c_size_t),
                ('priority', wt.DWORD), ('scheduling', wt.DWORD)]


class JobLimits(ct.Structure):
    _fields_ = [('basic', BasicLimits), ('io', ct.c_ulonglong * 6),
                ('memory', ct.c_size_t * 4)]


@contextmanager
def service_job():
    """Kernel-owned process tree, closed automatically if the supervisor dies."""
    kernel = ct.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ct.c_void_p, wt.LPCWSTR]
    kernel.CreateJobObjectW.restype = wt.HANDLE
    kernel.SetInformationJobObject.argtypes = [wt.HANDLE, ct.c_int, ct.c_void_p, wt.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
    kernel.GetCurrentProcess.restype = wt.HANDLE
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ct.WinError(ct.get_last_error())
    assigned = False
    try:
        limits = JobLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(job, 9, ct.byref(limits), ct.sizeof(limits)):
            raise ct.WinError(ct.get_last_error())

        # Assign before starting either program so the venv launcher and all
        # descendants inherit the job from their first instruction.
        if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
            raise ct.WinError(ct.get_last_error())
        assigned = True
        yield
    finally:
        # The supervisor's process teardown closes the handle after it writes
        # its final status. Closing it here would terminate the supervisor.
        if not assigned:
            kernel.CloseHandle(job)


@contextmanager
def exclusive(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as stream:
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise DeliveryError('Another Cityrescue operation holds ' + path.name) from exc
        yield


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(.2)
        return sock.connect_ex(('127.0.0.1', port)) == 0


def validate_environment(back, front):
    if back == front or not all(1 <= port <= 65535 for port in (back, front)):
        raise DeliveryError('Choose two distinct ports between 1 and 65535')
    for port in (back, front):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                probe.bind(('127.0.0.1', port))
            except OSError as exc:
                raise DeliveryError(f'Port {port} is unavailable') from exc
    if sys.version_info < (3, 11) or sys.prefix == sys.base_prefix:
        raise DeliveryError('Use the project .venv with Python 3.11 or newer')
    node = shutil.which('node')
    if not node or not shutil.which('npm.cmd'):
        raise DeliveryError('Install Node.js and npm and add them to PATH')
    version = subprocess.check_output([node, '--version'], text=True, timeout=10).strip()
    major, minor, *_ = map(int, version.lstrip('v').split('.'))
    if not (major == 20 and minor >= 19 or (major, minor) >= (22, 12)):
        raise DeliveryError(f'Node.js {version} is incompatible with Vite (use 20.19+ or 22.12+)')
    if not VITE.is_file():
        raise DeliveryError('Run npm ci in frontend')
    try:
        subprocess.run([node, '--input-type=module', '-e',
                        "import { existsSync } from 'node:fs'; "
                        "for (const id of ['react','react-dom','maplibre-gl','vite']) "
                        "if (!existsSync(new URL(import.meta.resolve(id)))) throw Error(id + ' missing')"],
                       cwd=FRONTEND, check=True, timeout=15)
        subprocess.run([sys.executable, '-c', 'import backend.configured_app'], cwd=ROOT, check=True, timeout=15)
    except subprocess.CalledProcessError as exc:
        raise DeliveryError('Runtime dependencies are incomplete. Install requirements.txt and run npm ci in frontend.') from exc
    return node


def data_for(args):
    return Path(args.data_dir or (DATA / ('campuses/seu_sipailou' if args.mode == 'formal'
                                        else 'fixtures/synthetic_campus'))).resolve()


def check(args):
    node = validate_environment(args.backend_port, args.frontend_port)
    report = preflight(data_for(args))
    expected = 'SEU-SPL-01' if args.mode == 'formal' else 'SIM-CAMPUS-01'
    if report['campus_id'] and report['campus_id'] != expected:
        report['status'], report['ready'] = 'FAIL', False
        report['errors']['mode'] = f'Expected campus {expected}'
    report['mode'] = args.mode
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return node, report


def write_json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def wait_ready(client, url, predicate, process, cancel, deadline):
    while time.monotonic() < deadline and not cancel.exists():
        if process.poll() is not None:
            raise DeliveryError(f'Service exited ({process.returncode}) during startup at {url}')
        try:
            response = client.get(url)
            if response.is_success and predicate(response):
                return response
        except (httpx.TransportError, ValueError):
            pass
        time.sleep(.15)
    raise DeliveryError(f'Service readiness deadline or cancellation at {url}')


def supervise(directory, token):
    attempt = directory / token
    config = json.loads((attempt / 'launch.json').read_text(encoding='utf-8'))
    back, front = config['backend_port'], config['frontend_port']
    backend, frontend = (f'http://127.0.0.1:{port}' for port in (back, front))
    env = {**os.environ, 'CITYRESCUE_DATA_DIR': config['data_dir'], 'CITYRESCUE_API_URL': backend}
    env.pop('VITE_CITYRESCUE_MODE', None)
    env.pop('VITE_API_BASE_URL', None)
    processes = []
    cancel = attempt / 'stop'
    try:
        with exclusive(directory / 'service.lock'), service_job():
            try:
                commands = [
                    ([sys.executable, '-u', '-m', 'uvicorn', 'backend.configured_app:create_configured_app',
                      '--factory', '--host', '127.0.0.1', '--port', str(back)], ROOT, 'backend'),
                    ([config['node'], str(VITE), '--host', '127.0.0.1', '--strictPort', '--port', str(front)],
                     FRONTEND, 'frontend'),
                ]
                for command, cwd, name in commands:
                    with (attempt / f'{name}.log').open('wb') as log:
                        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT)
                    processes.append(process)
                deadline = time.monotonic() + config['timeout']
                with httpx.Client(timeout=2, trust_env=False) as client:
                    wait_ready(client, backend + '/health', lambda r: r.json()['status'] == 'ok', processes[0], cancel, deadline)
                    campus = lambda r: r.json()['campus_id'] == config['campus_id']
                    campus_response = wait_ready(client, backend + '/api/v1/campus', campus, processes[0], cancel, deadline)
                    wait_ready(client, frontend, lambda r: '<html' in r.text.lower(), processes[1], cancel, deadline)
                    wait_ready(client, frontend + '/api/v1/campus', campus, processes[1], cancel, deadline)
                write_json(attempt / 'ready.json', {'backend': backend, 'frontend': frontend,
                           'campus_id': config['campus_id'], 'mode': config['mode'],
                           'campus': campus_response.json(),
                           'service_pids': [p.pid for p in processes],
                           'startup_seconds': round(time.monotonic() - (deadline - config['timeout']), 3)})
                while not cancel.exists() and all(p.poll() is None for p in processes):
                    time.sleep(.15)
                if not cancel.exists():
                    raise DeliveryError('A service exited unexpectedly; see the service logs')
            finally:
                # Popen owns process handles. The job additionally covers any descendants.
                for process in reversed(processes):
                    if process.poll() is None:
                        process.terminate()
                for process in processes:
                    process.wait(timeout=5)
    except (DeliveryError, OSError, subprocess.SubprocessError) as exc:
        write_json(attempt / 'failed.json', {'error': str(exc)})
        return 1
    finally:
        write_json(attempt / 'stopped.json', {'service_pids': [p.pid for p in processes]})
    return 0


def active_attempt(directory):
    marker = directory / 'active'
    if not marker.exists():
        return None
    token = marker.read_text(encoding='ascii').strip()
    if len(token) == 32 and all(letter in '0123456789abcdef' for letter in token):
        return directory / token
    return None


def service_alive(directory):
    try:
        with exclusive(directory / 'service.lock'):
            return False
    except DeliveryError:
        return True


def start(args):
    directory = args.runtime_dir.resolve()
    with exclusive(directory / 'operation.lock'):
        if service_alive(directory):
            raise DeliveryError('Cityrescue is already running in this runtime directory')
        (directory / 'active').unlink(missing_ok=True)
        node, report = check(args)
        if not report['ready']:
            return 2 if report['status'] == 'BLOCKED' else 1
        token = uuid4().hex
        attempt = directory / token
        attempt.mkdir()
        config = {'node': node, 'data_dir': report['directory'], 'mode': args.mode,
                  'campus_id': report['campus_id'], 'backend_port': args.backend_port,
                  'frontend_port': args.frontend_port, 'timeout': args.timeout}
        write_json(attempt / 'launch.json', config)
        write_json(attempt / 'preflight.json', report)
        with (attempt / 'supervisor.log').open('wb') as log:
            proc = subprocess.Popen([sys.executable, '-m', 'scripts.delivery', 'supervise', str(directory), token],
                                    cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        (directory / 'active').write_text(token, encoding='ascii')
        deadline = time.monotonic() + args.timeout + 3
        while time.monotonic() < deadline and proc.poll() is None:
            if (attempt / 'ready.json').exists():
                ready = json.loads((attempt / 'ready.json').read_text(encoding='utf-8'))
                print(json.dumps({**ready, 'logs': str(attempt)}, ensure_ascii=False), flush=True)
                return 0
            time.sleep(.1)
        (attempt / 'stop').touch()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)
        (directory / 'active').unlink(missing_ok=True)
        detail = attempt / 'failed.json'
        raise DeliveryError(f'Startup failed. Logs: {attempt}. ' +
                            (json.loads(detail.read_text(encoding='utf-8'))['error'] if detail.exists() else ''))


def stop(directory):
    directory = directory.resolve()
    with exclusive(directory / 'operation.lock'):
        attempt = active_attempt(directory)
        was_alive = service_alive(directory)
        if was_alive:
            if attempt is None or not (attempt / 'launch.json').exists():
                raise DeliveryError('Live supervisor without a valid control record')
            (attempt / 'stop').touch()
            deadline = time.monotonic() + 12
            while service_alive(directory) and time.monotonic() < deadline:
                time.sleep(.15)
            if service_alive(directory):
                raise DeliveryError(f'Services did not stop; see {attempt}')
        (directory / 'active').unlink(missing_ok=True)
        if was_alive:
            launch = json.loads((attempt / 'launch.json').read_text(encoding='utf-8'))
            ports = launch['backend_port'], launch['frontend_port']
            deadline = time.monotonic() + 5
            while any(map(listening, ports)) and time.monotonic() < deadline:
                time.sleep(.15)
            if any(map(listening, ports)):
                raise DeliveryError('Ports still have listeners after the project supervisor stopped')
        print('Cityrescue services stopped (or already stopped).')
    return 0


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('start', 'preflight', 'stop'):
        command = sub.add_parser(action)
        command.add_argument('--runtime-dir', type=Path, default=ROOT / '.cityrescue/services')
        if action != 'stop':
            command.add_argument('--mode', choices=('formal', 'demo'), default='formal')
            command.add_argument('--data-dir', type=Path)
            command.add_argument('--backend-port', type=int, default=8000)
            command.add_argument('--frontend-port', type=int, default=5173)
            command.add_argument('--timeout', type=int, default=35)
    daemon = sub.add_parser('supervise')
    daemon.add_argument('runtime_dir', type=Path)
    daemon.add_argument('token')
    args = parser.parse_args()
    try:
        if args.action == 'supervise':
            return supervise(args.runtime_dir, args.token)
        if args.action == 'start':
            return start(args)
        if args.action == 'stop':
            return stop(args.runtime_dir)
        _, report = check(args)
        return {'PASS': 0, 'WARNING': 0, 'BLOCKED': 2, 'FAIL': 1}[report['status']]
    except (DeliveryError, OSError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
