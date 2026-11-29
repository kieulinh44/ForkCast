"""Confirmed soft tastes affect retrieval, never hard restrictions or menu facts."""
import pytest
from fastapi import HTTPException
from backend.ranking import shortlist_items, eligible_items, build_recommendations


def dish(i, name='Neutral bowl'):
    return {'id':f'dish-{i}','name':name,'description':'Rice and herbs','price':12.0,'price_note':''}


def preference(term, polarity='like', **changes):
    return {'id':'preference-1','term':term,'polarity':polarity,**changes}


def test_confirmed_preference_retrieves_a_tail_dish_without_raw_review_learning():
    items=[dish(i) for i in range(500)];items[411]=dish(411,'Lime lentil bowl')
    state={'profile':{},'confirmed_preferences':[preference('Lime')]}
    assert 'dish-411' in {x['id'] for x in shortlist_items(items,state)}
    assert len(shortlist_items(items,state))==40


def test_suggested_preferences_and_raw_feedback_do_not_influence_retrieval():
    items=[dish(i) for i in range(500)];items[411]=dish(411,'Lime lentil bowl')
    neutral=shortlist_items(items,{'profile':{}})
    state={'profile':{},'feedback':[{'notes':'Lime is great'}], 'preferences':[preference('Lime',status='suggested')]}
    assert shortlist_items(items,state)==neutral


def test_confirmed_likes_never_override_explicit_allergies():
    menu={'currency':'USD','items':[dish(1,'Peanut noodles'),dish(2,'Lime lentils')]}
    state={'profile':{'allergies':'Peanuts'},'confirmed_preferences':[preference('Peanut')]}
    allowed,excluded=eligible_items(menu,state['profile'])
    assert [x['id'] for x in allowed]==['dish-2']
    assert excluded[0]['item_id']=='dish-1'
    assert shortlist_items(allowed,state)==allowed


def test_learned_avoidance_is_soft_not_an_ingredient_exclusion():
    menu={'currency':'USD','items':[dish(1,'Sweet rice')]}
    allowed,excluded=eligible_items(menu,{})
    assert len(allowed)==1 and excluded==[]
    state={'profile':{},'confirmed_preferences':[preference('Sweet','avoid')]}
    result=build_recommendations(menu,state,{'selections':[{'item_id':'dish-1','evidence':'Sweet rice','match_tags':[]}]},[])
    assert result['items'][0]['name']=='Sweet rice'
    assert any('confirmed avoid' in caution.lower() for caution in result['items'][0]['cautions'])


def test_learned_reason_is_server_composed_and_requires_a_matching_confirmed_term():
    menu={'currency':'USD','items':[dish(1,'Lime lentils')]}
    state={'profile':{},'confirmed_preferences':[preference('Lime')]}
    data={'selections':[{'item_id':'dish-1','evidence':'Lime lentils','match_tags':['learned']}]}
    result=build_recommendations(menu,state,data,[])
    assert 'confirmed' in result['items'][0]['reason'].lower()
    assert result['items'][0]['price']==12.0
    with pytest.raises(HTTPException):build_recommendations(menu,{'profile':{}},data,[])
    with pytest.raises(HTTPException):build_recommendations(menu,{'profile':{},'confirmed_preferences':[preference('Garlic')]},data,[])
