"""Crash recovery regressions using isolated jobs and synthetic model transport."""
import json
from types import SimpleNamespace
import httpx
import pytest
from test_import_jobs import api, start, wait_job, model_response, H, V, URL


def retry(api, job, revision=0):
    response = api.post('/api/menu/import-jobs/'+job['id']+'/retry', headers=H,
                        json={**V, 'menu_revision':revision})
    assert response.status_code == 202, response.text
    return wait_job(api, response.json()['job']['id'])


def cached(api, job):
    from backend.storage import connection
    with connection(api.app.state.settings) as db:
        return json.loads(db.execute('SELECT data FROM import_jobs WHERE id=?', (job['id'],)).fetchone()[0])


def test_interrupted_planning_replans_all_pages_before_any_model(api, monkeypatch):
    import backend.menu_pdf as pdf
    from test_menu_pdf_pages import mixed_pdf
    body = mixed_pdf(['Soup 12', 'Bread 5', 'Salad 9'])
    api.app.state.import_fetcher = lambda url, **kw: SimpleNamespace(url=url, content_type='application/pdf', content=body)
    original = pdf.extract_pdf_pages
    def interrupted(content, **kw):
        for page in original(content, **kw):
            yield page
            raise RuntimeError('synthetic planner interruption')
    monkeypatch.setattr(pdf, 'extract_pdf_pages', interrupted)
    calls = []
    def respond(request):
        text = json.loads(request.content)['messages'][1]['content']; calls.append(text)
        return model_response([{'name':text.split()[0], 'evidence':text}])
    api.app.state.model_transport = httpx.MockTransport(respond)
    first = wait_job(api, start(api))
    assert first['status'] == 'failed' and not calls
    planned = cached(api, first)
    assert len(planned['batches']) == 1 and not planned['planning_complete']
    assert planned['planned_pages'] == [1]
    monkeypatch.setattr(pdf, 'extract_pdf_pages', original)
    second = retry(api, first)
    assert second['status'] == 'complete' and second['item_count'] == 3, second
    assert second['processed_pages'] == second['total_pages'] == 3
    assert cached(api, second)['source_sha256'] == planned['source_sha256']
    assert cached(api, second)['planned_pages'] == [1, 2, 3]
    assert len(calls) == 3


def test_result_checkpoint_crashes_resume_splitting_without_repeating_model(api, monkeypatch):
    import re
    import backend.import_jobs as jobs
    source = '\n'.join(f'Dish {i:03d} '+('x'*35) for i in range(85))
    api.app.state.import_fetcher = lambda url, **kw: SimpleNamespace(url=url, content_type='text/plain', content=source.encode())
    calls = []
    def respond(request):
        text = json.loads(request.content)['messages'][1]['content']; calls.append(text)
        return model_response([{'name':n, 'evidence':n} for n in re.findall(r'Dish \d+', text)[:40]])
    api.app.state.model_transport = httpx.MockTransport(respond)
    original = jobs._checkpoint
    crashes = [0]
    def crash_after_result(*args, **kwargs):
        saved = original(*args, **kwargs)
        if crashes[0] < 2 and any(b.get('result') and len(b['result']['items']) >= 40 and not b.get('superseded') for b in saved['batches']):
            crashes[0] += 1
            raise RuntimeError('synthetic crash after durable result')
        return saved
    monkeypatch.setattr(jobs, '_checkpoint', crash_after_result)
    first = wait_job(api, start(api))
    assert first['status'] == 'failed' and len(calls) == 1
    second = retry(api, first)
    assert second['status'] == 'failed' and len(calls) == 1
    third = retry(api, second)
    assert third['status'] == 'complete' and third['item_count'] == 85, third
    assert calls.count(source) == 1
    assert not any(b.get('postprocess_pending') for b in cached(api, third)['batches'])


@pytest.mark.parametrize('legacy', [False, True])
def test_repair_rejects_changed_or_unidentified_document_preserving_menu(api, legacy):
    from test_menu_pdf_pages import mixed_pdf
    from backend.storage import connection
    bodies = [mixed_pdf(['Soup 12', '', 'Salad 9']), mixed_pdf(['New Soup 20', 'Bread 5', 'New Salad 10'])]
    fetches = []
    def fetch(url, **kw):
        assert kw['max_bytes'] == 10*1024*1024
        body = bodies[min(len(fetches), 1)]; fetches.append(url)
        return SimpleNamespace(url=url, content_type='application/pdf', content=body)
    calls = []
    def respond(request):
        text = json.loads(request.content)['messages'][1]['content']; calls.append(text)
        return model_response([{'name':text.split()[0], 'evidence':text}])
    api.app.state.import_fetcher = fetch
    api.app.state.model_transport = httpx.MockTransport(respond)
    first = wait_job(api, start(api))
    assert first['status'] == 'partial' and first['item_count'] == 2
    previous_menu = api.get('/api/menu').json()
    if legacy:
        raw = cached(api, first); raw.pop('source_sha256', None)
        with connection(api.app.state.settings) as db:
            db.execute('UPDATE import_jobs SET data=? WHERE id=?', (json.dumps(raw), first['id']))
    second = retry(api, first, 1)
    assert second['status'] == 'failed' and not second['committed'], second
    assert 'fresh Read' in str(second['errors'])
    assert len(calls) == 2 and api.get('/api/menu').json() == previous_menu


@pytest.mark.parametrize('case', ['names', 'currencies', 'unknown', 'missing-name'])
def test_all_page_metadata_reconciles_before_publication(api, case):
    from test_menu_pdf_pages import mixed_pdf
    names = ['First Restaurant', 'Second Restaurant' if case == 'names' else 'First Restaurant']
    currencies = ['USD', 'EUR' if case == 'currencies' else None if case == 'unknown' else 'USD']
    body = mixed_pdf([names[0]+' USD Soup 12', names[1]+' '+(currencies[1] or '')+' Salad 9'])
    api.app.state.import_fetcher = lambda url, **kw: SimpleNamespace(url=url, content_type='application/pdf', content=body)
    assert api.put('/api/menu', headers=H, json={**V, 'menu':{'items':[{'name':'Existing'}]}}).status_code == 200
    previous = api.get('/api/menu').json()
    def respond(request):
        text = json.loads(request.content)['messages'][1]['content']
        index = 0 if 'Soup' in text else 1
        data = {'restaurant_name':'' if case == 'missing-name' and index == 1 else names[index],
                'currency':currencies[index], 'items':[{'name':'Soup' if index == 0 else 'Salad', 'evidence':text}]}
        return httpx.Response(200, json={'model':'text-test', 'choices':[{'finish_reason':'stop', 'message':{'content':json.dumps(data)}}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    job = wait_job(api, start(api, menu_revision=1))
    if case in ('names', 'currencies'):
        assert job['status'] == 'failed' and not job['committed'], job
        assert 'conflicting' in str(job['errors'])
        assert api.get('/api/menu').json() == previous
    else:
        assert job['status'] == 'complete', job
        menu = api.get('/api/menu').json()['menu']
        assert menu['restaurant_name'] == 'First Restaurant'
        assert menu['currency'] == (None if case == 'unknown' else 'USD')


def test_superseded_parent_metadata_still_blocks_conflicting_publication(api):
    import re
    source = 'First Restaurant USD\nSecond Restaurant EUR\n'+'\n'.join(f'Dish {i:03d} '+('x'*35) for i in range(85))
    api.app.state.import_fetcher = lambda url, **kw: SimpleNamespace(url=url, content_type='text/plain', content=source.encode())
    calls = []
    def respond(request):
        text = json.loads(request.content)['messages'][1]['content']; calls.append(text)
        data = {'restaurant_name':'First Restaurant' if len(calls) == 1 else 'Second Restaurant',
                'currency':'USD' if len(calls) == 1 else 'EUR',
                'items':[{'name':n, 'evidence':n} for n in re.findall(r'Dish \d+', text)[:40]]}
        return httpx.Response(200, json={'model':'text-test', 'choices':[{'finish_reason':'stop', 'message':{'content':json.dumps(data)}}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    job = wait_job(api, start(api))
    assert job['status'] == 'failed' and not job['committed'], job
    assert 'conflicting' in str(job['errors'])
    assert api.get('/api/menu').json()['menu'] is None


@pytest.mark.parametrize('categories', [('LUNCH', 'DINNER'), ('LUNCH', 'LUNCH')])
def test_identical_dishes_on_distinct_pdf_pages_are_retained(api, categories):
    from test_menu_pdf_pages import mixed_pdf
    body = mixed_pdf([category+' Soup 12' for category in categories])
    api.app.state.import_fetcher = lambda url, **kw: SimpleNamespace(url=url, content_type='application/pdf', content=body)
    def respond(request):
        text = json.loads(request.content)['messages'][1]['content']
        item = {'name':'Soup', 'price':12, 'category':text.split()[0], 'evidence':text}
        return model_response([item, item])
    api.app.state.model_transport = httpx.MockTransport(respond)
    job = wait_job(api, start(api))
    assert job['status'] == 'complete' and job['item_count'] == 2, job
    items = api.get('/api/menu').json()['menu']['items']
    assert [(i['category'], i['source_page']) for i in items] == [(categories[0], 1), (categories[1], 2)]


def test_deduplication_includes_category_page_and_url_but_not_evidence():
    from backend.import_jobs import collect_items
    item = {'name':'Soup', 'description':'', 'price':12, 'price_note':'', 'category':'LUNCH', 'source_page':1, 'source_url':URL}
    variants = [item, {**item, 'evidence':'different overlap'}, {**item, 'category':'DINNER'},
                {**item, 'source_page':2}, {**item, 'source_url':URL+'-other'}]
    assert collect_items({'verified_items':variants}) == [variants[i] for i in (0, 2, 3, 4)]


def test_pending_disposition_resolves_even_when_earlier_failed_batch_exhausted_budget(api, monkeypatch):
    import re
    import backend.import_jobs as jobs
    from backend.storage import connection
    source = 'Soup 12\n'+'x'*5700+'\n'+'\n'.join(f'Dish {i:03d} '+('y'*35) for i in range(85))
    api.app.state.import_fetcher = lambda url, **kw: SimpleNamespace(url=url, content_type='text/plain', content=source.encode())
    calls = []
    def respond(request):
        text = json.loads(request.content)['messages'][1]['content']; calls.append(text)
        return httpx.Response(500) if len(calls) == 1 else model_response([{'name':n, 'evidence':n} for n in re.findall(r'Dish \d+', text)[:40]])
    api.app.state.model_transport = httpx.MockTransport(respond)
    original = jobs._checkpoint
    def crash(*args, **kwargs):
        saved = original(*args, **kwargs)
        if any(b.get('postprocess_pending') for b in saved['batches']):
            raise RuntimeError('synthetic crash before disposition')
        return saved
    monkeypatch.setattr(jobs, '_checkpoint', crash)
    first = wait_job(api, start(api))
    assert first['status'] == 'failed' and len(calls) == 2
    raw = cached(api, first)
    # Simulate the persisted global budget already spent on earlier attempts.
    raw['model_calls'] = 60
    with connection(api.app.state.settings) as db:
        db.execute('UPDATE import_jobs SET data=? WHERE id=?', (json.dumps(raw), first['id']))
    monkeypatch.setattr(jobs, '_checkpoint', original)
    second = retry(api, first)
    assert second['status'] == 'partial' and second['committed'], second
    assert len(calls) == 2 and second['item_count'] == 40
    assert not any(b.get('postprocess_pending') for b in cached(api, second)['batches'])


@pytest.mark.parametrize('second_valid', [False, True])
def test_conflicting_discovered_pdf_is_rejected_before_source_selection(api, second_valid):
    from test_menu_pdf_pages import mixed_pdf
    home = 'https://restaurant.example/'
    conflicting = mixed_pdf(['Restaurant USD Soup 12', 'Restaurant EUR Salad 9'])
    fetches, deadlines, calls = [], [], []
    def fetch(url, **kw):
        fetches.append(url); deadlines.append(kw['deadline'])
        assert kw['max_bytes'] == 10*1024*1024
        if url == home:
            content = b'<p>OriginalBurger 15</p><a href="/menu-a">Menu A</a><a href="/menu-b">Menu B</a><a href="/menu-c">Menu C</a>'
            return SimpleNamespace(url=url, content_type='text/html', content=content)
        if url == home+'menu-a':
            return SimpleNamespace(url=url, content_type='application/pdf', content=conflicting)
        assert url == home+'menu-b'
        return SimpleNamespace(url=url, content_type='text/plain', content=b'SecondBurger 16' if second_valid else b'Enable JavaScript')
    def respond(request):
        text = json.loads(request.content)['messages'][1]['content']; calls.append(text)
        currency = 'USD' if 'Soup' in text else 'EUR' if 'Salad' in text else None
        name = next((name for name in ('Soup', 'Salad', 'OriginalBurger', 'SecondBurger') if name in text), None)
        data = {'restaurant_name':'Restaurant' if currency else '', 'currency':currency,
                'items':[{'name':name, 'evidence':text}] if name else []}
        return httpx.Response(200, json={'model':'text-test', 'choices':[{'finish_reason':'stop', 'message':{'content':json.dumps(data)}}]})
    api.app.state.import_fetcher = fetch
    api.app.state.model_transport = httpx.MockTransport(respond)
    job = wait_job(api, start(api, url=home))
    assert job['status'] == 'complete' and job['committed'], job
    menu = api.get('/api/menu').json()['menu']
    expected_url = home+'menu-b' if second_valid else home
    assert menu['source_url'] == expected_url and menu['source_requested_url'] == home
    assert menu['source_discovered'] is second_valid
    assert [item['name'] for item in menu['items']] == ['SecondBurger' if second_valid else 'OriginalBurger']
    assert all(item['source_url'] == expected_url for item in menu['items'])
    assert fetches == [home, home+'menu-a', home+'menu-b']
    assert deadlines[0] == deadlines[1] == deadlines[2]
    assert cached(api, job)['model_calls'] == len(calls) == (3 if second_valid else 4)
