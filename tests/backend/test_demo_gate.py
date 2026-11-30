"""Synthetic, in-process demo checks; never read private dotenv or start ports."""
import base64
import hashlib
import importlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

HOST = 'synthetic-class.trycloudflare.com'
TOKEN = 'a' * 43
DIGEST = hashlib.sha256(('forkcast-demo-access-v1:' + TOKEN).encode()).hexdigest()


def demo_module():
    try:
        return importlib.import_module('backend.demo')
    except ModuleNotFoundError as error:
        if error.name != 'backend.demo':
            raise
        pytest.fail('backend.demo factory has not been implemented')


def basic(user='demo', token=TOKEN):
    return 'Basic ' + base64.b64encode(f'{user}:{token}'.encode()).decode()


async def echo_app(scope, receive, send):
    from starlette.responses import JSONResponse
    await JSONResponse({'headers': [[k.decode(), v.decode()] for k, v in scope['headers']]})(scope, receive, send)


@pytest.mark.parametrize('authorization,expected', [
    (None, 401), (basic(token='wrong'), 401), (basic(user='other'), 401),
    ('Basic %%%', 401), ('Basic ' + 'A' * 8192, 401),
    ('Bearer ' + TOKEN, 401), ('Basic /w==', 401),
    ('Basic ' + base64.b64encode(b'demo').decode(), 401),
    (basic(), 200),
])
def test_gate_validates_basic_and_strips_it(authorization, expected):
    module = demo_module()
    assert hasattr(module, 'DemoGate'), 'DemoGate is missing'
    app = module.DemoGate(echo_app, host=HOST, access_hash=DIGEST)
    client = TestClient(app, base_url='https://' + HOST)
    headers = {'Authorization': authorization} if authorization else {}
    response = client.get('/api/health?access_code=' + TOKEN, headers=headers)
    assert response.status_code == expected
    assert TOKEN not in response.text
    if expected == 200:
        assert not any(k.lower() == 'authorization' for k, _ in response.json()['headers'])
    else:
        assert response.headers['www-authenticate'].startswith('Basic ')
        assert response.headers['cache-control'] == 'no-store'
        assert response.headers['x-content-type-options'] == 'nosniff'
        assert response.headers['x-frame-options'] == 'DENY'


@pytest.mark.parametrize('url,path,peer,expected', [
    ('http://' + HOST, '/', '127.0.0.1', 403),
    ('http://' + HOST, '/api/health', '127.0.0.1', 403),
    ('http://127.0.0.1', '/api/health', '127.0.0.1', 200),
    ('http://localhost', '/api/health', '127.0.0.1', 200),
    ('http://127.0.0.1', '/api/health', '203.0.113.1', 403),
    ('https://evil.invalid', '/', '127.0.0.1', 400),
    ('https://other.trycloudflare.com', '/', '127.0.0.1', 400),
    ('https://' + HOST + ':444', '/', '127.0.0.1', 400),
    ('https://127.0.0.1', '/', '127.0.0.1', 403),
])
def test_gate_requires_exact_host_and_trusted_https(url, path, peer, expected):
    app = demo_module().DemoGate(echo_app, host=HOST, access_hash=DIGEST)
    client = TestClient(app, base_url=url, client=(peer, 1234))
    response = client.get(path, headers={'Authorization': basic(), 'X-Forwarded-Proto': 'https'})
    assert response.status_code == expected
    if expected != 200:
        assert 'www-authenticate' not in response.headers
        assert response.headers['cache-control'] == 'no-store'


def test_duplicate_auth_and_host_are_denied():
    app = demo_module().DemoGate(echo_app, host=HOST, access_hash=DIGEST)
    client = TestClient(app, base_url='https://' + HOST)
    assert client.get('/', headers=[('Authorization', basic()), ('Authorization', basic())]).status_code == 401
    assert client.get('/', headers=[('Host', HOST), ('Host', 'evil.invalid')]).status_code == 400


@pytest.mark.parametrize('host', ['127.0.0.1:' + '9' * 5000, 'localhost:²', ''])
def test_malformed_host_is_bounded_and_denied(host):
    gate = demo_module().DemoGate(echo_app, host=HOST, access_hash=DIGEST)
    client = TestClient(gate, base_url='https://' + HOST)
    response = client.get('/', headers=[(b'host', host.encode('latin-1'))])
    assert response.status_code == 400


def test_websocket_cannot_bypass_gate():
    from starlette.websockets import WebSocketDisconnect
    async def unsafe_websocket(scope, receive, send):
        await send({'type': 'websocket.accept'})
        await send({'type': 'websocket.close', 'code': 1000})
    gate = demo_module().DemoGate(unsafe_websocket, host=HOST, access_hash=DIGEST)
    with pytest.raises(WebSocketDisconnect) as denied:
        with TestClient(gate, base_url='https://' + HOST).websocket_connect('/api/private'):
            pass
    assert denied.value.code == 1008


@pytest.fixture
def factory_config(monkeypatch, tmp_path):
    from backend import config
    monkeypatch.setattr(config, 'dotenv_values', lambda *_: {})
    monkeypatch.setenv('FORKCAST_DEMO_HOST', HOST)
    monkeypatch.setenv('FORKCAST_DEMO_ACCESS_HASH', DIGEST)
    data = tmp_path / 'private-demo'
    monkeypatch.setenv('FORKCAST_DEMO_DATA_DIR', str(data))
    monkeypatch.setenv('FORKCAST_DB_PATH', str(tmp_path / 'MUST-NOT-OPEN.db'))
    return data


def test_factory_isolates_settings_before_main_import(factory_config, monkeypatch):
    import builtins
    import os
    from backend.config import Settings
    original_import = builtins.__import__
    observed = []
    def checked_import(name, *args, **kwargs):
        if name == 'main' and kwargs.get('level', args[3] if len(args) > 3 else 0) == 1:
            observed.append(os.environ['FORKCAST_DB_PATH'])
        return original_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', checked_import)
    gate = demo_module().create_demo_app(settings=Settings(db_path=factory_config.parent / 'unsafe.db'))
    assert observed == [str(factory_config / 'forkcast.sqlite3')]
    settings = gate.app.state.settings
    assert settings.db_path == factory_config / 'forkcast.sqlite3'
    assert settings.secure_cookie is True
    assert settings.allowed_hosts == (HOST, '127.0.0.1', 'localhost')
    client = TestClient(gate, base_url='https://' + HOST, headers={'Authorization': basic()})
    assert client.get('/api/health').status_code == 200
    assert (factory_config / 'forkcast.sqlite3').is_file()
    assert factory_config.stat().st_mode & 0o777 == 0o700
    assert not (factory_config.parent / 'MUST-NOT-OPEN.db').exists()
    assert not (factory_config.parent / 'unsafe.db').exists()


@pytest.mark.parametrize('key,value', [
    ('HOST', ''), ('HOST', '*.trycloudflare.com'), ('HOST', 'api.trycloudflare.com'),
    ('HOST', 'www.trycloudflare.com'), ('HOST', 'a.b.trycloudflare.com'),
    ('HOST', 'https://a.trycloudflare.com'), ('HOST', 'a.trycloudflare.com:443'),
    ('HOST', '-a.trycloudflare.com'), ('HOST', 'a_.trycloudflare.com'),
    ('HOST', 'A.trycloudflare.com'), ('HOST', 'a.trycloudflare.com.'),
    ('ACCESS_HASH', ''), ('ACCESS_HASH', 'A' * 64), ('ACCESS_HASH', 'a' * 63),
    ('DATA_DIR', 'relative/demo'), ('DATA_DIR', ''),
])
def test_factory_rejects_malformed_configuration(factory_config, monkeypatch, key, value):
    monkeypatch.setenv('FORKCAST_DEMO_' + key, value)
    with pytest.raises(ValueError, match='demo configuration'):
        demo_module().create_demo_app()
    assert not factory_config.exists()


def test_factory_rejects_repository_data_and_symlinks(factory_config, monkeypatch):
    from backend.config import ROOT
    for directory in (ROOT, ROOT / 'data'):
        monkeypatch.setenv('FORKCAST_DEMO_DATA_DIR', str(directory))
        with pytest.raises(ValueError, match='demo configuration'):
            demo_module().create_demo_app()
    target = factory_config.parent / 'target'
    target.mkdir()
    factory_config.symlink_to(target, target_is_directory=True)
    monkeypatch.setenv('FORKCAST_DEMO_DATA_DIR', str(factory_config))
    with pytest.raises(ValueError, match='demo configuration'):
        demo_module().create_demo_app()


@pytest.fixture
def demo_client(factory_config):
    gate = demo_module().create_demo_app()
    return TestClient(gate, base_url='https://' + HOST, headers={'Authorization': basic()})


def test_every_actual_route_is_gated_before_app(demo_client):
    app = demo_client.app.app
    for route in app.routes:
        path = route.path.replace('{path:path}', 'styles.css').replace('{jid}', 'synthetic').replace('{review_id}', 'synthetic').replace('{preference_id}', 'synthetic')
        for method in route.methods:
            response = demo_client.request(method, path, headers={'Authorization': basic(token='wrong')})
            assert response.status_code == 401, (method, path)
            assert response.headers['cache-control'] == 'no-store'
    for path in ('/', '/app.js', '/api/health', '/api/auth/session', '/api/state', '/api/menu/import-jobs/active'):
        assert demo_client.get(path).status_code == 200


@pytest.mark.parametrize('path', ['/.env', '/backend/demo.py', '/data/forkcast.sqlite3', '/forkcast.sqlite3', '/.git/config', '/access.json', '/assets/../.env'])
def test_private_files_not_served_with_valid_gate(demo_client, path):
    assert demo_client.get(path).status_code == 404


def test_accounts_keep_secure_cookies_nonce_origin_and_persistence(demo_client, factory_config):
    client = demo_client
    session = client.get('/api/auth/session')
    assert session.status_code == 200
    assert 'Secure' in session.headers['set-cookie']
    guest_nonce = session.json()['workspace_nonce']
    h = {'X-ForkCast-Request': '1', 'X-ForkCast-Workspace': guest_nonce,
         'Origin': 'https://' + HOST}
    body = {'email': 'demo-synthetic@example.invalid', 'password': 'synthetic demo password 123',
            'state_revision': 0, 'transfer_guest': False}
    assert client.post('/api/auth/register', json=body, headers={**h, 'Origin': 'https://evil.invalid'}).status_code == 403
    registered = client.post('/api/auth/register', json=body, headers=h)
    assert registered.status_code == 200
    assert all(flag in registered.headers['set-cookie'] for flag in ('Secure', 'HttpOnly', 'SameSite=strict'))
    account = registered.json()['account']
    nonce = registered.json()['workspace_nonce']
    assert nonce != guest_nonce
    assert client.get('/api/state').status_code == 409
    assert client.get('/api/state', headers=h).status_code == 409
    h['X-ForkCast-Workspace'] = nonce
    saved = client.get('/api/state', headers=h).json()
    saved['state']['craving'] = 'synthetic persistent demo'
    assert client.put('/api/state', json=saved, headers={**h, 'Origin': 'http://' + HOST}).status_code == 403
    assert client.put('/api/state', json=saved, headers=h).status_code == 200
    assert client.get('/api/state', headers={**h, 'Authorization': basic(token='wrong')}).status_code == 401
    assert client.post('/api/auth/logout', json={}, headers=h).status_code == 200
    h['X-ForkCast-Workspace'] = client.get('/api/auth/session').json()['workspace_nonce']
    login = client.post('/api/auth/login', json={'email': body['email'], 'password': body['password']}, headers=h)
    assert login.status_code == 200
    assert login.json()['account'] == account
    assert 'Secure' in login.headers['set-cookie']
    h['X-ForkCast-Workspace'] = login.json()['workspace_nonce']
    assert client.get('/api/state', headers=h).json()['state']['craving'] == 'synthetic persistent demo'
    restarted = TestClient(demo_module().create_demo_app(), base_url='https://' + HOST, headers={'Authorization': basic()})
    restarted.cookies.update(client.cookies)
    assert restarted.get('/api/state', headers=h).json()['state']['craving'] == 'synthetic persistent demo'


def test_readiness_plaintext_requires_code_only_health(demo_client):
    local = TestClient(demo_client.app, base_url='http://127.0.0.1:8018', client=('127.0.0.1', 10000))
    assert local.get('/api/health').status_code == 403
    assert 'www-authenticate' not in local.get('/api/health').headers
    assert local.get('/api/health', headers={'Authorization': basic()}).status_code == 200
    assert local.get('/api/auth/session', headers={'Authorization': basic()}).status_code == 403


def test_factory_rejects_database_aliases_and_public_directory(factory_config):
    factory_config.mkdir(mode=0o755)
    factory_config.chmod(0o755)
    with pytest.raises(ValueError, match='demo configuration'):
        demo_module().create_demo_app()
    factory_config.chmod(0o700)
    original = factory_config.parent / 'synthetic-private.db'
    original.write_bytes(b'not a real private database')
    db = factory_config / 'forkcast.sqlite3'
    db.symlink_to(original)
    with pytest.raises(ValueError, match='demo configuration'):
        demo_module().create_demo_app()
    db.unlink()
    import os
    os.link(original, db)
    with pytest.raises(ValueError, match='demo configuration'):
        demo_module().create_demo_app()
    assert original.read_bytes() == b'not a real private database'


def test_missing_config_fails_closed(monkeypatch):
    for name in ('HOST', 'DATA_DIR', 'ACCESS_HASH'):
        monkeypatch.delenv('FORKCAST_DEMO_' + name, raising=False)
    with pytest.raises(ValueError, match='demo configuration'):
        demo_module().create_demo_app()
