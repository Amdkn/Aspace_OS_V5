"""Monitor the owner's existing loopback AMF installation. Never replay user work."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import http.client
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

ROOT = Path.home() / '.aspace' / 'dc'
HERE = Path(__file__).resolve().parent
RUN = ROOT / 'run'
REPORT = RUN / 'amf-recovery.json'
PAUSE = RUN / 'amf-maintenance'
LOCAL = '127.0.0.1'
PYTHON = Path(sys.executable).with_name('pythonw.exe')
PORTS = dict(tools=54302, relay=54300, tunnel=54301)
COMMANDS = {
    k: [str(PYTHON), str(HERE / f'sovereign_dc_{k}.py'), '--host', LOCAL, '--port', str(PORTS[k])]
    for k in ('tools', 'relay')
}
COMMANDS['tunnel'] = [str(ROOT / 'bin/tunnel-client.exe'), 'run', '--config',
                      str(ROOT / 'openai-tunnel.yaml'), '--harpoon.allow-plaintext-http']
USER = psutil.Process().username()
LOG = logging.getLogger('amf')


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def request(port, path, method='GET'):
    conn = http.client.HTTPConnection(LOCAL, port, timeout=2)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        return resp.status, resp.read(2048)
    finally:
        conn.close()


def probe(name):
    port = PORTS[name]
    try:
        if name == 'tunnel':
            return request(port, '/readyz')[0] == 200
        status, raw = request(port, '/health')
        data = json.loads(raw)
        if status != 200 or not isinstance(data, dict) or data.get('ok') is not True:
            return False
        if data.get('service') != 'aspace-sovereign-dc-' + name:
            return False
        return name == 'tools' or (data.get('oauth_enabled') is True and
                                    request(port, '/mcp', 'POST')[0] == 401)
    except (OSError, ValueError, http.client.HTTPException):
        return False


def matches(name, args):
    return [os.path.normcase(x) for x in args] == [os.path.normcase(x) for x in COMMANDS[name]]


def owned(proc, name):
    try:
        return (proc.is_running() and proc.username() == USER and
                Path(proc.exe()) == Path(COMMANDS[name][0]) and matches(name, proc.cmdline()))
    except (psutil.Error, OSError):
        return False


def action(deps, present, healthy, conflict, age, misses):
    if conflict:
        return 'conflict'
    if healthy:
        return 'online'
    if not deps:
        return 'wait'
    if not present:
        return 'start'
    return 'recycle' if age >= 60 and misses >= 5 else 'probing'


@dataclass
class Service:
    retry: float = 0
    strikes: int = 0
    misses: int = 0
    good_since: float | None = None
    proc: object = None
    handle: object = None

    def failure(self, now):
        self.good_since = None
        self.misses = 0
        self.strikes = min(self.strikes + 1, 7)
        self.retry = now + min(2 ** self.strikes, 120)

    def success(self, now):
        self.misses = 0
        self.retry = 0
        if self.good_since is None:
            self.good_since = now
        if now - self.good_since >= 60:
            self.strikes = 0


def snapshot():
    """One listener snapshot. Never evict another process from a port."""
    procs = {k: [] for k in PORTS}
    cores = []
    for p in psutil.process_iter(['name']):
        if (p.info['name'] or '').lower() not in ('python.exe','pythonw.exe','tunnel-client.exe'):
            continue
        try:
            args = p.cmdline()
            if (len(args) == 2 and Path(args[1]) == ROOT / 'supervisor.py' and
                    p.username() == USER):
                cores.append(p)
            for k in PORTS:
                if matches(k, args) and owned(p, k):
                    procs[k].append(p)
        except (psutil.Error, OSError, ValueError):
            continue
    listeners = {}
    for c in psutil.net_connections(kind='tcp'):
        if c.status == psutil.CONN_LISTEN:
            listeners.setdefault(c.laddr.port, []).append((c.laddr.ip, c.pid))
    return procs, cores, listeners


def port_conflict(found, binds):
    return len(found) > 1 or bool(binds and (not found or binds != [(LOCAL, found[0].pid)]))


def unsafe_upstream(conflicts):
    # Never keep forwarding remote traffic to another program occupying the port.
    if 'tools' in conflicts:
        return {'relay', 'tunnel'}
    if 'relay' in conflicts:
        return {'tunnel'}
    return set()


def core_status(cores, listeners):
    try:
        m = json.loads((RUN / 'runtime.json').read_text(encoding='utf-8-sig'))
        if not cores:
            # On a stale manifest, never duplicate an orphaned native stack.
            if any((LOCAL, pid) in listeners.get(m['ports'].get('filesystem' if k == 'm0' else k), [])
                   for k, pid in m['pids'].items()):
                return 'orphan'
            return 'missing'
        if len(cores) != 1 or cores[0].pid != m['supervisor_pid']:
            return 'starting'
        ok = m['schema'] == 'aspace.dc.runtime.v1' and m['state'] == 'ONLINE'
        for k in ('gateway', 'filesystem', 'process', 'session', 'worker'):
            pid = m['pids']['m0' if k == 'filesystem' else k]
            ok = ok and (LOCAL, pid) in listeners.get(m['ports'][k], [])
        return 'online' if ok else 'starting'
    except (OSError, KeyError, ValueError, TypeError):
        return 'starting' if cores else 'missing'


def start_core():
    # Use the installed V3 control, including its singleton and dynamic port discovery.
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    result = subprocess.run([str(shell), '-NoProfile', '-NonInteractive', '-File',
                             str(ROOT / 'dc.ps1'), 'start', '-Root', str(ROOT)],
                            cwd=ROOT, timeout=85, creationflags=subprocess.CREATE_NO_WINDOW,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    LOG.info('core start returned %s', result.returncode)


def prerequisites():
    """Refuse first-time setup or implicit credential creation during recovery."""
    for rel, minimum in [('run/relay_token.txt',24), ('secrets/oauth_signing_key.txt',32),
                         ('data/relay_oauth.sqlite3',1), ('secrets/openai_tunnel_key.txt',1),
                         ('openai-tunnel.yaml',1), ('bin/tunnel-client.exe',1)]:
        path = ROOT / rel
        if not path.is_file() or path.stat().st_size < minimum:
            return False
    return True


def reconcile(name, svc, found, binds, deps, now, isolate=False):
    p = found[0] if len(found) == 1 else None
    conflict = port_conflict(found, binds)
    if svc.proc is not None and not svc.proc.is_running():
        code = svc.handle.poll() if svc.handle else None
        LOG.warning('%s exited pid=%s code=%s', name, svc.proc.pid, code)
        svc.proc = svc.handle = None
        svc.failure(now)
    if p and not conflict:
        svc.proc = p
    if isolate and not conflict:
        if p and owned(p, name):
            LOG.warning('%s isolated due to a downstream port conflict pid=%s', name, p.pid)
            p.terminate()
        return 'isolated'
    ok = bool(p and binds and not conflict and probe(name))
    if ok:
        svc.success(now)
    else:
        svc.good_since = None
        svc.misses += 1
    age = time.time() - p.create_time() if p else 0
    job = action(deps, bool(p), ok, conflict, age, svc.misses)
    if job in ('start', 'recycle') and now < svc.retry:
        return 'backoff'
    if job == 'start':
        try:
            svc.handle = subprocess.Popen(COMMANDS[name], cwd=HERE, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            svc.proc = psutil.Process(svc.handle.pid)
            svc.misses = 0
            LOG.info('%s started pid=%s', name, svc.proc.pid)
        except (psutil.Error, OSError) as exc:
            LOG.warning('%s start failed %s', name, type(exc).__name__)
            svc.failure(now)
            return 'failed'
    elif job == 'recycle':
        # psutil checks creation time to guard against PID reuse. Never stop V3.
        if not owned(p, name):
            return 'conflict'
        LOG.warning('%s unresponsive pid=%s', name, p.pid)
        p.terminate()
    return job


def monitor():
    services = {k: Service() for k in PORTS}
    core_retry = time.monotonic() + 45
    previous = None
    while True:
        now = time.monotonic()
        states, pids = {}, {}
        try:
            if PAUSE.exists():
                states['maintenance'] = 'paused'
                core_retry = now + 45
            elif not prerequisites():
                states['configuration'] = 'incomplete'
            else:
                procs, cores, listeners = snapshot()
                states['core'] = core_status(cores, listeners)
                if states['core'] == 'missing' and now >= core_retry:
                    core_retry = now + 120
                    start_core()
                if states['core'] == 'online':
                    core_retry = now + 15
                ready = states['core'] == 'online'
                blocked = unsafe_upstream({k for k, port in PORTS.items()
                                           if port_conflict(procs[k], listeners.get(port, []))})
                for name, svc in services.items():
                    deps = ready and (name != 'tunnel' or
                           (states['relay'] == states['tools'] == 'online'))
                    states[name] = reconcile(name, svc, procs[name],
                                             listeners.get(PORTS[name], []), deps, now, name in blocked)
                    if svc.proc is not None:
                        pids[name] = svc.proc.pid
        except Exception as exc:
            states['inspection'] = type(exc).__name__
        healthy = len(states) == 4 and all(s == 'online' for s in states.values())
        if states != previous:
            LOG.info('state %s', json.dumps(states, sort_keys=True))
            previous = states
        data = dict(at=stamp(), monitor=os.getpid(), states=states, pids=pids, local_ready=healthy)
        try:
            tmp = REPORT.with_suffix('.tmp')
            tmp.write_text(json.dumps(data), encoding='utf-8')
            tmp.replace(REPORT)
        except OSError as exc:
            LOG.warning('report %s', type(exc).__name__)
        time.sleep(12 if healthy else 5)


def main():
    import msvcrt
    RUN.mkdir(parents=True, exist_ok=True)
    with (RUN / 'amf-recovery.lock').open('a+b') as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return
        (ROOT / 'logs').mkdir(exist_ok=True)
        handler = RotatingFileHandler(ROOT / 'logs/amf-recovery.log', maxBytes=262144,
                                      backupCount=3, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
        LOG.setLevel(logging.INFO)
        LOG.addHandler(handler)
        LOG.info('monitor started pid=%s', os.getpid())
        monitor()


if __name__ == '__main__':
    main()
