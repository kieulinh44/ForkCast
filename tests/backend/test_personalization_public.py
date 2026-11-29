"""Actual API advertises and serves the implemented learning module, not private code."""
from fastapi.testclient import TestClient
from backend.config import Settings
from backend.main import create_app


def test_step4_health_and_frontend_module_are_available(tmp_path):
    client=TestClient(create_app(Settings(db_path=tmp_path/'public.sqlite3')))
    health=client.get('/api/health').json()
    assert health['database']['schema_version']==5
    assert health['features']['preference_learning'] is True
    response=client.get('/personalization.js')
    assert response.status_code==200 and 'javascript' in response.headers['content-type']
    assert client.get('/backend/personalization.py').status_code==404
