"""Revoked worker finalization: real threads, isolated SQLite, no network/AI."""
import sqlite3
import threading
from threading import Event
from types import SimpleNamespace

import pytest

# This helper isolates dotenv/global-app storage BEFORE importing backend.main.
from test_auth import TestClient, PASSWORD, client, headers, register


@pytest.mark.parametrize('fetch_fails', [False, True])
def test_revoked_import_worker_exits_without_finalization_write(client, monkeypatch, fetch_fails):
    from backend import import_jobs, inference, pipeline, web_import
    from backend.config import Service

    entered, release = Event(), Event()
    workers, failures = [], []

    def forbidden(*args, **kwargs):
        raise AssertionError('revoked import must not call network or inference')

    def fetch(url, **kwargs):
        workers.append(threading.current_thread())
        entered.set()
        assert release.wait(5), 'fetch was not released'
        if fetch_fails:
            raise import_jobs.SourceError('Synthetic source failure.')
        return SimpleNamespace(url=url, content_type='text/plain', content=b'Soup 12')

    monkeypatch.setattr(threading, 'excepthook', failures.append)
    monkeypatch.setattr(inference, 'complete_json', forbidden)
    monkeypatch.setattr(pipeline, 'complete_json', forbidden)
    monkeypatch.setattr(web_import, 'fetch_public', forbidden)
    object.__setattr__(client.app.state.settings, 'text',
                       Service('https://example.invalid/v1','synthetic','text-test'))
    client.app.state.import_fetcher = fetch
    assert register(client).status_code == 200
    h = headers(client)
    stale = TestClient(client.app)
    stale.cookies.update(client.cookies)

    response = client.post('/api/menu/import-jobs', json={
        'url': 'https://example.invalid/menu', 'state_revision': 0, 'menu_revision': 0,
    }, headers=h)
    assert response.status_code == 202, response.text
    jid = response.json()['job']['id']
    path = client.app.state.settings.db_path
    try:
        assert entered.wait(5), 'worker did not enter fetch'
        with sqlite3.connect(path) as db:
            before = db.execute('SELECT status,data FROM import_jobs WHERE id=?', (jid,)).fetchone()
        assert client.post('/api/auth/logout', json={}, headers=h).status_code == 200
    finally:
        release.set()
        for worker in workers:
            worker.join(5)
            assert not worker.is_alive(), 'worker did not exit'

    # No authenticated cleanup write is allowed after logout, even on fetch errors.
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT status,data FROM import_jobs WHERE id=?', (jid,)).fetchone() == before
        assert db.execute('SELECT count(*) FROM workflows WHERE menu IS NOT NULL').fetchone()[0] == 0
    key = (str(path.resolve()), jid)
    with import_jobs._registry_lock:
        assert key not in import_jobs._registry
    assert stale.get('/api/menu/import-jobs/' + jid, headers=h).status_code == 401
    assert client.get('/api/menu/import-jobs/' + jid, headers=headers(client)).status_code == 404

    assert client.post('/api/auth/login', json={
        'email': 'sample-a@example.invalid', 'password': PASSWORD,
    }, headers=headers(client)).status_code == 200
    restored = headers(client)
    receipt = client.get('/api/menu/import-jobs/' + jid, headers=restored)
    assert receipt.status_code == 200, receipt.text
    job = receipt.json()['job']
    assert job['status'] == job['phase'] == 'interrupted'
    assert job['committed'] is False
    assert client.get('/api/menu', headers=restored).json()['menu'] is None
    assert failures == [], [(type(f.exc_value).__name__, str(f.exc_value)) for f in failures]
