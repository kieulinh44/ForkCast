"""Menu extraction grounding against actual visible source text, no model calls."""
import pytest
from fastapi import HTTPException

TEXT = 'Sample Cafe Menu Prices in USD Lentil Bowl Lentils and lemon 12.00 Garden Salad Lettuce and cucumber Price varies'

def facts(**changes):
    return {'restaurant_name':'Sample Cafe','currency':'USD','items':[{'name':'Lentil Bowl','description':'Lentils and lemon','price':12.0,'price_note':'','evidence':'Lentil Bowl Lentils and lemon 12.00'}], **changes}

def test_text_menu_requires_exact_source_evidence_and_preserves_unknown_prices():
    from backend.web_import import grounded_text_menu
    data = facts(items=facts()['items'] + [{'name':'Garden Salad','description':'Lettuce and cucumber','price':None,'price_note':'Price varies','evidence':'Garden Salad Lettuce and cucumber Price varies'}])
    menu = grounded_text_menu(data, TEXT)
    assert menu['items'][0]['name'] == 'Lentil Bowl'
    assert menu['items'][0]['price'] == 12
    assert menu['items'][1]['price'] is None
    assert menu['currency'] == 'USD'
    assert 'evidence' not in menu['items'][0]
    assert 'id' not in menu['items'][0] or menu['items'][0]['id'] is None


def test_dollar_sign_in_source_establishes_usd_currency():
    from backend.web_import import grounded_text_menu
    dollar_text = 'Sample Cafe Lentil Bowl Lentils and lemon $12.00'
    data = {'restaurant_name': 'Sample Cafe', 'currency': 'USD',
            'items': [{'name': 'Lentil Bowl', 'description': 'Lentils and lemon',
                       'price': 12.0, 'price_note': '',
                       'evidence': 'Lentil Bowl Lentils and lemon $12.00'}]}
    menu = grounded_text_menu(data, dollar_text)
    assert menu['currency'] == 'USD'


def test_other_currency_requires_literal_code_even_with_dollar_sign(data=None):
    from backend.web_import import grounded_text_menu
    dollar_text = 'Sample Cafe Lentil Bowl Lentils and lemon $12.00'
    data = {'restaurant_name': 'Sample Cafe', 'currency': 'CAD',
            'items': [{'name': 'Lentil Bowl', 'description': 'Lentils and lemon',
                       'price': 12.0, 'price_note': '',
                       'evidence': 'Lentil Bowl Lentils and lemon $12.00'}]}
    with pytest.raises(HTTPException) as error:
        grounded_text_menu(data, dollar_text)
    assert error.value.status_code == 502


def test_usd_still_rejected_without_dollar_or_literal_code():
    from backend.web_import import grounded_text_menu
    plain_text = 'Sample Cafe Lentil Bowl Lentils and lemon 12.00'
    data = {'restaurant_name': 'Sample Cafe', 'currency': 'USD',
            'items': [{'name': 'Lentil Bowl', 'description': 'Lentils and lemon',
                       'price': 12.0, 'price_note': '',
                       'evidence': 'Lentil Bowl Lentils and lemon 12.00'}]}
    with pytest.raises(HTTPException) as error:
        grounded_text_menu(data, plain_text)
    assert error.value.status_code == 502


@pytest.mark.parametrize('change', ['name','description','price','evidence','currency','restaurant','extra','no_evidence','model_id'])
def test_fabricated_or_malformed_source_facts_are_rejected(change):
    from backend.web_import import grounded_text_menu
    data=facts()
    if change=='name': data['items'][0]['name']='Invented pizza'
    elif change=='description': data['items'][0]['description']='Invented peanut sauce'
    elif change=='price': data['items'][0]['price']=99
    elif change=='evidence': data['items'][0]['evidence']='Lentil Bowl is safe for all allergies'
    elif change=='currency': data['currency']='CAD'
    elif change=='restaurant': data['restaurant_name']='Imaginary Restaurant'
    elif change=='extra': data['source_url']='https://invented.invalid/'
    elif change=='no_evidence': del data['items'][0]['evidence']
    elif change=='model_id': data['items'][0]['id']='invented'
    with pytest.raises(HTTPException) as error:
        grounded_text_menu(data,TEXT)
    assert error.value.status_code==502
    assert 'Invented' not in error.value.detail


def test_non_menu_source_is_not_synthesized_into_dishes():
    from backend.web_import import grounded_text_menu
    with pytest.raises(HTTPException) as error:
        grounded_text_menu(facts(items=[]),'Sign in or enable JavaScript')
    assert error.value.status_code==422


def test_verified_oversized_text_menu_is_limited_with_an_explicit_partial_notice():
    from backend.web_import import grounded_text_menu
    items=[{'name':f'Dish {i}','description':f'Ingredient {i}','price':None,'price_note':'','evidence':f'Dish {i} Ingredient {i}'} for i in range(41)]
    source='Sample Cafe USD '+' '.join(x['evidence'] for x in items)
    menu=grounded_text_menu(facts(items=items),source)
    assert len(menu['items'])==40
    assert menu['extracted_item_count']==41
    assert any('40' in w and '41' in w and 'partial' in w.lower() for w in menu['warnings'])
    assert menu['items'][0]['name']=='Dish 0' and menu['items'][-1]['name']=='Dish 39'
    assert all(x['price'] is None for x in menu['items'])


@pytest.mark.parametrize('poison', ['name', 'description', 'price', 'price_note', 'evidence', 'extra', 'id', 'missing_evidence'])
def test_discarded_41st_dish_must_still_be_valid_and_source_grounded(poison):
    from backend.web_import import grounded_text_menu
    items = [dict(facts()['items'][0]) for _ in range(41)]
    tail = items[-1]
    if poison == 'missing_evidence':
        del tail['evidence']
    elif poison == 'price':
        tail['price'] = 99
    else:
        tail[poison] = 'Invented'
    with pytest.raises(HTTPException) as error:
        grounded_text_menu(facts(items=items), TEXT)
    assert error.value.status_code == 502
    assert 'Invented' not in error.value.detail


@pytest.mark.parametrize('count', [40, 200, 201])
def test_text_menu_candidate_bound_and_unchanged_40_dish_result(count):
    from backend.web_import import grounded_text_menu
    data = facts(items=[dict(facts()['items'][0]) for _ in range(count)])
    if count == 201:
        with pytest.raises(HTTPException) as error:
            grounded_text_menu(data, TEXT)
        assert error.value.status_code == 502
        assert 'source' in error.value.detail
    else:
        menu = grounded_text_menu(data, TEXT)
        assert len(menu['items']) == 40
        if count == 40:
            assert set(menu) == {'restaurant_name', 'currency', 'items'}
        else:
            assert menu['extracted_item_count'] == 200
            assert 'not guaranteed' in menu['warnings'][0]


def test_category_must_be_copied_from_source_not_invented():
    from backend.web_import import grounded_text_menu
    data=facts();data['items'][0]['category']='Invented category'
    with pytest.raises(HTTPException) as error:grounded_text_menu(data,TEXT)
    assert error.value.status_code==502


def test_job_batch_preserves_all_verified_candidates_without_legacy_truncation():
    from backend.web_import import grounded_text_menu
    items=[{'name':f'Dish {i}','description':'','price':None,'price_note':'','evidence':f'Dish {i}'} for i in range(85)]
    result=grounded_text_menu(facts(items=items),'Sample Cafe USD '+' '.join(x['name'] for x in items),item_limit=200)
    assert len(result['items'])==85
    assert 'extracted_item_count' not in result and not result.get('warnings')
