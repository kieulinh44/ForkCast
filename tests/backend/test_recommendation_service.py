"""Explicit recommendation model routing, independent of reviewed menu source."""
import pytest


def test_recommendation_service_can_select_existing_vision_endpoint(monkeypatch, tmp_path):
    import backend.config as config
    monkeypatch.setattr(config, 'ROOT', tmp_path)
    monkeypatch.setattr(config, 'dotenv_values', lambda path: {})
    monkeypatch.setenv('FORKCAST_RECOMMENDATION_SERVICE', 'vision')
    monkeypatch.setenv('FORKCAST_TEXT_BASE_URL', 'https://text.invalid/v1')
    monkeypatch.setenv('FORKCAST_TEXT_API_KEY', 'synthetic-text')
    monkeypatch.setenv('FORKCAST_TEXT_MODEL', 'text-test')
    monkeypatch.setenv('FORKCAST_VISION_BASE_URL', 'https://vision.invalid/v1')
    monkeypatch.setenv('FORKCAST_VISION_API_KEY', 'synthetic-vision')
    monkeypatch.setenv('FORKCAST_VISION_MODEL', 'vision-test')
    settings = config.Settings.from_env()
    assert settings.recommendation_service == 'vision'
    assert settings.recommendation is settings.vision
    assert settings.text.model == 'text-test'


@pytest.mark.parametrize('name', ['', 'db_path', 'unknown'])
def test_unknown_recommendation_service_is_rejected(name):
    from backend.config import Settings
    with pytest.raises(ValueError, match='Recommendation service must be text or vision'):
        Settings(recommendation_service=name)


def test_health_reports_selected_recommendation_service_without_ai(monkeypatch, tmp_path):
    import httpx
    import backend.config as config
    monkeypatch.setattr(config, 'dotenv_values', lambda path: {})
    monkeypatch.setenv('FORKCAST_DB_PATH', str(tmp_path / 'module-import.db'))
    from backend.main import create_app
    def forbidden(*args, **kwargs):
        raise AssertionError('Health must not call a model')
    monkeypatch.setattr(httpx.Client, 'request', forbidden)
    app = create_app(config.Settings(db_path=tmp_path / 'health.db', recommendation_service='vision'))
    result = next(route for route in app.routes if route.path == '/api/health').endpoint()
    assert result['recommendation_service'] == 'vision'
