"""Source-preserving paragraph chunks with overlap and explicit bounds."""
import re

MAX_TEXT = 250000
MAX_BATCHES = 60
BATCH_CHARS = 6000
OVERLAP = 500
BOUNDARY_LOOKAROUND = 2000


def public_text(text):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)


def line_start(text, offset):
    """Include the whole leading source line without unbounded look-behind."""
    boundary = text.rfind('\n', max(0, offset-BOUNDARY_LOOKAROUND), offset)
    return boundary+1 if boundary>=0 else offset


def line_end(text, offset):
    if offset == len(text) or (offset and text[offset-1] == '\n'):
        return offset
    boundary = text.find('\n', offset, min(len(text), offset+BOUNDARY_LOOKAROUND))
    return boundary+1 if boundary>=0 else offset


def split_batch(batch):
    """Split a potentially capped frame, retaining boundary descriptions."""
    text=batch['text']
    if len(text)<=1000:
        return []
    midpoint=len(text)//2
    boundary=text.rfind('\n',max(1,midpoint-500),min(len(text)-1,midpoint+500))
    if boundary>=0:
        midpoint=boundary+1
    left_end=line_end(text,min(len(text),midpoint+250))
    right_start=line_start(text,max(0,midpoint-250))
    if left_end>=len(text) or right_start<=0:
        return []  # Do not recursively reprocess an unchanged frame.
    children=[]
    for suffix,chunk in (('a',text[:left_end]),('b',text[right_start:])):
        child={k:v for k,v in batch.items() if k not in ('result','error','superseded')}
        child.update(id=batch['id']+'-'+suffix,text=chunk)
        children.append(child)
    return children


def make_batches(pages, *, source_url):
    batches, consumed, limited = [], 0, False
    for page in pages:
        text = page['text']
        if not isinstance(text, str):
            raise ValueError('Expected public text')
        # Remove control characters, never alter case or facts.
        text = public_text(text)
        room = MAX_TEXT - consumed
        if len(text) > room:
            text, limited = text[:room], True
        consumed += len(text)
        start = 0
        while start < len(text):
            if len(batches) == MAX_BATCHES:
                return batches, True
            end = min(len(text), start+BATCH_CHARS)
            if end < len(text):
                boundary = text.rfind('\n', start+3000, end)
                if boundary >= 0:
                    end = boundary+1
            chunk = text[line_start(text,max(0,start-OVERLAP)):end]
            if chunk.strip():
                batches.append({'id':f'batch-{len(batches)+1}', 'text':chunk, 'page':page.get('page'), 'section':page.get('section'), 'source_url':source_url})
            start = end
        if consumed >= MAX_TEXT:
            # Equality alone is not a truncation; remaining nonempty pages are.
            continue
    return batches, limited
