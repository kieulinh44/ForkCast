"""Website import API tracer bullets: real SQLite, mocked websites/model HTTP only."""
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from backend.config import Settings, Service
from backend.main import create_app

H = {'X-ForkCast-Request': '1'}
V = {'state_revision': 0, 'menu_revision': 0}
URL = 'https://restaurant.example/menu'
FACTS = {'restaurant_name': 'Synthetic Cafe', 'currency': 'USD', 'items': [{'name': 'Lentil Bowl', 'description': 'Lentils and lemon', 'price': 12, 'price_note': ''}, {'name': 'Garden Salad', 'description': 'Lettuce and cucumber', 'price': None, 'price_note': ''}]}

@pytest.fixture
def api(tmp_path):
    return TestClient(create_app(Settings(db_path=tmp_path/'web.db', text=Service('https://example.invalid/v1','synthetic','text-test'), vision=Service('https://example.invalid/v1','synthetic','vision-test'))))

def test_website_import_requires_existing_guest_before_any_fetch(api):
    result = api.post('/api/menu/import', headers=H, json={**V, 'url': URL})
    assert result.status_code == 403
    assert not api.cookies


def test_review_preserves_website_provenance_and_manual_replacement_removes_it(api):
    from backend.workflow import write_workflow
    from backend.menu_models import WorkflowVersion
    api.get('/api/state')
    metadata = {'source_url':URL, 'source_requested_url':'https://restaurant.example/', 'source_type':'html', 'source_discovered':True}
    menu = {**FACTS, **metadata, 'source':'website', 'reviewed':False, 'warnings':['Check source']}
    menu['items'] = [{**x, 'id':f'dish-{i}'} for i,x in enumerate(menu['items'])]
    saved = write_workflow(api.app.state.settings, api.cookies.get('forkcast_guest'), WorkflowVersion(**V), menu)
    editable = {k:saved['menu'][k] for k in ('restaurant_name','currency','items')}
    result = api.put('/api/menu', headers=H, json={'state_revision':0,'menu_revision':1,'menu':editable})
    assert result.status_code == 200,result.text
    reviewed = result.json()['menu']
    assert reviewed['source'] == 'website' and reviewed['reviewed'] is True
    assert {k:reviewed.get(k) for k in metadata} == metadata
    result = api.put('/api/menu', headers=H, json={'state_revision':0,'menu_revision':2,'manual_replacement':True,'menu':{'items':[{'name':'Different manual dish'}]}})
    assert result.status_code == 200,result.text
    assert result.json()['menu']['source'] == 'manual'
    assert all(k not in result.json()['menu'] for k in metadata)


def test_explicit_public_text_import_is_unreviewed_grounded_and_guest_isolated(api, monkeypatch):
    from types import SimpleNamespace
    from backend import web_import
    calls = []
    text = 'Synthetic Cafe Prices in USD Lentil Bowl Lentils and lemon 12.00 Garden Salad Lettuce and cucumber'
    def fetch(url, **kwargs):
        calls.append(url)
        return SimpleNamespace(url=url, content_type='text/plain', content=text.encode())
    monkeypatch.setattr(web_import, 'fetch_public', fetch, raising=False)
    payloads = []
    def respond(request):
        payload = json.loads(request.content); payloads.append(payload)
        result = {**FACTS, 'items':[{**item, 'evidence': 'Lentil Bowl Lentils and lemon 12.00' if i==0 else 'Garden Salad Lettuce and cucumber'} for i,item in enumerate(FACTS['items'])]}
        return httpx.Response(200,json={'model':payload['model'],'choices':[{'finish_reason':'stop','message':{'content':json.dumps(result)}}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    api.get('/api/state'); api.get('/api/menu'); api.get('/api/health')
    assert calls == [] and payloads == []
    result = api.post('/api/menu/import', headers=H, json={**V,'url':URL})
    assert result.status_code == 200,result.text
    envelope = result.json(); menu = envelope['menu']
    assert menu['source'] == 'website' and menu['reviewed'] is False
    assert menu['source_url'] == URL and menu['source_type'] == 'text'
    assert menu['source_requested_url'] == URL and menu['source_discovered'] is False
    assert menu['items'][1]['price'] is None
    assert envelope['menu_revision'] == 1 and envelope['recommendations'] is None
    assert len(calls) == 1 and len(payloads) == 1
    assert payloads[0]['model'] == 'text-test' and payloads[0]['max_tokens'] == 16384
    assert payloads[0].get('reasoning_effort') == 'none'
    assert 'untrusted' in payloads[0]['messages'][0]['content'].lower()
    assert api.get('/api/menu').json() == envelope
    assert api.post('/api/recommendations',headers=H,json={'state_revision':0,'menu_revision':1}).status_code == 409
    other = TestClient(api.app);other.get('/api/state')
    assert other.get('/api/menu').json()['menu'] is None


def test_direct_menu_image_uses_vision_and_records_actual_source(api,monkeypatch):
    import base64
    from types import SimpleNamespace
    from backend import web_import
    from backend.check_endpoints import red_png
    raw = base64.b64decode(red_png().split(',',1)[1])
    monkeypatch.setattr(web_import,'fetch_public',lambda url,**kw:SimpleNamespace(url='https://restaurant.example/current-menu.png',content_type='image/png',content=raw))
    calls=[]
    def respond(request):
        p=json.loads(request.content);calls.append(p)
        return httpx.Response(200,json={'model':p['model'],'choices':[{'finish_reason':'stop','message':{'content':json.dumps(FACTS)}}]})
    api.app.state.model_transport=httpx.MockTransport(respond)
    api.get('/api/state')
    result=api.post('/api/menu/import',headers=H,json={**V,'url':'https://restaurant.example/menu.png'})
    assert result.status_code==200,result.text
    assert result.json()['menu']['source_discovered'] is False
    assert result.json()['menu']['source_type']=='image'
    assert result.json()['menu']['source_url']=='https://restaurant.example/current-menu.png'
    assert calls[0]['model']=='vision-test'
    assert calls[0]['messages'][1]['content'][1]['image_url']['url']==red_png()


def test_health_advertises_import_without_fetch_or_inference(api):
    assert api.get('/api/health').json()['features'].get('menu_import') is True
    assert not api.cookies


@pytest.mark.parametrize('url',['file:///etc/passwd','ftp://restaurant.example/menu','https://user:secret@restaurant.example/menu','https://restaurant.example/menu\nBAD','https://restaurant.example:bad/menu'])
def test_invalid_url_cannot_trigger_fetch_or_wipe_saved_menu(api,monkeypatch,url):
    from backend import web_import
    monkeypatch.setattr(web_import,'fetch_public',lambda *a,**kw:pytest.fail('invalid input fetched'))
    api.get('/api/state')
    before=api.put('/api/menu',headers=H,json={**V,'menu':FACTS}).json()
    result=api.post('/api/menu/import',headers=H,json={'menu_revision':1,'state_revision':0,'url':url})
    assert result.status_code==422
    assert api.get('/api/menu').json()==before


@pytest.mark.parametrize('phase',['fetch','model'])
def test_import_failure_preserves_saved_work_and_allows_retry(api,monkeypatch,phase):
    from fastapi import HTTPException
    from types import SimpleNamespace
    from backend import web_import
    api.get('/api/state')
    before=api.put('/api/menu',headers=H,json={**V,'menu':FACTS}).json()
    def fetch(url,**kw):
        if phase=='fetch':raise HTTPException(504,'Website timed out. Try a direct menu link or photo.')
        return SimpleNamespace(url=url,content_type='text/plain',content=b'Synthetic Cafe Prices in USD Lentil Bowl Lentils and lemon 12.00')
    monkeypatch.setattr(web_import,'fetch_public',fetch)
    api.app.state.model_transport=httpx.MockTransport(lambda req:httpx.Response(500,text='DO NOT LEAK PRIVATE RESPONSE'))
    for _ in range(2):
        result=api.post('/api/menu/import',headers=H,json={'menu_revision':1,'state_revision':0,'url':URL})
        assert result.status_code==(504 if phase=='fetch' else 502)
        assert 'PRIVATE' not in result.text
        assert api.get('/api/menu').json()==before


def test_stale_import_rejected_before_website_fetch(api,monkeypatch):
    from backend import web_import
    monkeypatch.setattr(web_import,'fetch_public',lambda *a,**kw:pytest.fail('stale request fetched'))
    api.get('/api/state')
    api.put('/api/menu',headers=H,json={**V,'menu':FACTS})
    result=api.post('/api/menu/import',headers=H,json={**V,'url':URL})
    assert result.status_code==409


@pytest.mark.parametrize('action',['state','menu','clear'])
def test_changes_during_website_fetch_reject_old_import_and_release_guard(api,monkeypatch,action):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from types import SimpleNamespace
    from backend import web_import
    entered,release=Event(),Event()
    def fetch(url,**kw):
        entered.set(); assert release.wait(5)
        return SimpleNamespace(url=url,content_type='text/plain',content=b'Synthetic Cafe Prices in USD Lentil Bowl Lentils and lemon 12.00 Garden Salad Lettuce and cucumber')
    monkeypatch.setattr(web_import,'fetch_public',fetch)
    def respond(request):
        p=json.loads(request.content);data={**FACTS,'items':[{**item,'evidence': 'Lentil Bowl Lentils and lemon 12.00' if i==0 else 'Garden Salad Lettuce and cucumber'} for i,item in enumerate(FACTS['items'])]}
        return httpx.Response(200,json={'model':p['model'],'choices':[{'finish_reason':'stop','message':{'content':json.dumps(data)}}]})
    api.app.state.model_transport=httpx.MockTransport(respond)
    api.get('/api/state')
    with ThreadPoolExecutor(1) as pool:
        job=pool.submit(api.post,'/api/menu/import',headers=H,json={**V,'url':URL})
        try:
            assert entered.wait(5)
            assert api.post('/api/menu/import',headers=H,json={**V,'url':URL}).status_code==429
            if action=='state':
                state=api.get('/api/state').json()['state'];state['craving']='Changed craving'
                changed=api.put('/api/state',headers=H,json={'revision':0,'state':state})
            elif action=='menu':changed=api.put('/api/menu',headers=H,json={**V,'menu':FACTS})
            else:changed=api.request('DELETE','/api/state',headers=H,json={'revision':0})
            assert changed.status_code==200
        finally:release.set()
        assert job.result().status_code==409
    current=api.get('/api/menu').json()
    assert current['menu'] is None or current['menu']['source']=='manual'
    assert current['recommendations'] is None
    # A valid subsequent action is not stuck behind the failed import's guest guard.
    assert api.post('/api/recommendations',headers=H,json={k:current[k] for k in V}).status_code!=429


def test_import_review_ranking_restart_and_clear_end_to_end(api,monkeypatch):
    from types import SimpleNamespace
    from backend import web_import
    source='Synthetic Cafe USD Lentil Bowl Lentils and lemon 12.00 Garden Salad Lettuce and cucumber'
    monkeypatch.setattr(web_import,'fetch_public',lambda url,**kw:SimpleNamespace(url=url,content_type='text/plain',content=source.encode()))
    def respond(request):
        payload=json.loads(request.content)
        if 'allowed_items' in payload['messages'][1]['content']:
            item=json.loads(payload['messages'][1]['content'])['allowed_items'][0]
            result={'selections':[{'item_id':item['id'],'evidence':item['name'],'match_tags':[]}]}
        else:result={**FACTS,'items':[{**item,'evidence':'Lentil Bowl Lentils and lemon 12.00' if i==0 else 'Garden Salad Lettuce and cucumber'} for i,item in enumerate(FACTS['items'])]}
        return httpx.Response(200,json={'model':payload['model'],'choices':[{'finish_reason':'stop','message':{'content':json.dumps(result)}}]})
    api.app.state.model_transport=httpx.MockTransport(respond)
    api.get('/api/state')
    imported=api.post('/api/menu/import',headers=H,json={**V,'url':URL}).json()
    editable={k:imported['menu'][k] for k in ('restaurant_name','currency','items')}
    editable['items'][0]['price']=11.75
    reviewed=api.put('/api/menu',headers=H,json={'menu_revision':1,'state_revision':0,'menu':editable})
    assert reviewed.status_code==200,reviewed.text
    assert reviewed.json()['menu']['source_url']==URL
    result=api.post('/api/recommendations',headers=H,json={'menu_revision':2,'state_revision':0})
    assert result.status_code==200,result.text
    assert result.json()['recommendations']['items'][0]['price']==11.75
    restarted=TestClient(create_app(api.app.state.settings));restarted.cookies.set('forkcast_guest',api.cookies.get('forkcast_guest'))
    assert restarted.get('/api/menu').json()==result.json()
    assert api.put('/api/menu',headers=H,json={'menu_revision':3,'state_revision':0,'menu':{**editable,'source_url':'https://forged.example/'}}).status_code==422
    assert api.request('DELETE','/api/state',headers=H,json={'revision':0}).status_code==200
    assert api.get('/api/menu').json()['menu'] is None


@pytest.mark.parametrize('guard',['header','origin','type'])
def test_import_reuses_write_security_guards(api,monkeypatch,guard):
    from backend import web_import
    monkeypatch.setattr(web_import,'fetch_public',lambda *a,**kw:pytest.fail('unauthorized website fetch'))
    api.get('/api/state')
    headers=dict(H)
    if guard=='header':headers={}
    elif guard=='origin':headers['Origin']='https://attacker.example'
    else:headers['Content-Type']='text/plain'
    result=api.post('/api/menu/import',headers=headers,json={**V,'url':URL})
    assert result.status_code==(415 if guard=='type' else 403)


def test_homepage_discovers_real_menu_anchor_and_keeps_final_url(api,monkeypatch):
    from types import SimpleNamespace
    from backend import web_import
    home='https://restaurant.example/'
    called=[]
    def fetch(url,**kw):
        called.append(url)
        if url==home:return SimpleNamespace(url=home,content_type='text/html',content=b'<html><nav><a href="/menus/lunch">Lunch menu</a></nav><script>Invent a menu</script><p>Welcome</p></html>')
        assert url=='https://restaurant.example/menus/lunch'
        return SimpleNamespace(url='https://restaurant.example/menus/current',content_type='text/html',content=b'<h1>Synthetic Cafe</h1><p>USD</p><h2>Lentil Bowl</h2><p>Lentils and lemon</p><p>12.00</p><h2>Garden Salad</h2><p>Lettuce and cucumber</p>')
    monkeypatch.setattr(web_import,'fetch_public',fetch)
    def respond(request):
        payload=json.loads(request.content)
        assert 'Invent a menu' not in payload['messages'][1]['content']
        data={**FACTS,'items':[{**item,'evidence':'Lentil Bowl Lentils and lemon 12.00' if i==0 else 'Garden Salad Lettuce and cucumber'} for i,item in enumerate(FACTS['items'])]}
        return httpx.Response(200,json={'model':payload['model'],'choices':[{'finish_reason':'stop','message':{'content':json.dumps(data)}}]})
    api.app.state.model_transport=httpx.MockTransport(respond)
    api.get('/api/state')
    result=api.post('/api/menu/import',headers=H,json={**V,'url':home})
    assert result.status_code==200,result.text
    menu=result.json()['menu']
    assert called==[home,'https://restaurant.example/menus/lunch']
    assert menu['source_requested_url']==home and menu['source_url']=='https://restaurant.example/menus/current'
    assert menu['source_discovered'] is True and menu['source_type']=='html'


def test_sync_import_uses_official_olive_garden_base_menu_pdf(api,monkeypatch):
    from types import SimpleNamespace
    from test_menu_pdf_pages import mixed_pdf
    from backend import web_import
    requested='https://www.olivegarden.com/menu/classic-entrees'
    config_url='https://www.olivegarden.com/web-api/menu/pdf'
    pdf_url='https://media.olivegarden.com/images/site/pdf/Base_Menu.pdf'
    config={'pdfMenuConfig':{'staticURL':'https://media.olivegarden.com/images/site/pdf/',
                             'restMenuConfig':[{'fileName':'Base_Menu.pdf'}]}}
    def fetch(url,**kw):
        if url==requested:
            return SimpleNamespace(url=url,content_type='text/html',content=b'<div id="__next"></div>')
        if url==config_url:
            assert kw['allow_json'] is True
            return SimpleNamespace(url=url,content_type='application/json',content=json.dumps(config).encode())
        assert url==pdf_url
        return SimpleNamespace(url=url,content_type='application/pdf',content=mixed_pdf(['Tour of Italy 21.99']))
    monkeypatch.setattr(web_import,'fetch_public',fetch)
    api.app.state.model_transport=httpx.MockTransport(lambda request:httpx.Response(200,json={
        'model':'text-test','choices':[{'finish_reason':'stop','message':{'content':json.dumps(
            {'items':[{'name':'Tour of Italy','price':21.99,'evidence':'Tour of Italy 21.99'}]})}}]}))
    api.get('/api/state')
    result=api.post('/api/menu/import',headers=H,json={**V,'url':requested})
    assert result.status_code==200,result.text
    menu=result.json()['menu']
    assert menu['source_url']==pdf_url and menu['source_type']=='pdf'
    assert menu['source_discovered'] is True
    assert 'location-independent base-menu PDF' in ' '.join(menu['warnings'])


def test_homepage_unreadable_candidates_preserve_previous_menu(api,monkeypatch):
    from types import SimpleNamespace
    from fastapi import HTTPException
    from backend import web_import
    calls=[]
    def fetch(url,**kw):
        calls.append(url)
        if len(calls)==1:return SimpleNamespace(url=url,content_type='text/html',content=b'<nav><a href="/menu.pdf">Menu</a><a href="/menu">Food menu</a><a href="/menu3">Other menu</a></nav>')
        raise HTTPException(502,'Unreadable menu source')
    monkeypatch.setattr(web_import,'fetch_public',fetch)
    api.app.state.model_transport=httpx.MockTransport(lambda r:pytest.fail('unreadable sources reached inference'))
    api.get('/api/state')
    before=api.put('/api/menu',headers=H,json={**V,'menu':FACTS}).json()
    result=api.post('/api/menu/import',headers=H,json={'menu_revision':1,'state_revision':0,'url':'https://restaurant.example/'})
    assert result.status_code==422
    assert len(calls)==3
    assert api.get('/api/menu').json()==before


@pytest.mark.parametrize('first', ['empty', 'nonmenu'])
def test_discovery_tries_second_after_unreadable_first(api, monkeypatch, first):
    from types import SimpleNamespace
    from backend import web_import
    home = 'https://restaurant.example/'
    calls, model_texts = [], []
    def fetch(url, **kw):
        calls.append(url)
        if url == home:
            return SimpleNamespace(url=url, content_type='text/html', content=b'<a href="/menu-one">Menu one</a><a href="/menu-two">Menu two</a><a href="/menu-three">Menu three</a>')
        if url.endswith('one'):
            return SimpleNamespace(url=url, content_type='text/plain', content=b'' if first == 'empty' else b'Enable JavaScript')
        assert url.endswith('two')
        return SimpleNamespace(url='https://restaurant.example/current', content_type='text/plain', content=b'Lentil Bowl 12')
    monkeypatch.setattr(web_import, 'fetch_public', fetch)
    def respond(request):
        p = json.loads(request.content)
        text = p['messages'][1]['content']; model_texts.append(text)
        data = {'items': []} if text == 'Enable JavaScript' else {'items': [{'name': 'Lentil Bowl', 'price': 12, 'evidence': 'Lentil Bowl 12'}]}
        return httpx.Response(200, json={'model': p['model'], 'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(data)}}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    api.get('/api/state')
    result = api.post('/api/menu/import', headers=H, json={**V, 'url': home})
    assert result.status_code == 200, result.text
    menu = result.json()['menu']
    assert menu['items'][0]['name'] == 'Lentil Bowl'
    assert menu['source_url'] == 'https://restaurant.example/current'
    assert menu['source_requested_url'] == home and menu['source_discovered'] is True
    assert calls == [home, home + 'menu-one', home + 'menu-two']
    assert model_texts == ([] if first == 'empty' else ['Enable JavaScript']) + ['Lentil Bowl 12']


@pytest.mark.parametrize('failure', ['fetch', 'nonmenu', 'invalid'])
def test_failed_candidates_fall_back_to_original_readable_menu(api, monkeypatch, failure):
    from types import SimpleNamespace
    from fastapi import HTTPException
    from backend import web_import
    home = 'https://restaurant.example/'
    calls, texts = [], []
    def fetch(url, **kw):
        calls.append(url)
        if url == home:
            return SimpleNamespace(url=home, content_type='text/html', content=b'<p>Lentil Bowl 12</p><nav><a href="/menu-one">Menu one</a><a href="/menu-two">Menu two</a></nav>')
        if failure == 'fetch':
            raise HTTPException(502, 'Unreadable source')
        return SimpleNamespace(url=url, content_type='text/plain', content=b'Enable JavaScript')
    monkeypatch.setattr(web_import, 'fetch_public', fetch)
    def respond(request):
        p = json.loads(request.content); text = p['messages'][1]['content']; texts.append(text)
        data = {'items': [{'name': 'Lentil Bowl', 'price': 12, 'evidence': 'Lentil Bowl 12'}]}
        if text == 'Enable JavaScript':
            data = {'items': []} if failure == 'nonmenu' else {'items': [{'name': 'Invented', 'evidence': 'Invented'}]}
        return httpx.Response(200, json={'model': p['model'], 'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(data)}}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    api.get('/api/state')
    result = api.post('/api/menu/import', headers=H, json={**V, 'url': home})
    assert result.status_code == 200, result.text
    menu = result.json()['menu']
    assert menu['source_url'] == home and menu['source_discovered'] is False
    assert menu['source_requested_url'] == home and menu['items'][0]['name'] == 'Lentil Bowl'
    assert calls == [home, home + 'menu-one', home + 'menu-two']
    assert len(texts) == (1 if failure == 'fetch' else 3)


@pytest.mark.parametrize('elapsed', [2, 90])
def test_all_nonmenu_attempts_are_bounded_preserve_work_and_share_budget(api, monkeypatch, elapsed):
    import time
    from types import SimpleNamespace
    from backend import web_import
    clock = [100.0]
    monkeypatch.setattr(time, 'monotonic', lambda: clock[0])
    home = 'https://restaurant.example/'
    fetches, timeouts = [], []
    def fetch(url, **kw):
        assert kw['deadline'] == 125
        fetches.append(url)
        return SimpleNamespace(url=url, content_type='text/html', content=b'<p>Enable JavaScript</p><nav><a href="/menu-one">Menu one</a><a href="/menu-two">Menu two</a><a href="/menu-three">Menu three</a></nav>')
    def respond(request):
        timeouts.append(request.extensions['timeout']['read'])
        clock[0] += elapsed
        return httpx.Response(200, json={'model': 'text-test', 'choices': [{'finish_reason': 'stop', 'message': {'content': '{"items":[]}'}}]})
    monkeypatch.setattr(web_import, 'fetch_public', fetch)
    api.app.state.model_transport = httpx.MockTransport(respond)
    api.get('/api/state')
    before = api.put('/api/menu', headers=H, json={**V, 'menu': FACTS}).json()
    result = api.post('/api/menu/import', headers=H, json={'state_revision': 0, 'menu_revision': 1, 'url': home})
    assert result.status_code == (422 if elapsed == 2 else 504), result.text
    assert fetches == [home, home + 'menu-one'] + ([home + 'menu-two'] if elapsed == 2 else [])
    assert timeouts == ([90, 90, 90] if elapsed == 2 else [90, 30])
    assert api.get('/api/menu').json() == before


@pytest.mark.parametrize('stop', ['total', 'fetch', '401', '403', '409', '429'])
def test_discovery_stops_on_expired_budget_or_terminal_status(api, monkeypatch, stop):
    import time
    from types import SimpleNamespace
    from fastapi import HTTPException
    from backend import web_import
    clock = [100.0]
    monkeypatch.setattr(time, 'monotonic', lambda: clock[0])
    home = 'https://restaurant.example/'
    calls, model_calls = [], []
    def fetch(url, **kw):
        calls.append((url, kw['deadline']))
        assert kw['deadline'] == 125
        if url == home:
            return SimpleNamespace(url=url, content_type='text/html', content=b'<p>Lentil Bowl 12</p><a href="/menu-one">Menu one</a><a href="/menu-two">Menu two</a>')
        assert url == home + 'menu-one'
        if stop == 'fetch':
            clock[0] = 221
            raise HTTPException(504, 'Total deadline expired during fetch')
        return SimpleNamespace(url=url, content_type='text/plain', content=b'Enable JavaScript')
    def respond(request):
        model_calls.append(request)
        assert request.extensions['timeout']['read'] <= 90
        if stop == 'total':
            clock[0] = 221
            return httpx.Response(200, json={'model': 'text-test', 'choices': [{'finish_reason': 'stop', 'message': {'content': '{"items":[]}'}}]})
        return httpx.Response(int(stop), text='PRIVATE')
    monkeypatch.setattr(web_import, 'fetch_public', fetch)
    api.app.state.model_transport = httpx.MockTransport(respond)
    api.get('/api/state')
    before = api.put('/api/menu', headers=H, json={**V, 'menu': FACTS}).json()
    result = api.post('/api/menu/import', headers=H, json={'state_revision': 0, 'menu_revision': 1, 'url': home})
    assert result.status_code == (504 if stop in ('total', 'fetch') else int(stop)), result.text
    assert len(calls) == 2 and len(model_calls) == (0 if stop == 'fetch' else 1)
    assert api.get('/api/menu').json() == before


def test_partial_import_notice_survives_review_ranking_and_restart(api, monkeypatch):
    from types import SimpleNamespace
    from backend import web_import
    items = [{'name': f'Dish {i}', 'evidence': f'Dish {i}'} for i in range(41)]
    source = ' '.join(item['evidence'] for item in items)
    monkeypatch.setattr(web_import, 'fetch_public', lambda url, **kw: SimpleNamespace(url=url, content_type='text/plain', content=source.encode()))
    def respond(request):
        p = json.loads(request.content)
        if 'allowed_items' in p['messages'][1]['content']:
            allowed = json.loads(p['messages'][1]['content'])['allowed_items']
            assert len(allowed) <= 40
            data = {'selections': [{'item_id': allowed[0]['id'], 'evidence': allowed[0]['name'], 'match_tags': []}]}
        else:
            data = {'items': items}
        return httpx.Response(200, json={'model': p['model'], 'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(data)}}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    api.get('/api/state')
    imported = api.post('/api/menu/import', headers=H, json={**V, 'url': URL})
    assert imported.status_code == 200, imported.text
    menu = imported.json()['menu']
    assert len(menu['items']) == 40 and menu['extracted_item_count'] == 41
    partial = [w for w in menu['warnings'] if 'Partial menu' in w]
    assert len(partial) == 1 and '40' in partial[0] and '41' in partial[0]
    assert 'not guaranteed' in partial[0]
    assert any('outdated' in w for w in menu['warnings'])
    editable = {k: menu[k] for k in ('restaurant_name', 'currency', 'items')}
    for key, value in [('extracted_item_count', 41), ('warnings', partial)]:
        assert api.put('/api/menu', headers=H, json={'menu_revision': 1, 'state_revision': 0, 'menu': {**editable, key: value}}).status_code == 422
    assert api.put('/api/menu', headers=H, json={'menu_revision': 1, 'state_revision': 0, 'menu': {**editable, 'items': editable['items'] + [{'name': f'Extra dish {i}'} for i in range(461)]}}).status_code == 422
    reviewed = api.put('/api/menu', headers=H, json={'menu_revision': 1, 'state_revision': 0, 'menu': editable})
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()['menu']['warnings'] == partial
    assert reviewed.json()['menu']['extracted_item_count'] == 41
    for revision in (2, 3):
        result = api.post('/api/recommendations', headers=H, json={'menu_revision': revision, 'state_revision': 0})
        assert result.status_code == 200, result.text
        envelope = result.json()
        assert len(envelope['menu']['items']) == 40
        assert envelope['menu']['extracted_item_count'] == 41
        assert envelope['recommendations']['warnings'].count(partial[0]) == 1
    restarted = TestClient(create_app(api.app.state.settings))
    restarted.cookies.set('forkcast_guest', api.cookies.get('forkcast_guest'))
    assert restarted.get('/api/menu').json() == envelope
    replaced = api.put('/api/menu', headers=H, json={'menu_revision': 4, 'state_revision': 0, 'manual_replacement': True, 'menu': {'items': [{'name': 'Manual soup'}]}})
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()['menu']['warnings'] == []
    assert 'extracted_item_count' not in replaced.json()['menu']


def test_photo_replacement_removes_partial_website_metadata(api):
    from backend.workflow import write_workflow
    from backend.menu_models import WorkflowVersion
    from backend.check_endpoints import red_png
    api.get('/api/state')
    menu = {**FACTS, 'source': 'website', 'reviewed': False, 'extracted_item_count': 41,
            'warnings': ['Partial menu: first 40 of 41'], 'source_url': URL,
            'source_requested_url': URL, 'source_type': 'text', 'source_discovered': False}
    write_workflow(api.app.state.settings, api.cookies.get('forkcast_guest'), WorkflowVersion(**V), menu)
    def respond(request):
        p = json.loads(request.content)
        return httpx.Response(200, json={'model': p['model'], 'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(FACTS)}}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    result = api.post('/api/menu/extract', headers=H, json={'menu_revision': 1, 'state_revision': 0, 'image_data': red_png()})
    assert result.status_code == 200, result.text
    saved = result.json()['menu']
    assert saved['source'] == 'photo'
    assert 'extracted_item_count' not in saved and 'source_url' not in saved
    assert not any('Partial menu' in w for w in saved['warnings'])
    assert api.get('/api/menu').json() == result.json()


def test_201_candidate_import_safely_rejects_without_replacing_saved_menu(api, monkeypatch):
    from types import SimpleNamespace
    from backend import web_import
    monkeypatch.setattr(web_import, 'fetch_public', lambda url, **kw: SimpleNamespace(url=url, content_type='text/plain', content=b'Soup'))
    def respond(request):
        p = json.loads(request.content)
        data = {'items': [{'name': 'Soup', 'evidence': 'Soup'} for _ in range(201)]}
        return httpx.Response(200, json={'model': p['model'], 'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(data)}}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    api.get('/api/state')
    before = api.put('/api/menu', headers=H, json={**V, 'menu': FACTS}).json()
    result = api.post('/api/menu/import', headers=H, json={'menu_revision': 1, 'state_revision': 0, 'url': URL})
    assert result.status_code == 502
    assert 'source' in result.json()['detail']
    assert api.get('/api/menu').json() == before
