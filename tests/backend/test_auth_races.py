"""Deterministic identity-transition races; no inference or network calls."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import pytest
from test_auth import TestClient, PASSWORD, headers, register, client


def test_guest_write_during_hashing_makes_transfer_conflict(client, monkeypatch):
    from backend import auth
    real = auth.PASSWORDS
    started, release = Event(), Event()
    class HeldHasher:
        def hash(self, password):
            started.set()
            assert release.wait(5)
            return real.hash(password)
    monkeypatch.setattr(auth, 'PASSWORDS', HeldHasher())
    h = headers(client)
    state = client.get('/api/state').json()['state']
    state['craving'] = 'newer guest change'
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(client.post, '/api/auth/register', json={'email':'race@example.invalid','password':PASSWORD,
                           'transfer_guest':True,'state_revision':0}, headers=h)
        assert started.wait(5)
        try:
            assert client.put('/api/state',json={'state':state,'revision':0},headers=h).status_code == 200
        finally:
            release.set()
        assert future.result().status_code == 409
    assert client.get('/api/state').json() == {'state':state,'revision':1}
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT count(*) FROM accounts').fetchone()[0] == 0


def test_two_new_accounts_cannot_transfer_same_guest(client):
    h = headers(client)
    other = TestClient(client.app)
    other.cookies.update(client.cookies)
    def attempt(c, email):
        return c.post('/api/auth/register',json={'email':email,'password':PASSWORD,'transfer_guest':True,'state_revision':0},headers=h).status_code
    with ThreadPoolExecutor(2) as pool:
        a = pool.submit(attempt,client,'a@example.invalid')
        b = pool.submit(attempt,other,'b@example.invalid')
        assert sorted([a.result(),b.result()]) == [200,409]
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT count(*) FROM accounts').fetchone()[0] == 1
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []


@pytest.mark.parametrize('transition', ['transfer','logout-switch','expire'])
def test_captured_pipeline_result_never_publishes_after_transition(client, monkeypatch, transition):
    from backend import pipeline
    from backend.check_endpoints import red_png
    started, release = Event(), Event()
    def held_facts(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return {'restaurant_name':'Synthetic only','currency':None,'items':[{'name':'Soup','description':'Soup','price':None,'price_note':''}]}
    monkeypatch.setattr(pipeline,'extract_photo_facts',held_facts)
    if transition != 'transfer':
        assert register(client).status_code == 200
    h = headers(client)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(client.post,'/api/menu/extract',json={'state_revision':0,'menu_revision':0,
                             'image_data':red_png()},headers=h)
        assert started.wait(5)
        try:
            if transition == 'transfer':
                assert register(client, transfer=True).status_code == 200
            elif transition == 'logout-switch':
                assert client.post('/api/auth/logout',json={},headers=h).status_code == 200
                assert register(client, 'b@example.invalid').status_code == 200
            else:
                with sqlite3.connect(client.app.state.settings.db_path) as db:
                    db.execute('UPDATE auth_sessions SET expires_at=0')
        finally:
            release.set()
        assert future.result().status_code == (403 if transition == 'transfer' else 401)
    if transition == 'expire':
        assert client.get('/api/auth/session').json()['account'] is None
    else:
        assert client.get('/api/menu',headers=headers(client)).json()['menu'] is None
    with sqlite3.connect(client.app.state.settings.db_path) as db:
        assert db.execute('SELECT count(*) FROM workflows WHERE menu IS NOT NULL').fetchone()[0] == 0


def test_authenticated_real_background_import_uses_captured_workspace(tmp_path):
    import json, time, httpx
    from types import SimpleNamespace
    from backend.config import Settings, Service
    from test_auth import create_app
    app = create_app(Settings(db_path=tmp_path/'account-job.db', text=Service('https://example.invalid/v1','synthetic','test')))
    app.state.import_fetcher = lambda url, **kwargs: SimpleNamespace(url=url, content_type='text/plain', content=b'Soup 12')
    app.state.model_transport = httpx.MockTransport(lambda request: httpx.Response(200,json={'model':'test','choices':[{'finish_reason':'stop','message':{'content':json.dumps({'items':[{'name':'Soup','price':12,'evidence':'Soup 12'}]})}}]}))
    c = TestClient(app)
    assert register(c).status_code == 200
    h = headers(c)
    response = c.post('/api/menu/import-jobs',json={'state_revision':0,'menu_revision':0,'url':'https://example.invalid/menu'},headers=h)
    assert response.status_code == 202
    jid = response.json()['job']['id']
    deadline = time.monotonic()+5
    while True:
        job = c.get('/api/menu/import-jobs/'+jid,headers=h).json()['job']
        if job['status'] not in ('queued','running','cancelling'):
            break
        assert time.monotonic() < deadline
        time.sleep(.01)
    assert job['status'] == 'complete' and job['committed'] is True
    assert c.get('/api/menu',headers=h).json()['menu']['items'][0]['name'] == 'Soup'
    outsider = TestClient(app)
    assert register(outsider,'other@example.invalid').status_code == 200
    assert outsider.get('/api/menu/import-jobs/'+jid,headers=headers(outsider)).status_code == 404
