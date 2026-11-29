"""Source-bound pipeline context includes confirmed tastes, not the whole journal."""
import json
import httpx
from backend.config import Settings, Service
from backend.menu_models import WorkflowVersion
from backend.pipeline import recommend


def test_model_receives_confirmed_tastes_and_only_supporting_feedback(tmp_path,monkeypatch):
    import backend.pipeline as pipeline
    settings=Settings(db_path=tmp_path/'sample.sqlite3',text=Service('https://example.invalid/v1','synthetic','text-test'))
    item={'id':'lime','name':'Lime lentils','description':'Lentils with lime','price':12.0,'price_note':''}
    menu={'reviewed':True,'source':'manual','currency':'USD','restaurant_name':'Synthetic','items':[item]}
    preferences=[{'id':'p1','term':'lime','polarity':'like','evidence':[{'review_id':'r1','quote':'Loved lime'}]}]
    supporting=[{'review_id':'r1','dish':'Previous bowl','rating':5,'quote':'Loved lime'}]
    state={'profile':{},'mood':'','craving':'','confirmed_preferences':preferences,'relevant_feedback':supporting,'feedback':[{'notes':'UNCONFIRMED_RAW_REVIEW','photo':'MUST_NOT_SEND_MEAL_PHOTO'}]}
    monkeypatch.setattr(pipeline,'read_workflow',lambda *a:({'menu':menu},state))
    monkeypatch.setattr(pipeline,'write_workflow',lambda settings,cookie,version,menu,recs,digest:{'menu':menu,'recommendations':recs,'digest':digest})
    observed=[]
    def respond(request):
        payload=json.loads(request.content);observed.append(payload)
        return httpx.Response(200,json={'model':'text-test','choices':[{'finish_reason':'stop','message':{'content':json.dumps({'selections':[{'item_id':'lime','evidence':'Lime lentils','match_tags':['learned']}]})}}]})
    result=recommend(settings,'A'*43,WorkflowVersion(menu_revision=0,state_revision=0),transport=httpx.MockTransport(respond))
    context=json.loads(observed[0]['messages'][1]['content'])['context']
    assert context['confirmed_preferences']==preferences
    assert context['relevant_feedback']==supporting
    assert 'UNCONFIRMED_RAW_REVIEW' not in json.dumps(observed) and 'MUST_NOT_SEND_MEAL_PHOTO' not in json.dumps(observed)
    assert 'confirmed' in result['recommendations']['items'][0]['reason'].lower()


def test_without_confirmed_tastes_prompt_does_not_offer_a_learned_tag(tmp_path,monkeypatch):
    import backend.pipeline as pipeline
    settings=Settings(db_path=tmp_path/'unconfirmed.sqlite3',text=Service('https://example.invalid/v1','synthetic','text-test'))
    item={'id':'lentil','name':'Lentil bowl','description':'Lentils and herbs','price':12.0,'price_note':''}
    menu={'reviewed':True,'source':'manual','currency':'USD','restaurant_name':'Synthetic','items':[item]}
    state={'profile':{'favorites':'Lentils'},'mood':'Light','craving':'','confirmed_preferences':[]}
    monkeypatch.setattr(pipeline,'read_workflow',lambda *a:({'menu':menu},state))
    monkeypatch.setattr(pipeline,'write_workflow',lambda *a:{})
    observed=[]
    def respond(request):
        observed.append(json.loads(request.content))
        return httpx.Response(200,json={'model':'text-test','choices':[{'finish_reason':'stop','message':{'content':'{"selections":[]}'}}]})
    recommend(settings,'A'*43,WorkflowVersion(menu_revision=0,state_revision=0),transport=httpx.MockTransport(respond))
    assert '"learned"' not in observed[0]['messages'][0]['content']
