"""Offline menu service roles; synthetic sources and model responses only."""
import json
from dataclasses import replace
from types import SimpleNamespace
import httpx
import pytest
from backend.config import Settings, Service


@pytest.fixture
def api(tmp_path, monkeypatch):
    from backend import config
    # Only the actual private dotenv is suppressed; fixture dotenv remains usable.
    original = config.dotenv_values
    private = config.ROOT / '.env'
    monkeypatch.setattr(config, 'dotenv_values', lambda path: {} if path == private else original(path))
    monkeypatch.setenv('FORKCAST_DB_PATH', str(tmp_path / 'module-import.db'))
    from backend.main import create_app
    from fastapi.testclient import TestClient
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', lambda *a, **kw: pytest.fail('real network forbidden'))
    settings = Settings(db_path=tmp_path / 'roles.db',
                        text=Service('https://text.invalid/v1', 'synthetic', 'text-test'),
                        vision=Service('https://vision.invalid/v1', 'synthetic', 'vision-test'),
                        menu_text_service='vision')
    calls = []
    def respond(request):
        payload = json.loads(request.content)
        calls.append((request.url.host, payload))
        item = {'name': 'Soup', 'price': 12}
        if isinstance(payload['messages'][1]['content'], str):
            item['evidence'] = 'Soup $12'
        return httpx.Response(200, json={'model': payload['model'], 'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps({'items': [item]})}}]})
    client = TestClient(create_app(settings))
    client.app.state.model_transport = httpx.MockTransport(respond)
    client.get('/api/state')
    return client, calls


@pytest.mark.parametrize('mode', ['legacy', 'durable'])
@pytest.mark.parametrize('kind', ['html', 'text', 'pdf'])
def test_readable_documents_use_selected_vision_text_extraction(api, monkeypatch, mode, kind):
    from test_menu_pdf import menu_pdf
    from test_import_jobs import wait_job
    client, calls = api
    contents = {'html': ('text/html', b'<html><body>Soup $12</body></html>'),
                'text': ('text/plain', b'Soup $12'), 'pdf': ('application/pdf', menu_pdf())}
    mime, content = contents[kind]
    fetch = lambda url, **kw: SimpleNamespace(url=url, content_type=mime, content=content)
    monkeypatch.setattr('backend.web_import.fetch_public', fetch)
    client.app.state.import_fetcher = fetch
    response = client.post('/api/menu/import' + ('-jobs' if mode == 'durable' else ''),
                           headers={'X-ForkCast-Request': '1'},
                           json={'state_revision': 0, 'menu_revision': 0, 'url': 'https://restaurant.example/menu'})
    assert response.status_code == (202 if mode == 'durable' else 200), response.text
    if mode == 'durable':
        job = wait_job(client, response.json()['job']['id'])
        assert job['status'] == 'complete', job
    assert len(calls) == 1
    host, payload = calls[0]
    assert host == 'vision.invalid' and payload['model'] == 'vision-test'
    assert isinstance(payload['messages'][1]['content'], str)
    assert payload['reasoning_effort'] == 'none'
    assert payload['max_tokens'] == 16384


def test_health_reports_only_selected_menu_role_without_inference(api):
    client, calls = api
    health = client.get('/api/health').json()
    assert health['menu_text_service'] == 'vision'
    assert 'vision.invalid' not in json.dumps(health)
    assert calls == []


def test_legacy_pdf_upload_uses_selected_text_role(api):
    import base64
    from test_menu_pdf import menu_pdf
    client, calls = api
    result = client.post('/api/menu/import-upload', headers={'X-ForkCast-Request': '1'},
                         json={'state_revision': 0, 'menu_revision': 0,
                               'filename': 'synthetic.pdf',
                               'file_data': 'data:application/pdf;base64,' + base64.b64encode(menu_pdf()).decode()})
    assert result.status_code == 200, result.text
    assert len(calls) == 1 and calls[0][0] == 'vision.invalid'
    assert calls[0][1]['reasoning_effort'] == 'none'


@pytest.mark.parametrize('mode', ['photo', 'legacy-image', 'durable-image'])
def test_real_image_inputs_always_use_vision_when_text_role_selected(api, monkeypatch, mode):
    import base64
    from backend.check_endpoints import red_png
    from backend.main import create_app
    from fastapi.testclient import TestClient
    from test_import_jobs import wait_job
    previous, calls = api
    client = TestClient(create_app(replace(previous.app.state.settings, menu_text_service='text')))
    client.app.state.model_transport = previous.app.state.model_transport
    client.get('/api/state')
    fetch = lambda url, **kw: SimpleNamespace(url=url, content_type='image/png', content=base64.b64decode(red_png().split(',')[1]))
    monkeypatch.setattr('backend.web_import.fetch_public', fetch)
    client.app.state.import_fetcher = fetch
    body = {'state_revision': 0, 'menu_revision': 0}
    if mode == 'photo':
        path = '/api/menu/extract'
        body['image_data'] = red_png()
    else:
        path = '/api/menu/import' + ('-jobs' if mode == 'durable-image' else '')
        body['url'] = 'https://restaurant.example/menu.png'
    result = client.post(path, headers={'X-ForkCast-Request': '1'}, json=body)
    assert result.status_code == (202 if mode == 'durable-image' else 200), result.text
    if mode == 'durable-image':
        assert wait_job(client, result.json()['job']['id'])['status'] == 'complete'
    assert len(calls) == 1 and calls[0][0] == 'vision.invalid'
    assert isinstance(calls[0][1]['messages'][1]['content'], list)


@pytest.mark.parametrize('role', ['text', 'vision'])
@pytest.mark.parametrize('mode', ['legacy', 'durable'])
def test_unconfigured_selected_role_does_not_call_other_endpoint(api, monkeypatch, role, mode):
    client, calls = api
    # create_app captures settings; build a new isolated app for the missing role.
    from backend.main import create_app
    from fastapi.testclient import TestClient
    settings = replace(client.app.state.settings, menu_text_service=role, **{role: Service()})
    client = TestClient(create_app(settings))
    client.app.state.model_transport = api[0].app.state.model_transport
    client.get('/api/state')
    fetch = lambda url, **kw: SimpleNamespace(url=url, content_type='text/plain', content=b'Soup $12')
    monkeypatch.setattr('backend.web_import.fetch_public', fetch)
    client.app.state.import_fetcher = fetch
    result = client.post('/api/menu/import' + ('-jobs' if mode == 'durable' else ''), headers={'X-ForkCast-Request': '1'}, json={'state_revision': 0, 'menu_revision': 0, 'url': 'https://restaurant.example/menu'})
    if mode == 'durable' and role == 'text':
        from test_import_jobs import wait_job
        assert result.status_code == 202, result.text
        assert wait_job(client, result.json()['job']['id'])['status'] == 'failed'
    else:
        assert result.status_code == 503, result.text
    assert calls == []


@pytest.mark.parametrize('role', ['text', 'vision'])
def test_explicit_menu_text_role_selects_without_fallback(monkeypatch, tmp_path, role):
    from backend import config
    monkeypatch.setattr(config, 'ROOT', tmp_path)
    for key in list(config.os.environ):
        if key.startswith('FORKCAST_'):
            monkeypatch.delenv(key)
    assert Settings.from_env().menu_text_service == 'text'
    monkeypatch.setenv('FORKCAST_MENU_TEXT_SERVICE', role)
    settings = Settings.from_env()
    assert settings.menu_text_service == role
    selected = Service('https://selected.invalid/v1', 'synthetic', role)
    other = Service('https://other.invalid/v1', 'synthetic', 'other')
    configured = replace(settings, **{role: selected, ('vision' if role == 'text' else 'text'): other})
    assert configured.menu_text is selected
    assert not replace(configured, **{role: Service()}).menu_text.configured


@pytest.mark.parametrize('role', ['', 'VISION', ' vision ', 'other', None])
def test_menu_text_role_rejects_nonliteral_values(monkeypatch, tmp_path, role):
    from backend import config
    monkeypatch.setattr(config, 'ROOT', tmp_path)
    with pytest.raises(ValueError, match='Menu text service'):
        Settings(menu_text_service=role)
    if role is not None:
        monkeypatch.setenv('FORKCAST_MENU_TEXT_SERVICE', role)
        with pytest.raises(ValueError, match='Menu text service'):
            Settings.from_env()
