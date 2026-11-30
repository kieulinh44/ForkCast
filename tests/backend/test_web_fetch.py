"""Public-only URL policy and real http.client transport plumbing."""
import socket
import io
import ssl
import time
import pytest
from fastapi import HTTPException


class WireSocket:
    def __init__(self, response):
        self.response = response
        self.sent = b''
        self.peer = None
        self.closed = False
        self.timeout = None

    def setsockopt(self, *args):
        pass

    def settimeout(self, value):
        self.timeout = value

    def connect(self, peer):
        self.peer = peer

    def sendall(self, data):
        self.sent += data

    def makefile(self, *args, **kwargs):
        return io.BytesIO(self.response)

    def shutdown(self, how):
        self.closed = True

    def close(self):
        self.closed = True


def transport(monkeypatch, responses):
    from backend import web_fetch
    dns(monkeypatch)
    sockets = []
    def create(*args, **kwargs):
        sock = WireSocket(responses[len(sockets)])
        sockets.append(sock)
        return sock
    monkeypatch.setattr(web_fetch.socket, 'socket', create)
    return sockets


def response(body=b'Dish $12', headers=b'Content-Type: text/html\r\n', status=b'200 OK'):
    return b'HTTP/1.1 ' + status + b'\r\n' + headers + b'Content-Length: ' + str(len(body)).encode() + b'\r\n\r\n' + body


def test_get_pins_socket_preserves_host_and_https_sni(monkeypatch):
    from backend.web_fetch import fetch_public
    sockets = transport(monkeypatch, [response(), response()])
    assert fetch_public('http://example.com/menu').content == b'Dish $12'
    assert sockets[0].peer == ('93.184.216.34', 80)
    assert b'GET /menu HTTP/1.1' in sockets[0].sent
    assert b'Host: example.com' in sockets[0].sent
    assert b'User-Agent: ForkCastMenuImporter/1.0' in sockets[0].sent
    assert b'Authorization:' not in sockets[0].sent
    names = []
    class Context:
        check_hostname = True
        verify_mode = ssl.CERT_REQUIRED
        def wrap_socket(self, sock, server_hostname):
            names.append(server_hostname)
            return sock
    monkeypatch.setattr(ssl, 'create_default_context', lambda **kwargs: Context())
    document = fetch_public('https://example.com/menu')
    assert document.url == 'https://example.com/menu'
    assert document.content_type == 'text/html'
    assert sockets[1].peer == ('93.184.216.34', 443)
    assert names == ['example.com']
    assert all(sock.closed for sock in sockets)


def dns(monkeypatch, addresses=('93.184.216.34',)):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: [
        (socket.AF_INET6 if ':' in ip else socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, a[1]))
        for ip in addresses])


def test_redirects_are_revalidated_and_bounded(monkeypatch):
    from backend.web_fetch import fetch_public
    redirect = lambda location: response(b'', b'Location: ' + location + b'\r\n', b'302 Found')
    sockets = transport(monkeypatch, [redirect(b'/menus/dinner'), response()])
    assert fetch_public('http://example.com').url == 'http://example.com/menus/dinner'
    assert len(sockets) == 2
    for location in [b'http://127.0.0.1/menu', b'http://user:secret@example.com/menu', b'http://10.0.0.1/menu']:
        sockets = transport(monkeypatch, [redirect(location)])
        with pytest.raises(HTTPException):
            fetch_public('http://example.com')
        assert len(sockets) == 1
    sockets = transport(monkeypatch, [redirect(b'/menu')] * 4)
    with pytest.raises(HTTPException, match='redirect'):
        fetch_public('http://example.com')
    assert len(sockets) == 4


def test_https_redirect_cannot_downgrade(monkeypatch):
    from backend.web_fetch import fetch_public
    sockets = transport(monkeypatch, [response(b'', b'Location: http://example.com/menu\r\n', b'302 Found')])
    class Context:
        def wrap_socket(self, sock, server_hostname):
            return sock
    monkeypatch.setattr(ssl, 'create_default_context', lambda **kwargs: Context())
    with pytest.raises(HTTPException):
        fetch_public('https://example.com')
    assert len(sockets) == 1


@pytest.mark.parametrize('wire', [
    response(b'x', b'Content-Type: application/json\r\n'),
    response(b'x', b'Content-Type: text/html\r\nContent-Encoding: gzip\r\n'),
    response(b'x', b'Content-Type: text/html\r\nTransfer-Encoding: compress\r\n'),
    response(b'x', status=b'403 secret upstream body'),
    response(b'x' * (3 * 1024 * 1024 + 1)),
    b'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n' + b'x' * (3 * 1024 * 1024 + 1),
    b'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 99999999\r\n\r\n',
])
def test_response_limits_fail_closed(monkeypatch, wire):
    from backend.web_fetch import fetch_public
    transport(monkeypatch, [wire])
    with pytest.raises(HTTPException) as caught:
        fetch_public('http://example.com')
    assert 'secret' not in caught.value.detail


def test_json_is_available_only_for_explicit_internal_adapter_fetch(monkeypatch):
    from backend.web_fetch import fetch_public
    transport(monkeypatch, [response(b'{}', b'Content-Type: application/json\r\n')])
    document = fetch_public('http://example.com', allow_json=True)
    assert document.content_type == 'application/json' and document.content == b'{}'


@pytest.mark.parametrize('mime', ['application/pdf', 'image/jpeg', 'image/png', 'image/webp', 'text/plain'])
def test_explicit_document_types(monkeypatch, mime):
    from backend.web_fetch import fetch_public
    transport(monkeypatch, [response(headers=f'Content-Type: {mime}; charset=utf-8\r\n'.encode())])
    assert fetch_public('http://example.com').content_type == mime


def test_network_failures_are_sanitized(monkeypatch):
    from backend.web_fetch import fetch_public
    transport(monkeypatch, [response()])
    def fail(self, peer):
        raise OSError('secret password upstream body')
    monkeypatch.setattr(WireSocket, 'connect', fail)
    with pytest.raises(HTTPException) as caught:
        fetch_public('http://example.com')
    assert caught.value.status_code == 502
    assert 'secret' not in caught.value.detail


def test_absolute_deadline_interrupts_header_read(monkeypatch):
    import threading
    from backend.web_fetch import fetch_public
    sockets = transport(monkeypatch, [response()])
    stopped = threading.Event()
    class SlowHeaders:
        def readline(self, *args):
            stopped.wait(1)
            raise OSError('secret stalled socket')
        def flush(self):
            pass
        def close(self):
            pass
    monkeypatch.setattr(WireSocket, 'makefile', lambda *args, **kwargs: SlowHeaders())
    monkeypatch.setattr(WireSocket, 'shutdown', lambda *args: stopped.set())
    start = time.monotonic()
    with pytest.raises(HTTPException) as caught:
        fetch_public('http://example.com', deadline=start + .04)
    assert time.monotonic() - start < .5
    assert caught.value.status_code == 504
    assert stopped.is_set()
    assert sockets[0].closed


def test_dns_timeouts_do_not_spawn_unbounded_threads(monkeypatch):
    import threading
    from backend import web_fetch
    release = threading.Event()
    started = []
    def stalled(*args, **kwargs):
        started.append(1)
        release.wait(1)
        return []
    monkeypatch.setattr(socket, 'getaddrinfo', stalled)
    try:
        for _ in range(8):
            with pytest.raises(HTTPException):
                web_fetch.fetch_public('https://example.com', deadline=time.monotonic() + .005)
        assert len(started) == 4
    finally:
        release.set()


def test_https_closed_connection_body_still_obeys_deadline(monkeypatch):
    import threading
    from backend.web_fetch import fetch_public
    transport(monkeypatch, [response()])
    stopped = threading.Event()
    class SlowBody(io.BytesIO):
        def read(self, *args):
            stopped.wait(1)
            raise OSError('stalled TLS body')
    class TLS(WireSocket):
        def makefile(self, *args, **kwargs):
            return SlowBody(response(headers=b'Content-Type: text/html\r\nConnection: close\r\n'))
        def shutdown(self, how):
            stopped.set()
    tls = TLS(b'')
    def wrap(context, sock, server_hostname, **kwargs):
        assert context.check_hostname is True
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert server_hostname == 'example.com'
        return tls
    monkeypatch.setattr(ssl.SSLContext, 'wrap_socket', wrap)
    start = time.monotonic()
    with pytest.raises(HTTPException) as caught:
        fetch_public('https://example.com', deadline=start + .04)
    assert caught.value.status_code == 504
    assert time.monotonic() - start < .5
    assert stopped.is_set()


def test_connect_reduces_following_socket_timeout_to_remaining_budget(monkeypatch):
    from backend import web_fetch
    transport(monkeypatch, [response()])
    clock = [100.0]
    monkeypatch.setattr(web_fetch.time, 'monotonic', lambda: clock[0])
    original = WireSocket.connect
    def connect(self, peer):
        original(self, peer)
        clock[0] = 100.1
    monkeypatch.setattr(WireSocket, 'connect', connect)
    original_send = WireSocket.sendall
    def send(self, data):
        assert self.timeout <= .101
        original_send(self, data)
    monkeypatch.setattr(WireSocket, 'sendall', send)
    assert web_fetch.fetch_public('http://example.com', deadline=100.2).content


def test_redirect_dns_and_rebinding_never_reach_a_private_socket(monkeypatch):
    from backend.web_fetch import fetch_public
    sockets = transport(monkeypatch, [response(b'', b'Location: http://other.example/menu\r\n', b'302 Found')])
    calls = []
    def resolve(host, port, **kwargs):
        calls.append(host)
        ip = '93.184.216.34' if host == 'example.com' else '192.168.1.5'
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, port))]
    monkeypatch.setattr(socket, 'getaddrinfo', resolve)
    with pytest.raises(HTTPException):
        fetch_public('http://example.com')
    assert calls == ['example.com', 'other.example']
    assert len(sockets) == 1
    assert sockets[0].peer == ('93.184.216.34', 80)


@pytest.mark.parametrize('addresses', [
    ('93.184.216.34', '::1'), ('93.184.216.34', 'fc00::1'),
    ('93.184.216.34', '169.254.169.254'), ('224.0.0.1',), ('100.100.100.200',),
    ('0.0.0.0',), ('255.255.255.255',), ('::ffff:8.8.8.8',),
])
def test_all_dns_address_families_must_be_public(monkeypatch, addresses):
    from backend.web_fetch import validate_public_url
    dns(monkeypatch, addresses)
    with pytest.raises(HTTPException):
        validate_public_url('https://example.com')


def test_https_context_uses_certifi_without_relaxing_verification(monkeypatch):
    import certifi
    from backend.web_fetch import fetch_public
    transport(monkeypatch, [response()])
    original = ssl.create_default_context
    calls = []
    def context(*args, **kwargs):
        calls.append(kwargs)
        return original(*args, **kwargs)
    def wrap(context, sock, server_hostname, **kwargs):
        assert context.check_hostname is True
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert server_hostname == 'example.com'
        return sock
    monkeypatch.setattr(ssl, 'create_default_context', context)
    monkeypatch.setattr(ssl.SSLContext, 'wrap_socket', wrap)
    assert fetch_public('https://example.com/menu').content
    assert calls == [{'cafile': certifi.where()}]


def test_url_validation_resolves_all_addresses(monkeypatch):
    from backend.web_fetch import validate_public_url
    dns(monkeypatch)
    assert validate_public_url('https://example.com/menu?q=1') == 'https://example.com/menu?q=1'
    for url in ['file:///etc/passwd', 'https://user:pass@example.com', 'https://example.com:444/',
                'http://127.0.0.1', 'http://[::1]', 'http://169.254.169.254',
                'http://cafe.local', 'https://example.com/#menu', ' https://example.com',
                'https://example.com/\\x', 'https://example.com/\n', 'http://2130706433',
                'https://a..com', 'https://-bad.com', 'https://example.com:0/',
                'https://example.com:/', 'https://[2606:4700:4700::1111%25en0]/',
                'https://example.com/\x85', 'https://example.com/\x80']:
        with pytest.raises(HTTPException):
            validate_public_url(url)
    dns(monkeypatch, ('93.184.216.34', '10.0.0.1'))
    with pytest.raises(HTTPException):
        validate_public_url('https://example.com')


def test_redirect_urls_cannot_exceed_the_renderable_source_contract():
    from backend.web_fetch import _parse_url
    with pytest.raises(HTTPException):
        _parse_url('https://example.com/'+('a'*2048))
