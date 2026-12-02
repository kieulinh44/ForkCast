"""Foreground, temporary class-demo supervisor (macOS/Linux; POSIX only).

Never prints the access code or child output. The normal port-8014 app is untouched.
"""
from pathlib import Path
import hashlib
import json
import os
import secrets
import tempfile
import re
import sys
import shutil
import socket
import time
import queue
import threading
import fcntl
import signal
import stat
import subprocess
from contextlib import contextmanager
import ssl
import http.client
import ipaddress
import base64

import certifi
import httpx


def bounded_health_get(client, url, **options):
    with client.stream('GET', url, **options) as response:
        content = bytearray()
        for chunk in response.iter_bytes(chunk_size=4096):
            content.extend(chunk)
            if len(content) > 65536:
                raise ValueError('Oversized demo health response')
        return httpx.Response(response.status_code, headers=response.headers, content=bytes(content))


def public_ready(url, code):
    validate_url(url)
    # Never inherit proxy settings, disable verification, or follow redirects
    # carrying the demo code. certifi avoids a broken system-Python CA store.
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        with httpx.Client(verify=context, trust_env=False, follow_redirects=False, timeout=3) as client:
            denied = bounded_health_get(client, url + '/api/health')
            if denied.status_code in {502, 503, 504, 530}:
                return False
            if denied.status_code != 401 or not denied.headers.get('www-authenticate', '').lower().startswith('basic'):
                raise DemoError('Public demo gate did not reject unauthenticated access.')
            health = bounded_health_get(client, url + '/api/health', auth=('demo', code))
            if health.status_code != 200:
                return False
            value = health.json()
            return isinstance(value, dict) and value.get('ok') is True and isinstance(value.get('database'), dict) and value['database'].get('ok') is True
    except httpx.ConnectError:
        return pinned_public_ready(url, code)
    except (httpx.RequestError, ValueError):
        return False


def resolve_public_ipv4(hostname):
    validate_url('https://' + hostname)
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        with httpx.stream('GET', 'https://cloudflare-dns.com/dns-query',
                          params={'name': hostname, 'type': 'A'}, headers={'Accept': 'application/dns-json'},
                          verify=context, trust_env=False, follow_redirects=False, timeout=3) as response:
            if response.status_code != 200:
                return []
            content = bytearray()
            for chunk in response.iter_bytes(chunk_size=4096):
                content.extend(chunk)
                if len(content) > 65536:
                    return []
            value = json.loads(content)
        if not isinstance(value, dict) or value.get('Status') != 0:
            return []
        addresses = []
        for answer in value.get('Answer', []):
            if not isinstance(answer, dict) or answer.get('type') != 1:
                continue
            name = answer.get('name')
            if not isinstance(name, str) or name.rstrip('.') != hostname:
                continue
            address = ipaddress.ip_address(answer.get('data', ''))
            if address.version == 4 and address.is_global and not address.is_multicast and not address.is_reserved:
                addresses.append(str(address))
        return list(dict.fromkeys(addresses))[:2]
    except (httpx.RequestError, ValueError, TypeError):
        return []


def pinned_public_ready(url, code):
    """Resolver fallback only: keep original HTTPS Host, SNI and cert checking.

    No global DNS changes, proxies, redirects or credentials sent to DNS.
    """
    hostname = validate_url(url)
    context = ssl.create_default_context(cafile=certifi.where())
    for address in resolve_public_ipv4(hostname):
        connection = http.client.HTTPSConnection(hostname, timeout=3, context=context)
        # HTTPSConnection still performs its own TLS wrap with server_hostname
        # set to hostname. Override only the underlying TCP destination.
        connection._create_connection = lambda *a, address=address, **k: socket.create_connection((address, 443), timeout=3)
        try:
            connection.request('GET', '/api/health', headers={})
            denied = connection.getresponse()
            denied.read(65537)
            if denied.status in {502, 503, 504, 530}:
                continue
            if denied.status != 401 or not denied.getheader('www-authenticate', '').lower().startswith('basic'):
                raise DemoError('Public demo gate did not reject unauthenticated access.')
            authorization = base64.b64encode(('demo:' + code).encode()).decode('ascii')
            connection.request('GET', '/api/health', headers={'Authorization': 'Basic ' + authorization})
            health = connection.getresponse()
            content = health.read(65537)
            if health.status != 200 or len(content) > 65536:
                continue
            value = json.loads(content)
            if isinstance(value, dict) and value.get('ok') is True and isinstance(value.get('database'), dict) and value['database'].get('ok') is True:
                return True
        except (OSError, http.client.HTTPException, ValueError):
            continue
        finally:
            connection.close()
    return False



def lock_file(directory):
    fd = os.open(directory / 'supervisor.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    metadata = os.fstat(fd)
    if metadata.st_uid != os.getuid() or not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
        os.close(fd)
        raise DemoError('Unsafe demo lock file.')
    os.fchmod(fd, 0o600)
    return os.fdopen(fd, 'r+')


@contextmanager
def run_lock(directory):
    # Never unlink: replacing a locked inode would admit a second supervisor.
    with lock_file(directory) as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DemoError('A demo supervisor is already running in this directory.') from None
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def lock_is_held(directory):
    with lock_file(directory) as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(stream, fcntl.LOCK_UN)
        return False


def process_identity(pid):
    try:
        result = subprocess.run(['ps', '-ww', '-p', str(pid), '-o', 'uid=', '-o', 'lstart=', '-o', 'command='],
                                capture_output=True, text=True, timeout=3, check=True)
        fields = result.stdout.strip().split(None, 6)
        if len(fields) != 7:
            return None
        return {'uid': int(fields[0]), 'started': ' '.join(fields[1:6]), 'command': fields[6]}
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def read_running(directory):
    try:
        if not lock_is_held(directory):
            return None
        path = directory / 'run.json'
        metadata = path.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
            return None
        if metadata.st_size > 16384:
            return None
        record = json.loads(path.read_text())
        pid = record['pid']
        identity = record['identity']
        if type(pid) is not int or pid <= 1 or identity['uid'] != os.getuid():
            return None
        if identity != process_identity(pid):
            return None
        # The exact live command/start/owner must match our private record.
        import shlex
        command = shlex.split(identity['command'])
        if not command or not re.fullmatch(r'(?:python|Python)(?:\d+(?:\.\d+)*)?', Path(command[0]).name):
            return None
        index = 1
        while index < len(command) and command[index].startswith('-'):
            option = command[index]
            if option == '--':
                index += 1
                break
            if option in {'-W', '-X'}:
                index += 2
                continue
            if option.startswith(('-W', '-X')) or re.fullmatch(r'-[bBdEhiIOPqRsSuvVx]+', option):
                index += 1
                continue
            # In particular, -c/-m (including combined flags) are not scripts.
            return None
        if index + 1 >= len(command) or command[index + 1] != 'start':
            return None
        cwd = Path(record.get('cwd', ROOT))
        if not cwd.is_absolute() or (cwd / command[index]).resolve() != Path(__file__).resolve():
            return None
        if record.get('url'):
            validate_url(record['url'])
        return record if lock_is_held(directory) else None
    except (OSError, ValueError, KeyError, TypeError, DemoError):
        return None


def read_shutdown(directory):
    """Read only the private, bounded shutdown receipt; never signal children."""
    try:
        path = directory / 'shutdown.json'
        metadata = path.lstat()
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid()
                or metadata.st_mode & 0o077 or metadata.st_size > 16384):
            return None
        value = json.loads(path.read_text())
        if (isinstance(value, dict) and isinstance(value.get('run_id'), str)
                and value.get('state') in {'closed', 'shutdown-unconfirmed'}):
            return value
    except (OSError, ValueError):
        pass
    return None


def stop_demo(directory):
    record = read_running(directory)
    if not record or record != read_running(directory):
        return False
    try:
        os.kill(record['pid'], signal.SIGTERM)
    except ProcessLookupError:
        return False
    return True


def validate_url(url):
    match = re.fullmatch(r'https://([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)\.trycloudflare\.com', url)
    if not match or match[1] in {'api', 'www'}:
        raise DemoError('Invalid assigned Quick Tunnel URL.')
    return url.removeprefix('https://')


def checked_port(port):
    if not 1 <= port <= 65535 or port == 8014:
        raise DemoError('Use an unused demo port other than 8014 (1–65535).')
    return port


def tunnel_command(binary, config, port):
    return [str(binary), 'tunnel', '--config', str(config), '--no-autoupdate',
            '--url', f'http://127.0.0.1:{checked_port(port)}', '--protocol', 'http2',
            '--metrics', '127.0.0.1:0']


def backend_command(port):
    return [sys.executable, '-m', 'uvicorn', 'backend.demo:create_demo_app', '--factory',
            '--host', '127.0.0.1', '--port', str(checked_port(port)), '--workers', '1',
            '--proxy-headers', '--forwarded-allow-ips', '127.0.0.1', '--no-access-log']

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = Path.home() / '.local/share/forkcast/demo'
DEFAULT_BINARY = Path.home() / '.local/share/forkcast/tools/cloudflared'


class DemoError(Exception):
    """Safe-to-display launcher failure (never includes child output/secrets)."""


def data_path(directory):
    directory = Path(directory).expanduser().absolute()
    if directory.is_symlink():
        raise DemoError('Demo directory must not be a symlink.')
    resolved = directory.resolve()
    if resolved == Path.home() or resolved in ROOT.parents or resolved == ROOT or ROOT in resolved.parents:
        raise DemoError('Use a dedicated demo directory outside the repository.')
    return resolved


def private_directory(directory):
    directory = data_path(directory)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if directory.stat().st_uid != os.getuid():
        raise DemoError('Demo directory must belong to this user.')
    directory.chmod(0o700)
    return directory


def private_json(path, value):
    fd, temporary = tempfile.mkstemp(prefix='.demo-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def write_access(directory, url):
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # confusion-free for phone entry (no 0/O/1/I)
    code = ''.join(secrets.choice(alphabet) for _ in range(8))
    private_json(directory / 'access.json', {'url': url, 'username': 'demo', 'access_code': code})
    digest = hashlib.sha256(('forkcast-demo-access-v1:' + code).encode()).hexdigest()
    return code, digest


def find_cloudflared(supplied):
    candidate = Path(supplied).expanduser() if supplied else DEFAULT_BINARY
    if not supplied and not candidate.is_file():
        candidate = Path(shutil.which('cloudflared') or '/nonexistent/cloudflared')
    if not candidate.is_file() or not os.access(candidate, os.X_OK):
        raise DemoError('cloudflared executable not found; supply --cloudflared PATH.')
    return str(candidate.resolve())


def ensure_port_available(port):
    """Reserve loopback until uvicorn inherits the socket; no exposure race."""
    checked_port(port)
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # Permit restart after owned connections enter TIME_WAIT, without
        # SO_REUSEPORT or sharing a live listener with another application.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(('127.0.0.1', port))
    except OSError:
        probe.close()
        raise DemoError('Demo port is busy or unavailable; choose another --port. No listener was stopped.') from None
    return probe


def discover_url(process, stopping):
    assigned = queue.Queue(maxsize=1)
    def drain():
        try:
            while True:
                line = process.stdout.readline(8193)
                if not line:
                    break
                for url in re.findall(r'https://[^\s|"<>]+', line):
                    try:
                        validate_url(url)
                    except DemoError:
                        continue
                    try:
                        assigned.put_nowait(url)
                    except queue.Full:
                        pass
        except (OSError, ValueError):
            pass
    # Continue draining after assignment so cloudflared cannot block on a full
    # pipe. Output is never persisted or forwarded to the terminal.
    threading.Thread(target=drain, daemon=True, name='demo-tunnel-output').start()
    deadline = time.monotonic() + 45
    while not stopping.is_set() and time.monotonic() < deadline:
        if process.poll() is not None:
            raise DemoError('Quick Tunnel exited before assigning a URL.')
        try:
            return assigned.get(timeout=0.1)
        except queue.Empty:
            pass
    raise DemoError('Quick Tunnel assignment interrupted or timed out (45 seconds).')


class Supervisor:
    def __init__(self, directory, port, cloudflared):
        self.directory = Path(directory)
        self.port = checked_port(port)
        self.cloudflared = cloudflared
        self.stopping = threading.Event()
        self.children = []
        self.listener = None
        self.run_id = secrets.token_hex(16)

    def spawn(self, command, **options):
        child = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                                 close_fds=True, **options)
        self.children.append(child)
        return child

    def check_children(self):
        if any(child.poll() is not None for child in self.children):
            raise DemoError('A demo child exited; the temporary demo has been stopped.')

    def cleanup(self):
        # Tunnel first: stop public traffic before gracefully closing the DB app.
        failed = False
        for child in self.children:
            reaped = False
            try:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait(timeout=2)
                reaped = True
            except ProcessLookupError:
                reaped = True
            except (OSError, subprocess.SubprocessError):
                failed = True
            finally:
                if reaped and child.stdout is not None:
                    child.stdout.close()
        if self.listener is not None:
            self.listener.close()
            self.listener = None
        for name in ('access.json', 'empty.yml'):
            (self.directory / name).unlink(missing_ok=True)
        receipt = {'run_id': self.run_id, 'state': 'shutdown-unconfirmed' if failed else 'closed'}
        # Persist proof of the owned Popen waits, not merely supervisor exit.
        # No child arguments, environment, output, credentials or orphan PIDs.
        private_json(self.directory / 'shutdown.json', receipt)
        if failed:
            private_json(self.directory / 'run.json', receipt)
            raise DemoError('Demo child shutdown is not confirmed; manual review required. No arbitrary PID was killed.')
        (self.directory / 'run.json').unlink(missing_ok=True)

    def run(self):
        self.directory = private_directory(self.directory)
        with run_lock(self.directory):
            receipt = read_shutdown(self.directory)
            if ((self.directory / 'run.json').exists()
                    or receipt and receipt['state'] == 'shutdown-unconfirmed'):
                raise DemoError('Previous demo shutdown is not confirmed; manual review required before restarting.')
            previous = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}
            try:
                for sig in previous:
                    signal.signal(sig, lambda signum, frame: self.stopping.set())
                self._run()
            finally:
                try:
                    self.cleanup()
                finally:
                    for sig, handler in previous.items():
                        signal.signal(sig, handler)

    def _run(self):
        self.listener = ensure_port_available(self.port)
        binary = find_cloudflared(self.cloudflared)
        identity = process_identity(os.getpid())
        if not identity:
            raise DemoError('Cannot establish supervisor process identity; not starting.')
        record = {'pid': os.getpid(), 'identity': identity, 'state': 'starting', 'url': None,
                  'run_id': self.run_id, 'cwd': os.getcwd()}
        private_json(self.directory / 'run.json', record)
        # Empty JSON is valid YAML and cannot inherit the user's tunnel config.
        private_json(self.directory / 'empty.yml', {})
        tunnel = self.spawn(tunnel_command(binary, self.directory / 'empty.yml', self.port),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        url = discover_url(tunnel, self.stopping)
        hostname = validate_url(url)
        if self.stopping.is_set():
            return
        code, digest = write_access(self.directory, url)
        env = dict(os.environ, FORKCAST_DEMO_HOST=hostname,
                   FORKCAST_DEMO_DATA_DIR=str(self.directory), FORKCAST_DEMO_ACCESS_HASH=digest)
        # Keep exclusive ownership from the initial port check through startup.
        # Only the gated uvicorn child inherits this already-bound socket.
        fd = self.listener.fileno()
        self.spawn(backend_command(self.port) + ['--fd', str(fd)], env=env, pass_fds=(fd,),
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.listener.close()
        self.listener = None
        awake = shutil.which('caffeinate') if sys.platform == 'darwin' else None
        if awake:
            self.spawn([awake, '-i', '-w', str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 90
        while not self.stopping.is_set():
            self.check_children()
            ready = public_ready(url, code)
            if time.monotonic() >= deadline:
                raise DemoError('Public HTTPS gate/health readiness timed out (90 seconds). Check network/DNS and try again.')
            if ready:
                break
            self.stopping.wait(0.5)
        if self.stopping.is_set():
            return
        record.update(state='ready', url=url)
        private_json(self.directory / 'run.json', record)
        print(f'Temporary demo: {url}\nPrivate access file: {self.directory / "access.json"}\n'
              'Keep this foreground process running. Ctrl+C or the stop command closes the demo.', flush=True)
        while not self.stopping.wait(0.2):
            self.check_children()


def main(argv=None):
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for action in ('start', 'status', 'stop'):
        command = commands.add_parser(action)
        command.add_argument('--data-dir', type=Path, default=DEFAULT_DATA,
                             help='Dedicated private demo directory outside the repo')
        if action == 'start':
            command.add_argument('--port', type=int, default=8018)
            command.add_argument('--cloudflared', help='Executable path; defaults to private tools install or PATH')
    args = parser.parse_args(argv)
    if os.name != 'posix':
        print('Demo supervisor supports macOS/Linux POSIX only; Windows is not supported.', file=sys.stderr)
        return 1
    directory = args.data_dir.expanduser().absolute()
    try:
        directory = data_path(directory)
        if args.command == 'start':
            Supervisor(directory, args.port, args.cloudflared).run()
            return 0
        if not directory.is_dir():
            print('No verified running demo.')
            return 0
        record = read_running(directory)
        receipt = read_shutdown(directory)
        if not record and ((directory / 'run.json').exists()
                           or receipt and receipt['state'] == 'shutdown-unconfirmed'):
            raise DemoError('Demo shutdown is not confirmed; manual review required. No process was signaled.')
        if args.command == 'status':
            if record:
                print(f'Demo state: {record["state"]}\nTemporary demo: {record.get("url") or "not ready"}\n'
                      f'Private access file: {directory / "access.json"}')
            else:
                print('No verified running demo. A stale record is never a reason to signal a PID.')
            return 0
        if not stop_demo(directory):
            print('No verified running demo. No process was signaled.')
            return 0
        deadline = time.monotonic() + 32
        while lock_is_held(directory) and time.monotonic() < deadline:
            time.sleep(0.1)
        if lock_is_held(directory):
            raise DemoError('Stop requested, but shutdown is not confirmed. Check the foreground supervisor; no arbitrary PID was killed.')
        receipt = read_shutdown(directory)
        if (not record or not record.get('run_id') or not receipt
                or receipt['run_id'] != record['run_id'] or receipt['state'] != 'closed'):
            raise DemoError('Supervisor exited, but owned-child shutdown is not confirmed; manual review required. No arbitrary PID was killed.')
        print('Demo stopped; temporary URL closed. Separate demo database preserved.')
        return 0
    except KeyboardInterrupt:
        return 130
    except DemoError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError):
        # Exception strings may contain private paths, command output or env.
        print('Demo operation failed (process/file permissions). Check installation and the dedicated data directory.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
