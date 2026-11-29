"""The browser-only preview serves the public module, never backend/private files."""
from pathlib import Path
import runpy


def test_restricted_preview_includes_personalization_frontend_only():
    root=Path(__file__).resolve().parents[2]
    preview=runpy.run_path(str(root/'scripts/preview.py'))
    public=preview['PUBLIC_FILES']
    assert public['/personalization.js']==('personalization.js','text/javascript; charset=utf-8')
    assert '/backend/personalization.py' not in public and '/.env' not in public
