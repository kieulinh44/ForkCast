"""Offline regressions for atomic lazy history and full-source taste evidence."""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from backend.config import Settings, Service

# Importing the app must not read private dotenv configuration.
with patch.object(Settings, 'from_env', return_value=Settings()):
    from backend.main import create_app

from backend import personalization
from backend.storage import connection, guest_id

H = {'X-ForkCast-Request': '1'}


@pytest.fixture
def client(tmp_path):
    c = TestClient(create_app(Settings(db_path=tmp_path/'test.db',
        text=Service('https://example.invalid/v1', 'fake', 'test'))))
    c.get('/api/state')
    c.app.state.model_transport = httpx.MockTransport(
        lambda request: pytest.fail('GETs must never call AI'))
    return c


def seed_legacy(client):
    state = client.get('/api/state').json()
    state['state']['feedback'] = [{'dish':'Rice', 'rating':5, 'notes':'PRIVATE OLD JOURNAL'}]
    response = client.put('/api/state', headers=H, json=state)
    assert response.status_code == 200, response.text
    return response.json()


def race_legacy_write(client, monkeypatch, endpoint, clear):
    saved = seed_legacy(client)
    entered, writer_started, writer_done, release = (Event() for _ in range(4))
    original = personalization.ensure_data

    def paused(db, ident, state):
        entered.set()
        assert release.wait(5)
        return original(db, ident, state)

    monkeypatch.setattr(personalization, 'ensure_data', paused)
    def write():
        writer_started.set()
        try:
            if clear:
                return client.request('DELETE', '/api/state', headers=H,
                                      json={'revision':saved['revision']})
            saved['state']['feedback'][0]['notes'] = 'NEW JOURNAL'
            return client.put('/api/state', headers=H, json=saved)
        finally:
            writer_done.set()

    with ThreadPoolExecutor(2) as pool:
        reading = pool.submit(client.get, endpoint)
        try:
            assert entered.wait(5)
            writing = pool.submit(write)
            assert writer_started.wait(5)
            # A correct snapshot queues the writer. Never require it to finish
            # while the reader owns the short lock (an artificial deadlock).
            writer_done.wait(0.2)
        finally:
            release.set()
        assert reading.result(5).status_code == 200
        response = writing.result(5)
        assert response.status_code == 200, response.text
    final = client.get('/api/personalization').json()
    assert [r['notes'] for r in final['reviews']] == ([] if clear else ['NEW JOURNAL'])
    assert client.get('/api/state').json()['state']['feedback'] == (
        [] if clear else saved['state']['feedback'])


@pytest.mark.parametrize('endpoint', ['/api/personalization', '/api/menu'])
@pytest.mark.parametrize('clear', [True, False], ids=['clear', 'legacy_replace'])
def test_get_cannot_restore_obsolete_legacy_history(client, monkeypatch, endpoint, clear):
    race_legacy_write(client, monkeypatch, endpoint, clear)


@pytest.mark.parametrize('endpoint', ['/api/personalization', '/api/menu'])
@pytest.mark.parametrize('legacy', [False, True], ids=['new_guest', 'legacy_history'])
def test_parallel_first_gets_have_one_stable_legacy_import(client, monkeypatch, endpoint, legacy):
    if legacy:
        seed_legacy(client)
    selected, release, second_started, second_done = (Event() for _ in range(4))
    original = personalization.ensure_data

    def observed(db, ident, state):
        class Observed:
            def execute(self, sql, args=()):
                cursor = db.execute(sql, args)
                if sql.startswith('SELECT revision, data FROM personalization') and not selected.is_set():
                    row = cursor.fetchone()
                    assert row is None
                    selected.set()
                    assert release.wait(5)
                    class Result:
                        def fetchone(self):
                            return row
                    return Result()
                return cursor
        return original(Observed(), ident, state)

    monkeypatch.setattr(personalization, 'ensure_data', observed)

    def second_get():
        second_started.set()
        try:
            return client.get(endpoint)
        finally:
            second_done.set()

    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(client.get, endpoint)
        try:
            assert selected.wait(5)
            second = pool.submit(second_get)
            assert second_started.wait(5)
            second_done.wait(0.2)
        finally:
            release.set()
        responses = [first.result(5), second.result(5)]
    assert [r.status_code for r in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    final = client.get('/api/personalization').json()
    assert len(final['reviews']) == (1 if legacy else 0)
    assert client.get('/api/personalization').json() == final
    with connection(client.app.state.settings) as db:
        assert db.execute('SELECT count(*) FROM personalization').fetchone()[0] == 1
    if endpoint == '/api/personalization':
        assert responses[0].json() == final


def versions(client):
    data = client.get('/api/personalization').json()
    return {key:data[key] for key in ('state_revision', 'personalization_revision')}


def model_reply(client, preferences, seen):
    def respond(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={'model':'test', 'choices':[{
            'finish_reason':'stop', 'message':{'content':json.dumps({'preferences':preferences})}}]})
    client.app.state.model_transport = httpx.MockTransport(respond)


@pytest.mark.parametrize('notes', [
    'I avoid peanut because of anaphylaxis.',
    'I avoid peanut. ' + 'ordinary food words ' * 60 + 'anaphylaxis.',
])
def test_full_medical_notes_are_never_sent_even_when_excerpt_looks_safe(client, notes):
    saved = client.get('/api/state').json()
    saved['state']['profile'] = {'allergies':'eggs', 'dietary':'user only'}
    saved['state']['feedback'] = [{'dish':'Rice', 'rating':3, 'notes':notes}]
    assert client.put('/api/state', headers=H, json=saved).status_code == 200
    before = client.get('/api/personalization').json()
    review = before['reviews'][0]
    seen = []
    model_reply(client, [{'term':'peanut', 'polarity':'avoid',
        'evidence':[{'review_id':review['id'], 'quote':'I avoid peanut'}]}], seen)
    response = client.post('/api/personalization/analyze', headers=H, json=versions(client))
    assert response.status_code == 200, response.text
    assert seen == []
    assert response.json()['personalization'] == before
    assert client.get('/api/state').json()['state'] == saved['state']


@pytest.mark.parametrize('action', ['confirm', 'ranking_context'])
def test_old_preferences_cannot_use_medical_source_subquotes(client, action):
    saved = client.get('/api/state').json()
    saved['state']['feedback'] = [{'dish':'Rice', 'rating':3,
        'notes':'I avoid peanut because of anaphylaxis.'}]
    assert client.put('/api/state', headers=H, json=saved).status_code == 200
    before = client.get('/api/personalization').json()
    pref = {'id':'old-pref', 'term':'peanut', 'polarity':'avoid', 'origin':'ai',
        'status':'suggested' if action == 'confirm' else 'confirmed',
        'evidence':[{'review_id':before['reviews'][0]['id'], 'quote':'I avoid peanut'}]}
    data = {'reviews':before['reviews'], 'preferences':[pref]}
    with connection(client.app.state.settings) as db:
        db.execute('UPDATE personalization SET data=? WHERE guest_id=?',
            (json.dumps(data), guest_id(client.cookies.get('forkcast_guest'))))
    if action == 'confirm':
        response = client.patch('/api/personalization/preferences/old-pref', headers=H,
            json={**versions(client), 'term':'peanut', 'polarity':'avoid', 'status':'confirmed'})
        assert response.status_code == 422, response.text
    else:
        from backend.workflow import read_workflow
        _, state = read_workflow(client.app.state.settings, client.cookies.get('forkcast_guest'))
        assert state['confirmed_preferences'] == []
        assert state['relevant_feedback'] == []
    assert client.get('/api/personalization').json()['preferences'] == [pref]
    # A no-input Analyze is a no-op, including for pre-fix stored preferences.
    before_analyze = client.get('/api/personalization').json()
    response = client.post('/api/personalization/analyze', headers=H, json=versions(client))
    assert response.status_code == 200, response.text
    assert response.json()['personalization'] == before_analyze
    assert client.get('/api/state').json()['state'] == saved['state']


@pytest.mark.parametrize('excluded_proposal', [False, True])
def test_sensitive_sources_excluded_before_last_twenty_and_ids_fail_closed(client, excluded_proposal):
    saved = client.get('/api/state').json()
    saved['state']['feedback'] = [{'dish':'Rice', 'rating':5, 'notes':'I love smoky flavor'}] + [
        {'dish':'Rice', 'rating':3, 'notes':'I avoid peanut because of anaphylaxis.'}
        for _ in range(20)]
    assert client.put('/api/state', headers=H, json=saved).status_code == 200
    before = client.get('/api/personalization').json()
    good, bad = before['reviews'][0], before['reviews'][-1]
    proposal = {'term':'smoky', 'polarity':'like',
        'evidence':[{'review_id':good['id'], 'quote':'I love smoky flavor'}]}
    proposals = [proposal]
    if excluded_proposal:
        proposals.append({'term':'peanut', 'polarity':'avoid',
            'evidence':[{'review_id':bad['id'], 'quote':'I avoid peanut'}]})
    seen = []
    def respond(request):
        # Model I/O must run after the snapshot's write transaction closes.
        with connection(client.app.state.settings) as db:
            db.execute('BEGIN IMMEDIATE')
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={'model':'test', 'choices':[{
            'finish_reason':'stop', 'message':{'content':json.dumps({'preferences':proposals})}}]})
    client.app.state.model_transport = httpx.MockTransport(respond)
    response = client.post('/api/personalization/analyze', headers=H, json=versions(client))
    assert response.status_code == (502 if excluded_proposal else 200), response.text
    assert len(seen) == 1
    assert json.loads(seen[0]['messages'][1]['content']) == {
        'reviews':[{'review_id':good['id'], 'notes':good['notes']}]}
    after = client.get('/api/personalization').json()
    if excluded_proposal:
        assert after == before
    else:
        assert len(after['preferences']) == 1
        assert after['preferences'][0]['evidence'] == proposal['evidence']
        assert after['preferences'][0]['status'] == 'suggested'
    assert after['reviews'] == before['reviews']
    assert client.get('/api/state').json()['state'] == saved['state']


def test_legacy_put_preserves_linkage_and_derived_preferences_only_if_unchanged(client):
    response = client.put('/api/menu', headers=H, json={
        'state_revision':0, 'menu_revision':0,
        'menu':{'restaurant_name':'Diner', 'currency':'USD',
            'items':[{'name':'Rice', 'description':'Smoky rice', 'price':12}]}})
    assert response.status_code == 200, response.text
    menu = response.json()
    response = client.post('/api/feedback', headers=H, json={**versions(client),
        'dish':'', 'rating':5, 'notes':'I love smoky flavor',
        'item_id':menu['menu']['items'][0]['id'], 'menu_revision':menu['menu_revision']})
    assert response.status_code == 200, response.text
    review = response.json()['personalization']['reviews'][0]
    seen = []
    model_reply(client, [{'term':'smoky', 'polarity':'like',
        'evidence':[{'review_id':review['id'], 'quote':'I love smoky flavor'}]}], seen)
    response = client.post('/api/personalization/analyze', headers=H, json=versions(client))
    assert response.status_code == 200, response.text
    pref = response.json()['personalization']['preferences'][0]
    response = client.patch('/api/personalization/preferences/'+pref['id'], headers=H,
        json={**versions(client), 'term':'smoky', 'polarity':'like', 'status':'confirmed'})
    assert response.status_code == 200, response.text
    pref = response.json()['personalization']['preferences'][0]
    legacy = client.get('/api/state').json()
    legacy['state']['mood'] = 'Hearty'
    assert client.put('/api/state', headers=H, json=legacy).status_code == 200
    personal = client.get('/api/personalization').json()
    assert personal['reviews'] == [review]
    assert personal['preferences'] == [pref]
    # A workflow snapshot must not leak internal taste context into saved state.
    assert client.get('/api/menu').status_code == 200
    legacy = client.get('/api/state').json()
    assert 'confirmed_preferences' not in legacy['state']
    assert 'relevant_feedback' not in legacy['state']
    legacy['state']['feedback'][0]['notes'] = 'Changed review'
    assert client.put('/api/state', headers=H, json=legacy).status_code == 200
    personal = client.get('/api/personalization').json()
    assert personal['preferences'] == []
    assert personal['reviews'][0]['id'] != review['id']
    assert personal['reviews'][0]['origin'] == 'manual'
    assert 'menu_snapshot' not in personal['reviews'][0]
    assert len(seen) == 1
