"""Additive schema-five migration and conservative connection settings."""
import sqlite3
import os


def connect(settings):
    settings.db_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    db = sqlite3.connect(settings.db_path, timeout=1)
    try:
        if os.name == 'posix':
            settings.db_path.chmod(0o600)
        db.execute('PRAGMA busy_timeout=1000')
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA journal_mode=WAL')
        with db:
            db.execute('BEGIN IMMEDIATE')
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version > 5:
                raise sqlite3.DatabaseError('Unsupported schema')
            if version == 0:
                db.execute('CREATE TABLE IF NOT EXISTS guests (id TEXT PRIMARY KEY, expires_at INTEGER NOT NULL, state TEXT NOT NULL, revision INTEGER NOT NULL, updated_at INTEGER NOT NULL)')
            if version < 2:
                db.execute('CREATE TABLE workflows (guest_id TEXT PRIMARY KEY REFERENCES guests(id) ON DELETE CASCADE, revision INTEGER NOT NULL DEFAULT 0, menu TEXT, recommendations TEXT, context_digest TEXT)')
                db.execute('PRAGMA user_version=2')
            if version < 3:
                db.execute('CREATE TABLE import_jobs (id TEXT PRIMARY KEY, guest_id TEXT NOT NULL REFERENCES guests(id) ON DELETE CASCADE, status TEXT NOT NULL, worker_pid INTEGER NOT NULL, created_at INTEGER NOT NULL, data TEXT NOT NULL)')
                db.execute("CREATE UNIQUE INDEX import_jobs_active_guest ON import_jobs(guest_id) WHERE status IN ('queued','running','cancelling')")
                db.execute('CREATE INDEX import_jobs_guest ON import_jobs(guest_id, created_at)')
                db.execute('PRAGMA user_version=3')
            if version < 4:
                db.execute('CREATE TABLE personalization (guest_id TEXT PRIMARY KEY REFERENCES guests(id) ON DELETE CASCADE, revision INTEGER NOT NULL DEFAULT 0, data TEXT NOT NULL)')
                db.execute('PRAGMA user_version=4')
            if version < 5:
                db.execute('CREATE TABLE accounts (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, workspace_seed TEXT NOT NULL UNIQUE, workspace_id TEXT NOT NULL UNIQUE REFERENCES guests(id), created_at INTEGER NOT NULL)')
                db.execute('CREATE TABLE auth_sessions (token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, revoked_at INTEGER)')
                db.execute('CREATE INDEX auth_sessions_account ON auth_sessions(account_id)')
                db.execute('CREATE TABLE auth_limits (bucket TEXT PRIMARY KEY, started_at INTEGER NOT NULL, attempts INTEGER NOT NULL)')
                db.execute('PRAGMA user_version=5')
        return db
    except BaseException:
        db.close()
        raise
