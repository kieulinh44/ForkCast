"""Only confirmed learning changes recommendation identity."""
from backend.workflow import context_digest


def test_confirmed_preference_changes_recommendation_context_digest():
    original={'profile':{},'mood':'','craving':''}
    confirmed={**original,'confirmed_preferences':[{'id':'p1','term':'lime','polarity':'like'}]}
    assert context_digest(confirmed)!=context_digest(original)
    assert context_digest({**confirmed,'confirmed_preferences':[]})==context_digest(original)


def test_raw_reviews_and_suggestions_do_not_change_recommendation_digest():
    original={'profile':{},'mood':'','craving':''}
    suggested={**original,'feedback':[{'notes':'I liked lime'}],'preferences':[{'status':'suggested','term':'lime'}],'confirmed_preferences':[]}
    assert context_digest(suggested)==context_digest(original)


def test_workflow_snapshot_loads_confirmed_context_from_guest_owned_storage(monkeypatch):
    import json,sqlite3,sys,time
    from types import SimpleNamespace
    from backend.workflow import snapshot
    confirmed=[{'id':'p1','term':'lime','polarity':'like'}]
    def load(db,ident,state):
        assert ident=='sample-guest' and state['profile']=={}
        return {'confirmed_preferences':confirmed,'relevant_feedback':[]}
    monkeypatch.setitem(sys.modules,'backend.personalization',SimpleNamespace(personalization_context=load))
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE guests (id TEXT, expires_at INTEGER, state TEXT, revision INTEGER)')
        db.execute('CREATE TABLE workflows (guest_id TEXT, revision INTEGER, menu TEXT, recommendations TEXT, context_digest TEXT)')
        original={'profile':{},'mood':'','craving':'','feedback':[],'menuUrl':''}
        db.execute('INSERT INTO guests VALUES (?,?,?,?)',('sample-guest',int(time.time())+1000,json.dumps(original),0))
        db.execute('INSERT INTO workflows VALUES (?,?,?,?,?)',('sample-guest',1,None,json.dumps({'items':[]}),context_digest(original)))
        envelope,state=snapshot(db,'sample-guest')
        assert state['confirmed_preferences']==confirmed
        assert envelope['context_changed'] and envelope['recommendations'] is None
