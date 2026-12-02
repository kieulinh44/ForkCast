"""Reviewed-menu ranking is source independent; failures never invent results.

Synthetic-only protocol checks: no user databases, photos, model endpoints or keys.
"""
from copy import deepcopy
from dataclasses import replace
import json
from unittest.mock import Mock

import httpx
import pytest
from fastapi import HTTPException

from backend.config import Service, Settings
from backend.menu_models import WorkflowVersion
import backend.pipeline as pipeline


@pytest.fixture
def ranking_case(tmp_path, monkeypatch):
    settings = Settings(db_path=tmp_path / 'unused.sqlite3',
                        text=Service('https://example.invalid/v1', 'synthetic', 'text-test'),
                        vision=Service('https://example.invalid/vision', 'synthetic', 'vision-test'))
    state = {'profile': {'budget': '15', 'currency': 'USD', 'allergies': 'Dairy',
                         'favorites': 'potatoes', 'dislikes': 'Bean sprouts', 'spice': 'Hot'},
             'mood': 'Comforting', 'craving': '', 'confirmed_preferences': []}
    menu = {'restaurant_name': 'Synthetic pasta sample', 'currency': 'USD',
            'reviewed': True, 'warnings': [], 'items': [
                {'id': 'tomato', 'name': 'Tomato pasta', 'description': 'Pasta with tomato and herbs', 'price': 12.0, 'price_note': ''},
                {'id': 'cream', 'name': 'Cream pasta', 'description': 'Pasta with cream', 'price': 12.0, 'price_note': ''},
                {'id': 'over-budget', 'name': 'Special pasta', 'description': 'Tomato sauce', 'price': 20.0, 'price_note': ''},
            ]}
    write = Mock(side_effect=lambda s, c, v, m, r, d: {'menu': m, 'recommendations': r})
    monkeypatch.setattr(pipeline, 'read_workflow', lambda *args: ({'menu': menu}, state))
    monkeypatch.setattr(pipeline, 'write_workflow', write)
    return settings, state, menu, write


@pytest.mark.parametrize('source', ['photo', 'manual', 'website'])
@pytest.mark.parametrize('service_name', ['text', 'vision'])
def test_reviewed_menu_ranking_uses_only_eligible_saved_facts(ranking_case, source, service_name):
    settings, state, menu, write = ranking_case
    settings = replace(settings, recommendation_service=service_name)
    menu['source'] = source
    observed = []

    def respond(request):
        payload = json.loads(request.content)
        observed.append(payload)
        assert payload['model'] == f'{service_name}-test'
        expected_path = '/v1/chat/completions' if service_name == 'text' else '/vision/chat/completions'
        assert request.url.path == expected_path
        supplied = json.loads(payload['messages'][1]['content'])
        assert [dish['id'] for dish in supplied['allowed_items']] == ['tomato']
        assert 'image_data' not in supplied and 'image_url' not in request.content.decode()
        return httpx.Response(200, json={'model': f'{service_name}-test', 'choices': [
            {'finish_reason': 'stop', 'message': {'content': json.dumps({'selections': [
                {'item_id': 'tomato', 'evidence': 'Pasta with tomato and herbs', 'match_tags': ['craving']}
            ]})}}
        ]})

    result = pipeline.recommend(settings, 'S' * 43, WorkflowVersion(state_revision=0, menu_revision=0),
                                transport=httpx.MockTransport(respond))
    assert len(observed) == 1
    assert result['recommendations']['items'][0]['name'] == 'Tomato pasta'
    assert {item['item_id'] for item in result['recommendations']['excluded']} == {'cream', 'over-budget'}
    write.assert_called_once()


@pytest.mark.parametrize('source', ['photo', 'manual', 'website'])
@pytest.mark.parametrize('service_name', ['text', 'vision'])
def test_upstream_timeout_preserves_reviewed_menu_without_retry(ranking_case, source, service_name):
    settings, state, menu, write = ranking_case
    settings = replace(settings, recommendation_service=service_name)
    menu['source'] = source
    original = deepcopy(menu)
    requests = []

    def timeout(request):
        requests.append(request)
        raise httpx.ReadTimeout('synthetic stalled completion', request=request)

    with pytest.raises(HTTPException) as error:
        pipeline.recommend(settings, 'S' * 43, WorkflowVersion(state_revision=0, menu_revision=0),
                           transport=httpx.MockTransport(timeout))
    assert error.value.status_code == 504
    assert error.value.detail == 'AI service timed out; retry explicitly'
    assert len(requests) == 1
    assert json.loads(requests[0].content)['model'] == f'{service_name}-test'
    assert menu == original
    write.assert_not_called()


@pytest.mark.parametrize('source', ['photo', 'manual', 'website'])
@pytest.mark.parametrize('service_name', ['text', 'vision'])
def test_invalid_model_selection_is_not_replaced_with_invented_results(ranking_case, source, service_name):
    settings, state, menu, write = ranking_case
    settings = replace(settings, recommendation_service=service_name)
    menu['source'] = source

    def invalid(request):
        return httpx.Response(200, json={'model': f'{service_name}-test', 'choices': [
            {'finish_reason': 'stop', 'message': {'content': json.dumps({'selections': [
                {'item_id': 'not-in-this-menu', 'evidence': 'Invented dish'}
            ]})}}
        ]})

    with pytest.raises(HTTPException) as error:
        pipeline.recommend(settings, 'S' * 43, WorkflowVersion(state_revision=0, menu_revision=0),
                           transport=httpx.MockTransport(invalid))
    assert error.value.status_code == 502
    write.assert_not_called()


def test_unconfigured_selected_vision_service_never_falls_back_to_text(ranking_case):
    settings, state, menu, write = ranking_case
    settings = replace(settings, recommendation_service='vision', vision=Service())
    menu['source'] = 'manual'
    original = deepcopy(menu)

    def forbidden(request: httpx.Request) -> httpx.Response:
        raise AssertionError('An unconfigured selected service must not contact another endpoint')

    with pytest.raises(HTTPException) as error:
        pipeline.recommend(settings, 'S' * 43, WorkflowVersion(state_revision=0, menu_revision=0),
                           transport=httpx.MockTransport(forbidden))
    assert error.value.status_code == 503
    assert menu == original
    write.assert_not_called()
