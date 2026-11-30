"""Fail-closed classroom demo entry point, separate from the local app."""

import base64
import binascii
import hashlib
import secrets

from starlette.responses import PlainTextResponse

MAX_AUTHORIZATION_BYTES = 256


class DemoGate:
    """Outer ASGI boundary: no route or asset bypasses shared-code access."""

    def __init__(self, app, *, host, access_hash):
        self.app, self.host, self.access_hash = app, host, access_hash

    def authorized(self, headers):
        values = [value for key, value in headers if key.lower() == b'authorization']
        if len(values) != 1 or len(values[0]) > MAX_AUTHORIZATION_BYTES:
            return False
        try:
            scheme, encoded = values[0].split(b' ', 1)
            if scheme.lower() != b'basic':
                return False
            decoded = base64.b64decode(encoded, validate=True).decode('utf-8')
            username, token = decoded.split(':', 1)
        except (ValueError, UnicodeError, binascii.Error):
            return False
        digest = hashlib.sha256(('forkcast-demo-access-v1:' + token).encode()).hexdigest()
        user_ok = secrets.compare_digest(username.encode(), b'demo')
        token_ok = secrets.compare_digest(digest, self.access_hash)
        return user_ok & token_ok

    async def deny(self, scope, receive, send, status):
        headers = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                   'X-Frame-Options': 'DENY'}
        if status == 401:
            headers['WWW-Authenticate'] = 'Basic realm="ForkCast demo", charset="UTF-8"'
        await PlainTextResponse('Access denied', status_code=status, headers=headers)(scope, receive, send)

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'websocket':
            return await send({'type': 'websocket.close', 'code': 1008})
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        hosts = [v for k, v in scope['headers'] if k.lower() == b'host']
        if len(hosts) != 1 or not 1 <= len(hosts[0]) <= 253:
            return await self.deny(scope, receive, send, 400)
        host = hosts[0].decode('latin-1')
        local_host = host.split(':', 1)[0] in ('127.0.0.1', 'localhost')
        local_authority = local_host and (':' not in host or
            (host.count(':') == 1 and host.isascii() and host.rsplit(':', 1)[1].isdigit() and
             1 <= int(host.rsplit(':', 1)[1]) <= 65535))
        if host != self.host and not local_authority:
            return await self.deny(scope, receive, send, 400)
        local_health = (local_authority and scope.get('path') == '/api/health'
                        and scope.get('method') in ('GET', 'HEAD')
                        and scope.get('client', ('',))[0] == '127.0.0.1')
        secure = scope.get('scheme') == 'https'
        if (not secure and not local_health) or (local_authority and not local_health):
            return await self.deny(scope, receive, send, 403)
        if not self.authorized(scope['headers']):
            return await self.deny(scope, receive, send, 401 if secure else 403)
        scope = {**scope, 'headers': [(k, v) for k, v in scope['headers'] if k.lower() != b'authorization']}
        await self.app(scope, receive, send)


def create_demo_app(*, settings=None):
    """Uvicorn factory; optional Settings supplies services, never security paths.

    Validate before dotenv/main imports; force the import-time global application's
    DB as well as the returned app's DB into the isolated demo directory.
    """
    import os
    import re
    import stat
    from dataclasses import replace
    from pathlib import Path
    from .config import ROOT, Settings

    host = os.environ.get('FORKCAST_DEMO_HOST', '')
    access_hash = os.environ.get('FORKCAST_DEMO_ACCESS_HASH', '')
    raw_dir = os.environ.get('FORKCAST_DEMO_DATA_DIR', '')
    label = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
    if (not re.fullmatch(label + r'\.trycloudflare\.com', host)
            or host.split('.')[0] in ('api', 'www')
            or not re.fullmatch(r'[0-9a-f]{64}', access_hash)
            or not raw_dir or not Path(raw_dir).is_absolute()):
        raise ValueError('Invalid demo configuration')
    directory = Path(raw_dir)
    resolved = directory.resolve()
    if (directory != resolved or resolved == Path.home() or
            resolved == ROOT or ROOT in resolved.parents or resolved in ROOT.parents):
        raise ValueError('Invalid demo configuration')
    database = directory / 'forkcast.sqlite3'
    # Refuse aliases of any other database; never follow a DB symlink/hardlink.
    if database.exists() or database.is_symlink():
        info = database.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('Invalid demo configuration')
    if directory.exists():
        info = directory.stat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077):
            raise ValueError('Invalid demo configuration')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.environ['FORKCAST_DB_PATH'] = str(database)
    os.environ['FORKCAST_SECURE_COOKIE'] = 'true'
    os.environ['FORKCAST_ALLOWED_HOSTS'] = ','.join((host, '127.0.0.1', 'localhost'))
    isolated = replace(settings if settings is not None else Settings.from_env(),
                       db_path=database, secure_cookie=True,
                       allowed_hosts=(host, '127.0.0.1', 'localhost'))
    from .main import create_app
    return DemoGate(create_app(isolated), host=host, access_hash=access_hash)
