"""Offline team-local setup. Never overwrite .env, call AI, or print credentials."""
import os
import hashlib
import json
import re
import sys
from importlib import metadata
from urllib.parse import urlsplit
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def initialize(root=ROOT):
    """Create a private file once; O_EXCL protects even concurrent initialization."""
    target = root / '.env'
    if target.exists() or target.is_symlink():
        return False
    source = root / '.env.team.example'
    if not source.is_file():
        source = root / '.env.example'
    content = source.read_bytes()
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, 'wb') as stream:
        stream.write(content)
    return True


def endpoint_identity(base_url, model):
    """Fingerprint only URL/model, never an API key or other credential."""
    return hashlib.sha256(json.dumps([base_url.rstrip('/'), model], separators=(',', ':')).encode()).hexdigest()


def validate_environment(root=ROOT, environ=None):
    """Return a shareable report separately from the private child environment."""
    from dotenv import dotenv_values
    environment = dict(os.environ if environ is None else environ)
    profile = json.loads((root / 'config/team-environment.json').read_text())
    allowed_defaults = {'FORKCAST_MENU_TEXT_SERVICE', 'FORKCAST_RECOMMENDATION_SERVICE', 'FORKCAST_PERSONALIZATION_SERVICE', 'FORKCAST_SECURE_COOKIE', 'FORKCAST_ALLOW_INSECURE_LAN', 'FORKCAST_ALLOWED_HOSTS'}
    if (not isinstance(profile, dict) or type(profile.get('schema_version')) is not int or profile['schema_version'] != 1 or profile.get('python') != '3.12'
            or not isinstance(profile.get('profile'), str) or not re.fullmatch('[a-z0-9-]{1,64}', profile['profile'])
            or not isinstance(profile.get('local_defaults'), dict) or set(profile['local_defaults']) != allowed_defaults):
        raise ValueError('Invalid team profile')
    defaults = profile['local_defaults']
    if (any(defaults[k] not in ('text', 'vision') for k in ('FORKCAST_MENU_TEXT_SERVICE', 'FORKCAST_RECOMMENDATION_SERVICE', 'FORKCAST_PERSONALIZATION_SERVICE'))
            or defaults['FORKCAST_SECURE_COOKIE'] != 'false' or defaults['FORKCAST_ALLOW_INSECURE_LAN'] != 'false'
            or defaults['FORKCAST_ALLOWED_HOSTS'] != 'localhost,127.0.0.1,testserver'):
        raise ValueError('Invalid team-local defaults')
    services = profile.get('services')
    if not isinstance(services, dict) or set(services) != {'text', 'vision'}:
        raise ValueError('Invalid service identities')
    for identity in services.values():
        if not isinstance(identity, dict) or set(identity) != {'identity_sha256'} or not isinstance(identity['identity_sha256'], str) or not re.fullmatch('[0-9a-f]{64}', identity['identity_sha256']):
            raise ValueError('Invalid service identity')
    values = dotenv_values(root / '.env') if (root / '.env').is_file() else {}
    defaults = profile['local_defaults']
    effective = {**environment, **{k: v for k, v in values.items() if k.startswith('FORKCAST_') and v is not None}, **defaults}
    report = {'ok': True, 'profile': profile['profile'], 'python': '.'.join(map(str, sys.version_info[:2])), 'services': {}, 'roles': {'menu_text_service': defaults['FORKCAST_MENU_TEXT_SERVICE'], 'recommendation_service': defaults['FORKCAST_RECOMMENDATION_SERVICE'], 'personalization_service': defaults['FORKCAST_PERSONALIZATION_SERVICE']}, 'overridden_settings': sorted(k for k, v in defaults.items() if values.get(k, v) != v or environment.get(k, v) != v), 'errors': [], 'network_checked': False}
    if not (root / '.env').is_file():
        report['errors'].append('Missing .env. Run the init command and fill your assigned API keys privately.')
    # Photos always require vision; the three text-only operations select roles.
    required_services = {'vision'} | {defaults[key] for key in ('FORKCAST_MENU_TEXT_SERVICE', 'FORKCAST_RECOMMENDATION_SERVICE', 'FORKCAST_PERSONALIZATION_SERVICE')}
    for role in ('text', 'vision'):
        if role not in required_services:
            report['services'][role] = {'required': False, 'checked': False}
            continue
        prefix = f'FORKCAST_{role.upper()}_'
        for part in ('BASE_URL', 'MODEL', 'API_KEY'):
            key = prefix + part
            value = values.get(key)
            if not isinstance(value, str) or not value.strip():
                report['errors'].append('Missing setting: ' + key)
            elif '\n' in value or '\r' in value:
                report['errors'].append('Setting contains an invalid line break: ' + key)
            if key in environment and environment[key] != value:
                report['errors'].append('Conflicting process environment override: ' + key + ' (values hidden).')
        base, model = effective.get(prefix + 'BASE_URL', ''), effective.get(prefix + 'MODEL', '')
        matches = endpoint_identity(base, model) == profile['services'][role]['identity_sha256']
        report['services'][role] = {'required': True, 'checked': True, 'configured': bool(base and model and effective.get(prefix + 'API_KEY')), 'matches_team': matches}
        if not matches:
            report['errors'].append(role.title() + ' endpoint/model differs from the team profile. Use the private team template.')
        try:
            parsed = urlsplit(base)
            _ = parsed.port
            if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment or any(c.isspace() for c in base):
                raise ValueError
        except ValueError:
            report['errors'].append('Invalid service URL: ' + prefix + 'BASE_URL (value hidden).')
    if report['python'] != profile['python']:
        report['errors'].append('Python ' + profile['python'] + ' is required for the team setup; recreate .venv with uv.')
    pins = re.findall(r'^([A-Za-z0-9][A-Za-z0-9_.-]*)==([^\s;]+)', (root / 'requirements.txt').read_text(), re.M)
    if not pins:
        report['errors'].append('Pinned dependency list is missing or invalid.')
    for package, expected in pins:
        try:
            if metadata.version(package) != expected:
                report['errors'].append('Pinned dependency version mismatch: ' + package)
        except metadata.PackageNotFoundError:
            report['errors'].append('Missing pinned dependency: ' + package)
    report['ok'] = not report['errors']
    return report, effective


def main(argv=None, *, root=ROOT):
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('init', 'check', 'start'))
    parser.add_argument('--port', type=int, default=8014)
    args = parser.parse_args(argv)
    if not 1024 <= args.port <= 65535:
        parser.error('Use a local port between 1024 and 65535.')
    try:
        if args.command == 'init':
            created = initialize(root)
            print('Created private .env. Fill your assigned API keys, then run check.' if created else 'Existing .env preserved; no values were changed. Run check next.')
            return 0
        report, effective = validate_environment(root)
        print(json.dumps(report, indent=2), flush=True)
        if not report['ok']:
            return 1
        if args.command == 'start':
            os.chdir(root)
            os.execve(sys.executable, [sys.executable, '-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', str(args.port), '--workers', '1', '--no-access-log'], effective)
        return 0
    except (OSError, ValueError, TypeError, KeyError, ImportError):
        print(json.dumps({'ok': False, 'errors': ['Setup files or dependencies are unavailable or invalid. Install the pinned requirements and refresh the checkout. No configuration values were printed.']}), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
