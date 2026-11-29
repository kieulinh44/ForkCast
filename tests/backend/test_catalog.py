"""Full-catalog contract, independent of visible page and model batch size."""
from fastapi.testclient import TestClient
from backend.config import Settings
from backend.main import create_app

H={'X-ForkCast-Request':'1'}

def test_review_saves_full_500_item_catalog_with_optional_categories(tmp_path):
    c=TestClient(create_app(Settings(db_path=tmp_path/'catalog.sqlite3')))
    c.get('/api/state')
    items=[{'name':f'Dish {i}','category':'Mains' if i%2 else 'Desserts','price':None} for i in range(500)]
    r=c.put('/api/menu',headers=H,json={'menu_revision':0,'state_revision':0,'menu':{'restaurant_name':'Synthetic big diner','items':items}})
    assert r.status_code==200,r.text
    assert len(r.json()['menu']['items'])==500
    assert r.json()['menu']['items'][-1]['category']=='Mains'
    assert c.get('/api/menu').json()==r.json()
    items.append({'name':'Too many'})
    assert c.put('/api/menu',headers=H,json={'menu_revision':1,'state_revision':0,'menu':{'items':items}}).status_code==422


def test_review_preserves_import_coverage_and_readonly_item_origins(tmp_path):
    from backend.workflow import write_workflow
    from backend.menu_models import WorkflowVersion
    c=TestClient(create_app(Settings(db_path=tmp_path/'origins.sqlite3')));c.get('/api/state')
    summary={'status':'partial','total_batches':3,'completed_batches':2,'failed_batches':1,'total_pages':8,'processed_pages':8,'limits_reached':False}
    menu={'restaurant_name':'Sample','currency':None,'items':[{'id':'one','name':'Soup','description':'','price':None,'price_note':'','category':'Mains','source_page':7,'source_url':'https://example.com/menu.pdf'}], 'source':'website','reviewed':False,'warnings':[], 'source_url':'https://example.com/menu.pdf','source_requested_url':'https://example.com/','source_type':'pdf','source_discovered':True,'import_summary':summary}
    write_workflow(c.app.state.settings,c.cookies.get('forkcast_guest'),WorkflowVersion(menu_revision=0,state_revision=0),menu)
    r=c.put('/api/menu',headers=H,json={'menu_revision':1,'state_revision':0,'menu':{'items':[{'id':'one','name':'Corrected soup','category':'Mains'}]}})
    assert r.status_code==200,r.text
    value=r.json()['menu'];assert value['import_summary']==summary
    assert value['items'][0]['source_page']==7 and value['items'][0]['source_url']=='https://example.com/menu.pdf'
    assert any('partial' in w.lower() for w in value['warnings'])
    assert c.put('/api/menu',headers=H,json={'menu_revision':2,'state_revision':0,'menu':{'items':[{'name':'Manual'}],'import_summary':summary}}).status_code==422
    replaced=c.put('/api/menu',headers=H,json={'menu_revision':2,'state_revision':0,'manual_replacement':True,'menu':{'items':[{'id':'one','name':'Manual'}]}})
    assert replaced.status_code==200
    assert 'import_summary' not in replaced.json()['menu'] and 'source_page' not in replaced.json()['menu']['items'][0]


def test_repeated_website_review_then_photo_replacement_clears_job_receipts(tmp_path):
    import json
    import httpx
    from backend.config import Service
    from backend.check_endpoints import red_png
    from backend.menu_models import WorkflowVersion
    from backend.workflow import write_workflow
    settings=Settings(db_path=tmp_path/'photo-receipts.sqlite3',vision=Service('https://example.invalid/v1','synthetic','vision-test'))
    app=create_app(settings)
    c=TestClient(app);c.get('/api/state')
    summary={'status':'partial','total_batches':2,'completed_batches':1,'failed_batches':1,'total_pages':2,'processed_pages':2,'limits_reached':False}
    original={'restaurant_name':'Synthetic','currency':None,'items':[{'id':'one','name':'Soup','description':'','price':None,'price_note':'','source_page':2,'source_url':'https://example.com/menu.pdf'}], 'source':'website','reviewed':False,'warnings':[], 'source_url':'https://example.com/menu.pdf','source_requested_url':'https://example.com/','source_type':'pdf','source_discovered':True,'import_summary':summary}
    write_workflow(settings,c.cookies.get('forkcast_guest'),WorkflowVersion(menu_revision=0,state_revision=0),original)
    for revision in (1,2):
        reviewed=c.put('/api/menu',headers=H,json={'menu_revision':revision,'state_revision':0,'menu':{'items':[{'id':'one','name':f'Reviewed soup {revision}'}]}})
        assert reviewed.status_code==200,reviewed.text
        menu=reviewed.json()['menu'];assert menu['import_summary']==summary and menu['items'][0]['source_page']==2
        assert c.get('/api/menu').json()==reviewed.json()
    app.state.model_transport=httpx.MockTransport(lambda request:httpx.Response(200,json={'model':'vision-test','choices':[{'finish_reason':'stop','message':{'content':json.dumps({'items':[{'name':'Photo salad'}]})}}]}))
    replacement=c.post('/api/menu/extract',headers=H,json={'menu_revision':3,'state_revision':0,'image_data':red_png()})
    assert replacement.status_code==200,replacement.text
    menu=replacement.json()['menu'];assert menu['source']=='photo'
    assert 'import_summary' not in menu and 'source_url' not in menu
    assert 'source_page' not in menu['items'][0] and 'source_url' not in menu['items'][0]
    assert c.get('/api/menu').json()==replacement.json()
