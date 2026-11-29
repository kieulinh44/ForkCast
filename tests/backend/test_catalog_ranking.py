"""Full-catalog retrieval, bounded AI input, and canonical output contracts."""
import json
import httpx
import pytest
from fastapi import HTTPException


def catalog(count=500):
    return {'currency': 'CAD', 'source': 'manual', 'reviewed': True, 'warnings': [],
            'items': [{'id': f'd{i}', 'name': f'Dish {i}', 'description': 'Listed dish',
                       'price': None, 'price_note': '', 'category': f'Section {i // 100}'}
                      for i in range(count)]}


def test_favorite_in_tail_is_retrieved_after_full_catalog_filters():
    from backend.ranking import eligible_items, shortlist_items
    menu = catalog()
    menu['items'][451].update(name='Saffron dumplings', description='Steamed saffron dumplings')
    menu['items'][498].update(name='Peanut saffron dumplings')
    menu['items'][499].update(price=100)
    state = {'profile': {'favorites': 'saffron dumplings', 'allergies': 'peanut', 'budget': '20', 'currency': 'CAD'}}
    eligible, excluded = eligible_items(menu, state['profile'])
    selected = shortlist_items(eligible, state)
    assert len(selected) == 40
    assert 'd451' in {item['id'] for item in selected}
    assert not {'d498', 'd499'} & {item['id'] for item in selected}
    assert {item['item_id'] for item in excluded} == {'d498', 'd499'}
    assert selected == shortlist_items(eligible, state)
    assert selected[0]['name'] == 'Saffron dumplings'


@pytest.mark.parametrize('state', [{}, {'craving': 'unmatched'}, {'craving': 'Listed dish'}])
@pytest.mark.parametrize('categories', [True, False])
def test_ties_sample_whole_catalog_including_last_item(state, categories):
    from backend.ranking import shortlist_items
    menu = catalog()
    if not categories:
        for item in menu['items']:
            item.pop('category')
    selected = shortlist_items(menu['items'], state)
    ids = {item['id'] for item in selected}
    assert len(ids) == 40
    assert 'd499' in ids
    assert all(any(f'd{i}' in ids for i in range(start, start + 100)) for start in range(0, 500, 100))
    assert selected == shortlist_items(menu['items'], state)
    assert all(item is menu['items'][int(item['id'][1:])] for item in selected)


def test_null_optional_categories_are_equivalent_to_absent_categories():
    from backend.ranking import shortlist_items
    menu = catalog()
    for item in menu['items']:
        item['category'] = None
    selected = shortlist_items(menu['items'], {'craving': 'dumplings'})
    assert len(selected) == 40
    assert selected[1]['id'] == 'd499'


def test_eligible_id_outside_actual_shortlist_is_rejected():
    from backend.ranking import build_recommendations, shortlist_items
    menu = catalog()
    ids = {item['id'] for item in shortlist_items(menu['items'], {})}
    outsider = next(item for item in menu['items'] if item['id'] not in ids)
    with pytest.raises(HTTPException) as error:
        build_recommendations(menu, {}, {'selections': [{'item_id': outsider['id'], 'evidence': outsider['name']}]}, [])
    assert error.value.status_code == 502
    assert error.value.detail == 'AI service returned an invalid selection'


@pytest.fixture
def api(tmp_path):
    from backend.config import Settings, Service
    from backend.main import create_app
    from fastapi.testclient import TestClient
    client = TestClient(create_app(Settings(db_path=tmp_path / 'catalog-ranking.sqlite3',
                                           text=Service('https://example.invalid/v1', 'synthetic', 'text-test'))))
    client.get('/api/state')
    return client


def save_catalog(api, count=500):
    menu = catalog(count)
    menu['items'][-3].update(name='Saffron dumplings', description='Steamed saffron dumplings', price_note='Seasonal')
    menu['items'][-2]['name'] = 'Peanut bowl'
    menu['items'][-1]['price'] = 100
    state = api.get('/api/state').json()['state']
    state['profile'] = {'favorites': 'saffron dumplings', 'allergies': 'peanut', 'budget': '20', 'currency': 'CAD'}
    assert api.put('/api/state', headers={'X-ForkCast-Request': '1'}, json={'state': state, 'revision': 0}).status_code == 200
    response = api.put('/api/menu', headers={'X-ForkCast-Request': '1'}, json={
        'menu': {key: menu[key] for key in ('currency', 'items')}, 'menu_revision': 0, 'state_revision': 1})
    assert response.status_code == 200, response.text
    return response.json()


def model_response(value):
    return httpx.Response(200, json={'model': 'text-test', 'choices': [
        {'finish_reason': 'stop', 'message': {'content': json.dumps(value)}}]})


def test_mock_http_payload_is_bounded_but_canonical_full_menu_persists(api):
    before = save_catalog(api)
    captured = []
    def respond(request):
        data = json.loads(json.loads(request.content)['messages'][1]['content'])
        captured.append(data)
        assert len(data['allowed_items']) == 40
        ids = {item['id'] for item in data['allowed_items']}
        assert 'd497' in ids
        assert not {'d498', 'd499'} & ids
        return model_response({'selections': [{'item_id': 'd497', 'evidence': 'Steamed saffron dumplings', 'match_tags': ['favorites']}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    response = api.post('/api/recommendations', headers={'X-ForkCast-Request': '1'}, json={'menu_revision': 1, 'state_revision': 1})
    assert response.status_code == 200, response.text
    after = response.json()
    assert after['menu'] == before['menu']
    assert len(after['menu']['items']) == 500
    recs = after['recommendations']
    assert recs['catalog_counts'] == {'total': 500, 'eligible': 498, 'shortlisted': 40}
    assert {item['item_id'] for item in recs['excluded']} == {'d498', 'd499'}
    selected = recs['items'][0]
    assert selected['name'] == 'Saffron dumplings'
    assert selected['price'] is None and selected['currency'] == 'CAD'
    assert selected['budget_status'] == 'unknown'
    assert any('cross-contact' in warning for warning in selected['cautions'])
    assert 'Menu price note: Seasonal' in selected['cautions']
    assert any('Budget cannot be verified' in warning for warning in selected['cautions'])
    assert after['menu_revision'] == 2 and after['state_revision'] == 1
    assert api.get('/api/menu').json() == after
    assert len(captured) == 1


def test_pipeline_rejects_id_outside_exact_payload_even_if_default_retrieval_allows_it(api, monkeypatch):
    from backend import pipeline
    before = save_catalog(api)
    # A distinct retrieval result must not fall back to the canonical eligible IDs
    # (or a recomputed default shortlist) when validating the model's selection.
    monkeypatch.setattr(pipeline, 'shortlist_items', lambda eligible, state: [eligible[0]])
    def respond(request):
        data = json.loads(json.loads(request.content)['messages'][1]['content'])
        assert [item['id'] for item in data['allowed_items']] == ['d0']
        return model_response({'selections': [{'item_id': 'd497', 'evidence': 'Saffron dumplings'}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    response = api.post('/api/recommendations', headers={'X-ForkCast-Request': '1'}, json={'menu_revision': 1, 'state_revision': 1})
    assert response.status_code == 502, response.text
    assert response.json() == {'detail': 'AI service returned an invalid selection'}
    assert api.get('/api/menu').json() == before


@pytest.mark.parametrize('context_key', ['craving', 'mood', 'favorites', 'spice'])
@pytest.mark.parametrize('field', ['name', 'description', 'category'])
def test_each_saved_context_field_can_retrieve_tail_from_each_menu_field(context_key, field):
    from backend.ranking import shortlist_items
    menu = catalog()
    menu['items'][421][field] = 'Smoky saffron'
    state = {context_key: 'Smoky saffron'} if context_key in ('craving', 'mood') else {'profile': {context_key: 'Smoky saffron'}}
    assert shortlist_items(menu['items'], state)[0]['id'] == 'd421'


@pytest.mark.parametrize('count', [0, 1, 39, 40])
def test_small_catalog_preserves_order_and_text(count):
    from backend.ranking import shortlist_items
    menu = catalog(count)
    assert shortlist_items(menu['items'], {'craving': 'Dish 39'}) == menu['items']


def test_real_shortlist_eligible_outsider_returns_502_and_preserves_saved_menu(api):
    from backend.ranking import eligible_items, shortlist_items
    before = save_catalog(api, 120)
    state = api.get('/api/state').json()['state']
    eligible, _ = eligible_items(before['menu'], state['profile'])
    ids = {item['id'] for item in shortlist_items(eligible, state)}
    outsider = next(item for item in eligible if item['id'] not in ids)
    def respond(request):
        sent = json.loads(json.loads(request.content)['messages'][1]['content'])['allowed_items']
        assert outsider['id'] not in {item['id'] for item in sent}
        return model_response({'selections': [{'item_id': outsider['id'], 'evidence': outsider['name']}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    response = api.post('/api/recommendations', headers={'X-ForkCast-Request': '1'}, json={'menu_revision': 1, 'state_revision': 1})
    assert response.status_code == 502
    assert api.get('/api/menu').json() == before


@pytest.mark.parametrize('summary', [None, {'status': 'partial'}, {'status': 'complete'}])
def test_website_receipts_and_partial_warnings_survive_ranking(api, summary):
    from backend.menu_models import WorkflowVersion, partial_import_warning
    from backend.workflow import write_workflow
    before = save_catalog(api, 120)
    menu = before['menu']
    menu.update(source='website', source_url='https://example.invalid/menu',
                source_requested_url='https://example.invalid/', source_type='html',
                source_discovered=True, extracted_item_count=150)
    if summary is not None:
        menu['import_summary'] = summary
    menu['items'][117]['source_origin'] = {'page': 3, 'batch': 7}
    write_workflow(api.app.state.settings, api.cookies.get('forkcast_guest'),
                   WorkflowVersion(menu_revision=1, state_revision=1), menu)
    api.app.state.model_transport = httpx.MockTransport(lambda request: model_response({
        'selections': [{'item_id': 'd117', 'evidence': 'Saffron dumplings'}]}))
    response = api.post('/api/recommendations', headers={'X-ForkCast-Request': '1'}, json={'menu_revision': 2, 'state_revision': 1})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['menu'] == menu
    warning = partial_import_warning(menu)
    if warning:
        assert warning in data['recommendations']['warnings']
    else:
        assert len(data['recommendations']['warnings']) == 1
    assert api.get('/api/menu').json() == data


def test_large_catalog_all_excluded_has_truthful_zero_counts_without_ai(api):
    before = save_catalog(api, 120)
    state = api.get('/api/state').json()['state']
    state['profile']['dislikes'] = 'dish dumplings bowl'
    changed = api.put('/api/state', headers={'X-ForkCast-Request': '1'}, json={'state': state, 'revision': 1})
    assert changed.status_code == 200
    api.app.state.model_transport = httpx.MockTransport(lambda request: pytest.fail('No eligible items must skip AI'))
    response = api.post('/api/recommendations', headers={'X-ForkCast-Request': '1'}, json={'menu_revision': 1, 'state_revision': 2})
    assert response.status_code == 200, response.text
    recs = response.json()['recommendations']
    assert recs['catalog_counts'] == {'total': 120, 'eligible': 0, 'shortlisted': 0}
    assert len(recs['excluded']) == 120
    assert recs['items'] == [] and recs['message']
    assert response.json()['menu'] == before['menu']


def test_small_catalog_api_keeps_old_shape_and_payload_order(api):
    before = save_catalog(api, 40)
    def respond(request):
        allowed = json.loads(json.loads(request.content)['messages'][1]['content'])['allowed_items']
        assert [item['id'] for item in allowed] == [f'd{i}' for i in range(38)]
        return model_response({'selections': [{'item_id': 'd37', 'evidence': 'Saffron dumplings'}]})
    api.app.state.model_transport = httpx.MockTransport(respond)
    response = api.post('/api/recommendations', headers={'X-ForkCast-Request': '1'}, json={'menu_revision': 1, 'state_revision': 1})
    assert response.status_code == 200, response.text
    assert response.json()['menu'] == before['menu']
    assert set(response.json()['recommendations']) == {'items', 'message', 'excluded', 'warnings'}
