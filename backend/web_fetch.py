"""Bounded, direct public-web GETs; no proxy or ambient credentials."""
from dataclasses import dataclass
import http.client
import ssl
import ipaddress
import queue
import re
import socket
import threading
import time
from urllib.parse import urljoin, urlsplit, urlunsplit

import certifi
from fastapi import HTTPException

_DNS_SLOTS = threading.BoundedSemaphore(4)


def _error(message, status=422):
    return HTTPException(status_code=status, detail=message)


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise _error('Website request timed out. Please try another menu source.', 504)
    return remaining


def _public(address):
    ip = ipaddress.ip_address(address)
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified
                                or ip.is_loopback or ip.is_link_local
                                or getattr(ip, 'ipv4_mapped', None) is not None
                                or ip in ipaddress.ip_network('64:ff9b::/96')
                                or ip in ipaddress.ip_network('2002::/16'))


def _parse_url(url):
    if not isinstance(url, str) or not url or len(url) > 2048 or re.search(r'[\s\x00-\x1f\x7f-\x9f\\]', url):
        raise _error('Enter a valid public HTTP or HTTPS website URL.')
    try:
        parts = urlsplit(url)
        if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username is not None or parts.password is not None or '#' in url:
            raise ValueError
        if parts.netloc.endswith(':') or '%' in parts.hostname:
            raise ValueError
        port = parts.port if parts.port is not None else (443 if parts.scheme == 'https' else 80)
        if port != (443 if parts.scheme == 'https' else 80):
            raise ValueError
        host = parts.hostname.encode('idna').decode('ascii').lower()
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            labels = host.rstrip('.').split('.')
            if len(labels) < 2 or len(host) > 253 or all(c in '0123456789.' for c in host) or any(
                not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels
            ) or host.rstrip('.').endswith(('.local', '.localhost', '.internal', '.home', '.test', '.invalid')):
                raise ValueError
        else:
            if not _public(str(ip)):
                raise ValueError
        authority = f'[{host}]' if ':' in host else host
        normalized = urlunsplit((parts.scheme, authority, parts.path or '/', parts.query, ''))
        if len(normalized) > 2048:
            raise ValueError
        return normalized, host, port
    except (ValueError, UnicodeError):
        raise _error('Only public websites on standard HTTP or HTTPS ports are allowed.') from None


def _resolve(host, port, deadline):
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if not _DNS_SLOTS.acquire(blocking=False):
            raise _error('Website DNS lookup is busy. Please try again.', 503)
        result = queue.Queue(maxsize=1)

        def lookup():
            try:
                result.put(socket.getaddrinfo(host, port, type=socket.SOCK_STREAM))
            except Exception as exc:
                result.put(exc)
            finally:
                _DNS_SLOTS.release()

        threading.Thread(target=lookup, daemon=True, name='menu-dns').start()
        try:
            records = result.get(timeout=min(5.0, _remaining(deadline)))
        except queue.Empty:
            raise _error('Website DNS lookup timed out.', 504) from None
        if isinstance(records, Exception):
            raise _error('Unable to resolve the website hostname.', 502)
        addresses = list(dict.fromkeys(record[4][0] for record in records))
    else:
        addresses = [str(ip)]
    if not addresses or any(not _public(address) for address in addresses):
        raise _error('Website hostname must resolve only to public internet addresses.')
    return addresses


def _validated(url, deadline):
    normalized, host, port = _parse_url(url)
    return normalized, host, port, _resolve(host, port, deadline)


def validate_public_url(url: str) -> str:
    """Validate URL syntax and every DNS address, without connecting."""
    return _validated(url, time.monotonic() + 25.0)[0]


@dataclass(frozen=True)
class FetchedDocument:
    url: str
    content_type: str
    content: bytes


def _connection(host, port, scheme, address, deadline):
    timeout = min(10.0, _remaining(deadline))
    connection = (http.client.HTTPSConnection(host, port, timeout=timeout,
                  context=ssl.create_default_context(cafile=certifi.where())) if scheme == 'https'
                  else http.client.HTTPConnection(host, port, timeout=timeout))
    timers = []
    active_socket: list[socket.socket | None] = [None]

    def pinned_connect(*args, **kwargs):
        # Numeric socket.connect deliberately avoids a second getaddrinfo call.
        sock = socket.socket(socket.AF_INET6 if ':' in address else socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(min(10.0, _remaining(deadline)))
        try:
            sock.connect((address, port))
            # TLS handshake has its own total timeout; deduct TCP connect time.
            sock.settimeout(min(10.0, _remaining(deadline)))
            def expire():
                target = connection.sock or active_socket[0] or sock
                try:
                    target.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                target.close()
            timer = threading.Timer(_remaining(deadline), expire)
            timer.daemon = True
            timers.append(timer)
            timer.start()
        except Exception:
            sock.close()
            raise
        return sock

    setattr(connection, '_create_connection', pinned_connect)
    return connection, timers, active_socket


def fetch_public(url: str, *, deadline: float | None = None, max_bytes: int = 3 * 1024 * 1024,
                 allow_json: bool = False) -> FetchedDocument:
    """GET an internet document. deadline, when supplied, is monotonic time."""
    if type(max_bytes) is not int or not 1 <= max_bytes <= 10 * 1024 * 1024:
        raise ValueError("Invalid trusted download limit")
    deadline = min(time.monotonic() + 25.0, deadline) if deadline is not None else time.monotonic() + 25.0
    for hop in range(4):
        normalized, host, port, addresses = _validated(url, deadline)
        scheme = urlsplit(normalized).scheme
        connection, timers, active_socket = _connection(host, port, scheme, addresses[0], deadline)
        response = None
        try:
            parts = urlsplit(normalized)
            connection.request('GET', parts.path + ('?' + parts.query if parts.query else ''),
                               headers={'User-Agent': 'ForkCastMenuImporter/1.0',
                                        'Accept-Encoding': 'identity', 'Connection': 'close'})
            # HTTPResponse may detach a Connection: close TLS socket while its
            # makefile still reads the body. Retain it for the wall watchdog.
            active_socket[0] = connection.sock
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader('Location')
                if hop == 3 or not location:
                    raise _error('Website has too many redirects or an invalid redirect.')
                if re.search(r'[\s\x00-\x1f\x7f-\x9f\\]', location):
                    raise _error('Website returned an unsafe redirect.')
                url = urljoin(normalized, location)
                if scheme == 'https' and urlsplit(url).scheme != 'https':
                    raise _error('Website redirect cannot downgrade HTTPS to HTTP.')
                continue
            if response.status != 200:
                raise _error('Website did not return an accessible menu document.', 502)
            content_type = response.getheader('Content-Type', '').split(';', 1)[0].strip().lower()
            allowed_types = {'text/html', 'application/xhtml+xml', 'application/pdf',
                             'image/jpeg', 'image/png', 'image/webp', 'text/plain'}
            if allow_json:
                allowed_types.add('application/json')
            if content_type not in allowed_types:
                raise _error('Website must return HTML, PDF, JPEG, PNG, WebP, or plain text.')
            if response.getheader('Content-Encoding', 'identity').strip().lower() != 'identity':
                raise _error('Website returned an unsupported content encoding.')
            transfer = response.getheader('Transfer-Encoding', '').strip().lower()
            length = response.getheader('Content-Length')
            if transfer not in ('', 'chunked') or (transfer and length is not None):
                raise _error('Website returned unsupported response framing.')
            limit = max_bytes
            if length is not None and (not re.fullmatch(r'[0-9]+', length) or len(length) > 10 or int(length) > limit):
                raise _error('Website menu document is too large or has an invalid length.')
            content = response.read(limit + 1)
            _remaining(deadline)
            if len(content) > limit:
                raise _error(f'Website menu document exceeds the {max_bytes // (1024 * 1024)} MiB limit.')
            if length is not None and len(content) != int(length):
                raise _error('Website returned an incomplete menu document.', 502)
            _remaining(deadline)
            return FetchedDocument(normalized, content_type, content)
        except (TimeoutError, socket.timeout):
            raise _error('Website request timed out. Please try another menu source.', 504) from None
        except (OSError, http.client.HTTPException, ValueError, UnicodeError):
            _remaining(deadline)
            raise _error('Unable to fetch the website menu securely. Please try another source.', 502) from None
        finally:
            for timer in timers:
                timer.cancel()
            if response is not None:
                response.close()
            connection.close()
    raise _error('Website has too many redirects.')
