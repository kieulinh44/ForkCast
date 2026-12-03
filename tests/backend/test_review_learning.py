"""Offline, isolated regressions for explicit review-save learning requests."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from backend.config import Settings, Service

H = {'X-ForkCast-Request': '1'}


@pytest.fixture
def client(tmp_path, monkeypatch):
    import backend.config as config
    monkeypatch.setattr(config, 'dotenv_values', lambda path: {})
    monkeypatch.setenv('FORKCAST_DB_PATH', str(tmp_path/'module-import.db'))
    from backend.main import create_app
    c = TestClient(create_app(Settings(db_path=tmp_path/'learning.db',
        text=Service('https://text.invalid/v1', 'fake-text', 'text-test'),
        vision=Service('https://vision.invalid/v1', 'fake-vision', 'vision-test'),
        personalization_service='vision')))
    c.get('/api/state')
    c.app.state.model_transport = httpx.MockTransport(lambda request: pytest.fail('Unexpected AI call'))
    return c


def versions(c):
    data = c.get('/api/personalization').json()
    return {k:data[k] for k in ('state_revision', 'personalization_revision')}


def add(c, notes='I love smoky flavor'):
    response = c.post('/api/feedback', headers=H, json={**versions(c), 'dish':'Rice', 'rating':5, 'notes':notes})
    assert response.status_code == 200, response.text
    return response.json()['personalization']['reviews'][-1]


def proposal(r, term='smoky'):
    return {'term':term, 'polarity':'like', 'evidence':[{'review_id':r['id'], 'quote':r['notes']}]}


def reply(c, prefs, seen):
    def respond(request):
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={'model':'vision-test', 'choices':[{'finish_reason':'stop', 'message':{'content':json.dumps({'preferences':prefs})}}]})
    c.app.state.model_transport = httpx.MockTransport(respond)


def analyze(c, **fields):
    return c.post('/api/personalization/analyze', headers=H, json={**versions(c), **fields})


def test_descriptive_food_evaluations_are_supported_without_requiring_i_like(client):
    r = add(client, 'Tofu was flavorful. The sauce was too salty.')
    seen = []
    reply(client, [proposal(r, 'flavorful')], seen)
    result = analyze(client, apply=True, review_id=r['id'])
    assert result.status_code == 200
    system = seen[0][1]['messages'][0]['content']
    assert 'positive and negative descriptions' in system
    assert 'too salty' in system
    assert 'thick or thin' in system
    assert result.json()['personalization']['preferences'][0]['status'] == 'confirmed'


def test_personalization_service_configuration(monkeypatch):
    import backend.config as config
    monkeypatch.setattr(config, 'dotenv_values', lambda path: {})
    monkeypatch.setenv('FORKCAST_PERSONALIZATION_SERVICE', 'vision')
    settings = Settings.from_env()
    assert settings.personalization_service == 'vision'
    assert settings.personalization is settings.vision
    default = Settings()
    assert default.personalization_service == 'text'
    assert default.personalization is default.text
    for name in ('', 'unknown', 'db_path', 'VISION'):
        with pytest.raises(ValueError, match='Personalization service must be text or vision'):
            Settings(personalization_service=name)


def test_targeted_apply_is_active_text_only_vision_and_changes_workflow_digest(client):
    from backend.workflow import read_workflow, context_digest
    old = add(client, 'I love lime')
    target = add(client)
    before = client.get('/api/personalization').json()
    _, original_context = read_workflow(client.app.state.settings, client.cookies.get('forkcast_guest'))
    seen = []
    reply(client, [proposal(target)], seen)
    response = analyze(client, apply=True, review_id=target['id'])
    assert response.status_code == 200, response.text
    data = response.json()
    p = data['personalization']['preferences'][0]
    assert p['status'] == 'confirmed' and p['origin'] == 'ai'
    assert data['personalization']['reviews'] == before['reviews'] == [old, target]
    assert data['state'] == client.get('/api/state').json()['state']
    assert data['state']['profile'] == {}
    assert len(seen) == 1
    url, payload = seen[0]
    assert url == 'https://vision.invalid/v1/chat/completions'
    assert payload['model'] == 'vision-test'
    assert all(isinstance(m['content'], str) for m in payload['messages'])
    assert json.loads(payload['messages'][1]['content']) == {'reviews':[{'review_id':target['id'], 'notes':target['notes']}]}
    _, context = read_workflow(client.app.state.settings, client.cookies.get('forkcast_guest'))
    assert context['confirmed_preferences'] == [{k:p[k] for k in ('id','term','polarity','evidence')}]
    assert context_digest(context) != context_digest(original_context)
    health = client.get('/api/health').json()
    assert health['personalization_service'] == 'vision'
    assert 'vision.invalid' not in json.dumps(health) and 'vision-test' not in json.dumps(health)


def test_apply_promotes_only_exact_ai_match_and_deduplicates_without_editing_manual_tastes(client):
    r = add(client, 'I love smoky lime flavor')
    seen = []
    reply(client, [proposal(r), proposal(r, 'lime'), proposal(r, 'flavor')], seen)
    initial = analyze(client).json()['personalization']['preferences']
    smoky, lime, flavor = initial
    edited = client.patch('/api/personalization/preferences/'+lime['id'], headers=H,
        json={**versions(client), 'term':'lime', 'polarity':'avoid', 'status':'suggested'})
    assert edited.status_code == 200
    manual = edited.json()['personalization']['preferences'][1]
    reply(client, [proposal(r), proposal(r), {**proposal(r, 'lime'), 'polarity':'avoid'}], seen)
    response = analyze(client, apply=True, review_id=r['id'])
    assert response.status_code == 200, response.text
    prefs = response.json()['personalization']['preferences']
    assert prefs == [{**smoky, 'status':'confirmed'}, manual, flavor]
    again = analyze(client, apply=True, review_id=r['id'])
    assert again.status_code == 200
    assert again.json()['personalization']['preferences'] == prefs


@pytest.mark.parametrize('total,active,promote', [(20,20,False), (21,20,True), (50,0,False)])
def test_apply_limits_are_atomic_without_dropping_old_preferences(client, total, active, promote):
    from backend.storage import connection, guest_id
    r = add(client)
    prefs = [{**proposal(r), 'id':f'p{i}', 'term':f'existing{i}', 'origin':'ai',
        'status':'confirmed' if i < active else 'suggested'} for i in range(total)]
    if promote:
        prefs[-1].update(proposal(r))
    with connection(client.app.state.settings) as db:
        db.execute('UPDATE personalization SET data=? WHERE guest_id=?',
            (json.dumps({'reviews':[r], 'preferences':prefs}), guest_id(client.cookies.get('forkcast_guest'))))
    before = client.get('/api/personalization').json()
    reply(client, [proposal(r)], [])
    result = analyze(client, apply=True, review_id=r['id'])
    assert result.status_code == 422, result.text
    assert client.get('/api/personalization').json() == before


@pytest.mark.parametrize('notes', ['', '   ', 'I love smoky flavor because of my allergy',
    'I love smoky flavor ' + 'ordinary words ' * 90 + 'anaphylaxis'])
def test_empty_or_sensitive_target_is_unchanged_no_model_call(client, notes):
    add(client)
    target = add(client, notes)
    before = client.get('/api/personalization').json()
    response = analyze(client, apply=True, review_id=target['id'])
    assert response.status_code == 200, response.text
    assert response.json()['personalization'] == before
    assert client.get('/api/personalization').json() == before


def test_unknown_or_foreign_review_is_404_without_call(client):
    other = TestClient(client.app)
    other.get('/api/state')
    foreign = add(other)
    before = client.get('/api/personalization').json()
    for ident in ('missing', foreign['id']):
        response = analyze(client, apply=True, review_id=ident)
        assert response.status_code == 404, response.text
    assert client.get('/api/personalization').json() == before


@pytest.mark.parametrize('fields', [{'apply':'true'}, {'apply':1}, {'apply':None},
    {'review_id':''}, {'review_id':'contains space'}, {'review_id':1}, {'status':'confirmed'}])
def test_analyze_input_remains_strict(client, fields):
    add(client)
    assert analyze(client, **fields).status_code == 422


@pytest.mark.parametrize('bad', ['foreign', 'invented', 'status', 'origin'])
def test_apply_validates_entire_response_before_writes(client, bad):
    r = add(client)
    seen = []
    reply(client, [proposal(r)], seen)
    assert analyze(client).status_code == 200
    before = client.get('/api/personalization').json()
    invalid = proposal(r)
    if bad == 'foreign':
        invalid['evidence'] = [{'review_id':'missing', 'quote':r['notes']}]
    elif bad == 'invented':
        invalid['term'] = 'invented'
    else:
        invalid[bad] = 'confirmed' if bad == 'status' else 'ai'
    reply(client, [proposal(r), invalid], seen)
    result = analyze(client, apply=True, review_id=r['id'])
    assert result.status_code == 502, result.text
    assert client.get('/api/personalization').json() == before


def test_other_saved_review_cannot_support_targeted_output(client):
    old = add(client, 'I love lime')
    target = add(client)
    before = client.get('/api/personalization').json()
    reply(client, [proposal(target), proposal(old, 'lime')], [])
    assert analyze(client, apply=True, review_id=target['id']).status_code == 502
    assert client.get('/api/personalization').json() == before


@pytest.mark.parametrize('failure,expected', [('timeout',504), ('unavailable',503), ('invalid',502)])
def test_selected_vision_failure_never_retries_or_falls_back_and_preserves_reviews(client, failure, expected):
    r = add(client)
    before = client.get('/api/personalization').json()
    calls = []
    def fail(request):
        calls.append(str(request.url))
        if failure == 'timeout':
            raise httpx.ReadTimeout('synthetic private provider details')
        if failure == 'unavailable':
            raise httpx.ConnectError('synthetic private provider details')
        return httpx.Response(200, json={'private':'provider detail'})
    client.app.state.model_transport = httpx.MockTransport(fail)
    response = analyze(client, apply=True, review_id=r['id'])
    assert response.status_code == expected, response.text
    assert calls == ['https://vision.invalid/v1/chat/completions']
    assert 'private' not in response.text and 'vision.invalid' not in response.text
    assert client.get('/api/personalization').json() == before


def test_unconfigured_selected_vision_never_calls_configured_text(tmp_path, monkeypatch):
    import backend.config as config_module
    monkeypatch.setattr(config_module, 'dotenv_values', lambda path: {})
    monkeypatch.setenv('FORKCAST_DB_PATH', str(tmp_path/'module-import.db'))
    from backend.main import create_app
    config = Settings(db_path=tmp_path/'unconfigured.db', text=Service('https://text.invalid/v1','fake','text-test'), personalization_service='vision')
    c = TestClient(create_app(config))
    c.get('/api/state')
    c.app.state.model_transport = httpx.MockTransport(lambda request: pytest.fail('No fallback permitted'))
    r = add(c)
    before = c.get('/api/personalization').json()
    assert analyze(c, apply=True, review_id=r['id']).status_code == 503
    assert c.get('/api/personalization').json() == before


@pytest.mark.parametrize('change', ['write', 'clear', 'reset', 'review_edit'])
def test_late_apply_is_rejected_after_concurrent_change(client, change):
    r = add(client)
    saved_versions = versions(client)
    def change_while_model_runs(request):
        if change == 'write':
            state = client.get('/api/state').json()
            state['state']['craving'] = 'new craving'
            result = client.put('/api/state', headers=H, json=state)
        elif change == 'clear':
            result = client.request('DELETE', '/api/state', headers=H, json={'revision':saved_versions['state_revision']})
        elif change == 'reset':
            result = client.request('DELETE', '/api/personalization/preferences', headers=H, json=saved_versions)
        else:
            result = client.patch('/api/feedback/'+r['id'], headers=H, json={**saved_versions,
                'dish':'Rice', 'rating':4, 'notes':'new review notes'})
        assert result.status_code == 200, result.text
        return httpx.Response(200, json={'model':'vision-test', 'choices':[{'finish_reason':'stop',
            'message':{'content':json.dumps({'preferences':[proposal(r)]})}}]})
    client.app.state.model_transport = httpx.MockTransport(change_while_model_runs)
    result = client.post('/api/personalization/analyze', headers=H,
        json={**saved_versions, 'apply':True, 'review_id':r['id']})
    assert result.status_code == 409, result.text
    final = client.get('/api/personalization').json()
    assert final['preferences'] == []
    assert [review['notes'] for review in final['reviews']] == ([] if change == 'clear' else
        ['new review notes'] if change == 'review_edit' else [r['notes']])


@pytest.mark.parametrize('transition', ['logout', 'expire'])
def test_authenticated_apply_rechecks_authorization_before_publication(client, transition):
    from backend.storage import connection
    c = TestClient(client.app, base_url='http://127.0.0.1')
    bootstrap = c.get('/api/auth/session').json()
    registration = c.post('/api/auth/register', headers={**H, 'X-ForkCast-Workspace':bootstrap['workspace_nonce']},
        json={'email':'synthetic-learning@example.invalid', 'password':'synthetic password only 123',
            'transfer_guest':False, 'state_revision':0})
    assert registration.status_code == 200, registration.text
    headers = {**H, 'X-ForkCast-Workspace':registration.json()['workspace_nonce']}
    before = c.get('/api/personalization', headers=headers).json()
    version = {key:before[key] for key in ('state_revision','personalization_revision')}
    saved = c.post('/api/feedback', headers=headers, json={**version, 'dish':'Rice', 'rating':5, 'notes':'I love smoky flavor'})
    assert saved.status_code == 200, saved.text
    personal = saved.json()['personalization']
    version = {key:personal[key] for key in ('state_revision','personalization_revision')}
    r = personal['reviews'][0]
    def revoke(request):
        if transition == 'logout':
            # A separate browser request must not inherit the model worker's
            # captured account ContextVar (TestClient otherwise copies it).
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(1) as pool:
                logout = pool.submit(c.post, '/api/auth/logout', headers=headers, json={}).result(5)
            assert logout.status_code == 200, logout.text
        else:
            with connection(c.app.state.settings) as db:
                db.execute('UPDATE auth_sessions SET expires_at=0')
        return httpx.Response(200, json={'model':'vision-test', 'choices':[{'finish_reason':'stop',
            'message':{'content':json.dumps({'preferences':[proposal(r)]})}}]})
    c.app.state.model_transport = httpx.MockTransport(revoke)
    result = c.post('/api/personalization/analyze', headers=headers,
        json={**version, 'apply':True, 'review_id':r['id']})
    assert result.status_code == 401, result.text
    with connection(c.app.state.settings) as db:
        rows = db.execute('SELECT data FROM personalization').fetchall()
    assert any(json.loads(row[0])['reviews'] == [r] for row in rows)
    assert all(json.loads(row[0])['preferences'] == [] for row in rows)


def test_review_crud_gets_and_resets_remain_no_ai_for_legacy_clients(client):
    r = add(client)
    assert client.get('/api/health').status_code == 200
    assert client.get('/api/state').status_code == 200
    assert client.get('/api/menu').status_code == 200
    edited = client.patch('/api/feedback/'+r['id'], headers=H,
        json={**versions(client), 'dish':'Rice', 'rating':4, 'notes':'I love lime'})
    assert edited.status_code == 200, edited.text
    assert edited.json()['personalization']['preferences'] == []
    assert client.request('DELETE', '/api/personalization/preferences', headers=H, json=versions(client)).status_code == 200
    assert client.request('DELETE', '/api/feedback/'+r['id'], headers=H, json=versions(client)).status_code == 200
    add(client)
    assert client.request('DELETE', '/api/feedback', headers=H, json=versions(client)).status_code == 200


def test_apply_without_target_keeps_latest_twenty_safe_notes_bound(client):
    # Legacy import seeds a bounded journal without invoking inference.
    state = client.get('/api/state').json()
    state['state']['feedback'] = [{'dish':'Rice', 'rating':5, 'notes':f'I love smoky flavor {i}'} for i in range(21)]
    state['state']['feedback'].extend([{'dish':'Rice', 'rating':1, 'notes':'I love lime because of allergy'}] * 20)
    assert client.put('/api/state', headers=H, json=state).status_code == 200
    before = client.get('/api/personalization').json()
    seen = []
    reply(client, [proposal(before['reviews'][20])], seen)
    response = analyze(client, apply=True)
    assert response.status_code == 200, response.text
    supplied = json.loads(seen[0][1]['messages'][1]['content'])['reviews']
    assert supplied == [{'review_id':r['id'], 'notes':r['notes']} for r in before['reviews'][1:21]]
    assert response.json()['personalization']['preferences'][0]['status'] == 'confirmed'
    assert response.json()['personalization']['reviews'] == before['reviews']


def test_stale_apply_is_rejected_before_model_call(client):
    r = add(client)
    stale = versions(client)
    add(client, 'I love lime')
    response = client.post('/api/personalization/analyze', headers=H,
        json={**stale, 'apply':True, 'review_id':r['id']})
    assert response.status_code == 409, response.text
