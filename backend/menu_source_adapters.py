"""Small, explicit adapters for official menu sources hidden behind app shells."""
import json
import re
from urllib.parse import urljoin, urlsplit

from fastapi import HTTPException


OLIVE_GARDEN_WARNING = (
    'Olive Garden fallback: imported the official location-independent base-menu PDF. '
    'Items, availability, and prices may differ at the selected restaurant.'
)


def _olive_garden_menu_page(url):
    parts = urlsplit(url)
    return (parts.scheme == 'https' and parts.hostname in {'olivegarden.com', 'www.olivegarden.com'}
            and (parts.path == '/menu' or parts.path.startswith('/menu/')))


def resolve_official_menu(document, fetcher, *, deadline, max_bytes):
    """Return (document, adapter name, warning), or None when no adapter applies."""
    kind = document.content_type.split(';', 1)[0].strip().lower()
    if kind not in {'text/html', 'application/xhtml+xml'} or not _olive_garden_menu_page(document.url):
        return None

    config = fetcher('https://www.olivegarden.com/web-api/menu/pdf', deadline=deadline,
                     max_bytes=512 * 1024, allow_json=True)
    config_url = urlsplit(config.url)
    if (config.content_type.split(';', 1)[0].strip().lower() != 'application/json'
            or config_url.scheme != 'https' or config_url.hostname != 'www.olivegarden.com'
            or config_url.path != '/web-api/menu/pdf'):
        raise HTTPException(502, 'The official menu fallback returned an invalid response.')
    try:
        payload = json.loads(config.content)
        pdf_config = payload['pdfMenuConfig']
        static_url = pdf_config['staticURL']
        entries = pdf_config['restMenuConfig']
        if (not isinstance(static_url, str) or not isinstance(entries, list)
                or not 1 <= len(entries) <= 2000):
            raise ValueError
        if any(not isinstance(entry, dict) or not isinstance(entry.get('fileName'), str)
               for entry in entries):
            raise ValueError
        filenames = {entry['fileName'] for entry in entries}
        if len(filenames) != 1:
            raise ValueError
        filename = filenames.pop()
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,199}\.pdf', filename, re.IGNORECASE):
            raise ValueError
    except (KeyError, TypeError, ValueError, json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(502, 'The official menu fallback returned invalid configuration.') from None

    base = urlsplit(static_url)
    if (base.scheme != 'https' or base.hostname != 'media.olivegarden.com'
            or base.query or base.fragment or not base.path.startswith('/images/site/pdf/')):
        raise HTTPException(502, 'The official menu fallback returned an unsafe document URL.')
    pdf_url = urljoin(static_url.rstrip('/') + '/', filename)
    pdf = fetcher(pdf_url, deadline=deadline, max_bytes=max_bytes)
    final = urlsplit(pdf.url)
    if (pdf.content_type.split(';', 1)[0].strip().lower() != 'application/pdf'
            or final.scheme != 'https' or final.hostname != 'media.olivegarden.com'
            or not final.path.startswith('/images/site/pdf/')):
        raise HTTPException(502, 'The official menu fallback did not return a valid PDF.')
    return pdf, 'olive_garden_base_pdf', OLIVE_GARDEN_WARNING
