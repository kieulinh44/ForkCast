"""Durable jobs: synthetic sources/models and isolated SQLite only."""
import json
import time
from threading import Event
from types import SimpleNamespace
import httpx
import pytest
from fastapi.testclient import TestClient
from backend.config import Settings, Service
from backend.main import create_app

H = {'X-ForkCast-Request': '1'}
V = {'state_revision': 0, 'menu_revision': 0}
URL = 'https://restaurant.example/menu'

@pytest.fixture
def api(tmp_path,monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail('import-job tests must not use environment settings or real network')
    monkeypatch.setattr(Settings,'from_env',forbidden)
    monkeypatch.setattr(httpx.HTTPTransport,'handle_request',forbidden)
    monkeypatch.setattr('backend.web_import.fetch_public',forbidden)
    app = create_app(Settings(db_path=tmp_path/'jobs.db', text=Service('https://example.invalid/v1','synthetic','text-test')))
    app.state.import_fetcher = lambda url, **kw: SimpleNamespace(url=url, content_type='text/plain', content=b'Soup 12')
    def respond(request):
        return httpx.Response(200,json={'model':'text-test','choices':[{'finish_reason':'stop','message':{'content':json.dumps({'items':[{'name':'Soup','price':12,'evidence':'Soup 12'}]})}}]})
    app.state.model_transport = httpx.MockTransport(respond)
    client = TestClient(app)
    client.get('/api/state')
    return client

def wait_job(api, ident):
    for _ in range(300):
        r = api.get('/api/menu/import-jobs/'+ident)
        assert r.status_code == 200, r.text
        job = r.json()['job']
        if job['status'] not in ('queued','running','cancelling'):
            return job
        time.sleep(.01)
    pytest.fail('worker did not terminate')

def start(api, **extra):
    response = api.post('/api/menu/import-jobs', headers=H, json={**V,'url':URL,**extra})
    assert response.status_code == 202, response.text
    return response.json()['job']['id']

def test_failed_fetch_reports_a_safe_website_failure_without_calling_ai(api):
    from fastapi import HTTPException
    def inaccessible(*args, **kwargs):
        raise HTTPException(502, 'upstream-private-provider-detail-must-not-be-shown')
    api.app.state.import_fetcher = inaccessible
    api.app.state.model_transport = httpx.MockTransport(lambda request: pytest.fail('Fetching failed; no model may be called'))
    before = api.get('/api/menu').json()
    job = wait_job(api, start(api))
    assert job is not None
    assert job['status'] == 'failed' and not job['committed']
    assert job.get('failure_code') == 'website_unavailable'
    assert 'website' in job['errors'][0]['detail'].lower()
    assert 'upstream-private' not in json.dumps(job)
    assert api.get('/api/menu').json() == before


@pytest.mark.parametrize(('status', 'code'), [(429, 'menu_service_busy'), (503, 'menu_service_unavailable'), (504, 'menu_service_timeout'), (401, 'menu_service_rejected'), (403, 'menu_service_rejected'), (502, 'menu_service_invalid')])
def test_service_failures_are_distinct_from_website_failures_and_never_leak_provider_data(api, status, code):
    api.app.state.model_transport = httpx.MockTransport(lambda request: httpx.Response(status, json={'detail': 'private-upstream-body-and-key-must-not-appear'}))
    before = api.get('/api/menu').json()
    job = wait_job(api, start(api))
    assert job is not None
    assert job['status'] == 'failed' and not job['committed']
    assert job.get('failure_code') == code
    assert 'private-upstream' not in json.dumps(job)
    assert api.get('/api/menu').json() == before


@pytest.mark.parametrize(('status', 'code'), [(429, 'menu_service_busy'), (503, 'menu_service_unavailable'), (401, 'menu_service_rejected'), (403, 'menu_service_rejected'), (409, 'menu_service_rejected')])
def test_terminal_service_failure_takes_precedence_over_earlier_unreadable_batch(api, status, code):
    source = 'Soup 12\n' + 'x'*5700 + '\nSalad 9\n' + 'y'*5700 + '\nBread 5\n' + 'z'*5700
    api.app.state.import_fetcher = lambda url, **kw: SimpleNamespace(url=url, content_type='text/plain', content=source.encode())
    calls = []
    def respond(request):
        calls.append(request)
        if len(calls) == 1:
            return model_response([])
        return httpx.Response(status, json={'detail': 'private-upstream-body-and-key-must-not-appear'})
    api.app.state.model_transport = httpx.MockTransport(respond)
    saved = api.put('/api/menu', headers=H, json={**V, 'menu': {'items': [{'name': 'Existing'}]}})
    assert saved.status_code == 200, saved.text
    before = api.get('/api/menu').json()
    job = wait_job(api, start(api, menu_revision=1))
    assert job is not None
    assert job['status'] == 'failed' and not job['committed']
    assert len(calls) == 2
    assert job['total_batches'] >= 3 and job['failed_batches'] == 2
    assert api.get('/api/menu').json() == before
    assert 'private-upstream' not in json.dumps(job)
    assert job.get('failure_code') == code


def test_empty_grounded_extraction_reports_unreadable_source_not_service_failure(api):
    api.app.state.model_transport = httpx.MockTransport(lambda request: model_response([]))
    before = api.get('/api/menu').json()
    job = wait_job(api, start(api))
    assert job is not None and job['status'] == 'failed'
    assert job.get('failure_code') == 'source_unreadable'
    assert api.get('/api/menu').json() == before


def test_job_publishes_grounded_unreviewed_menu_atomically(api):
    job = wait_job(api, start(api))
    assert job['status'] == 'complete' and job['committed'] is True
    assert job['completed_batches'] == job['total_batches'] == 1
    assert job['item_count'] == 1
    menu = api.get('/api/menu').json()['menu']
    assert menu['items'][0]['name'] == 'Soup'
    assert menu['reviewed'] is False and menu['source_url'] == URL
    assert menu['import_summary']['status'] == 'complete'
    assert api.get('/api/menu/import-jobs/active').json()['job'] is None
    assert api.get('/api/menu/import-jobs/latest').json()['job']['id'] == job['id']
    other = TestClient(api.app); other.get('/api/state')
    assert other.get('/api/menu/import-jobs/'+job['id']).status_code == 404


def model_response(items):
    return httpx.Response(200,json={'model':'text-test','choices':[{'finish_reason':'stop','message':{'content':json.dumps({'items':items})}}]})


def test_partial_batches_progress_and_retry_reuse_good_batches(api):
    source = 'Soup 12\n' + 'x'*5700 + '\nSalad 9\n' + 'y'*5700
    api.app.state.import_fetcher = lambda url, **kw: SimpleNamespace(url=url,content_type='text/plain',content=source.encode())
    calls = []
    def respond(request):
        text = json.loads(request.content)['messages'][1]['content']; calls.append(text)
        if len(calls) == 2:
            return httpx.Response(500)
        name = 'Soup' if 'Soup 12' in text else 'Salad'
        return model_response([{'name':name,'evidence':name+' '+('12' if name=='Soup' else '9')}])
    api.app.state.model_transport = httpx.MockTransport(respond)
    first = wait_job(api,start(api))
    assert first['status']=='partial' and first['committed']
    assert first['completed_batches']==1 and first['failed_batches']==1
    assert len(calls)==2
    api.app.state.import_fetcher = lambda *a, **kw: pytest.fail('cached retry refetched')
    response = api.post('/api/menu/import-jobs/'+first['id']+'/retry',headers=H,json={**V,'menu_revision':1})
    assert response.status_code==202,response.text
    second = wait_job(api,response.json()['job']['id'])
    assert second['id']!=first['id'] and second['status']=='complete'
    assert second['completed_batches']==2 and second['failed_batches']==0
    assert len(calls)==3
    assert len(api.get('/api/menu').json()['menu']['items'])==2


@pytest.mark.parametrize('action',['cancel','clear','stale'])
def test_running_job_cannot_late_publish_after_cancel_clear_or_stale(api,action):
    entered, release = Event(), Event()
    def respond(request):
        entered.set(); assert release.wait(5)
        return model_response([{'name':'Soup','evidence':'Soup 12'}])
    api.app.state.model_transport = httpx.MockTransport(respond)
    jid = start(api)
    try:
        assert entered.wait(5)
        assert api.get('/api/menu/import-jobs/active').json()['job']['id']==jid
        assert api.post('/api/menu/import-jobs',headers=H,json={**V,'url':URL}).status_code==429
        if action=='cancel':
            response=api.post('/api/menu/import-jobs/'+jid+'/cancel',headers=H,json={})
            assert response.status_code==200,response.text
            assert response.json()['job']['cancel_requested']
        elif action=='clear':
            assert api.request('DELETE','/api/state',headers=H,json={'revision':0}).status_code==200
            assert api.get('/api/menu/import-jobs/'+jid).status_code==404
        else:
            state=api.get('/api/state').json()['state'];state['craving']='new'
            assert api.put('/api/state',headers=H,json={'revision':0,'state':state}).status_code==200
    finally:
        release.set()
    if action!='clear':
        final=wait_job(api,jid)
        assert final['status']==('cancelled' if action=='cancel' else 'failed')
        assert not final['committed']
    else:
        time.sleep(.05)
        assert api.get('/api/menu/import-jobs/active').json()['job'] is None
    assert api.get('/api/menu').json()['menu'] is None


def test_restart_recovers_only_dead_or_unregistered_owners_without_ai(api,monkeypatch):
    import os
    from backend.storage import connection,guest_id
    from backend.import_jobs import recover_jobs
    cookie=api.cookies.get('forkcast_guest')
    ident=guest_id(cookie)
    def row(jid,pid):
        data={'id':jid,'guest_id':ident,'url':URL,'version':V,'status':'running','phase':'extracting','batches':[], 'committed':False,'cancel_requested':False}
        with connection(api.app.state.settings) as db:
            db.execute('INSERT INTO import_jobs VALUES (?,?,?,?,?,?)',(jid,ident,'running',pid,time.time_ns(),json.dumps(data)))
    row('orphan',os.getpid())
    recover_jobs(api.app.state.settings)
    assert api.get('/api/menu/import-jobs/orphan').json()['job']['status']=='interrupted'
    row('live-other',987654)
    def alive(pid,sig):
        assert pid>0
    monkeypatch.setattr(os,'kill',alive)
    recover_jobs(api.app.state.settings)
    assert api.get('/api/menu/import-jobs/live-other').json()['job']['status']=='running'
    def dead(pid,sig):
        assert pid>0
        raise ProcessLookupError()
    monkeypatch.setattr(os,'kill',dead)
    recover_jobs(api.app.state.settings)
    assert api.get('/api/menu/import-jobs/live-other').json()['job']['status']=='interrupted'
    assert api.get('/api/menu').json()['menu'] is None


def test_model_batch_retains_all_verified_candidates_and_catalog_cap(api):
    names=[f'Dish {i}' for i in range(510)]
    source='\n'.join(name+' '+('x'*80) for name in names)
    api.app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='text/plain',content=source.encode())
    import re
    def respond(request):
        text=json.loads(request.content)['messages'][1]['content']
        return model_response([{'name':n,'evidence':n} for n in re.findall(r'Dish \d+',text)])
    api.app.state.model_transport=httpx.MockTransport(respond)
    job=wait_job(api,start(api))
    assert job['status']=='partial' and job['committed']
    menu=api.get('/api/menu').json()['menu']
    assert len(menu['items'])==500
    assert menu['import_summary']['limits_reached']
    assert len({x['id'] for x in menu['items']})==500


def test_v2_migration_is_additive(tmp_path):
    import sqlite3
    from backend.storage import connection
    path=tmp_path/'old.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE guests (id TEXT PRIMARY KEY, expires_at INTEGER NOT NULL, state TEXT NOT NULL, revision INTEGER NOT NULL, updated_at INTEGER NOT NULL)')
        db.execute('CREATE TABLE workflows (guest_id TEXT PRIMARY KEY REFERENCES guests(id) ON DELETE CASCADE, revision INTEGER NOT NULL DEFAULT 0, menu TEXT, recommendations TEXT, context_digest TEXT)')
        db.execute('INSERT INTO guests VALUES (?,?,?,?,?)',('retained',9999999999,'{}',7,0))
        db.execute('INSERT INTO workflows VALUES (?,?,?,?,?)',('retained',9,'{"items":[]}',None,None))
        db.execute('PRAGMA user_version=2')
    with connection(Settings(db_path=path)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0]==5
        assert db.execute('SELECT revision FROM guests').fetchone()[0]==7
        assert db.execute('SELECT revision FROM workflows').fetchone()[0]==9
        assert db.execute('SELECT count(*) FROM import_jobs').fetchone()[0]==0


@pytest.mark.parametrize('candidate',['valid','nonmenu','fetch-error'])
def test_real_anchor_discovery_selects_only_verified_source_and_falls_back(api,candidate):
    from fastapi import HTTPException
    home='https://restaurant.example/'
    calls=[]
    def fetch(url,**kw):
        calls.append(url)
        assert kw['max_bytes']==10*1024*1024
        if url==home:
            return SimpleNamespace(url=url,content_type='text/html',content=b'<p>Soup 12</p><a href="/menu-a">Menu A</a><a href="/menu-b">Menu B</a><a href="https://evil.example/menu">Menu external</a>')
        if candidate=='fetch-error':
            raise HTTPException(502,'PRIVATE BODY')
        return SimpleNamespace(url=url+'-current',content_type='text/plain',content=b'Salad 9' if candidate=='valid' else b'Enable JavaScript')
    api.app.state.import_fetcher=fetch
    def respond(request):
        text=json.loads(request.content)['messages'][1]['content']
        return model_response([] if text=='Enable JavaScript' else [{'name':'Salad' if 'Salad' in text else 'Soup','evidence':'Salad 9' if 'Salad' in text else 'Soup 12'}])
    api.app.state.model_transport=httpx.MockTransport(respond)
    job=wait_job(api,start(api,url=home))
    assert job['status']=='complete',json.dumps(job)
    menu=api.get('/api/menu').json()['menu']
    assert menu['source_url']==(home+'menu-a-current' if candidate=='valid' else home)
    assert menu['source_discovered']==(candidate=='valid')
    assert menu['source_requested_url']==home
    assert calls==[home,home+'menu-a']+([] if candidate=='valid' else [home+'menu-b'])


def test_six_page_pdf_import_preserves_page_coverage_and_provenance(api):
    from test_menu_pdf_pages import mixed_pdf
    body=mixed_pdf([f'Dish {i} $12' for i in range(6)])
    api.app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='application/pdf',content=body)
    import re
    def respond(request):
        text=json.loads(request.content)['messages'][1]['content']
        name=re.search(r'Dish \d+',text).group()
        return model_response([{'name':name,'price':12,'evidence':name+' $12'}])
    api.app.state.model_transport=httpx.MockTransport(respond)
    job=wait_job(api,start(api))
    assert job['status']=='complete',job
    assert job['total_pages']==job['processed_pages']==6
    assert job['total_batches']==job['completed_batches']==6
    menu=api.get('/api/menu').json()['menu']
    assert {item['source_page'] for item in menu['items']}==set(range(1,7))
    assert all(item['source_url']==URL for item in menu['items'])


def test_empty_js_shell_fails_without_ai_and_preserves_prior_work(api):
    api.put('/api/menu',headers=H,json={**V,'menu':{'items':[{'name':'Existing'}]}})
    api.app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='text/html',content=b'<html><head><script>app()</script></head><app-root></app-root></html>')
    api.app.state.model_transport=httpx.MockTransport(lambda request:pytest.fail('empty JS shell reached model'))
    job=wait_job(api,start(api,menu_revision=1))
    assert job['status']=='failed' and not job['committed']
    assert 'JavaScript' in str(job['errors'])
    assert api.get('/api/menu').json()['menu']['items'][0]['name']=='Existing'


def test_olive_garden_js_shell_uses_official_base_menu_pdf(api):
    from test_menu_pdf_pages import mixed_pdf
    page='Olive Garden\nClassic EntrÃ©es\nTour of Italy 21.99'
    pdf=mixed_pdf([page])
    requested='https://www.olivegarden.com/menu/classic-entrees'
    config_url='https://www.olivegarden.com/web-api/menu/pdf'
    pdf_url='https://media.olivegarden.com/images/site/pdf/Base_Menu.pdf'
    config={'pdfMenuConfig':{'staticURL':'https://media.olivegarden.com/images/site/pdf/',
                             'restMenuConfig':[{'locationNum':1001,'fileName':'Base_Menu.pdf'},
                                               {'locationNum':1002,'fileName':'Base_Menu.pdf'}]}}
    calls=[]
    def fetch(url,**kw):
        calls.append((url,kw))
        if url==requested:
            return SimpleNamespace(url=url,content_type='text/html',content=b'<div id="__next"></div><script>app()</script>')
        if url==config_url:
            assert kw['allow_json'] is True and kw['max_bytes']==512*1024
            return SimpleNamespace(url=url,content_type='application/json',content=json.dumps(config).encode())
        assert url==pdf_url
        return SimpleNamespace(url=url,content_type='application/pdf',content=pdf)
    api.app.state.import_fetcher=fetch
    api.app.state.model_transport=httpx.MockTransport(
        lambda request:model_response([{'name':'Tour of Italy','price':21.99,'evidence':'Tour of Italy 21.99'}]))
    job=wait_job(api,start(api,url=requested))
    assert job['status']=='complete',job
    menu=api.get('/api/menu').json()['menu']
    assert menu['source_requested_url']==requested
    assert menu['source_url']==pdf_url and menu['source_type']=='pdf'
    assert menu['source_discovered'] is True
    assert 'location-independent base-menu PDF' in ' '.join(menu['warnings'])
    assert [call[0] for call in calls]==[requested,config_url,pdf_url]


def test_remote_image_job_uses_validated_vision_and_caches_no_bytes(api):
    import io
    from PIL import Image
    output=io.BytesIO();Image.new('RGB',(10,10),'white').save(output,format='PNG')
    content=output.getvalue()
    api.app.state.settings=Settings(db_path=api.app.state.settings.db_path,text=api.app.state.settings.text,vision=Service('https://example.invalid/v1','synthetic','vision-test'))
    # create_app closes over settings; configure a fresh app with the same tmp path.
    app=create_app(api.app.state.settings)
    client=TestClient(app);client.get('/api/state')
    app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='image/png',content=content)
    payloads=[]
    def respond(request):
        payload=json.loads(request.content);payloads.append(payload)
        return httpx.Response(200,json={'model':'vision-test','choices':[{'finish_reason':'stop','message':{'content':json.dumps({'items':[{'name':'Soup'}]})}}]})
    app.state.model_transport=httpx.MockTransport(respond)
    job=wait_job(client,start(client))
    assert job['status']=='complete',json.dumps({'job':job,'payloads':payloads})
    assert payloads[0]['model']=='vision-test'
    assert payloads[0]['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/png;base64,')
    from backend.storage import connection
    with connection(app.state.settings) as db:
        raw=db.execute('SELECT data FROM import_jobs WHERE id=?',(job['id'],)).fetchone()[0]
        assert 'base64' not in raw and 'PNG' not in raw


def test_health_reports_migrated_schema(api):
    assert api.get('/api/health').json()['database']['schema_version']==5


def test_processed_page_waits_for_all_its_chunks():
    from backend.import_jobs import summary
    job={'id':'j','batches':[{'id':'a','page':1,'result':{'items':[]}},{'id':'b','page':1}], 'total_pages':1}
    assert summary(job)['processed_pages']==0
    job['batches'][1]['error']='failed'
    assert summary(job)['processed_pages']==1


def test_thread_start_failure_marks_terminal_and_releases_reservations(api,monkeypatch):
    import threading
    original=threading.Thread.start
    def fail(thread):
        if thread.name=='menu-import':
            raise RuntimeError('synthetic startup failure')
        return original(thread)
    monkeypatch.setattr(threading.Thread,'start',fail)
    with pytest.raises(RuntimeError,match='synthetic startup failure'):
        start(api)
    assert api.get('/api/menu/import-jobs/active').json()['job'] is None
    failed=api.get('/api/menu/import-jobs/latest').json()['job']
    assert failed['status']=='failed'
    monkeypatch.setattr(threading.Thread,'start',original)
    assert wait_job(api,start(api))['status']=='complete'


def test_unconfigured_menu_ai_rejects_start_without_persisting_job(tmp_path):
    app=create_app(Settings(db_path=tmp_path/'unconfigured.db'))
    client=TestClient(app);client.get('/api/state')
    response=client.post('/api/menu/import-jobs',headers=H,json={**V,'url':URL})
    assert response.status_code==503
    assert response.json()['detail']=='Menu-reading AI service is not configured'
    assert client.get('/api/menu/import-jobs/active').json()['job'] is None
    assert client.get('/api/menu/import-jobs/latest').json()['job'] is None


def test_text_source_preserves_unconfigured_service_reason_when_vision_is_available(tmp_path):
    app=create_app(Settings(db_path=tmp_path/'vision-only.db',
                            vision=Service('https://example.invalid/v1','synthetic','vision-test')))
    app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='text/plain',content=b'Soup 12')
    app.state.model_transport=httpx.MockTransport(lambda request:pytest.fail('unconfigured text service reached transport'))
    client=TestClient(app);client.get('/api/state')
    response=client.post('/api/menu/import-jobs',headers=H,json={**V,'url':URL})
    assert response.status_code==202
    job=wait_job(client,response.json()['job']['id'])
    assert job['status']=='failed' and job['failed_batches']==0
    assert job['errors']==[{'batch_id':'planning','detail':'Text menu-reading service is not configured. Configure it on the server, restart ForkCast, and try again.'}]
    assert client.get('/api/menu/import-jobs/active').json()['job'] is None
    assert client.get('/api/menu/import-jobs/latest').json()['job']['id']==job['id']


def test_capped_model_frames_are_split_without_losing_verified_items(api):
    names=[f'Dish {i:03d}' for i in range(85)]
    source='\n'.join(n+' '+('x'*35) for n in names)
    api.app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='text/plain',content=source.encode())
    import re
    calls=[]
    def respond(request):
        text=json.loads(request.content)['messages'][1]['content'];calls.append(text)
        return model_response([{'name':n,'evidence':n} for n in re.findall(r'Dish \d+',text)[:40]])
    api.app.state.model_transport=httpx.MockTransport(respond)
    job=wait_job(api,start(api))
    assert job['status']=='complete',job
    assert len(calls)>1 and len(calls)<=60
    assert job['item_count']==85
    from backend.storage import connection
    with connection(api.app.state.settings) as db:
        raw=json.loads(db.execute('SELECT data FROM import_jobs WHERE id=?',(job['id'],)).fetchone()[0])
    assert all('text' not in b and 'result' not in b for b in raw['batches'] if b.get('superseded'))
    assert len(raw.get('verified_items',[]))<=500


def test_exact_catalog_capacity_does_not_imply_missing_items(api):
    names=[f'Dish {i:03d}' for i in range(500)]
    source='\n'.join(n+' '+('x'*180) for n in names)
    api.app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='text/plain',content=source.encode())
    import re
    api.app.state.model_transport=httpx.MockTransport(lambda request:model_response([{'name':n,'evidence':n} for n in re.findall(r'Dish \d+',json.loads(request.content)['messages'][1]['content'])]))
    job=wait_job(api,start(api))
    assert job['item_count']==500 and job['status']=='complete',job
    assert not api.get('/api/menu').json()['menu']['import_summary']['limits_reached']


def test_failed_pdf_page_retry_refetches_missing_text_but_reuses_verified_models(api,monkeypatch):
    from test_menu_pdf_pages import mixed_pdf
    import backend.menu_pdf as pdf
    body=mixed_pdf(['Soup 12','Bread 5','Salad 9'])
    original=pdf.extract_pdf_pages
    def transient_parse_error(content,**kw):
        for page in original(content,**kw):
            yield {'page':2,'total_pages':3,'error':{'status':422,'detail':'synthetic parse failure'}} if page['page']==2 and len(fetches)==1 else page
    monkeypatch.setattr(pdf,'extract_pdf_pages',transient_parse_error)
    fetches=[];calls=[]
    def fetch(url,**kw):
        fetches.append(url)
        return SimpleNamespace(url=url,content_type='application/pdf',content=body)
    def respond(request):
        text=json.loads(request.content)['messages'][1]['content'];calls.append(text)
        return model_response([{'name':text.split()[0],'evidence':text}])
    api.app.state.import_fetcher=fetch
    api.app.state.model_transport=httpx.MockTransport(respond)
    first=wait_job(api,start(api))
    assert first['status']=='partial' and first['failed_batches']==1
    assert first['processed_pages']==first['total_pages']==3
    response=api.post('/api/menu/import-jobs/'+first['id']+'/retry',headers=H,json={**V,'menu_revision':1})
    assert response.status_code==202,response.text
    second=wait_job(api,response.json()['job']['id'])
    assert second['status']=='complete' and second['item_count']==3,second
    assert len(fetches)==2 and len(calls)==3
    assert calls.count('Soup 12')==calls.count('Salad 9')==calls.count('Bread 5')==1


def test_category_is_literal_and_page_items_cannot_use_other_page_evidence(api):
    from test_menu_pdf_pages import mixed_pdf
    content=mixed_pdf(['STARTERS Soup 12','MAINS Salad 9'])
    api.app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='application/pdf',content=content)
    def respond(request):
        payload=json.loads(request.content)
        assert 'category' in payload['messages'][0]['content'] and 'heading' in payload['messages'][0]['content']
        text=payload['messages'][1]['content']
        return model_response([{'name':'Salad','evidence':'MAINS Salad 9','category':'MAINS'}])
    api.app.state.model_transport=httpx.MockTransport(respond)
    job=wait_job(api,start(api))
    assert job['status']=='partial' and job['failed_batches']==1
    menu=api.get('/api/menu').json()['menu']
    assert menu['items'][0]['category']=='MAINS' and menu['items'][0]['source_page']==2


def test_model_call_budget_is_shared_with_splits_and_never_exceeds_sixty(api):
    source='\n'.join(f'Dish {i:04d}' for i in range(8000))
    api.app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='text/plain',content=source.encode())
    import re
    calls=[]
    def respond(request):
        text=json.loads(request.content)['messages'][1]['content'];calls.append(text)
        return model_response([{'name':n,'evidence':n} for n in re.findall(r'Dish \d+',text)[:40]])
    api.app.state.model_transport=httpx.MockTransport(respond)
    job=wait_job(api,start(api))
    assert job['status']=='partial' and job['committed']
    assert 1<len(calls)<=60
    assert job['total_batches']<=60


def test_job_deadline_keeps_prior_verified_batches_and_starts_no_more_models(api,monkeypatch):
    import backend.import_jobs as jobs
    monkeypatch.setattr(jobs,'JOB_SECONDS',.08)
    source='Soup 12\n'+'x'*5700+'\nSalad 9\n'+'y'*5700+'\nBread 5\n'+'z'*5700
    api.app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='text/plain',content=source.encode())
    calls=[]
    def respond(request):
        text=json.loads(request.content)['messages'][1]['content'];calls.append(text)
        if len(calls)==2:
            time.sleep(.1)
        name=next(n for n in ('Soup','Salad','Bread') if n in text)
        return model_response([{'name':name,'evidence':{'Soup':'Soup 12','Salad':'Salad 9','Bread':'Bread 5'}[name]}])
    api.app.state.model_transport=httpx.MockTransport(respond)
    job=wait_job(api,start(api))
    assert job['status']=='partial' and job['committed'],job
    assert len(calls)==2 and job['item_count']==1
    assert api.get('/api/menu').json()['menu']['import_summary']['limits_reached']
    monkeypatch.setattr(jobs,'JOB_SECONDS',900)
    response=api.post('/api/menu/import-jobs/'+job['id']+'/retry',headers=H,json={**V,'menu_revision':1})
    assert response.status_code==202,response.text
    retried=wait_job(api,response.json()['job']['id'])
    assert retried['status']=='complete' and retried['item_count']==3,retried


def test_catalog_capacity_stops_models_for_remaining_chunks(api):
    names=[f'Dish {i:04d}' for i in range(900)]
    source='\n'.join(n+' '+('x'*180) for n in names)
    api.app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='text/plain',content=source.encode())
    import re
    calls=[]
    def respond(request):
        text=json.loads(request.content)['messages'][1]['content'];calls.append(text)
        return model_response([{'name':n,'evidence':n} for n in re.findall(r'Dish \d+',text)])
    api.app.state.model_transport=httpx.MockTransport(respond)
    job=wait_job(api,start(api))
    assert job['item_count']==500 and job['status']=='partial'
    assert len(calls)<job['total_batches']


def test_retention_keeps_newest_five_jobs_for_this_guest(api):
    ids=[]
    for revision in range(7):
        ids.append(wait_job(api,start(api,menu_revision=revision))['id'])
    assert all(api.get('/api/menu/import-jobs/'+jid).status_code==404 for jid in ids[:2])
    assert all(api.get('/api/menu/import-jobs/'+jid).status_code==200 for jid in ids[2:])


def test_job_routes_reuse_strict_auth_origin_header_json_and_versions(api):
    fresh=TestClient(api.app)
    assert fresh.post('/api/menu/import-jobs',headers=H,json={**V,'url':URL}).status_code==403
    assert api.post('/api/menu/import-jobs',json={**V,'url':URL}).status_code==403
    assert api.post('/api/menu/import-jobs',headers={**H,'Origin':'https://evil.example'},json={**V,'url':URL}).status_code==403
    assert api.post('/api/menu/import-jobs',headers={**H,'Content-Type':'text/plain'},content='{}').status_code==415
    assert api.post('/api/menu/import-jobs',headers=H,json={**V,'url':URL,'receipt':{}}).status_code==422
    assert api.post('/api/menu/import-jobs',headers=H,json={**V,'state_revision':1,'url':URL}).status_code==409
    jid=start(api);wait_job(api,jid)
    assert api.post('/api/menu/import-jobs/'+jid+'/cancel',headers=H,json={'cancel':True}).status_code==422
    assert api.post('/api/menu/import-jobs/'+jid+'/retry',headers=H,json=V).status_code==409
    other=TestClient(api.app);other.get('/api/state')
    assert other.post('/api/menu/import-jobs/'+jid+'/cancel',headers=H,json={}).status_code==404
    assert other.post('/api/menu/import-jobs/'+jid+'/retry',headers=H,json=V).status_code==404


def test_cached_public_source_removes_nonprinting_controls(api):
    api.app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='text/plain',content=b'Soup 12\n\x00\x01')
    job=wait_job(api,start(api))
    assert job['status']=='complete'
    from backend.storage import connection
    with connection(api.app.state.settings) as db:
        cached=json.loads(db.execute('SELECT data FROM import_jobs WHERE id=?',(job['id'],)).fetchone()[0])
    assert '\x00' not in cached['source_text'] and '\x01' not in cached['source_text']


def test_pdf_page_failures_cannot_overflow_durable_batch_cap(api,monkeypatch):
    import backend.menu_pdf as pdf
    pages=[{'page':i,'total_pages':30,'error':{'status':422,'detail':'scanned'}} for i in range(1,26)]
    pages += [{'page':i,'total_pages':30,'text':('Soup 12\n'+'x'*100+'\n')*400} for i in range(26,31)]
    monkeypatch.setattr(pdf,'extract_pdf_pages',lambda content,**kw:iter(pages))
    api.app.state.import_fetcher=lambda url,**kw:SimpleNamespace(url=url,content_type='application/pdf',content=b'%PDF-synthetic')
    job=wait_job(api,start(api))
    assert job['status']=='partial' and job['total_batches']<=60
    assert job['total_pages']==30
    assert api.get('/api/menu').json()['menu']['import_summary']['limits_reached']
