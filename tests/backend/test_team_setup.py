"""Offline team-setup contracts; never import the app or load private .env."""
from pathlib import Path
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]


def test_public_template_uses_the_shared_team_roles_without_credentials():
    values = dotenv_values(ROOT / '.env.example')
    assert values['FORKCAST_MENU_TEXT_SERVICE'] == 'vision'
    assert values['FORKCAST_RECOMMENDATION_SERVICE'] == 'vision'
    assert values['FORKCAST_PERSONALIZATION_SERVICE'] == 'vision'
    for role in ('TEXT', 'VISION'):
        assert not values[f'FORKCAST_{role}_API_KEY']
        assert not values[f'FORKCAST_{role}_BASE_URL']
        assert not values[f'FORKCAST_{role}_MODEL']


def load_helper():
    import runpy
    path = ROOT / 'scripts/team_setup.py'
    assert path.is_file(), 'Team setup helper is missing'
    return runpy.run_path(str(path))


def test_init_preserves_existing_environment_byte_for_byte(tmp_path):
    helper = load_helper()
    original = b'# keep my settings\nFORKCAST_DB_PATH=data/keep.sqlite3\n'
    (tmp_path / '.env').write_bytes(original)
    (tmp_path / '.env.example').write_text('replacement must not be written')
    assert helper['initialize'](tmp_path) is False
    assert (tmp_path / '.env').read_bytes() == original


def team_fixture(root):
    import hashlib
    import json
    from importlib.metadata import version
    values = {'FORKCAST_DB_PATH': 'data/fixture.sqlite3', 'FORKCAST_MENU_TEXT_SERVICE': 'text', 'FORKCAST_RECOMMENDATION_SERVICE': 'text', 'FORKCAST_PERSONALIZATION_SERVICE': 'text'}
    services = {}
    for role in ('text', 'vision'):
        base, model = f'http://{role}.example.invalid/v1', f'sample-{role}'
        for part, value in [('BASE_URL', base), ('MODEL', model), ('API_KEY', f'synthetic-{role}-key')]:
            values[f'FORKCAST_{role.upper()}_{part}'] = value
        services[role] = {'identity_sha256': hashlib.sha256(json.dumps([base, model], separators=(',', ':')).encode()).hexdigest()}
    (root / 'config').mkdir()
    profile = {'schema_version': 1, 'profile': 'team-local-v1', 'python': '3.12', 'services': services, 'local_defaults': {'FORKCAST_MENU_TEXT_SERVICE': 'vision', 'FORKCAST_RECOMMENDATION_SERVICE': 'vision', 'FORKCAST_PERSONALIZATION_SERVICE': 'vision', 'FORKCAST_SECURE_COOKIE': 'false', 'FORKCAST_ALLOW_INSECURE_LAN': 'false', 'FORKCAST_ALLOWED_HOSTS': 'localhost,127.0.0.1,testserver'}}
    (root / 'config/team-environment.json').write_text(json.dumps(profile))
    (root / 'requirements.txt').write_text('python-dotenv==' + version('python-dotenv') + '\n')
    (root / '.env').write_text('\n'.join(f'{k}={v}' for k, v in values.items()) + '\n')
    return values


def test_all_vision_setup_accepts_no_unused_text_configuration(tmp_path):
    helper = load_helper()
    values = team_fixture(tmp_path)
    values = {key: value for key, value in values.items() if not key.startswith('FORKCAST_TEXT_')}
    (tmp_path / '.env').write_text('\n'.join(f'{key}={value}' for key, value in values.items()) + '\n')
    original = (tmp_path / '.env').read_bytes()
    report, effective = helper['validate_environment'](tmp_path, environ={})
    assert report['ok'], report
    assert report['services']['text'] == {'required': False, 'checked': False}
    assert report['services']['vision']['required'] is True
    assert report['services']['vision']['matches_team'] is True
    assert effective['FORKCAST_MENU_TEXT_SERVICE'] == 'vision'
    assert (tmp_path / '.env').read_bytes() == original


def test_validation_applies_shared_roles_without_editing_private_environment(tmp_path):
    helper = load_helper()
    assert callable(helper.get('validate_environment')), 'Offline team validation is missing'
    values = team_fixture(tmp_path)
    original = (tmp_path / '.env').read_bytes()
    report, effective = helper['validate_environment'](tmp_path, environ={})
    assert report['ok'], report
    assert report['roles'] == {'menu_text_service': 'vision', 'recommendation_service': 'vision', 'personalization_service': 'vision'}
    assert effective['FORKCAST_MENU_TEXT_SERVICE'] == 'vision'
    assert 'FORKCAST_MENU_TEXT_SERVICE' in report['overridden_settings']
    assert effective['FORKCAST_TEXT_API_KEY'] == values['FORKCAST_TEXT_API_KEY']
    assert effective['FORKCAST_RECOMMENDATION_SERVICE'] == 'vision'
    assert report['services']['text'] == {'required': False, 'checked': False}
    assert (tmp_path / '.env').read_bytes() == original
    import json
    encoded = json.dumps(report)
    assert 'synthetic-' not in encoded
    assert '.example.invalid' not in encoded


import pytest


@pytest.mark.parametrize('failure', ['different_model', 'invalid_url', 'blank_key', 'environment_conflict'])
def test_unused_text_settings_do_not_block_all_vision_startup(tmp_path, failure):
    import json
    helper = load_helper()
    values = team_fixture(tmp_path)
    environment = {}
    if failure == 'different_model':
        values['FORKCAST_TEXT_MODEL'] = 'namespaced/legacy-model-alias'
    elif failure == 'invalid_url':
        values['FORKCAST_TEXT_BASE_URL'] = 'not a valid unused URL'
    elif failure == 'blank_key':
        values['FORKCAST_TEXT_API_KEY'] = ''
    else:
        environment['FORKCAST_TEXT_API_KEY'] = 'do-not-print-unused-override'
    (tmp_path / '.env').write_text('\n'.join(f'{key}={value}' for key, value in values.items()) + '\n')
    original = (tmp_path / '.env').read_bytes()
    report, _ = helper['validate_environment'](tmp_path, environ=environment)
    assert report['ok'], report
    assert report['services']['text'] == {'required': False, 'checked': False}
    assert 'namespaced/legacy' not in json.dumps(report)
    assert 'do-not-print-unused' not in json.dumps(report)
    assert (tmp_path / '.env').read_bytes() == original


@pytest.mark.parametrize('selector', ['FORKCAST_MENU_TEXT_SERVICE', 'FORKCAST_RECOMMENDATION_SERVICE', 'FORKCAST_PERSONALIZATION_SERVICE'])
def test_selecting_text_makes_its_identity_and_keys_required(tmp_path, selector):
    import json
    helper = load_helper()
    values = team_fixture(tmp_path)
    path = tmp_path / 'config/team-environment.json'
    profile = json.loads(path.read_text())
    profile['local_defaults'][selector] = 'text'
    path.write_text(json.dumps(profile))
    values['FORKCAST_TEXT_MODEL'] = 'wrong-active-model'
    (tmp_path / '.env').write_text('\n'.join(f'{key}={value}' for key, value in values.items()) + '\n')
    report, _ = helper['validate_environment'](tmp_path, environ={})
    assert not report['ok']
    assert report['services']['text']['required'] is True
    assert report['services']['text']['matches_team'] is False
    assert report['services']['vision']['required'] is True
    values = {key: value for key, value in values.items() if not key.startswith('FORKCAST_TEXT_')}
    (tmp_path / '.env').write_text('\n'.join(f'{key}={value}' for key, value in values.items()) + '\n')
    missing, _ = helper['validate_environment'](tmp_path, environ={})
    assert not missing['ok']
    assert any('Missing setting: FORKCAST_TEXT_API_KEY' == error for error in missing['errors'])


@pytest.mark.parametrize('part', ['BASE_URL', 'MODEL', 'API_KEY'])
@pytest.mark.parametrize('mode', ['blank', 'different', 'identical'])
def test_active_vision_overrides_stay_strict_and_identical_values_are_allowed(tmp_path, part, mode):
    import json
    helper = load_helper()
    values = team_fixture(tmp_path)
    key = 'FORKCAST_VISION_' + part
    value = values[key] if mode == 'identical' else '' if mode == 'blank' else 'do-not-print-active-override'
    report, _ = helper['validate_environment'](tmp_path, environ={key: value})
    assert report['ok'] is (mode == 'identical')
    assert report['services']['vision']['required'] is True
    assert 'do-not-print-active' not in json.dumps(report)


@pytest.mark.parametrize('failure', ['wrong_endpoint', 'missing_key', 'environment_override', 'invalid_url', 'missing_file'])
def test_invalid_or_shadowed_team_configuration_fails_without_disclosing_values(tmp_path, failure):
    helper = load_helper()
    values = team_fixture(tmp_path)
    environment = {}
    if failure == 'wrong_endpoint':
        values['FORKCAST_VISION_BASE_URL'] = 'http://different.example.invalid/v1'
    elif failure == 'missing_key':
        values['FORKCAST_VISION_API_KEY'] = ''
    elif failure == 'environment_override':
        environment['FORKCAST_VISION_API_KEY'] = 'do-not-print-this-override'
    elif failure == 'invalid_url':
        values['FORKCAST_VISION_BASE_URL'] = 'http://user:do-not-print-this@sample.invalid/v1'
    (tmp_path / '.env').write_text('\n'.join(f'{k}={v}' for k, v in values.items()))
    if failure == 'missing_file':
        (tmp_path / '.env').unlink()
    report, _ = helper['validate_environment'](tmp_path, environ=environment)
    assert not report['ok']
    assert report['errors']
    import json
    encoded = json.dumps(report)
    assert 'do-not-print-this' not in encoded
    assert '.example.invalid' not in encoded
    assert 'synthetic-' not in encoded


@pytest.mark.parametrize('failure', ['python', 'dependency'])
def test_runtime_drift_is_rejected(tmp_path, monkeypatch, failure):
    helper = load_helper()
    team_fixture(tmp_path)
    if failure == 'python':
        monkeypatch.setattr(helper['sys'], 'version_info', (3, 11, 0))
    else:
        (tmp_path / 'requirements.txt').write_text('forkcast-intentionally-not-installed==0.0\n')
    report, _ = helper['validate_environment'](tmp_path, environ={})
    assert not report['ok']
    assert any(('Python' if failure == 'python' else 'dependency') in error for error in report['errors'])


def test_shared_profile_and_start_command_are_checked_in_without_private_addresses():
    import json
    import re
    path = ROOT / 'config/team-environment.json'
    assert path.is_file(), 'Shared team profile is missing'
    profile = json.loads(path.read_text())
    assert profile['schema_version'] == 1
    assert profile['python'] == (ROOT / '.python-version').read_text().strip() == '3.12'
    assert profile['local_defaults']['FORKCAST_RECOMMENDATION_SERVICE'] == 'vision'
    assert profile['local_defaults']['FORKCAST_MENU_TEXT_SERVICE'] == 'vision'
    for service in profile['services'].values():
        assert set(service) == {'identity_sha256'}
        assert re.fullmatch('[0-9a-f]{64}', service['identity_sha256'])
    assert 'http://' not in path.read_text()
    assert 'https://' not in path.read_text()
    package = json.loads((ROOT / 'package.json').read_text())
    assert package['scripts']['start'] == 'python scripts/team_setup.py start'


def test_check_command_is_offline_and_prints_only_sanitized_configuration(tmp_path, capsys):
    import json
    helper = load_helper()
    assert callable(helper.get('main')), 'Team setup CLI is missing'
    team_fixture(tmp_path)
    original = (tmp_path / '.env').read_bytes()
    assert helper['main'](['check'], root=tmp_path) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['ok'] and report['network_checked'] is False
    assert not (tmp_path / 'data').exists()
    assert (tmp_path / '.env').read_bytes() == original


def test_start_command_passes_validated_environment_to_one_loopback_worker(tmp_path, monkeypatch, capsys):
    helper = load_helper()
    assert callable(helper.get('main')), 'Team setup CLI is missing'
    values = team_fixture(tmp_path)
    monkeypatch.chdir(tmp_path)
    calls = []
    monkeypatch.setattr(helper['os'], 'execve', lambda executable, argv, env: calls.append((executable, argv, env)))
    for key in list(helper['os'].environ):
        if key.startswith('FORKCAST_'):
            monkeypatch.delenv(key)
    assert helper['main'](['start', '--port', '18047'], root=tmp_path) == 0
    assert len(calls) == 1
    _, argv, env = calls[0]
    assert argv[argv.index('--host') + 1] == '127.0.0.1'
    assert argv[argv.index('--port') + 1] == '18047'
    assert argv[argv.index('--workers') + 1] == '1'
    assert env['FORKCAST_RECOMMENDATION_SERVICE'] == 'vision'
    assert env['FORKCAST_MENU_TEXT_SERVICE'] == 'vision'
    assert env['FORKCAST_TEXT_API_KEY'] == values['FORKCAST_TEXT_API_KEY']
    assert values['FORKCAST_TEXT_API_KEY'] not in capsys.readouterr().out


@pytest.mark.parametrize('failure', ['schema', 'unknown_default', 'invalid_role', 'invalid_menu_role'])
def test_malformed_profile_fails_closed_before_start(tmp_path, monkeypatch, capsys, failure):
    import json
    helper = load_helper()
    team_fixture(tmp_path)
    path = tmp_path / 'config/team-environment.json'
    profile = json.loads(path.read_text())
    if failure == 'schema':
        profile['schema_version'] = 99
    elif failure == 'unknown_default':
        profile['local_defaults']['FORKCAST_TEXT_API_KEY'] = 'do-not-print-profile-key'
    elif failure == 'invalid_menu_role':
        profile['local_defaults']['FORKCAST_MENU_TEXT_SERVICE'] = 'invalid-role'
    else:
        profile['local_defaults']['FORKCAST_RECOMMENDATION_SERVICE'] = 'invalid-role'
    path.write_text(json.dumps(profile))
    calls = []
    monkeypatch.setattr(helper['os'], 'execve', lambda *args: calls.append(args))
    assert helper['main'](['start'], root=tmp_path) == 1
    assert not calls
    assert 'do-not-print-profile-key' not in capsys.readouterr().out
