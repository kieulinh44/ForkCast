"""SQLite guest storage: opaque identifiers, transactional revisions."""
import hashlib
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from .main_db import connect

TTL = 30 * 24 * 60 * 60

def empty_state():
    return {'profile': {}, 'mood': '', 'craving': '', 'feedback': [], 'menuUrl': ''}


class WorkspaceCredential(str):
    """Internal bearer-shaped seed carrying a captured session into workers."""
    session_hash: str
    def __new__(cls, value, session_hash):
        instance = super().__new__(cls, value)
        instance.session_hash = session_hash
        return instance


class WorkspaceID(WorkspaceCredential):
    pass


def request_workspace(request):
    return request.scope.get('forkcast.workspace', request.cookies.get('forkcast_guest'))


def guest_id(cookie):
    if not cookie or not re.fullmatch(r'[A-Za-z0-9_-]{43}', cookie):
        return None
    ident = hashlib.sha256(cookie.encode()).hexdigest()
    if isinstance(cookie, WorkspaceCredential):
        return WorkspaceID(ident, cookie.session_hash)
    return ident


class SessionConnection:
    """A request's auth check and storage operation share one SQLite lock.

    Existing repositories explicitly BEGIN IMMEDIATE. A request-scoped guard
    may already have begun; acknowledge that instruction without nesting it.
    Worker-carried IDs recheck their original session under the same lock.
    """
    def __init__(self, db):
        self.db = db

    def __getattr__(self, name):
        return getattr(self.db, name)

    def execute(self, sql, parameters=()):
        if sql.strip().upper() == 'BEGIN IMMEDIATE' and self.db.in_transaction:
            return self.db.execute('SELECT 1')
        for parameter in parameters:
            if isinstance(parameter, WorkspaceID):
                from fastapi import HTTPException
                if not self.db.in_transaction:
                    self.db.execute('BEGIN IMMEDIATE')
                if not self.db.execute('SELECT 1 FROM auth_sessions s JOIN accounts a ON a.id=s.account_id WHERE s.token_hash=? AND s.expires_at>? AND s.revoked_at IS NULL AND a.workspace_id=?',
                                       (parameter.session_hash, int(time.time()), str(parameter))).fetchone():
                    raise HTTPException(401, 'Session expired; reload or sign in')
        return self.db.execute(sql, parameters)


@contextmanager
def connection(settings):
    db = connect(settings)
    try:
        with db:
            from .auth import request_session
            session_hash = request_session.get()
            if session_hash:
                from fastapi import HTTPException
                db.execute('BEGIN IMMEDIATE')
                if not db.execute('SELECT 1 FROM auth_sessions WHERE token_hash=? AND expires_at>? AND revoked_at IS NULL',
                                  (session_hash, int(time.time()))).fetchone():
                    raise HTTPException(401, 'Session expired; reload or sign in')
            yield SessionConnection(db)
    finally:
        db.close()


def get_state(settings, cookie):
    now = int(time.time())
    ident = guest_id(cookie)
    with connection(settings) as db:
        row = db.execute('SELECT state, revision FROM guests WHERE id=? AND expires_at>?', (ident, now)).fetchone()
        if row:
            return {'state': json.loads(row[0]), 'revision': row[1]}, None
        cookie = secrets.token_urlsafe(32)
        state = empty_state()
        db.execute('INSERT INTO guests VALUES (?, ?, ?, ?, ?)', (guest_id(cookie), now + TTL, json.dumps(state), 0, now))
        db.execute('DELETE FROM guests WHERE expires_at<=? AND NOT EXISTS (SELECT 1 FROM accounts WHERE workspace_id=guests.id)', (now,))
        return {'state': state, 'revision': 0}, cookie


def write_state(settings, cookie, state, revision, clear=False):
    from fastapi import HTTPException
    now = int(time.time())
    with connection(settings) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT revision FROM guests WHERE id=? AND expires_at>?', (guest_id(cookie), now)).fetchone()
        if not row:
            raise HTTPException(403, 'Guest session required')
        if row[0] != revision:
            raise HTTPException(409, 'State changed; reload before retrying')
        if clear:
            db.execute('DELETE FROM personalization WHERE guest_id=?', (guest_id(cookie),))
            db.execute('DELETE FROM import_jobs WHERE guest_id=?', (guest_id(cookie),))
            db.execute('DELETE FROM workflows WHERE guest_id=?', (guest_id(cookie),))
        else:
            from .personalization import reconcile_legacy
            reconcile_legacy(db, guest_id(cookie), state)
        db.execute('UPDATE guests SET state=?, revision=?, updated_at=? WHERE id=?', (json.dumps(state), revision + 1, now, guest_id(cookie)))
    return {'state': state, 'revision': revision + 1}
