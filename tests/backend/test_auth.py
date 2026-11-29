"""Isolated real HTTP/database regressions for account authorization."""
import os
import secrets
from pathlib import Path

# main constructs a global app; isolate BEFORE importing it, including dotenv.
os.environ['FORKCAST_DB_PATH'] = str(Path.home() / '.hermes/cache/scratch' / ('auth-global-' + secrets.token_hex(8) + '.db'))
from backend import config
from unittest.mock import patch
with patch.object(config, 'dotenv_values', lambda *_: {}):
    from backend.main import create_app
from backend.config import Settings
from fastapi.testclient import TestClient as StarletteTestClient
import pytest


def TestClient(*args, **kwargs):
    kwargs.setdefault('base_url', 'http://127.0.0.1')
    return StarletteTestClient(*args, **kwargs)


PASSWORD = 'synthetic password only 123'

@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(Settings(db_path=tmp_path / 'auth.db')))


def headers(client):
    return {'X-ForkCast-Request': '1', 'X-ForkCast-Workspace': client.get('/api/auth/session').json()['workspace_nonce']}


def test_guest_session_bootstrap_is_noncredential_and_stable(client):
    assert client.get('/api/health').json()['features'].get('accounts') is True
    assert client.get('/api/health').json()['database']['schema_version'] == 5
    response = client.get('/api/auth/session')
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {'account', 'workspace_nonce'}
    assert body['account'] is None
    assert len(body['workspace_nonce']) >= 32
    assert body['workspace_nonce'] != client.cookies['forkcast_guest']
    assert client.get('/api/auth/session').json() == body
    assert 'HttpOnly' in response.headers['set-cookie']
    assert 'SameSite=strict' in response.headers['set-cookie']
    assert client.get('/api/state').status_code == 200


def register(client, email='sample-a@example.invalid', transfer=False, revision=0):
    return client.post('/api/auth/register', json={'email': email, 'password': PASSWORD,
        'transfer_guest': transfer, 'state_revision': revision}, headers=headers(client))


def test_register_owns_hidden_workspace_with_hash_only_session(client):
    import sqlite3
    guest_headers = headers(client)
    guest_cookie = client.cookies['forkcast_guest']
    response = register(client)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {'account', 'workspace_nonce'}
    assert set(body['account']) == {'id', 'email', 'email_verified'}
    assert body['account']['email'] == 'sample-a@example.invalid'
    assert body['account']['email_verified'] is False
    assert body['workspace_nonce'] != guest_headers['X-ForkCast-Workspace']
    assert client.cookies['forkcast_guest'] == guest_cookie
    assert 'HttpOnly' in response.headers['set-cookie']
    assert 'SameSite=strict' in response.headers['set-cookie']
    h = {'X-ForkCast-Request': '1', 'X-ForkCast-Workspace': body['workspace_nonce']}
    assert client.get('/api/state').status_code == 409
    assert client.get('/api/state', headers=guest_headers).status_code == 409
    state = client.get('/api/state', headers=h).json()['state']
    state['craving'] = 'account only'
    assert client.put('/api/state', json={'state': state, 'revision': 0}, headers=h).status_code == 200
    anon = TestClient(client.app)
    anon.cookies.set('forkcast_guest', guest_cookie)
    assert anon.get('/api/state').json()['state']['craving'] == ''
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 5
        password_hash, workspace_seed = db.execute('SELECT password_hash, workspace_seed FROM accounts').fetchone()
        session_hash = db.execute('SELECT token_hash FROM auth_sessions').fetchone()[0]
        assert password_hash.startswith('$argon2id$v=19$m=19456,t=2,p=1$')
        assert session_hash != client.cookies['forkcast_session']
        assert workspace_seed not in response.text
        assert PASSWORD not in str(list(db.iterdump()))


def test_logout_login_restore_without_guest_merge_and_rotate(client):
    account = register(client).json()['account']
    h = headers(client)
    token = client.cookies['forkcast_session']
    state = client.get('/api/state', headers=h).json()['state']
    state['craving'] = 'saved account craving'
    assert client.put('/api/state', json={'state': state, 'revision': 0}, headers=h).status_code == 200
    out = client.post('/api/auth/logout', json={}, headers=h)
    assert out.status_code == 200
    assert out.json()['account'] is None
    assert out.json()['workspace_nonce'] != h['X-ForkCast-Workspace']
    assert not client.cookies.get('forkcast_session')
    stolen = TestClient(client.app)
    stolen.cookies.set('forkcast_session', token)
    assert stolen.get('/api/state', headers=h).status_code == 401
    guest_h = headers(client)
    state['craving'] = 'guest never merges'
    assert client.put('/api/state', json={'state': state, 'revision': 0}, headers=guest_h).status_code == 200
    result = client.post('/api/auth/login', json={'email': 'SAMPLE-A@example.invalid', 'password': PASSWORD}, headers=guest_h)
    assert result.status_code == 200
    assert result.json()['account'] == account
    assert client.cookies['forkcast_session'] != token
    assert result.json()['workspace_nonce'] != h['X-ForkCast-Workspace']
    assert client.get('/api/state', headers=headers(client)).json()['state']['craving'] == 'saved account craving'
    assert client.post('/api/auth/login', json={'email': 'sample-a@example.invalid', 'password': PASSWORD}, headers=headers(client)).status_code == 409
    restarted = TestClient(create_app(client.app.state.settings))
    restarted.cookies.set('forkcast_session', client.cookies['forkcast_session'])
    assert restarted.get('/api/state', headers=headers(restarted)).json()['revision'] == 1


def test_explicit_transfer_rotates_guest_and_preserves_every_table(client):
    import sqlite3, json, time
    from backend.storage import guest_id
    h = headers(client)
    old_cookie = client.cookies['forkcast_guest']
    old_id = guest_id(old_cookie)
    state = client.get('/api/state').json()['state']
    state.update(craving='transfer me', menuUrl='https://example.invalid/menu',
                 menuUrls=['https://example.invalid/menu'], feedback=[])
    assert client.put('/api/state', json={'state': state, 'revision': 0}, headers=h).status_code == 200
    menu = {'items': [{'id':'stable-dish', 'name':'Soup', 'photo':'data:image/png;base64,synthetic'}]}
    personal = {'reviews':[{'id':'stable-review','dish_id':'stable-dish','photo':'synthetic'}],
                'preferences':[{'id':'stable-preference','evidence':[{'review_id':'stable-review','quote':'warm'}]}]}
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        db.execute('INSERT INTO workflows VALUES (?,?,?,?,?)', (old_id,7,json.dumps(menu),json.dumps({'dish_id':'stable-dish'}),'digest'))
        db.execute('INSERT INTO personalization VALUES (?,?,?)', (old_id,6,json.dumps(personal)))
        db.execute('INSERT INTO import_jobs VALUES (?,?,?,?,?,?)', ('receipt',old_id,'completed',0,int(time.time()),json.dumps({'id':'receipt','guest_id':old_id,'status':'completed','published_revision':7})))
    result = register(client, transfer=True, revision=1)
    assert result.status_code == 200
    assert client.get('/api/state', headers=headers(client)).json()['state'] == state
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        new_id = db.execute('SELECT workspace_id FROM accounts').fetchone()[0]
        assert new_id != old_id
        assert db.execute('SELECT 1 FROM guests WHERE id=?',(old_id,)).fetchone() is None
        assert db.execute('SELECT revision,menu,recommendations,context_digest FROM workflows WHERE guest_id=?',(new_id,)).fetchone() == (7,json.dumps(menu),json.dumps({'dish_id':'stable-dish'}),'digest')
        assert json.loads(db.execute('SELECT data FROM personalization WHERE guest_id=?',(new_id,)).fetchone()[0]) == personal
        receipt = db.execute('SELECT guest_id,data FROM import_jobs WHERE id=?',('receipt',)).fetchone()
        assert receipt[0] == json.loads(receipt[1])['guest_id'] == new_id
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    anon = TestClient(client.app)
    anon.cookies.set('forkcast_guest', old_cookie)
    assert anon.put('/api/state', json={'state':state,'revision':1}, headers=h).status_code == 403
    assert anon.get('/api/state').json()['state']['craving'] == ''


def test_revoked_inflight_request_cannot_publish_late(client):
    from backend.auth import request_session
    from backend.storage import guest_id, write_state
    from fastapi import HTTPException
    import sqlite3, time
    register(client)
    token_hash = guest_id(client.cookies['forkcast_session'])
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        seed = db.execute('SELECT workspace_seed FROM accounts').fetchone()[0]
        db.execute('UPDATE auth_sessions SET revoked_at=?', (int(time.time()),))
    marker = request_session.set(token_hash)
    try:
        with pytest.raises(HTTPException) as error:
            write_state(client.app.state.settings, seed, {'craving':'late'}, 0)
        assert error.value.status_code == 401
    finally:
        request_session.reset(marker)


def test_login_throttle_persistent_concurrent_and_identifier_scoped(client):
    from concurrent.futures import ThreadPoolExecutor
    import sqlite3
    h = headers(client)
    def attempt(_):
        return client.post('/api/auth/login', json={'email':'unknown@example.invalid','password':PASSWORD}, headers=h).status_code
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(attempt, range(16)))
    assert set(codes) <= {401, 429}
    assert codes.count(429) >= 6
    other = TestClient(create_app(client.app.state.settings), client=('127.0.0.2', 40000))
    assert other.post('/api/auth/login', json={'email':'UNKNOWN@example.invalid','password':PASSWORD}, headers=headers(other)).status_code == 429
    assert other.post('/api/auth/login', json={'email':'different@example.invalid','password':PASSWORD}, headers=headers(other)).status_code == 401
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT count(*) FROM auth_limits').fetchone()[0] >= 3


def test_accounts_require_https_and_secure_off_loopback(tmp_path):
    settings = Settings(db_path=tmp_path/'tls.db', allowed_hosts=('accounts.example.invalid','testserver','127.0.0.1'))
    unsafe = TestClient(create_app(settings), base_url='http://accounts.example.invalid')
    assert unsafe.get('/api/auth/session').status_code == 403
    assert StarletteTestClient(create_app(settings)).get('/api/auth/session').status_code == 403
    assert TestClient(create_app(settings), base_url='https://accounts.example.invalid').get('/api/auth/session').status_code == 403
    secure = TestClient(create_app(Settings(db_path=settings.db_path, secure_cookie=True,
                        allowed_hosts=settings.allowed_hosts)), base_url='https://accounts.example.invalid')
    assert secure.get('/api/auth/session').status_code == 200
    response = register(secure)
    assert response.status_code == 200
    assert 'Secure' in response.headers['set-cookie']
    assert secure.get('/api/state', headers=headers(secure)).status_code == 200


def test_anonymous_cleanup_cannot_delete_account_workspace(client):
    import sqlite3
    register(client)
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        workspace_id = db.execute('SELECT workspace_id FROM accounts').fetchone()[0]
        db.execute('UPDATE guests SET expires_at=0 WHERE id=?', (workspace_id,))
    guest = TestClient(client.app)
    assert guest.get('/api/state').status_code == 200
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT id FROM guests WHERE id=?',(workspace_id,)).fetchone()


def test_background_cookie_cannot_publish_after_logout(client, monkeypatch):
    from backend import import_jobs
    from backend.workflow import write_workflow
    from backend.menu_models import WorkflowVersion
    from fastapi import HTTPException
    from concurrent.futures import ThreadPoolExecutor
    captured = []
    def capture(settings, cookie, *args):
        captured.append(cookie)
        return {'job': None}
    monkeypatch.setattr(import_jobs, 'start_job', capture)
    register(client)
    h = headers(client)
    assert client.post('/api/menu/import-jobs', json={'state_revision':0,'menu_revision':0,'url':'https://example.invalid/menu'}, headers=h).status_code == 202
    assert client.post('/api/auth/logout', json={}, headers=h).status_code == 200
    # A real worker thread does not inherit the request's ContextVar.
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(write_workflow, client.app.state.settings, captured[0], WorkflowVersion(state_revision=0,menu_revision=0), None)
        with pytest.raises(HTTPException) as error:
            future.result()
        assert error.value.status_code == 401


def test_invalid_unicode_password_is_generic_not_server_error(client):
    import json
    response = client.post('/api/auth/register', content=json.dumps({'email':'invalid@example.invalid','password':'a'*20+'\ud800','state_revision':0}),
                           headers={**headers(client), 'Content-Type':'application/json'})
    assert response.status_code == 422
    assert response.json() == {'detail':'Invalid request'}


def test_non_ascii_workspace_header_fails_closed(client):
    register(client)
    response = client.get('/api/state', headers=[(b'X-ForkCast-Workspace',b'\xc3\xa9')])
    assert response.status_code == 409


def test_irrelevant_malformed_cookie_cannot_break_authenticated_resolution(client):
    register(client)
    h = headers(client)
    cookie = 'forkcast_session=' + client.cookies['forkcast_session'] + '; bad name=value'
    assert client.get('/api/state', headers={**h,'Cookie':cookie}).status_code == 200
