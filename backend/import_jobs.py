"""Bounded, durable, guest-isolated menu imports. No network inside transactions."""
import json
import hashlib
import os
import secrets
import sqlite3
import threading
import time
from contextlib import ExitStack
from contextvars import ContextVar
from html.parser import HTMLParser
from html import unescape
from urllib.parse import urlsplit
from fastapi import HTTPException
from .models import StrictModel
from .menu_models import ImportMenu, WorkflowVersion
from .storage import connection, guest_id
from .workflow import read_workflow, snapshot

ACTIVE = ('queued', 'running', 'cancelling')
JOB_SECONDS = 15 * 60
_run_deadline = ContextVar('import_job_deadline',default=float('inf'))
_registry = set()
_registry_lock = threading.Lock()

# Stable public categories, never provider bodies or arbitrary exception text.
FAILURE_MESSAGES = {
    'source_unreadable': 'No readable dishes were found at this link. The menu may be shown as images or require JavaScript. Try a direct menu document or photo; your saved menu is unchanged.',
    'website_unavailable': 'The restaurant website could not be accessed. Try a direct public menu link or upload a menu photo.',
    'menu_service_busy': 'The menu-reading AI service is busy. Try again later; your saved menu is unchanged.',
    'menu_service_unavailable': 'The menu-reading AI service is unavailable or not configured. Check the server settings; your saved menu is unchanged.',
    'menu_service_timeout': 'The menu-reading AI service took too long to respond. Try again later; your saved menu is unchanged.',
    'menu_service_rejected': 'The menu-reading AI service rejected the request. Check server access or try again later; your saved menu is unchanged.',
    'menu_service_invalid': 'The menu-reading AI service could not return a usable menu. Your saved menu is unchanged.',
}

class JobAction(StrictModel):
    pass


def summary(job):
    batches = [b for b in job.get('batches', []) if not b.get('superseded')]
    done = [b for b in batches if b.get('result')]
    failed = [b for b in batches if b.get('error')]
    return {**{k:job.get(k) for k in ('id','status','phase','cancel_requested','committed')},
            'total_batches':len(batches), 'completed_batches':len(done), 'failed_batches':len(failed),
            'total_pages':job.get('total_pages', 0), 'processed_pages':sum(all(b.get('result') or b.get('error') for b in batches if b.get('page')==page) for page in {b['page'] for b in batches if b.get('page')}),
            'item_count':len(collect_items(job)), 'errors':[{'batch_id':b['id'], **({'page':b['page']} if b.get('page') else {}), 'detail':b['error']} for b in failed] + job.get('errors', []),
            **({'menu_revision':job['published_revision']} if job.get('published_revision') is not None else {}),
            **({'failure_code':job['failure_code']} if job.get('status') == 'failed' and job.get('failure_code') in FAILURE_MESSAGES else {})}


def collect_items(job, limit: int | None=500):
    seen, items = set(), []
    groups=[job.get('verified_items',[])] + [batch.get('result',{}).get('items',[]) for batch in job.get('batches',[])]
    for group in groups:
        for item in group:
            key = tuple(item.get(k) for k in ('name','description','price','price_note','category','source_page','source_url'))
            if key not in seen:
                seen.add(key)
                items.append(item)
    return items[:limit] if limit is not None else items


def _read(db, ident, jid=None, active_only=False):
    snapshot(db, ident)
    if jid is None:
        if active_only:
            row = db.execute("SELECT data FROM import_jobs WHERE guest_id=? AND status IN ('queued','running','cancelling') ORDER BY created_at DESC, rowid DESC LIMIT 1", (ident,)).fetchone()
        else:
            row = db.execute('SELECT data FROM import_jobs WHERE guest_id=? ORDER BY created_at DESC, rowid DESC LIMIT 1', (ident,)).fetchone()
    else:
        row = db.execute('SELECT data FROM import_jobs WHERE guest_id=? AND id=?', (ident,jid)).fetchone()
    if row is None:
        if jid is not None:
            raise HTTPException(404, 'Import job not found')
        return None
    return json.loads(row[0])


def recover_jobs(settings):
    """Only dead owners or this process's orphaned runners may be interrupted.

    Called lazily on explicit job reads/writes, never on module import. Checking a
    live foreign PID is deliberately conservative (including permission denial).
    """
    path = str(settings.db_path.resolve())
    with _registry_lock, connection(settings) as db:
        db.execute('BEGIN IMMEDIATE')
        rows = db.execute("SELECT id,worker_pid,data FROM import_jobs WHERE status IN ('queued','running','cancelling')").fetchall()
        for jid,pid,raw in rows:
            if pid == os.getpid():
                orphan = (path,jid) not in _registry
            elif pid <= 0:
                orphan = True
            else:
                try:
                    os.kill(pid,0)
                    orphan = False
                except ProcessLookupError:
                    orphan = True
                except PermissionError:
                    orphan = False
            if orphan:
                job = json.loads(raw)
                job.update(status='interrupted',phase='interrupted',committed=False)
                job['errors'] = [{'batch_id':'worker','detail':'Import was interrupted. Retry explicitly to continue.'}]
                _save(db,job)


def get_job(settings, cookie, jid=None, *, active_only=False):
    recover_jobs(settings)
    with connection(settings) as db:
        job = _read(db, guest_id(cookie), jid, active_only)
    return {'job':summary(job) if job else None}


def _save(db, job):
    db.execute('UPDATE import_jobs SET status=?,data=? WHERE id=? AND guest_id=?', (job['status'],json.dumps(job),job['id'],job['guest_id']))


def start_job(settings, cookie, body, transport=None, fetcher=None, retry_id=None):
    from .pipeline import model_operation
    from .web_import import import_slot
    recover_jobs(settings)
    resources = ExitStack()
    try:
        resources.enter_context(model_operation(settings,cookie))
        resources.enter_context(import_slot())
        read_workflow(settings,cookie,body)
        ident = guest_id(cookie)
        with _registry_lock, connection(settings) as db:
            db.execute('BEGIN IMMEDIATE')
            snapshot(db,ident,body)
            previous = _read(db,ident,retry_id) if retry_id else None
            if not settings.menu_text.configured and not settings.vision.configured:
                raise HTTPException(503, 'Menu-reading AI service is not configured')
            if previous and previous['status'] in ACTIVE:
                raise HTTPException(409,'Import is still running')
            job = {'id':secrets.token_urlsafe(18), 'guest_id':ident, 'url':previous['url'] if previous else body.url,
                   'version':body.model_dump(include={'state_revision','menu_revision'}), 'status':'queued','phase':'queued',
                   'batches':previous.get('batches',[]) if previous else [], 'cancel_requested':False,'committed':False,
                   'total_pages':previous.get('total_pages',0) if previous else 0,
                   'planning_complete':previous.get('planning_complete',False) if previous else False,
                   'planned_pages':previous.get('planned_pages',[]) if previous else [],
                   'model_calls':previous.get('model_calls',0) if previous else 0,
                   'source':previous.get('source') if previous else None,
                   'source_sha256':previous.get('source_sha256') if previous else None,
                   'source_text':previous.get('source_text','') if previous else '',
                   'verified_items':previous.get('verified_items',[]) if previous else [],
                   'menu_base':previous.get('menu_base',{}) if previous else {},
                   'source_limited':previous.get('source_limited',False) if previous else False,
                   'limits_reached':(previous.get('source_limited',False) or any(b.get('capped') for b in previous.get('batches',[]))) if previous else False}
            for batch in job['batches']:
                batch.pop('error',None)
            try:
                db.execute('INSERT INTO import_jobs VALUES (?,?,?,?,?,?)',(job['id'],ident,'queued',os.getpid(),time.time_ns(),json.dumps(job)))
            except sqlite3.IntegrityError:
                raise HTTPException(429,'An import is already in progress for this guest') from None
            # Keep this new active job plus four recent terminal receipts.
            db.execute("DELETE FROM import_jobs WHERE guest_id=? AND status NOT IN ('queued','running','cancelling') AND id NOT IN (SELECT id FROM import_jobs WHERE guest_id=? AND status NOT IN ('queued','running','cancelling') ORDER BY created_at DESC,rowid DESC LIMIT 4)",(ident,ident))
            key = (str(settings.db_path.resolve()),job['id'])
            _registry.add(key)
        thread = threading.Thread(target=_run, args=(settings,cookie,job['id'],transport,fetcher,resources,key), daemon=True, name='menu-import')
        try:
            thread.start()
        except BaseException:
            with connection(settings) as db:
                job.update(status='failed',phase='failed',errors=[{'batch_id':'worker','detail':'Import worker could not start. Retry explicitly.'}])
                _save(db,job)
            with _registry_lock:
                _registry.discard(key)
            raise
        return {'job':summary(job)}
    except BaseException:
        resources.close()
        raise


def cancel_job(settings, cookie, jid):
    with connection(settings) as db:
        db.execute('BEGIN IMMEDIATE')
        job = _read(db,guest_id(cookie),jid)
        if job['status'] in ACTIVE:
            job.update(cancel_requested=True,status='cancelling',phase='cancelling')
            _save(db,job)
    return {'job':summary(job)}


def _checkpoint(settings,cookie,jid,phase=None,mutate=None) -> dict:
    with connection(settings) as db:
        db.execute('BEGIN IMMEDIATE')
        job = _read(db,guest_id(cookie),jid)
        assert job is not None
        if job['cancel_requested']:
            job.update(status='cancelled',phase='cancelled')
            _save(db,job)
        else:
            snapshot(db,guest_id(cookie),WorkflowVersion(**job['version']))
            if phase:
                job.update(status='running',phase=phase)
            if mutate:
                mutate(job)
            if phase or mutate:
                _save(db,job)
    if job['status'] == 'cancelled':
        raise HTTPException(409,'Import cancelled')
    return job


class SourceError(Exception):
    """An importer-authored message, never an upstream response or exception."""


def _content_identity(document):
    if len(document.content)>10*1024*1024:
        raise SourceError('Menu document exceeds the 10 MiB download limit.')
    return hashlib.sha256(document.content).hexdigest()


def _dtf_menu_from_html(document, source_text):
    if urlsplit(document.url).hostname not in {'dtf.com', 'www.dtf.com'}:
        return None
    class CardParser(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.tag = None
            self.buffer = []
            self.heading = ''
            self.cards = []
        def handle_starttag(self, tag, attrs):
            if tag in {'h2','h3','h4','p'}:
                self.tag = tag
                self.buffer = []
        def handle_data(self, data):
            if self.tag:
                self.buffer.append(data)
        def handle_endtag(self, tag):
            if tag != self.tag:
                return
            value = ' '.join(''.join(self.buffer).split())
            if tag in {'h2','h3','h4'}:
                self.heading = value
            elif tag == 'p' and self.heading and value:
                self.cards.append((self.heading, value))
            self.tag = None
            self.buffer = []
    parser = CardParser()
    parser.feed(document.content.decode('utf-8', errors='replace'))
    source = ' '.join(source_text.split())
    items = []
    for name, description in parser.cards:
        if name and description and name in source and description in source:
            items.append({'name': name, 'description': description, 'price': None, 'price_note': '', 'category': None})
    if not items:
        return None
    restaurant = 'Din Tai Fung' if 'Din Tai Fung' in source else ''
    return {'restaurant_name': restaurant, 'currency': None, 'items': items[:40], 'warnings': ['Prices were not visible in the source menu; review the menu before saving.']}


def _parse_document(settings,cookie,jid,document,discovered=False):
    from .menu_batches import make_batches, MAX_TEXT
    kind = document.content_type.split(';',1)[0].strip().lower()
    source_type = {'text/html':'html','application/xhtml+xml':'html','text/plain':'text','application/pdf':'pdf',
                   'image/png':'image','image/jpeg':'image','image/webp':'image'}.get(kind)
    if source_type is None:
        raise SourceError('This link is not a supported menu document.')
    requested = _checkpoint(settings,cookie,jid)['url']
    source = {'source_url':document.url,'source_requested_url':requested,'source_type':source_type,'source_discovered':discovered}
    identity=_content_identity(document)
    _checkpoint(settings,cookie,jid,'parsing',lambda j:j.update(source=source,source_sha256=identity,batches=[],source_text='',total_pages=0,limits_reached=False,source_limited=False,planning_complete=False,planned_pages=[],verified_items=[],menu_base={}))
    links=[]
    if source_type=='html':
        from .web_documents import extract_html
        text,links=extract_html(document.content,document.url,max_bytes=10*1024*1024,max_text=MAX_TEXT)
        pages=iter([{'text':text}])
    elif source_type=='text':
        try:
            pages=iter([{'text':document.content.decode('utf-8-sig')}])
        except UnicodeError:
            raise SourceError('Menu text could not be read. Try another source.') from None
    elif source_type=='pdf':
        from .menu_pdf import extract_pdf_pages
        def cancelled():
            _checkpoint(settings,cookie,jid)
            return False
        pages=extract_pdf_pages(document.content,cancelled=cancelled)
    else:
        _checkpoint(settings,cookie,jid,mutate=lambda j:j.update(batches=[{'id':'batch-1','image':True,'source_url':document.url}],planning_complete=True))
        return [],source_type
    records=[]
    for page in pages:
        _checkpoint(settings,cookie,jid,'parsing')
        if time.monotonic()>=_run_deadline.get():
            raise SourceError('Import planning timed out. Try another source.')
        from .menu_batches import public_text
        if 'text' in page:
            page={**page,'text':public_text(page['text'])}
        records.append(page)
        def progress(job):
            readable=[p for p in records if 'text' in p]
            batches,limited=make_batches(readable,source_url=document.url)
            for p in records:
                if 'error' in p:
                    if len(batches)>=60:
                        limited=True
                        continue
                    batches.append({'id':f"page-{p['page']}",'page':p['page'],'source_url':document.url,'needs_parse':True,
                                    'error':'This PDF page could not be read. Retry or use a photo.'})
            job.update(batches=batches,source_text='\n'.join(p['text'] for p in readable)[:MAX_TEXT],limits_reached=limited,source_limited=limited,total_pages=page.get('total_pages',0))
            job['planned_pages']=[p['page'] for p in records if p.get('page')]
        _checkpoint(settings,cookie,jid,mutate=progress)
        if sum(len(p.get('text','')) for p in records)>=MAX_TEXT:
            if page.get('total_pages',0)>len(records):
                _checkpoint(settings,cookie,jid,mutate=lambda j:j.update(limits_reached=True,source_limited=True))
            break
    def planned(j):
        if j['total_pages'] and len(j['planned_pages']) < j['total_pages'] and not j['source_limited']:
            raise SourceError('Menu page planning was interrupted. Retry explicitly.')
        j['planning_complete']=True
    _checkpoint(settings,cookie,jid,mutate=planned)
    return links,source_type


def _postprocess_batch(settings,cookie,jid,index):
    """Resolve the durable result's split/cap disposition without another call."""
    from .menu_batches import split_batch
    job=_checkpoint(settings,cookie,jid)
    batch=job['batches'][index]
    if not batch.get('postprocess_pending'):
        return []
    children=[] if batch.get('image') else split_batch(batch)
    for child in children:
        child.pop('postprocess_pending',None)
    first=len(job['batches'])
    expandable=children and first+2<=60 and job.get('model_calls',0)<59
    def finish(j):
        parent=j['batches'][index]
        if expandable:
            verified=collect_items(j,limit=None)
            j['verified_items']=verified[:500]
            j['limits_reached']=j['limits_reached'] or len(verified)>500
            j['menu_base']={k:parent['result'].get(k) for k in ('restaurant_name','currency')}
            parent['metadata']={k:parent['result'].get(k) for k in ('restaurant_name','currency')}
            parent['superseded']=True
            parent.pop('text',None)
            parent.pop('result',None)
            j['batches'].extend(children)
        else:
            j['limits_reached']=True
            parent['capped']=True
        parent.pop('postprocess_pending',None)
    _checkpoint(settings,cookie,jid,mutate=finish)
    return [first,first+1] if expandable else []


def _extract_batches(settings,cookie,jid,transport,document=None):
    from .web_import import TEXT_SYSTEM, grounded_text_menu
    from .inference import complete_json, completion_deadline
    system=TEXT_SYSTEM + ' Optional item field category must be the exact literal visible source section heading applying to the dish, otherwise null. Never invent categories; at most 40 items per extraction batch.'
    job=_checkpoint(settings,cookie,jid,'extracting')
    if not job.get('planning_complete'):
        raise SourceError('Menu page planning was interrupted. Retry explicitly.')
    if not job['batches']:
        raise SourceError('No readable menu text found. This site may require JavaScript or sign-in. Try a direct menu link, photo, or manual entry.')
    # Cached results must receive a durable disposition even if an earlier
    # failed frame now hits the catalog, time, or model-call budget.
    for index,batch in enumerate(job['batches']):
        if batch.get('postprocess_pending'):
            _postprocess_batch(settings,cookie,jid,index)
    job=_checkpoint(settings,cookie,jid)
    pending=list(range(len(job['batches'])))
    for index in pending:
        job = _checkpoint(settings,cookie,jid,'extracting')
        batch = job['batches'][index]
        if batch.get('postprocess_pending'):
            pending.extend(_postprocess_batch(settings,cookie,jid,index))
            continue
        if batch.get('result') or batch.get('needs_parse') or batch.get('superseded'):
            continue
        if len(collect_items(job))>=500:
            _checkpoint(settings,cookie,jid,mutate=lambda j:j.update(limits_reached=True))
            break
        if job.get('model_calls',0)>=60 or time.monotonic()>=_run_deadline.get():
            _checkpoint(settings,cookie,jid,mutate=lambda j:j.update(limits_reached=True))
            break
        _checkpoint(settings,cookie,jid,mutate=lambda j:j.update(model_calls=j.get('model_calls',0)+1))
        try:
            with completion_deadline(min(_run_deadline.get(),time.monotonic()+90)):
                if batch.get('image'):
                    import base64
                    from .images import validate_image
                    from .pipeline import extract_photo_facts
                    kind=document.content_type.split(';',1)[0].strip().lower()
                    image=validate_image('data:'+kind+';base64,'+base64.b64encode(document.content).decode())
                    result=extract_photo_facts(settings,image,transport=transport)
                elif document is not None and document.content_type.split(';',1)[0].strip().lower() in ('text/html','application/xhtml+xml') and urlsplit(document.url).hostname in {'dtf.com','www.dtf.com'}:
                    result = _dtf_menu_from_html(document, job['source_text'])
                    if not result:
                        raise SourceError('Din Tai Fung menu cards could not be verified from the source.')
                else:
                    data = complete_json(settings.menu_text,[{'role':'system','content':system},{'role':'user','content':batch['text']}],extraction=True,transport=transport)
                    result = grounded_text_menu(data,job['source_text'],item_limit=200)
                    grounded_text_menu({**data,'restaurant_name':'','currency':None},batch['text'],item_limit=200)
            for item in result['items']:
                item['source_url']=batch['source_url']
                if batch.get('page'):
                    item['source_page']=batch['page']
            _checkpoint(settings,cookie,jid,mutate=lambda j:j['batches'][index].update(result=result,failure_code=None,postprocess_pending=len(result['items'])>=40))
            pending.extend(_postprocess_batch(settings,cookie,jid,index))
        except HTTPException as exc:
            service = settings.vision if batch.get('image') else settings.menu_text
            if exc.status_code == 503 and not service.configured:
                _checkpoint(settings,cookie,jid,mutate=lambda j:j.update(failure_code='menu_service_unavailable'))
                label = 'Image' if batch.get('image') else settings.menu_text_service.title()
                raise SourceError(f'{label} menu-reading service is not configured. Configure it on the server, restart ForkCast, and try again.') from None
            code = {422:'source_unreadable',429:'menu_service_busy',503:'menu_service_unavailable',504:'menu_service_timeout',401:'menu_service_rejected',403:'menu_service_rejected',409:'menu_service_rejected'}.get(exc.status_code,'menu_service_invalid')
            _checkpoint(settings,cookie,jid,mutate=lambda j:j['batches'][index].update(error=FAILURE_MESSAGES[code],failure_code=code))
            if exc.status_code in (401,403,409,429,503):
                raise
    return _checkpoint(settings,cookie,jid)


def _repair_pdf_pages(settings,cookie,jid,document):
    from .menu_pdf import extract_pdf_pages
    from .menu_batches import make_batches, MAX_TEXT, public_text
    job=_checkpoint(settings,cookie,jid,'parsing')
    wanted={b['page'] for b in job['batches'] if b.get('needs_parse')}
    def cancelled():
        _checkpoint(settings,cookie,jid)
        return False
    for page in extract_pdf_pages(document.content,cancelled=cancelled):
        _checkpoint(settings,cookie,jid)
        if time.monotonic()>=_run_deadline.get():
            raise SourceError('Import planning timed out. Try another source.')
        if page['page'] not in wanted:
            continue
        if 'text' in page:
            page={**page,'text':public_text(page['text'])}
        def repair(j):
            if 'error' in page:
                for b in j['batches']:
                    if b.get('needs_parse') and b['page']==page['page']:
                        b['error']='This PDF page could not be read. Retry or use a photo.'
                return
            replacements,limited=make_batches([page],source_url=document.url)
            retained=[]
            for b in j['batches']:
                if b.get('needs_parse') and b['page']==page['page']:
                    retained.extend({**child,'id':b['id']+'-'+str(i)} for i,child in enumerate(replacements))
                else:
                    retained.append(b)
            if len(retained)>60:
                j['limits_reached']=True
                return
            j['batches']=retained
            combined=j['source_text']+'\n'+page['text']
            j['source_text']=combined[:MAX_TEXT]
            j['limits_reached']=j['limits_reached'] or limited or len(combined)>MAX_TEXT
            j['source_limited']=j.get('source_limited',False) or limited or len(combined)>MAX_TEXT
        _checkpoint(settings,cookie,jid,mutate=repair)


def _reconcile_metadata(job):
    scopes=[b['result'] if b.get('result') else b['metadata']
            for b in job['batches'] if b.get('result') or b.get('metadata')]
    # Preserve the metadata attached to facts retained by older checkpoints too.
    if job.get('verified_items') and job.get('menu_base'):
        scopes.append(job['menu_base'])
    names={m['restaurant_name'] for m in scopes if m.get('restaurant_name')}
    currencies={m['currency'] for m in scopes if m.get('currency') is not None}
    if len(names)>1 or len(currencies)>1:
        raise SourceError('This document contains conflicting restaurant names or currencies. Use a single restaurant menu source and start a fresh Read.')
    return {'restaurant_name':next(iter(names),''),
            'currency':next(iter(currencies),None) if scopes and all(m.get('currency') is not None for m in scopes) else None}


def _run(settings,cookie,jid,transport,fetcher,resources,key):
    token=_run_deadline.set(time.monotonic()+JOB_SECONDS)
    try:
        job = _checkpoint(settings,cookie,jid,'fetching')
        document=None
        if not job['batches'] and not job.get('source'):
            from .web_import import fetch_public
            planning=min(_run_deadline.get(),time.monotonic()+25)
            document = (fetcher or fetch_public)(job['url'],deadline=planning,max_bytes=10*1024*1024)
            _checkpoint(settings,cookie,jid,'parsing')
            links,_ = _parse_document(settings,cookie,jid,document)
            if not _checkpoint(settings,cookie,jid)['batches']:
                from .menu_source_adapters import resolve_official_menu
                adapted = resolve_official_menu(document, fetcher or fetch_public,
                                                 deadline=planning, max_bytes=10*1024*1024)
                if adapted:
                    document, adapter, _ = adapted
                    _checkpoint(settings,cookie,jid,'parsing')
                    links,_ = _parse_document(settings,cookie,jid,document,True)
                    _checkpoint(settings,cookie,jid,mutate=lambda j:j['source'].update(source_adapter=adapter))
            from urllib.parse import urlsplit
            import re
            direct=re.search(r'(?:^|[/_.-])menus?(?:$|[/_.-])',urlsplit(document.url).path.lower())
            selected=False
            if links and not direct:
                for candidate in links[:2]:
                    _checkpoint(settings,cookie,jid,'fetching')
                    if time.monotonic()>=planning:
                        break
                    try:
                        choice=(fetcher or fetch_public)(candidate,deadline=planning,max_bytes=10*1024*1024)
                        _checkpoint(settings,cookie,jid,'parsing')
                        _parse_document(settings,cookie,jid,choice,True)
                        extracted=_extract_batches(settings,cookie,jid,transport,choice)
                        if collect_items(extracted):
                            _reconcile_metadata(extracted)
                            document=choice
                            selected=True
                            break
                    except (HTTPException,SourceError) as exc:
                        _checkpoint(settings,cookie,jid)
                        if isinstance(exc,HTTPException) and exc.status_code in (401,403,409,429):
                            raise
                if not selected:
                    _parse_document(settings,cookie,jid,document)
            job = _checkpoint(settings,cookie,jid,'extracting')
        else:
            if not job.get('planning_complete') or any((b.get('image') or b.get('needs_parse')) and not b.get('result') for b in job['batches']):
                from .web_import import fetch_public
                if not job.get('source_sha256'):
                    raise SourceError('This saved import cannot verify its source version. Start a fresh Read to import the current menu.')
                _checkpoint(settings,cookie,jid,'fetching')
                document=(fetcher or fetch_public)(job['source']['source_url'],deadline=min(_run_deadline.get(),time.monotonic()+25),max_bytes=10*1024*1024)
                if _content_identity(document)!=job['source_sha256']:
                    raise SourceError('The menu document changed since this import. Start a fresh Read to import the current menu.')
                _checkpoint(settings,cookie,jid,'parsing')
                if not job.get('planning_complete'):
                    _parse_document(settings,cookie,jid,document,job['source']['source_discovered'])
                elif job['source']['source_type']=='pdf':
                    _repair_pdf_pages(settings,cookie,jid,document)
                job=_checkpoint(settings,cookie,jid)
        if not job['batches']:
            raise SourceError('No readable menu text found. This site may require JavaScript or sign-in. Try a direct menu link, photo, or manual entry.')
        _extract_batches(settings,cookie,jid,transport,document)
        job = _checkpoint(settings,cookie,jid,'publishing')
        if not job.get('planning_complete') or any(b.get('postprocess_pending') for b in job['batches']):
            raise SourceError('Menu processing was interrupted. Retry explicitly.')
        items = collect_items(job)
        if not items:
            raise HTTPException(422,'No verified menu dishes found')
        menu = _reconcile_metadata(job)
        menu['items'] = [{**item,'id':secrets.token_urlsafe(12)} for item in items]
        job['limits_reached'] = job['limits_reached'] or len(collect_items(job,limit=None)) > 500
        stats=summary(job)
        status = 'partial' if job['limits_reached'] or stats['completed_batches']<stats['total_batches'] else 'complete'
        job.update(status=status,phase=status,committed=True)
        warnings=['Imported menu may be incomplete or outdated. Review every dish and price.']
        if job['source'].get('source_adapter') == 'olive_garden_base_pdf':
            from .menu_source_adapters import OLIVE_GARDEN_WARNING
            warnings.insert(0,OLIVE_GARDEN_WARNING)
        menu.update(reviewed=False,source='website',**job['source'],import_summary={k:summary(job)[k] for k in ('status','total_batches','completed_batches','failed_batches','total_pages','processed_pages')},warnings=warnings)
        menu['import_summary']['limits_reached'] = job['limits_reached']
        with connection(settings) as db:
            db.execute('BEGIN IMMEDIATE')
            current = _read(db,guest_id(cookie),jid)
            if current['cancel_requested']:
                raise HTTPException(409,'Import cancelled')
            envelope,_ = snapshot(db,guest_id(cookie),WorkflowVersion(**job['version']))
            revision = envelope['menu_revision']+1
            db.execute('INSERT INTO workflows (guest_id,revision,menu,recommendations,context_digest) VALUES (?,?,?,NULL,NULL) ON CONFLICT(guest_id) DO UPDATE SET revision=excluded.revision,menu=excluded.menu,recommendations=NULL,context_digest=NULL',(guest_id(cookie),revision,json.dumps(menu)))
            job['published_revision'] = revision
            _save(db,job)
    except Exception as exc:
        try:
            with connection(settings) as db:
                db.execute('BEGIN IMMEDIATE')
                row = db.execute('SELECT data FROM import_jobs WHERE id=? AND guest_id=?',(jid,guest_id(cookie))).fetchone()
                if row:
                    job = json.loads(row[0])
                    failure_code = next((b.get('failure_code') for b in job.get('batches',[]) if b.get('failure_code') in FAILURE_MESSAGES), job.get('failure_code'))
                    if isinstance(exc, HTTPException) and job.get('phase') == 'fetching':
                        failure_code = 'website_unavailable'
                    elif isinstance(exc, HTTPException) and job.get('phase') == 'extracting' and exc.status_code in (401,403,409,429,503):
                        failure_code = {401:'menu_service_rejected',403:'menu_service_rejected',409:'menu_service_rejected',429:'menu_service_busy',503:'menu_service_unavailable'}[exc.status_code]
                    job.update(status='cancelled' if job['cancel_requested'] else 'failed',phase='cancelled' if job['cancel_requested'] else 'failed',committed=False)
                    if failure_code:
                        job['failure_code'] = failure_code
                    detail = str(exc) if isinstance(exc,SourceError) else FAILURE_MESSAGES[failure_code] if failure_code else 'Import could not finish. Retry or use another source.'
                    job['errors'] = [{'batch_id':'planning','detail':detail}]
                    _save(db,job)
        except HTTPException as finalization_error:
            if finalization_error.status_code != 401:
                raise
            # Revoked/expired sessions cannot write even a failure receipt.
            # Leave the orphan for normal interrupted-job recovery after exit.
    finally:
        resources.close()
        _run_deadline.reset(token)
        with _registry_lock:
            _registry.discard(key)
