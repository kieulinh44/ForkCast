"""Account security regressions: synthetic inputs, SQLite and ASGI only."""
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
import pytest
from test_auth import TestClient, StarletteTestClient, create_app, Settings, PASSWORD, headers, register, client

DATA_ROUTES = [
    ('GET','/api/state'), ('PUT','/api/state'), ('DELETE','/api/state'),
    ('GET','/api/menu'), ('PUT','/api/menu'), ('DELETE','/api/menu'),
    ('POST','/api/menu/extract'), ('POST','/api/menu/import'), ('POST','/api/menu/import-upload'),
    ('POST','/api/menu/import-jobs'), ('GET','/api/menu/import-jobs/active'), ('GET','/api/menu/import-jobs/latest'),
    ('GET','/api/menu/import-jobs/other'), ('POST','/api/menu/import-jobs/other/cancel'),
    ('POST','/api/menu/import-jobs/other/retry'), ('POST','/api/recommendations'),
    ('GET','/api/personalization'), ('POST','/api/feedback'),
    ('PATCH','/api/feedback/other'), ('DELETE','/api/feedback/other'), ('DELETE','/api/feedback'),
    ('POST','/api/personalization/analyze'), ('PATCH','/api/personalization/preferences/other'),
    ('DELETE','/api/personalization/preferences/other'), ('DELETE','/api/personalization/preferences'),
]


def test_security_matrix_covers_every_registered_data_route(client):
    actual = set()
    for route in client.app.routes:
        if route.path.startswith('/api/') and route.path != '/api/health' and not route.path.startswith('/api/auth/'):
            path = route.path.replace('{review_id}', 'other').replace('{preference_id}', 'other').replace('{jid}', 'other')
            actual.update((method, path) for method in route.methods)
    assert actual == set(DATA_ROUTES)

@pytest.mark.parametrize('method,path', DATA_ROUTES)
def test_every_data_api_rejects_stale_or_missing_identity(client, method, path):
    anon_h = headers(client)
    register(client)
    a_h = headers(client)
    b = TestClient(client.app)
    assert register(b, 'sample-b@example.invalid').status_code == 200
    # Equal revision zero, stale tab A, cookies now B.
    client.cookies.clear()
    client.cookies.update(b.cookies)
    for h in ({'X-ForkCast-Request':'1'}, anon_h, a_h):
        assert client.request(method, path, json={}, headers=h).status_code == 409
    client.cookies.clear()
    headers(client)
    assert client.request(method, path, json={}, headers=a_h).status_code == 409

@pytest.mark.parametrize('method,path', DATA_ROUTES)
def test_every_data_api_fails_closed_for_expired_auth(client, method, path):
    register(client)
    h = headers(client)
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        db.execute('UPDATE auth_sessions SET expires_at=0')
        count = db.execute('SELECT count(*) FROM guests').fetchone()[0]
    response = client.request(method, path, json={}, headers=h)
    assert response.status_code == 401
    assert 'set-cookie' not in response.headers
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT count(*) FROM guests').fetchone()[0] == count
    boot = client.get('/api/auth/session')
    assert boot.status_code == 200 and boot.json()['account'] is None
    assert not client.cookies.get('forkcast_session')
    assert client.get('/api/state', headers=headers(client)).json()['state']['craving'] == ''

@pytest.mark.parametrize('route', ['register','login','logout'])
def test_auth_csrf_origin_json_and_body_bounds(client, route):
    h = headers(client)
    path = '/api/auth/' + route
    body = {'email':'sample@example.invalid','password':PASSWORD,'state_revision':0} if route=='register' else ({'email':'sample@example.invalid','password':PASSWORD} if route=='login' else {})
    assert client.post(path, json=body).status_code == 403
    assert client.post(path, json=body, headers={**h,'Origin':'http://127.0.0.1.evil'}).status_code == 403
    assert client.post(path, json=body, headers={**h,'Origin':'null'}).status_code == 403
    assert client.post(path, json=body, headers={**h,'X-ForkCast-Workspace':'wrong'}).status_code == 409
    assert client.post(path, content='{}', headers={**h,'Content-Type':'text/plain'}).status_code == 415
    j = {**h, 'Content-Type':'application/json'}
    for raw in ('{', '[]', 'null', '{"extra":true}'):
        result = client.post(path, content=raw, headers=j)
        assert result.status_code == 422
        assert result.json() == {'detail':'Invalid request'}
    assert client.post(path, content=iter([b' '*1000]*5), headers=j).status_code == 413

@pytest.mark.parametrize('change', [
    {'email':'no-address'}, {'email':'x'*255+'@example.invalid'}, {'email':False},
    {'password':'short'}, {'password':'x'*129}, {'password':True},
    {'state_revision':True}, {'state_revision':-1}, {'state_revision':'0'},
    {'transfer_guest':1}, {'transfer_guest':'true'}, {'unexpected':'field'},
])
def test_register_validation_never_echoes_payload(client, change):
    payload = {'email':'sample@example.invalid','password':PASSWORD,'transfer_guest':False,'state_revision':0,**change}
    result = client.post('/api/auth/register', json=payload, headers=headers(client))
    assert result.status_code == 422
    assert result.json() == {'detail':'Invalid request'}
    assert PASSWORD not in result.text
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT count(*) FROM accounts').fetchone()[0] == 0


def test_wrong_unknown_duplicate_and_salted_passwords(client):
    assert register(client).status_code == 200
    b = TestClient(client.app)
    h = headers(b)
    for email in ('sample-a@example.invalid','unknown@example.invalid'):
        r = b.post('/api/auth/login', json={'email':email,'password':'wrong but long password'}, headers=h)
        assert r.status_code == 401 and r.json() == {'detail':'Invalid email or password'}
    assert register(b).status_code == 409
    assert register(b,'sample-b@example.invalid').status_code == 200
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        hashes = [row[0] for row in db.execute('SELECT password_hash FROM accounts')]
        assert len(set(hashes)) == 2
        dump = '\n'.join(db.iterdump())
        assert PASSWORD not in dump
        assert client.cookies['forkcast_session'] not in dump
        assert b.cookies['forkcast_session'] not in dump


def test_password_spaces_and_unicode_are_not_trimmed_or_truncated(client):
    password = '  synthetic long password é 🥣  '
    result = client.post('/api/auth/register', json={'email':' Sample-A@Example.Invalid ','password':password,'state_revision':0}, headers=headers(client))
    assert result.status_code == 200
    assert result.json()['account']['email'] == 'sample-a@example.invalid'
    client.post('/api/auth/logout', json={}, headers=headers(client))
    h = headers(client)
    assert client.post('/api/auth/login', json={'email':'sample-a@example.invalid','password':password.strip()}, headers=h).status_code == 401
    assert client.post('/api/auth/login', json={'email':'sample-a@example.invalid','password':password}, headers=h).status_code == 200

@pytest.mark.parametrize('status', ['queued','running','cancelling','interrupted','stale'])
def test_transfer_conflict_is_atomic_and_preserves_guest(client, status):
    from backend.storage import guest_id
    h = headers(client)
    ident = guest_id(client.cookies['forkcast_guest'])
    state = client.get('/api/state').json()['state']
    state['craving'] = 'do not lose this'
    assert client.put('/api/state', json={'state':state,'revision':0}, headers=h).status_code == 200
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        if status != 'stale':
            db.execute('INSERT INTO import_jobs VALUES (?,?,?,?,?,?)', ('busy',ident,status,0,0,json.dumps({'guest_id':ident})))
    result = register(client, transfer=True, revision=0 if status=='stale' else 1)
    assert result.status_code == 409
    assert client.get('/api/state').json() == {'state':state,'revision':1}
    assert not client.cookies.get('forkcast_session')
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT count(*) FROM accounts').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM auth_sessions').fetchone()[0] == 0
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def test_register_false_preserves_guest_and_account_clear_keeps_identity(client):
    h = headers(client)
    old = client.cookies['forkcast_guest']
    state = client.get('/api/state').json()['state']
    state['craving'] = 'guest stays guest'
    client.put('/api/state',json={'state':state,'revision':0}, headers=h)
    account = register(client, revision=1).json()['account']
    account_h = headers(client)
    assert client.get('/api/state', headers=account_h).json()['state']['craving'] == ''
    assert client.request('DELETE','/api/state',json={'revision':0},headers=account_h).status_code == 200
    assert client.get('/api/auth/session').json()['account'] == account
    other = TestClient(client.app)
    other.cookies.set('forkcast_guest',old)
    assert other.get('/api/state').json()['state']['craving'] == 'guest stays guest'
    client.post('/api/auth/logout',json={},headers=account_h)
    assert client.post('/api/auth/login',json={'email':account['email'],'password':PASSWORD},headers=headers(client)).status_code == 200
    assert client.get('/api/auth/session').json()['account'] == account
    assert client.get('/api/state',headers=headers(client)).json()['revision'] == 1


def test_cross_account_canonical_and_job_ids_cannot_be_read_or_mutated(client):
    from backend.storage import guest_id
    register(client)
    ah = headers(client)
    menu = {'restaurant_name':'Private diner','items':[{'name':'Private soup'}]}
    saved_menu = client.put('/api/menu',json={'menu':menu,'state_revision':0,'menu_revision':0},headers=ah).json()
    dish_id = saved_menu['menu']['items'][0]['id']
    review = client.post('/api/feedback',json={'state_revision':0,'personalization_revision':0,'menu_revision':1,
        'item_id':dish_id,'dish':'','rating':5,'notes':'private smoky taste'},headers=ah).json()['personalization']['reviews'][0]
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        ident = db.execute('SELECT workspace_id FROM accounts').fetchone()[0]
        personal = json.loads(db.execute('SELECT data FROM personalization WHERE guest_id=?',(ident,)).fetchone()[0])
        personal['preferences'] = [{'id':'private-pref','term':'smoky','polarity':'like','status':'confirmed','origin':'ai','evidence':[{'review_id':review['id'],'quote':'private smoky taste'}]}]
        db.execute('UPDATE personalization SET data=? WHERE guest_id=?',(json.dumps(personal),ident))
        db.execute('INSERT INTO import_jobs VALUES (?,?,?,?,?,?)',('private-job',ident,'complete',0,0,json.dumps({'id':'private-job','guest_id':ident,'status':'complete','batches':[]})))
    b = TestClient(client.app)
    register(b,'sample-b@example.invalid')
    bh = headers(b)
    assert b.get('/api/state',headers=bh).json()['state']['feedback'] == []
    assert b.get('/api/menu',headers=bh).json()['menu'] is None
    assert b.get('/api/personalization',headers=bh).json()['preferences'] == []
    assert b.get('/api/menu/import-jobs/active',headers=bh).json() == {'job':None}
    assert b.get('/api/menu/import-jobs/latest',headers=bh).json() == {'job':None}
    assert b.get('/api/menu/import-jobs/private-job',headers=bh).status_code == 404
    assert b.post('/api/menu/import-jobs/private-job/cancel',json={},headers=bh).status_code == 404
    assert b.post('/api/menu/import-jobs/private-job/retry',json={'state_revision':0,'menu_revision':0},headers=bh).status_code == 404
    version = {'state_revision':0,'personalization_revision':0}
    assert b.patch('/api/feedback/'+review['id'],json={**version,'dish':'Private soup','rating':1,'notes':''},headers=bh).status_code == 404
    assert b.request('DELETE','/api/feedback/'+review['id'],json=version,headers=bh).status_code == 404
    assert b.patch('/api/personalization/preferences/private-pref',json={**version,'term':'smoky','polarity':'avoid','status':'confirmed'},headers=bh).status_code == 404
    assert b.request('DELETE','/api/personalization/preferences/private-pref',json=version,headers=bh).status_code == 404
    assert client.get('/api/personalization',headers=ah).json()['reviews'][0]['id'] == review['id']
    assert client.get('/api/menu',headers=ah).json()['menu']['items'][0]['id'] == dish_id
    # Even disclosure of a seed must not make an anonymous cookie an account credential.
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        seed = db.execute('SELECT workspace_seed FROM accounts WHERE workspace_id=?',(ident,)).fetchone()[0]
    anon = TestClient(client.app)
    anon.cookies.set('forkcast_guest',seed)
    assert anon.get('/api/state').status_code == 401


def test_hash_concurrency_bound_rejects_excess_work(client):
    from backend.auth import HASH_SLOTS
    assert HASH_SLOTS.acquire(blocking=False)
    assert HASH_SLOTS.acquire(blocking=False)
    try:
        assert register(client).status_code == 429
        assert client.post('/api/auth/login',json={'email':'missing@example.invalid','password':PASSWORD},headers=headers(client)).status_code == 429
    finally:
        HASH_SLOTS.release()
        HASH_SLOTS.release()
    assert register(client).status_code == 200


def test_source_throttle_ignores_forged_forwarded_addresses(client):
    h = headers(client)
    codes = [client.post('/api/auth/login',json={'email':f'unknown-{i}@example.invalid','password':PASSWORD},
                         headers={**h,'X-Forwarded-For':f'192.0.2.{i}'}).status_code for i in range(41)]
    assert codes[:40] == [401]*40
    assert codes[-1] == 429


def test_other_signed_in_session_survives_logout(client):
    register(client)
    b = TestClient(client.app)
    assert b.post('/api/auth/login',json={'email':'sample-a@example.invalid','password':PASSWORD},headers=headers(b)).status_code == 200
    bh = headers(b)
    client.post('/api/auth/logout',json={},headers=headers(client))
    assert b.get('/api/state',headers=bh).status_code == 200


def test_schema_four_migration_preserves_all_legacy_rows(tmp_path):
    from backend.storage import guest_id, empty_state
    from backend.main_db import connect
    settings = Settings(db_path=tmp_path/'legacy.db')
    db = connect(settings)
    db.close()
    cookie='L'*43
    ident=guest_id(cookie)
    with sqlite3.connect(settings.db_path) as db:
        db.execute('DROP TABLE auth_sessions')
        db.execute('DROP TABLE accounts')
        db.execute('DROP TABLE auth_limits')
        db.execute('PRAGMA user_version=4')
        db.execute('INSERT INTO guests VALUES (?,?,?,?,?)',(ident,int(time.time())+10000,json.dumps(empty_state()),8,0))
        db.execute('INSERT INTO workflows VALUES (?,?,?,?,?)',(ident,7,None,None,None))
        db.execute('INSERT INTO personalization VALUES (?,?,?)',(ident,6,json.dumps({'reviews':[],'preferences':[]})))
        db.execute('INSERT INTO import_jobs VALUES (?,?,?,?,?,?)',('legacy-job',ident,'complete',0,0,json.dumps({'guest_id':ident})))
        before={table:db.execute('SELECT * FROM '+table).fetchall() for table in ('guests','workflows','personalization','import_jobs')}
    c=TestClient(create_app(settings))
    c.cookies.set('forkcast_guest',cookie)
    assert c.get('/api/auth/session').status_code == 200
    with sqlite3.connect(settings.db_path) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 5
        assert all(db.execute('SELECT * FROM '+table).fetchall() == rows for table,rows in before.items())
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def test_unknown_identifier_still_performs_real_dummy_verification(client, monkeypatch):
    from backend import auth
    real = auth.PASSWORDS
    seen = []
    class ObservedHasher:
        def verify(self, encoded, password):
            seen.append(encoded)
            return real.verify(encoded, password)
    monkeypatch.setattr(auth, 'PASSWORDS', ObservedHasher())
    response = client.post('/api/auth/login', json={'email':'unknown@example.invalid','password':PASSWORD}, headers=headers(client))
    assert response.status_code == 401
    assert seen == [auth.DUMMY_HASH]


def test_omitted_transfer_flag_defaults_to_no_transfer(client):
    h = headers(client)
    state = client.get('/api/state').json()['state']
    state['craving'] = 'not automatic'
    client.put('/api/state',json={'state':state,'revision':0},headers=h)
    result = client.post('/api/auth/register',json={'email':'sample@example.invalid','password':PASSWORD,'state_revision':1},headers=h)
    assert result.status_code == 200
    assert client.get('/api/state',headers=headers(client)).json()['state']['craving'] == ''
