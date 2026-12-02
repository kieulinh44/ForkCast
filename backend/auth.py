"""Server-side accounts. Workspace seeds never leave the request boundary."""
from contextvars import ContextVar
from contextlib import contextmanager
import threading
from http.cookies import SimpleCookie
import hashlib
import json
import re
import secrets
import sqlite3
import time
from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from .storage import connection, get_state, guest_id, empty_state, TTL, WorkspaceCredential

COOKIE = 'forkcast_session'
SESSION_TTL = 7 * 24 * 60 * 60
WORKSPACE_EXPIRY = 2**62
PASSWORDS = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)
request_session: ContextVar[str | None] = ContextVar('forkcast_request_session', default=None)
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))
HASH_SLOTS = threading.BoundedSemaphore(2)
RATE_WINDOW = 15 * 60


@contextmanager
def hashing_slot():
    if not HASH_SLOTS.acquire(blocking=False):
        raise HTTPException(429, 'Too many attempts; try again later')
    try:
        yield
    finally:
        HASH_SLOTS.release()


def rate_limit(settings, operation, source, identifier):
    now, blocked = int(time.time()), False
    limits = ((f'{operation}:ip:{source}', {'login':40,'register':20,'logout':60}[operation]),
              (f'{operation}:identifier:{identifier}', {'login':10,'register':5,'logout':60}[operation]))
    with connection(settings) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM auth_limits WHERE started_at<=?', (now - RATE_WINDOW,))
        for raw, limit in limits:
            bucket = hashlib.sha256(raw.encode()).hexdigest()
            db.execute('INSERT INTO auth_limits VALUES (?,?,1) ON CONFLICT(bucket) DO UPDATE SET attempts=attempts+1', (bucket,now))
            if db.execute('SELECT attempts FROM auth_limits WHERE bucket=?', (bucket,)).fetchone()[0] > limit:
                blocked = True
                break
    if blocked:
        raise HTTPException(429, 'Too many attempts; try again later')


def nonce(token):
    return hashlib.sha256(('forkcast-workspace-v1:' + token).encode()).hexdigest()


def session_row(db, token):
    return db.execute('SELECT a.id,a.email,a.workspace_seed,a.workspace_id FROM auth_sessions s JOIN accounts a ON a.id=s.account_id WHERE s.token_hash=? AND s.expires_at>? AND s.revoked_at IS NULL',
                      (guest_id(token), int(time.time()))).fetchone()


def envelope(row, token):
    return {'account': {'id': row[0], 'email': row[1], 'email_verified': False} if row else None,
            'workspace_nonce': nonce(token)}


def guest_session(settings, request):
    _, cookie = get_state(settings, request.cookies.get('forkcast_guest'))
    token = cookie or request.cookies['forkcast_guest']
    response = JSONResponse(envelope(None, token))
    if cookie:
        response.set_cookie('forkcast_guest', cookie, max_age=TTL, httponly=True,
                            secure=settings.secure_cookie, samesite='strict')
    return response


def authenticated_response(settings, row, token):
    response = JSONResponse(envelope(row, token))
    response.set_cookie(COOKIE, token, max_age=SESSION_TTL, httponly=True,
                        secure=settings.secure_cookie, samesite='strict')
    return response


def validate_nonce(request, token, required=False):
    supplied = request.headers.get('X-ForkCast-Workspace')
    if (required or supplied is not None) and (not supplied or not re.fullmatch(r'[0-9a-f]{64}', supplied) or not token or not secrets.compare_digest(supplied, nonce(token))):
        raise HTTPException(409, 'Workspace changed; reload before retrying')


class AuthMiddleware:
    def __init__(self, app, settings):
        self.app, self.settings = app, settings

    async def __call__(self, scope, receive, send):
        path = scope.get('path', '')
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        request = Request(scope)
        protected = path.startswith('/api/auth/') or (path.startswith('/api/') and path != '/api/health' and COOKIE in request.cookies)
        if protected:
            local = request.url.hostname in ('localhost', '127.0.0.1', '::1')
            if (not local and not self.settings.secure_cookie and not self.settings.allow_insecure_lan) or (self.settings.secure_cookie and request.url.scheme != 'https'):
                return await JSONResponse({'detail': 'HTTPS with secure cookies required'}, status_code=403)(scope, receive, send)
        if not path.startswith('/api/') or path == '/api/health' or path.startswith('/api/auth/'):
            return await self.app(scope, receive, send)
        marker = None
        try:
            def resolve():
                with connection(self.settings) as db:
                    token = request.cookies.get(COOKIE)
                    row = session_row(db, token) if token is not None else None
                    if token is not None and not row:
                        raise HTTPException(401, 'Session expired; reload or sign in')
                    if row:
                        validate_nonce(request, token, required=True)
                        return row[2], guest_id(token)
                    cookie = request.cookies.get('forkcast_guest')
                    validate_nonce(request, cookie)
                    if db.execute('SELECT 1 FROM accounts WHERE workspace_id=?', (guest_id(cookie),)).fetchone():
                        raise HTTPException(401, 'Session required')
                    return None, None
            workspace, session_hash = await run_in_threadpool(resolve)
            if workspace:
                cookies = SimpleCookie()
                # Only these two cookies belong to the internal API context;
                # do not reserialize arbitrary/unrelated browser cookie names.
                cookies[COOKIE] = request.cookies[COOKIE]
                cookies['forkcast_guest'] = workspace
                scope = {**scope, 'forkcast.workspace': WorkspaceCredential(workspace, session_hash),
                         'headers': [(k,v) for k,v in scope['headers'] if k.lower() != b'cookie'] +
                         [(b'cookie', cookies.output(header='', sep=';').strip().encode('latin-1'))]}
                marker = request_session.set(session_hash)
            await self.app(scope, receive, send)
        except HTTPException as error:
            await JSONResponse({'detail': error.detail}, status_code=error.status_code)(scope, receive, send)
        except (sqlite3.Error, OSError):
            await JSONResponse({'detail': 'Database unavailable'}, status_code=503)(scope, receive, send)
        finally:
            if marker is not None:
                request_session.reset(marker)


async def parse_auth(request, settings, fields):
    if request.headers.get('X-ForkCast-Request') != '1':
        raise HTTPException(403, 'Request header required')
    origin = request.headers.get('origin')
    if origin is not None and origin != f'{request.url.scheme}://{request.url.netloc}':
        raise HTTPException(403, 'Origin not allowed')
    if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
        raise HTTPException(415, 'JSON required')
    raw = await request.body()
    if len(raw) > 4096:
        raise HTTPException(413, 'Request too large')
    try:
        body = json.loads(raw)
        if type(body) is not dict or set(body) - fields:
            raise ValueError()
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(422, 'Invalid request') from None
    with connection(settings) as db:
        token = request.cookies.get(COOKIE)
        row = session_row(db, token) if token is not None else None
        if token is not None and not row:
            raise HTTPException(401, 'Session expired; reload or sign in')
        validate_nonce(request, token if row else request.cookies.get('forkcast_guest'), required=True)
    return body, row


def credentials(body):
    email, password = body.get('email'), body.get('password')
    if (type(email) is not str or len(email) > 254 or
            not re.fullmatch(r'[A-Za-z0-9.!#$%&\'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}', email.strip()) or
            type(password) is not str or not 15 <= len(password) <= 128):
        raise HTTPException(422, 'Invalid request')
    try:
        password.encode('utf-8')
    except UnicodeError:
        raise HTTPException(422, 'Invalid request') from None
    return email.strip().lower(), password


def new_session(db, account_id):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute('INSERT INTO auth_sessions VALUES (?,?,?,?,NULL)', (guest_id(token), account_id, now, now + SESSION_TTL))
    return token


def transfer_workspace(db, old_id, new_id, revision, now):
    old = db.execute('SELECT state,revision,updated_at FROM guests WHERE id=? AND expires_at>?', (old_id, now)).fetchone()
    if not old or old[1] != revision or db.execute('SELECT 1 FROM accounts WHERE workspace_id=?', (old_id,)).fetchone():
        raise HTTPException(409, 'Guest work changed; reload before transferring')
    if db.execute("SELECT 1 FROM import_jobs WHERE guest_id=? AND status IN ('queued','running','cancelling','interrupted')", (old_id,)).fetchone():
        raise HTTPException(409, 'Resolve the current import before transferring')
    db.execute('INSERT INTO guests VALUES (?,?,?,?,?)', (new_id, WORKSPACE_EXPIRY, *old))
    db.execute('INSERT INTO workflows SELECT ?,revision,menu,recommendations,context_digest FROM workflows WHERE guest_id=?', (new_id, old_id))
    db.execute('INSERT INTO personalization SELECT ?,revision,data FROM personalization WHERE guest_id=?', (new_id, old_id))
    # Job identifiers/receipts survive; both indexed and embedded ownership rotate.
    for jid, raw in db.execute('SELECT id,data FROM import_jobs WHERE guest_id=?', (old_id,)).fetchall():
        data = json.loads(raw)
        data['guest_id'] = new_id
        db.execute('UPDATE import_jobs SET guest_id=?,data=? WHERE id=?', (new_id, json.dumps(data), jid))
    db.execute('DELETE FROM guests WHERE id=?', (old_id,))


def register_account(settings, body, guest_cookie):
    email, password = credentials(body)
    if type(body.get('transfer_guest', False)) is not bool or type(body.get('state_revision')) is not int or body['state_revision'] < 0:
        raise HTTPException(422, 'Invalid request')
    with hashing_slot():
        password_hash = PASSWORDS.hash(password)
    seed, account_id, now = secrets.token_urlsafe(32), secrets.token_urlsafe(18), int(time.time())
    with connection(settings) as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM accounts WHERE email=?', (email,)).fetchone():
            raise HTTPException(409, 'Account could not be created')
        if body.get('transfer_guest', False):
            transfer_workspace(db, guest_id(guest_cookie), guest_id(seed), body['state_revision'], now)
        else:
            db.execute('INSERT INTO guests VALUES (?,?,?,?,?)', (guest_id(seed), WORKSPACE_EXPIRY, json.dumps(empty_state()), 0, now))
        db.execute('INSERT INTO accounts VALUES (?,?,?,?,?,?)', (account_id,email,password_hash,seed,guest_id(seed),now))
        token = new_session(db, account_id)
        row = session_row(db, token)
    return authenticated_response(settings, row, token)


def login_account(settings, body, previous_token):
    email, password = credentials(body)
    with connection(settings) as db:
        row = db.execute('SELECT id,password_hash FROM accounts WHERE email=?', (email,)).fetchone()
    try:
        with hashing_slot():
            PASSWORDS.verify(row[1] if row else DUMMY_HASH, password)
    except VerificationError:
        raise HTTPException(401, 'Invalid email or password') from None
    if not row:
        raise HTTPException(401, 'Invalid email or password')
    with connection(settings) as db:
        db.execute('BEGIN IMMEDIATE')
        if previous_token:
            db.execute('UPDATE auth_sessions SET revoked_at=? WHERE token_hash=?', (int(time.time()), guest_id(previous_token)))
        token = new_session(db, row[0])
        account = session_row(db, token)
    return authenticated_response(settings, account, token)


def logout_account(settings, request):
    with connection(settings) as db:
        db.execute('UPDATE auth_sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL',
                   (int(time.time()), guest_id(request.cookies.get(COOKIE))))
    _, cookie = get_state(settings, None)
    response = JSONResponse(envelope(None, cookie))
    response.set_cookie('forkcast_guest', cookie, max_age=TTL, httponly=True,
                        secure=settings.secure_cookie, samesite='strict')
    response.delete_cookie(COOKIE, secure=settings.secure_cookie, httponly=True, samesite='strict')
    return response


def install_auth(app, settings):
    @app.get('/api/auth/session')
    def session(request: Request):
        token = request.cookies.get(COOKIE)
        with connection(settings) as db:
            row = session_row(db, token) if token is not None else None
        if row:
            return JSONResponse(envelope(row, token))
        response = guest_session(settings, request)
        if token is not None:
            response.delete_cookie(COOKIE, secure=settings.secure_cookie, httponly=True, samesite='strict')
        return response

    @app.post('/api/auth/register')
    async def register(request: Request):
        body, row = await parse_auth(request, settings, {'email','password','transfer_guest','state_revision'})
        if row:
            raise HTTPException(409, 'Sign out before changing accounts')
        email, _ = credentials(body)
        await run_in_threadpool(rate_limit, settings, 'register', request.client.host if request.client else 'unknown', email)
        return await run_in_threadpool(register_account, settings, body, request.cookies.get('forkcast_guest'))

    @app.post('/api/auth/login')
    async def login(request: Request):
        body, row = await parse_auth(request, settings, {'email','password'})
        if row:
            raise HTTPException(409, 'Sign out before changing accounts')
        email, _ = credentials(body)
        await run_in_threadpool(rate_limit, settings, 'login', request.client.host if request.client else 'unknown', email)
        return await run_in_threadpool(login_account, settings, body, request.cookies.get(COOKIE))

    @app.post('/api/auth/logout')
    async def logout(request: Request):
        await parse_auth(request, settings, set())
        await run_in_threadpool(rate_limit, settings, 'logout', request.client.host if request.client else 'unknown',
                                guest_id(request.cookies.get(COOKIE)) or guest_id(request.cookies.get('forkcast_guest')) or 'guest')
        return await run_in_threadpool(logout_account, settings, request)
