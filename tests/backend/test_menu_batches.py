import pytest


def test_batches_cover_whole_source_overlap_and_page_provenance():
    from backend.menu_batches import make_batches
    text = '\n'.join(f'Dish {i} description ' + 'x'*100 for i in range(170))
    batches, limited = make_batches([{'page':2,'text':text}], source_url='https://restaurant.example/menu')
    assert not limited and len(batches) > 2
    assert all(len(b['text']) <= 6600 for b in batches)
    assert all(b['page']==2 and b['source_url'].endswith('/menu') for b in batches)
    assert all(line in '\n'.join(b['text'] for b in batches) for line in text.splitlines())
    assert all(a['text'][-300:] in b['text'] for a,b in zip(batches,batches[1:]))


def test_batch_limits_are_explicit_not_silent():
    from backend.menu_batches import make_batches
    batches, limited = make_batches([{'page':i,'text':'x'*10000} for i in range(1,31)], source_url='https://restaurant.example/menu')
    assert limited and len(batches) <= 60
    assert sum(len(b['text']) for b in batches) <= 280000


def test_html_job_limits_are_opt_in_and_structural_guards_preserved():
    from fastapi import HTTPException
    from backend.web_documents import extract_html
    body=b'<p>'+b'x'*70000+b'</p>'
    with pytest.raises(HTTPException):
        extract_html(body,'https://restaurant.example/menu')
    text,_=extract_html(body,'https://restaurant.example/menu',max_bytes=10*1024*1024,max_text=250000)
    assert len(text)==70000
    with pytest.raises(HTTPException):
        extract_html(b'<div>'*129,'https://restaurant.example/menu',max_bytes=10*1024*1024,max_text=250000)
    with pytest.raises(ValueError):
        extract_html(body,'https://restaurant.example/menu',max_bytes=11*1024*1024,max_text=250000)


def test_fetch_job_byte_limit_is_opt_in_bounded_and_still_public_only(monkeypatch):
    from test_web_fetch import transport,response
    from backend.web_fetch import fetch_public
    from fastapi import HTTPException
    raw=b'x'*(3*1024*1024+1)
    transport(monkeypatch,[response(raw)])
    with pytest.raises(HTTPException):
        fetch_public('http://example.com/menu')
    sockets=transport(monkeypatch,[response(raw)])
    assert fetch_public('http://example.com/menu',max_bytes=10*1024*1024).content==raw
    assert sockets[0].peer==('93.184.216.34',80)
    with pytest.raises(ValueError):
        fetch_public('http://example.com/menu',max_bytes=11*1024*1024)
    with pytest.raises(HTTPException):
        fetch_public('http://127.0.0.1/menu',max_bytes=10*1024*1024)


def test_overlapping_batch_never_starts_inside_a_source_line():
    from backend.menu_batches import make_batches
    text='\n'.join(f'Dish {i} complete title and description '+ 'x'*83 for i in range(170))
    batches,limited=make_batches([{'page':1,'text':text}],source_url='https://example.com/menu')
    lines=set(text.splitlines())
    assert not limited and len(batches)>1
    assert all(batch['text'].splitlines()[0] in lines for batch in batches)


@pytest.mark.parametrize('count',[30,170])
def test_adaptive_splits_align_overlap_to_lines_and_strictly_shrink(count):
    from backend.menu_batches import split_batch
    text='\n'.join(f'Dish {i} with complete description '+ 'x'*40 for i in range(count))
    children=split_batch({'id':'parent','text':text,'source_url':'https://example.com/menu'})
    assert len(children)==2
    lines=set(text.splitlines())
    assert all(child['text'].splitlines()[0] in lines and child['text'].splitlines()[-1] in lines for child in children)
    assert all(len(child['text'])<len(text) for child in children)
    assert all(line in '\n'.join(child['text'] for child in children) for line in lines)
