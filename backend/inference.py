"""Bounded, final-content-only OpenAI-compatible HTTP protocol.

No retry or fallback inventions. Transport injection is solely for offline tests.
"""
import json
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.parse import urlsplit
import httpx
from fastapi import HTTPException

MAX_RESPONSE = 256 * 1024
MAX_CONTENT = 64 * 1024
_deadline = ContextVar('completion_deadline', default=None)


@contextmanager
def completion_deadline(deadline):
    """Scope one explicit import's absolute budget, including photo extraction."""
    token = _deadline.set(deadline)
    try:
        yield
    finally:
        _deadline.reset(token)


def check_completion_deadline():
    deadline = _deadline.get()
    if deadline is not None and time.monotonic() >= deadline:
        raise HTTPException(504, 'Menu importing timed out; retry explicitly')
    return deadline


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate key')
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError('Nonfinite JSON')


def strict_json(text):
    return json.loads(text, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)


def complete_json(service, messages, *, vision=False, extraction=False, transport=None):
    if not service.configured:
        raise HTTPException(503, 'AI service unavailable')
    try:
        parsed = urlsplit(service.base_url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
            raise ValueError('Invalid service URL')
        _ = parsed.port
        httpx.URL(service.base_url)
    except (ValueError, httpx.InvalidURL):
        raise HTTPException(503, 'AI service unavailable') from None
    deadline = check_completion_deadline()
    remaining = 90 if deadline is None else min(90, deadline - time.monotonic())
    if remaining <= 0:
        raise HTTPException(504, 'Menu importing timed out; retry explicitly')
    try:
        with httpx.Client(timeout=httpx.Timeout(remaining, connect=min(10, remaining), write=min(10, remaining), pool=min(10, remaining)), headers={'Authorization':f'Bearer {service.api_key}'}, transport=transport, trust_env=False, follow_redirects=False) as client:
            payload = {'model':service.model, 'messages':messages, 'temperature':0, 'stream':False, 'max_tokens':16384 if extraction else 4096 if vision else 2048}
            if extraction or not vision:
                payload['reasoning_effort'] = 'none'
            with client.stream('POST', service.base_url.rstrip('/') + '/chat/completions', json=payload) as response:
                check_completion_deadline()
                if deadline is not None and response.status_code in (401, 403, 409, 429, 503, 504):
                    raise HTTPException(response.status_code, 'AI service could not complete this import; retry explicitly')
                if not 200 <= response.status_code < 300:
                    raise ValueError('Upstream status')
                body = bytearray()
                for chunk in response.iter_bytes():
                    check_completion_deadline()
                    body.extend(chunk)
                    if len(body) > MAX_RESPONSE:
                        raise ValueError('Upstream too large')
        check_completion_deadline()
        data = strict_json(body)
        if data['model'] != service.model or len(data['choices']) != 1:
            raise ValueError('Wrong model or choices')
        choice = data['choices'][0]
        if choice['finish_reason'] != 'stop':
            raise ValueError('Incomplete final')
        content = choice['message']['content']
        if not isinstance(content, str) or not content.strip() or len(content.encode()) > MAX_CONTENT:
            raise ValueError('Invalid content')
        content = content.strip()
        fence = re.fullmatch(r'```(?:json)?\s*\n?(.*?)\n?```', content, flags=re.DOTALL)
        if fence:
            content = fence.group(1)
        result = strict_json(content)
        if not isinstance(result, dict):
            raise ValueError('Expected object')
        return result
    except httpx.TimeoutException:
        raise HTTPException(504, 'AI service timed out; retry explicitly') from None
    except (httpx.HTTPError, OSError):
        raise HTTPException(503, 'AI service unavailable') from None
    except (ValueError, TypeError, KeyError, IndexError, UnicodeError, RecursionError):
        raise HTTPException(502, 'AI service returned an invalid response') from None
