"""Launcher tests: no real subprocesses, ports, tunnels or private config."""
import hashlib
import importlib.util
import json
import re
from pathlib import Path
import stat
from unittest.mock import Mock

import pytest

PATH = Path(__file__).resolve().parents[1] / 'scripts' / 'demo.py'


@pytest.fixture(autouse=True)
def forbid_real_external_operations(monkeypatch):
    import socket
    import subprocess
    def forbidden(*args, **kwargs):
        raise AssertionError('Launcher tests must not spawn children or use real network/ports')
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    monkeypatch.setattr(subprocess, 'run', forbidden)
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket.socket, 'bind', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)


def load():
    assert PATH.exists(), 'demo launcher is not implemented'
    spec = importlib.util.spec_from_file_location('demo_launcher', PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_credentials_are_private_random_and_domain_separated(tmp_path):
    demo = load()
    directory = tmp_path / 'demo'
    demo.private_directory(directory)
    code, digest = demo.write_access(directory, 'https://quiet-bird.trycloudflare.com')
    record = json.loads((directory / 'access.json').read_text())
    assert record == {'url': 'https://quiet-bird.trycloudflare.com', 'username': 'demo', 'access_code': code}
    assert len(code) == 8
    assert re.fullmatch(r'[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}', code)
    assert demo.write_access(directory, record['url'])[0] != code
    assert digest == hashlib.sha256(('forkcast-demo-access-v1:' + code).encode()).hexdigest()
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert stat.S_IMODE((directory / 'access.json').stat().st_mode) == 0o600


@pytest.mark.parametrize('url', [
    'https://api.trycloudflare.com', 'https://www.trycloudflare.com',
    'https://a.b.trycloudflare.com', 'http://a.trycloudflare.com',
    'https://a.trycloudflare.com:443', 'https://user@a.trycloudflare.com',
    'https://a.trycloudflare.com/', 'https://a.trycloudflare.com?x=y',
    'https://a.trycloudflare.com.evil.org', 'https://-a.trycloudflare.com',
])
def test_assignment_rejects_non_exact_tunnel_origins(url):
    demo = load()
    with pytest.raises(demo.DemoError):
        demo.validate_url(url)


def test_assignment_and_child_commands_bind_only_demo_port():
    demo = load()
    assert demo.validate_url('https://quiet-bird.trycloudflare.com') == 'quiet-bird.trycloudflare.com'
    command = demo.tunnel_command('/tools/cloudflared', Path('/private/empty.yml'), 8018)
    assert command == ['/tools/cloudflared', 'tunnel', '--config', '/private/empty.yml', '--no-autoupdate',
                       '--url', 'http://127.0.0.1:8018', '--protocol', 'http2', '--metrics', '127.0.0.1:0']
    command = demo.backend_command(8018)
    assert command[1:] == ['-m', 'uvicorn', 'backend.demo:create_demo_app', '--factory',
                           '--host', '127.0.0.1', '--port', '8018', '--workers', '1',
                           '--proxy-headers', '--forwarded-allow-ips', '127.0.0.1', '--no-access-log']
    for port in [0, -1, 8014, 65536]:
        with pytest.raises(demo.DemoError):
            demo.backend_command(port)


def test_directory_lock_blocks_concurrent_start_and_stale_pid_stop(tmp_path, monkeypatch):
    demo = load()
    directory = demo.private_directory(tmp_path / 'demo')
    with demo.run_lock(directory):
        with pytest.raises(demo.DemoError, match='already'):
            with demo.run_lock(directory):
                pytest.fail('second supervisor acquired lock')
        assert demo.lock_is_held(directory)
    assert not demo.lock_is_held(directory)
    demo.private_json(directory / 'run.json', {'pid': 1234})
    kill = Mock()
    monkeypatch.setattr(demo.os, 'kill', kill)
    assert demo.stop_demo(directory) is False
    kill.assert_not_called()


def test_stop_requires_same_owner_start_command_and_held_lock(tmp_path, monkeypatch):
    demo = load()
    directory = demo.private_directory(tmp_path / 'demo')
    identity = {'uid': demo.os.getuid(), 'started': 'Sun Nov 29 10:01:01 2026',
                'command': f'/python {PATH} start'}
    record = {'pid': 1234, 'identity': identity, 'url': 'https://quiet-bird.trycloudflare.com', 'state': 'ready'}
    demo.private_json(directory / 'run.json', record)
    kill = Mock()
    monkeypatch.setattr(demo.os, 'kill', kill)
    monkeypatch.setattr(demo, 'process_identity', lambda pid: identity.copy())
    with demo.run_lock(directory):
        assert demo.read_running(directory) == record
        assert demo.stop_demo(directory)
        kill.assert_called_once_with(1234, demo.signal.SIGTERM)
        kill.reset_mock()
        for field, value in [('uid', -1), ('started', 'different'), ('command', '/python unrelated.py')]:
            wrong = dict(identity, **{field: value})
            monkeypatch.setattr(demo, 'process_identity', lambda pid, wrong=wrong: wrong)
            assert demo.stop_demo(directory) is False
        kill.assert_not_called()


@pytest.mark.parametrize('invocation', [
    '.venv/bin/python ./scripts/demo.py start',
    'python -u scripts/demo.py start',
    'python -I -W ignore -X dev ./scripts/../scripts/demo.py start',
])
def test_running_accepts_canonical_script_with_interpreter_options(tmp_path, monkeypatch, invocation):
    demo = load()
    directory = demo.private_directory(tmp_path / 'demo')
    identity = {'uid': demo.os.getuid(), 'started': 'exact-start', 'command': invocation}
    record = {'pid': 1234, 'identity': identity, 'state': 'starting', 'url': None}
    demo.private_json(directory / 'run.json', record)
    monkeypatch.setattr(demo, 'process_identity', lambda pid: identity.copy())
    with demo.run_lock(directory):
        assert demo.read_running(directory) == record


@pytest.mark.parametrize('invocation', [
    'python -c scripts/demo.py start', 'python -m scripts/demo.py start',
    'python -c "exec(open(\'scripts/demo.py\').read())" scripts/demo.py start',
    'sh scripts/demo.py start', 'python unrelated.py scripts/demo.py start',
])
def test_running_rejects_non_script_execution(tmp_path, monkeypatch, invocation):
    demo = load()
    directory = demo.private_directory(tmp_path / 'demo')
    identity = {'uid': demo.os.getuid(), 'started': 'exact-start', 'command': invocation}
    demo.private_json(directory / 'run.json', {'pid': 1234, 'identity': identity})
    monkeypatch.setattr(demo, 'process_identity', lambda pid: identity.copy())
    with demo.run_lock(directory):
        assert demo.read_running(directory) is None


def streaming_mock_client():
    from contextlib import contextmanager
    import httpx
    client = Mock()
    @contextmanager
    def stream(method, url, **options):
        assert method == 'GET'
        result = client.get(url, **options)
        headers = result.headers if isinstance(result.headers, dict) else {}
        value = result.json() if result.status_code == 200 else None
        body = json.dumps(value if isinstance(value, dict) else {}).encode()
        yield httpx.Response(result.status_code, headers=headers, content=body)
    client.stream = stream
    return client


def test_public_readiness_rejects_oversized_success_body(monkeypatch):
    demo = load()
    original_client = demo.httpx.Client
    body = json.dumps({'ok': True, 'database': {'ok': True}, 'padding': 'x' * 65536}).encode()
    def respond(request):
        if 'authorization' not in request.headers:
            return demo.httpx.Response(401, headers={'www-authenticate': 'Basic'})
        return demo.httpx.Response(200, content=body)
    monkeypatch.setattr(demo.httpx, 'Client', lambda **kw: original_client(transport=demo.httpx.MockTransport(respond), **kw))
    assert not demo.public_ready('https://quiet-bird.trycloudflare.com', 'secret')


def test_public_readiness_checks_gate_then_authenticated_health_with_verified_tls(monkeypatch):
    demo = load()
    import ssl
    responses = [Mock(status_code=401, headers={'www-authenticate': 'Basic realm="ForkCast demo"'}),
                 Mock(status_code=200, json=lambda: {'ok': True, 'database': {'ok': True}})]
    client = streaming_mock_client()
    client.get.side_effect = responses
    factory = Mock()
    factory.return_value.__enter__ = Mock(return_value=client)
    factory.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(demo.httpx, 'Client', factory)
    assert demo.public_ready('https://quiet-bird.trycloudflare.com', 'secret')
    options = factory.call_args.kwargs
    assert isinstance(options['verify'], ssl.SSLContext)
    assert options['verify'].verify_mode == ssl.CERT_REQUIRED
    assert options['verify'].check_hostname
    assert options['trust_env'] is False
    assert options['follow_redirects'] is False
    assert client.get.call_args_list[0].kwargs == {}
    assert client.get.call_args_list[1].kwargs == {'auth': ('demo', 'secret')}
    assert all(c.args == ('https://quiet-bird.trycloudflare.com/api/health',) for c in client.get.call_args_list)


@pytest.mark.parametrize('kind', ['dns', 'upstream', 'ungated', 'bad-health'])
def test_public_readiness_never_accepts_network_failure_or_ungated_health(monkeypatch, kind):
    demo = load()
    client = streaming_mock_client()
    if kind == 'dns':
        client.get.side_effect = demo.httpx.ConnectError('synthetic DNS failure')
        monkeypatch.setattr(demo, 'pinned_public_ready', lambda *args: False)
    elif kind == 'upstream':
        client.get.return_value.status_code = 502
    elif kind == 'ungated':
        client.get.return_value.status_code = 200
    else:
        client.get.side_effect = [Mock(status_code=401, headers={'www-authenticate': 'Basic'}),
                                  Mock(status_code=200, json=lambda: {'ok': False})]
    factory = Mock()
    factory.return_value.__enter__ = Mock(return_value=client)
    factory.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(demo.httpx, 'Client', factory)
    if kind == 'ungated':
        with pytest.raises(demo.DemoError, match='gate'):
            demo.public_ready('https://quiet-bird.trycloudflare.com', 'secret')
    else:
        assert not demo.public_ready('https://quiet-bird.trycloudflare.com', 'secret')


def test_binary_resolution_and_busy_port_never_starts_or_kills_a_process(tmp_path, monkeypatch):
    demo = load()
    binary = tmp_path / 'cloudflared'
    binary.write_text('synthetic executable')
    binary.chmod(0o700)
    assert demo.find_cloudflared(str(binary)) == str(binary)
    monkeypatch.setattr(demo.shutil, 'which', lambda name: str(binary))
    monkeypatch.setattr(demo, 'DEFAULT_BINARY', tmp_path / 'missing')
    assert demo.find_cloudflared(None) == str(binary)
    with pytest.raises(demo.DemoError):
        demo.find_cloudflared(str(tmp_path / 'missing'))
    from unittest.mock import MagicMock
    socket = MagicMock()
    socket.__enter__.return_value = socket
    socket.close.return_value = None
    socket.__exit__.side_effect = lambda *a: socket.close() or False
    socket.bind.side_effect = OSError('synthetic occupied port')
    factory = Mock()
    factory.return_value = socket
    monkeypatch.setattr(demo.socket, 'socket', factory)
    with pytest.raises(demo.DemoError, match='busy'):
        demo.ensure_port_available(8018)
    socket.bind.assert_called_once_with(('127.0.0.1', 8018))
    socket.setsockopt.assert_called_once_with(demo.socket.SOL_SOCKET, demo.socket.SO_REUSEADDR, 1)
    socket.close.assert_called_once()
    socket.bind.side_effect = None
    socket.close.reset_mock()
    assert demo.ensure_port_available(8018) is socket
    socket.close.assert_not_called()


def test_discovery_drains_private_output_and_ignores_control_urls():
    import io
    import threading
    demo = load()
    process = Mock()
    process.poll.return_value = None
    process.stdout = io.StringIO('register https://api.trycloudflare.com/tunnel\n'
                                'ignore https://www.trycloudflare.com\n'
                                '| https://quiet-bird.trycloudflare.com |\n')
    assert demo.discover_url(process, threading.Event()) == 'https://quiet-bird.trycloudflare.com'


def test_dns_failure_uses_verified_pinned_fallback_for_only_the_assigned_origin(monkeypatch):
    demo = load()
    client = streaming_mock_client()
    client.get.side_effect = demo.httpx.ConnectError('synthetic resolver failure')
    factory = Mock()
    factory.return_value.__enter__ = Mock(return_value=client)
    factory.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(demo.httpx, 'Client', factory)
    fallback = Mock(return_value=True)
    monkeypatch.setattr(demo, 'pinned_public_ready', fallback)
    assert demo.public_ready('https://quiet-bird.trycloudflare.com', 'secret')
    fallback.assert_called_once_with('https://quiet-bird.trycloudflare.com', 'secret')


def test_doh_answers_are_bounded_exact_host_global_ipv4_only(monkeypatch):
    demo = load()
    from unittest.mock import MagicMock
    payload = {'Status': 0, 'Answer': [
        {'type': 1, 'name': 'quiet-bird.trycloudflare.com.', 'data': '127.0.0.1'},
        {'type': 1, 'name': 'evil.example.', 'data': '8.8.8.8'},
        {'type': 28, 'name': 'quiet-bird.trycloudflare.com.', 'data': '::1'},
        {'type': 1, 'name': 'quiet-bird.trycloudflare.com.', 'data': '104.16.231.132'},
    ]}
    response = MagicMock(status_code=200)
    response.iter_bytes.return_value = [json.dumps(payload).encode()]
    factory = MagicMock()
    factory.return_value.__enter__.return_value = response
    monkeypatch.setattr(demo.httpx, 'stream', factory)
    assert demo.resolve_public_ipv4('quiet-bird.trycloudflare.com') == ['104.16.231.132']
    options = factory.call_args.kwargs
    assert options['params'] == {'name': 'quiet-bird.trycloudflare.com', 'type': 'A'}
    assert options['trust_env'] is False and options['follow_redirects'] is False
    assert options['verify'].check_hostname
    assert factory.call_args.args == ('GET', 'https://cloudflare-dns.com/dns-query')
    response.iter_bytes.return_value = [b'x' * 65537]
    assert demo.resolve_public_ipv4('quiet-bird.trycloudflare.com') == []
    with pytest.raises(demo.DemoError):
        demo.resolve_public_ipv4('api.trycloudflare.com')


def test_pinned_https_preserves_host_sni_tls_verification_and_auth_order(monkeypatch):
    demo = load()
    host = 'quiet-bird.trycloudflare.com'
    monkeypatch.setattr(demo, 'resolve_public_ipv4', lambda hostname: ['104.16.231.132'])
    connection = Mock()
    connection.getresponse.side_effect = [
        Mock(status=401, getheader=lambda name, default='': 'Basic', read=lambda size: b''),
        Mock(status=200, read=lambda size: b'{"ok":true,"database":{"ok":true}}'),
    ]
    constructor = Mock(return_value=connection)
    monkeypatch.setattr(demo.http.client, 'HTTPSConnection', constructor)
    connect = Mock()
    monkeypatch.setattr(demo.socket, 'create_connection', connect)
    assert demo.pinned_public_ready('https://' + host, 'secret')
    assert constructor.call_args.args == (host,)
    assert constructor.call_args.kwargs['context'].check_hostname
    connection._create_connection((host, 443), 3)
    connect.assert_called_once_with(('104.16.231.132', 443), timeout=3)
    assert connection.request.call_args_list[0].kwargs == {'headers': {}}
    headers = connection.request.call_args_list[1].kwargs['headers']
    assert headers['Authorization'].startswith('Basic ')
    assert all(call.args == ('GET', '/api/health') for call in connection.request.call_args_list)
    connection.close.assert_called_once()


def supervisor_fixture(demo, tmp_path, monkeypatch):
    directory = demo.private_directory(tmp_path / 'demo')
    (directory / 'forkcast.sqlite3').write_bytes(b'synthetic durable DB')
    tunnel, backend = Mock(name='tunnel'), Mock(name='backend')
    tunnel.stdout = Mock()
    backend.stdout = None
    for child in (tunnel, backend):
        child.poll.return_value = None
    calls = []
    def spawn(command, **kwargs):
        calls.append((command, kwargs))
        return tunnel if len(calls) == 1 else backend
    monkeypatch.setattr(demo.subprocess, 'Popen', spawn)
    monkeypatch.setattr(demo, 'find_cloudflared', lambda supplied: '/tools/cloudflared')
    listener = Mock(name='reserved-loopback-socket')
    listener.fileno.return_value = 99
    monkeypatch.setattr(demo, 'ensure_port_available', Mock(return_value=listener))
    monkeypatch.setattr(demo, 'process_identity', lambda pid: {
        'uid': demo.os.getuid(), 'started': 'synthetic-start', 'command': f'/python {PATH} start'})
    monkeypatch.setattr(demo, 'discover_url', lambda child, stopping: 'https://quiet-bird.trycloudflare.com')
    monkeypatch.setattr(demo.shutil, 'which', lambda name: None)
    monkeypatch.setattr(demo.signal, 'signal', Mock())
    supervisor = demo.Supervisor(directory, 8018, None)
    return supervisor, directory, tunnel, backend, calls


def test_readiness_success_after_deadline_is_never_published(tmp_path, monkeypatch, capsys):
    demo = load()
    supervisor, directory, tunnel, backend, calls = supervisor_fixture(demo, tmp_path, monkeypatch)
    clock = [0.0]
    monkeypatch.setattr(demo.time, 'monotonic', lambda: clock[0])
    def late_success(*args):
        clock[0] = 95.0
        return True
    monkeypatch.setattr(demo, 'public_ready', late_success)
    published = []
    def report(*args, **kwargs):
        published.append(args)
        supervisor.stopping.set()
    monkeypatch.setattr(demo, 'print', report, raising=False)
    with pytest.raises(demo.DemoError, match='timed out'):
        supervisor.run()
    assert not published
    assert not (directory / 'access.json').exists()


def test_supervisor_launches_once_retries_readiness_and_cleans_only_own_children(tmp_path, monkeypatch, capsys):
    demo = load()
    supervisor, directory, tunnel, backend, calls = supervisor_fixture(demo, tmp_path, monkeypatch)
    codes = []
    def readiness(url, code):
        codes.append(code)
        assert len(calls) == 2
        record = json.loads((directory / 'access.json').read_text())
        assert record['access_code'] == code
        assert len(codes) < 4
        return len(codes) > 1
    monkeypatch.setattr(demo, 'public_ready', readiness)
    def report(*args, **kwargs):
        # URL is advertised only after both gate and health checks pass.
        assert len(codes) == 2
        assert json.loads((directory / 'run.json').read_text())['state'] == 'ready'
        supervisor.stopping.set()
    monkeypatch.setattr(demo, 'print', report, raising=False)
    supervisor.run()
    assert len(calls) == 2
    assert calls[0][0] == demo.tunnel_command('/tools/cloudflared', directory / 'empty.yml', 8018)
    assert calls[1][0] == demo.backend_command(8018) + ['--fd', '99']
    assert calls[1][1]['pass_fds'] == (99,)
    demo.ensure_port_available.return_value.close.assert_called_once()
    env = calls[1][1]['env']
    assert env['FORKCAST_DEMO_HOST'] == 'quiet-bird.trycloudflare.com'
    assert env['FORKCAST_DEMO_DATA_DIR'] == str(directory)
    assert env['FORKCAST_DEMO_ACCESS_HASH'] == hashlib.sha256(('forkcast-demo-access-v1:' + codes[0]).encode()).hexdigest()
    assert codes[0] not in str(calls)
    for child in (tunnel, backend):
        child.terminate.assert_called_once()
        child.wait.assert_called_once()
    assert (directory / 'forkcast.sqlite3').read_bytes() == b'synthetic durable DB'
    for name in ('run.json', 'access.json', 'empty.yml'):
        assert not (directory / name).exists()
    assert not demo.lock_is_held(directory)
    assert codes[0] not in capsys.readouterr().out


def test_cli_help_status_and_stop_do_not_require_binary_or_reveal_code(tmp_path, monkeypatch, capsys):
    demo = load()
    binary = Mock(side_effect=AssertionError('must not resolve binary'))
    monkeypatch.setattr(demo, 'find_cloudflared', binary)
    with pytest.raises(SystemExit) as exit_info:
        demo.main(['--help'])
    assert exit_info.value.code == 0
    assert 'start' in capsys.readouterr().out
    directory = demo.private_directory(tmp_path / 'demo')
    demo.write_access(directory, 'https://quiet-bird.trycloudflare.com')
    assert demo.main(['status', '--data-dir', str(directory)]) == 0
    assert demo.main(['stop', '--data-dir', str(directory)]) == 0
    output = capsys.readouterr().out
    assert 'No verified running demo' in output
    assert 'access_code' not in output
    binary.assert_not_called()


def test_cli_passes_start_options_and_redacts_unexpected_oserror(tmp_path, monkeypatch, capsys):
    demo = load()
    constructor = Mock()
    monkeypatch.setattr(demo, 'Supervisor', constructor)
    assert demo.main(['start', '--port', '8020', '--data-dir', str(tmp_path / 'demo'), '--cloudflared', '/tools/cf']) == 0
    constructor.assert_called_once_with(tmp_path / 'demo', 8020, '/tools/cf')
    constructor.return_value.run.assert_called_once()
    constructor.return_value.run.side_effect = OSError('private-secret-do-not-display')
    assert demo.main(['start']) == 1
    assert 'private-secret-do-not-display' not in capsys.readouterr().err


def test_caffeinate_is_owned_bounded_and_attached_only_to_supervisor(tmp_path, monkeypatch):
    demo = load()
    supervisor, directory, tunnel, backend, calls = supervisor_fixture(demo, tmp_path, monkeypatch)
    awake = Mock()
    awake.poll.return_value = None
    original_spawn = demo.subprocess.Popen
    def spawn(command, **kwargs):
        if command[0] == '/usr/bin/caffeinate':
            calls.append((command, kwargs))
            return awake
        return original_spawn(command, **kwargs)
    monkeypatch.setattr(demo.subprocess, 'Popen', spawn)
    monkeypatch.setattr(demo.sys, 'platform', 'darwin')
    monkeypatch.setattr(demo.shutil, 'which', lambda name: '/usr/bin/caffeinate')
    monkeypatch.setattr(demo, 'public_ready', lambda *args: True)
    monkeypatch.setattr(demo, 'print', lambda *a, **k: supervisor.stopping.set(), raising=False)
    supervisor.run()
    assert calls[2][0] == ['/usr/bin/caffeinate', '-i', '-w', str(demo.os.getpid())]
    awake.terminate.assert_called_once()
    awake.wait.assert_called_once_with(timeout=8)


def test_cleanup_continues_after_stubborn_child_and_removes_partial_credentials(tmp_path, monkeypatch):
    demo = load()
    supervisor, directory, tunnel, backend, calls = supervisor_fixture(demo, tmp_path, monkeypatch)
    supervisor.children = [tunnel, backend]
    demo.write_access(directory, 'https://quiet-bird.trycloudflare.com')
    tunnel.wait.side_effect = demo.subprocess.TimeoutExpired(['synthetic'], 8)
    with pytest.raises(demo.DemoError, match='shutdown'):
        supervisor.cleanup()
    tunnel.terminate.assert_called_once()
    tunnel.kill.assert_called_once()
    backend.terminate.assert_called_once()
    backend.wait.assert_called_once_with(timeout=8)
    # Closing a pipe while an unreaped child/thread still writes can block.
    tunnel.stdout.close.assert_not_called()
    assert not (directory / 'access.json').exists()
    assert (directory / 'forkcast.sqlite3').exists()


@pytest.mark.parametrize('action', ['status', 'stop'])
def test_failed_owned_child_reap_preserves_receipt_never_claims_closed(tmp_path, monkeypatch, capsys, action):
    demo = load()
    supervisor, directory, tunnel, backend, calls = supervisor_fixture(demo, tmp_path, monkeypatch)
    supervisor.children = [tunnel, backend]
    demo.private_json(directory / 'run.json', {'state': 'ready', 'private': 'do-not-display'})
    demo.write_access(directory, 'https://quiet-bird.trycloudflare.com')
    tunnel.wait.side_effect = demo.subprocess.TimeoutExpired('secret-command', 8)
    with pytest.raises(demo.DemoError, match='shutdown'):
        supervisor.cleanup()
    assert (directory / 'run.json').exists()
    receipt = json.loads((directory / 'shutdown.json').read_text())
    assert receipt['state'] == 'shutdown-unconfirmed'
    assert stat.S_IMODE((directory / 'shutdown.json').stat().st_mode) == 0o600
    assert 'secret' not in json.dumps(receipt)
    assert not (directory / 'access.json').exists()
    kill = Mock(side_effect=AssertionError('must not signal orphan PIDs'))
    monkeypatch.setattr(demo.os, 'kill', kill)
    assert demo.main([action, '--data-dir', str(directory)]) == 1
    output = capsys.readouterr()
    assert 'not confirmed' in output.err and 'manual review' in output.err
    assert 'temporary URL closed' not in output.out
    assert 'do-not-display' not in str(output) and 'secret-command' not in str(output)
    kill.assert_not_called()
    backend.terminate.assert_called_once()


@pytest.mark.parametrize('receipt_state', [None, 'shutdown-unconfirmed', 'closed-wrong-run', 'closed'])
def test_stop_requires_matching_confirmed_shutdown_receipt(tmp_path, monkeypatch, capsys, receipt_state):
    demo = load()
    directory = demo.private_directory(tmp_path / 'demo')
    record = {'pid': 1234, 'run_id': 'requested-run', 'state': 'ready'}
    monkeypatch.setattr(demo, 'read_running', lambda directory: record)
    monkeypatch.setattr(demo, 'stop_demo', lambda directory: True)
    monkeypatch.setattr(demo, 'lock_is_held', lambda directory: False)
    if receipt_state:
        demo.private_json(directory / 'shutdown.json', {
            'run_id': 'other-run' if receipt_state == 'closed-wrong-run' else 'requested-run',
            'state': 'closed' if receipt_state.startswith('closed') else receipt_state})
    result = demo.main(['stop', '--data-dir', str(directory)])
    output = capsys.readouterr()
    assert result == (0 if receipt_state == 'closed' else 1)
    assert ('temporary URL closed' in output.out) == (receipt_state == 'closed')


def test_public_readiness_rejects_malformed_database_health(monkeypatch):
    demo = load()
    from unittest.mock import MagicMock
    client = streaming_mock_client()
    client.get.side_effect = [Mock(status_code=401, headers={'www-authenticate': 'Basic'}),
                              Mock(status_code=200, json=lambda: {'ok': True, 'database': None})]
    factory = MagicMock()
    factory.return_value.__enter__.return_value = client
    monkeypatch.setattr(demo.httpx, 'Client', factory)
    assert demo.public_ready('https://quiet-bird.trycloudflare.com', 'secret') is False


@pytest.mark.parametrize('phase', ['assignment', 'invalid-url', 'backend-spawn', 'readiness-timeout',
                                   'tunnel-exit', 'backend-exit', 'ctrl-c', 'sigterm', 'sigint'])
def test_startup_failures_and_signals_cleanup_without_advertising_url(tmp_path, monkeypatch, capsys, phase):
    demo = load()
    supervisor, directory, tunnel, backend, calls = supervisor_fixture(demo, tmp_path, monkeypatch)
    expected = demo.DemoError
    if phase in {'assignment', 'ctrl-c'}:
        expected = KeyboardInterrupt if phase == 'ctrl-c' else demo.DemoError
        monkeypatch.setattr(demo, 'discover_url', Mock(side_effect=expected('synthetic interruption')))
    elif phase == 'invalid-url':
        monkeypatch.setattr(demo, 'discover_url', lambda *a: 'https://api.trycloudflare.com')
    elif phase == 'backend-spawn':
        expected = OSError
        original = demo.subprocess.Popen
        monkeypatch.setattr(demo.subprocess, 'Popen', lambda command, **kwargs: original(command, **kwargs) if command[0] == '/tools/cloudflared' else (_ for _ in ()).throw(OSError('synthetic spawn failure')))
    elif phase == 'tunnel-exit':
        tunnel.poll.return_value = 1
    elif phase == 'backend-exit':
        backend.poll.return_value = 1
    elif phase == 'readiness-timeout':
        clock = iter([0, 100])
        monkeypatch.setattr(demo.time, 'monotonic', lambda: next(clock))
    if phase in {'sigterm', 'sigint'}:
        def readiness(*args):
            handlers = {call.args[0]: call.args[1] for call in demo.signal.signal.call_args_list}
            sig = demo.signal.SIGTERM if phase == 'sigterm' else demo.signal.SIGINT
            handlers[sig](sig, None)
            return False
        monkeypatch.setattr(demo, 'public_ready', readiness)
        supervisor.run()
    else:
        monkeypatch.setattr(demo, 'public_ready', lambda *args: False)
        with pytest.raises(expected):
            supervisor.run()
    assert not (directory / 'access.json').exists()
    assert not (directory / 'run.json').exists()
    assert not (directory / 'empty.yml').exists()
    assert (directory / 'forkcast.sqlite3').exists()
    assert not demo.lock_is_held(directory)
    if tunnel.poll.return_value is None:
        tunnel.terminate.assert_called_once()
    if len(calls) > 1 and backend.poll.return_value is None:
        backend.terminate.assert_called_once()
    demo.ensure_port_available.return_value.close.assert_called_once()
    assert 'Temporary demo:' not in capsys.readouterr().out


def test_grace_timeout_escalates_only_the_owned_child(tmp_path, monkeypatch):
    demo = load()
    supervisor, directory, tunnel, backend, calls = supervisor_fixture(demo, tmp_path, monkeypatch)
    supervisor.children = [tunnel]
    tunnel.wait.side_effect = [demo.subprocess.TimeoutExpired('synthetic', 8), 0]
    supervisor.cleanup()
    tunnel.kill.assert_called_once()
    assert [c.kwargs['timeout'] for c in tunnel.wait.call_args_list] == [8, 2]
    backend.terminate.assert_not_called()


def test_process_identity_uses_uid_start_time_full_command_without_env(monkeypatch):
    demo = load()
    run = Mock(return_value=Mock(stdout=f' 501 Sun Nov 29 10:01:01 2026 /python {PATH} start --port 8018\n'))
    monkeypatch.setattr(demo.subprocess, 'run', run)
    assert demo.process_identity(1234) == {'uid': 501, 'started': 'Sun Nov 29 10:01:01 2026',
                                          'command': f'/python {PATH} start --port 8018'}
    assert run.call_args.args[0] == ['ps', '-ww', '-p', '1234', '-o', 'uid=', '-o', 'lstart=', '-o', 'command=']
    run.side_effect = OSError('missing ps')
    assert demo.process_identity(1234) is None


def test_lock_rejects_hardlinks_before_changing_permissions(tmp_path):
    demo = load()
    directory = demo.private_directory(tmp_path / 'demo')
    target = tmp_path / 'outside-file'
    target.write_text('do not modify')
    target.chmod(0o644)
    (directory / 'supervisor.lock').hardlink_to(target)
    with pytest.raises(demo.DemoError, match='Unsafe'):
        with demo.run_lock(directory):
            pytest.fail('unsafe hardlink accepted')
    assert stat.S_IMODE(target.stat().st_mode) == 0o644


def test_status_rejects_repo_data_directory_before_touching_lock(monkeypatch, capsys):
    demo = load()
    monkeypatch.setattr(demo, 'lock_file', Mock(side_effect=AssertionError('must not touch repository')))
    assert demo.main(['status', '--data-dir', str(PATH.parents[1])]) == 1
    assert 'dedicated demo directory' in capsys.readouterr().err


def test_successful_status_prints_safe_url_and_access_path_not_code(tmp_path, monkeypatch, capsys):
    demo = load()
    directory = demo.private_directory(tmp_path / 'demo')
    code, digest = demo.write_access(directory, 'https://quiet-bird.trycloudflare.com')
    record = {'state': 'ready', 'url': 'https://quiet-bird.trycloudflare.com'}
    monkeypatch.setattr(demo, 'read_running', lambda path: record)
    assert demo.main(['status', '--data-dir', str(directory)]) == 0
    output = capsys.readouterr().out
    assert record['url'] in output
    assert str(directory / 'access.json') in output
    assert code not in output and digest not in output


def test_tunnel_exit_after_ready_stops_backend_and_erases_gate(tmp_path, monkeypatch):
    demo = load()
    supervisor, directory, tunnel, backend, calls = supervisor_fixture(demo, tmp_path, monkeypatch)
    monkeypatch.setattr(demo, 'public_ready', lambda *args: True)
    monkeypatch.setattr(demo, 'print', lambda *a, **k: setattr(tunnel.poll, 'return_value', 1), raising=False)
    with pytest.raises(demo.DemoError, match='child exited'):
        supervisor.run()
    backend.terminate.assert_called_once()
    assert not (directory / 'access.json').exists()
    assert not (directory / 'run.json').exists()
    assert (directory / 'forkcast.sqlite3').exists()


@pytest.mark.parametrize('answers', [None, [{'type': 1, 'name': 3, 'data': '8.8.8.8'}]])
def test_doh_malformed_answers_fail_closed(monkeypatch, answers):
    demo = load()
    from unittest.mock import MagicMock
    response = MagicMock(status_code=200)
    response.iter_bytes.return_value = [json.dumps({'Status': 0, 'Answer': answers}).encode()]
    factory = MagicMock()
    factory.return_value.__enter__.return_value = response
    monkeypatch.setattr(demo.httpx, 'stream', factory)
    assert demo.resolve_public_ipv4('quiet-bird.trycloudflare.com') == []


def test_pinned_gate_rejection_never_sends_code(monkeypatch):
    demo = load()
    monkeypatch.setattr(demo, 'resolve_public_ipv4', lambda host: ['104.16.231.132'])
    connection = Mock()
    connection.getresponse.return_value = Mock(status=200, read=lambda size: b'ungated')
    monkeypatch.setattr(demo.http.client, 'HTTPSConnection', Mock(return_value=connection))
    with pytest.raises(demo.DemoError, match='gate'):
        demo.pinned_public_ready('https://quiet-bird.trycloudflare.com', 'secret')
    connection.request.assert_called_once_with('GET', '/api/health', headers={})
    connection.close.assert_called_once()


def test_loopback_reservation_is_held_until_only_gated_backend_inherits_it(tmp_path, monkeypatch):
    demo = load()
    supervisor, directory, tunnel, backend, calls = supervisor_fixture(demo, tmp_path, monkeypatch)
    listener = demo.ensure_port_available.return_value
    original = demo.subprocess.Popen
    def spawn(command, **options):
        listener.close.assert_not_called()
        if command[0] == '/tools/cloudflared':
            assert 'pass_fds' not in options
        else:
            assert command[3] == 'backend.demo:create_demo_app'
            assert options['pass_fds'] == (99,)
            assert command[-2:] == ['--fd', '99']
        return original(command, **options)
    def assigned(*args):
        listener.close.assert_not_called()
        return 'https://quiet-bird.trycloudflare.com'
    monkeypatch.setattr(demo.subprocess, 'Popen', spawn)
    monkeypatch.setattr(demo, 'discover_url', assigned)
    monkeypatch.setattr(demo, 'public_ready', lambda *args: True)
    monkeypatch.setattr(demo, 'print', lambda *a, **k: supervisor.stopping.set(), raising=False)
    supervisor.run()
    listener.close.assert_called_once()
