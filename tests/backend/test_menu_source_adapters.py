import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.menu_source_adapters import resolve_official_menu


SHELL = SimpleNamespace(url='https://www.olivegarden.com/menu/classic-entrees',
                        content_type='text/html', content=b'<div id="__next"></div>')


def test_adapter_does_not_apply_to_other_dynamic_sites():
    other = SimpleNamespace(url='https://restaurant.example/menu', content_type='text/html', content=b'')
    assert resolve_official_menu(other, lambda *a, **k: pytest.fail('unexpected fetch'),
                                 deadline=1, max_bytes=100) is None


@pytest.mark.parametrize('config', [
    {'pdfMenuConfig': {'staticURL': 'https://evil.example/menu/',
                       'restMenuConfig': [{'fileName': 'menu.pdf'}]}},
    {'pdfMenuConfig': {'staticURL': 'https://media.olivegarden.com/images/site/pdf/',
                       'restMenuConfig': [{'fileName': 'one.pdf'}, {'fileName': 'two.pdf'}]}},
    {'pdfMenuConfig': {'staticURL': 'https://media.olivegarden.com/images/site/pdf/',
                       'restMenuConfig': [{'fileName': '../menu.pdf'}]}},
])
def test_adapter_rejects_unsafe_or_ambiguous_configuration(config):
    document = SimpleNamespace(url='https://www.olivegarden.com/web-api/menu/pdf',
                               content_type='application/json', content=json.dumps(config).encode())
    with pytest.raises(HTTPException):
        resolve_official_menu(SHELL, lambda *a, **k: document, deadline=1, max_bytes=100)
