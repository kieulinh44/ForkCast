"""Extract inert visible menu text and real same-origin menu anchors."""
from html.parser import HTMLParser
import re
from urllib.parse import unquote, urljoin, urlsplit

from fastapi import HTTPException
from backend.web_fetch import _parse_url

_BLOCK = {'address', 'article', 'aside', 'blockquote', 'dd', 'div', 'dl', 'dt',
          'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'hr', 'li', 'main', 'ol', 'p',
          'pre', 'section', 'table', 'tr', 'ul', 'br'}
_VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
         'meta', 'param', 'source', 'track', 'wbr'}
_EXCLUDED = {'script', 'style', 'template', 'noscript', 'head', 'nav', 'footer',
             'iframe', 'object', 'svg', 'canvas'}
_MAX_HTML_TAGS = 30000
_MAX_HTML_DEPTH = 128


class _MenuParser(HTMLParser):
    def __init__(self, url):
        super().__init__(convert_charrefs=True)
        self.url = _parse_url(url)[0]
        self.origin = urlsplit(self.url)[:2]
        self.stack = []
        self.text = []
        self.anchors = []
        self.anchor = None
        self.tag_count = 0

    def _count_tag(self):
        self.tag_count += 1
        if self.tag_count > _MAX_HTML_TAGS:
            raise HTTPException(status_code=422, detail='Website HTML document is too complex.')

    def handle_starttag(self, tag, attrs):
        self._count_tag()
        if tag not in _VOID and len(self.stack) >= _MAX_HTML_DEPTH:
            raise HTTPException(status_code=422, detail='Website HTML document is too complex.')
        attrs = {key: value or '' for key, value in attrs}
        inherited = self.stack[-1][1] if self.stack else False
        inherited_links = self.stack[-1][2] if self.stack else False
        explicit_hidden = 'hidden' in attrs or attrs.get('aria-hidden', '').lower() == 'true' or bool(
            re.search(r'(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse))', attrs.get('style', ''), re.I))
        hidden = inherited or tag in _EXCLUDED or explicit_hidden
        links_hidden = inherited_links or tag in (_EXCLUDED - {'nav', 'footer'}) or explicit_hidden
        if tag == 'a':
            self._finish_anchor()
            if not links_hidden:
                self.anchor = [attrs.get('href', ''), []]
        if tag == 'img' and self.anchor and not links_hidden:
            self.anchor[1].append(attrs.get('alt', ''))
        if tag not in _VOID:
            self.stack.append((tag, hidden, links_hidden))
        if not hidden and tag in _BLOCK:
            self.text.append('\n')
        if not hidden and tag in ('td', 'th', 'span', 'b', 'strong', 'em'):
            self.text.append(' ')

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self._end_tag(tag)

    def handle_endtag(self, tag):
        self._count_tag()
        self._end_tag(tag)

    def _end_tag(self, tag):
        if tag == 'a':
            self._finish_anchor()
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                hidden = self.stack[index][1]
                del self.stack[index:]
                if not hidden and tag in _BLOCK:
                    self.text.append('\n')
                break

    def handle_data(self, data):
        if self.anchor and (not self.stack or not self.stack[-1][2]):
            self.anchor[1].append(data)
        if not self.stack or not self.stack[-1][1]:
            self.text.append(re.sub(r'\s+', ' ', data))

    def _finish_anchor(self):
        if not self.anchor:
            return
        href, label = self.anchor
        self.anchor = None
        if not href or re.search(r'[\s\x00-\x1f\x7f\\]', href):
            return
        try:
            target = _parse_url(urljoin(self.url, href))[0]
        except HTTPException:
            return
        parts = urlsplit(target)
        if parts[:2] != self.origin:
            return
        label = ' '.join(label).lower()
        path = unquote(parts.path).lower()
        if re.search(r'(?:login|sign[-_ ]?in|booking|reservation|facebook|instagram|twitter|social|\bbook\b)', path + ' ' + label):
            return
        if 'menu' not in path and 'menu' not in label:
            return
        asset = bool(re.search(r'\.(?:pdf|jpe?g|png|webp)$', path))
        score = (30 if asset else 0) + (20 if 'menu' in label else 10)
        self.anchors.append((score, target))


def extract_html(content: bytes, url: str, *, max_bytes: int = 3 * 1024 * 1024, max_text: int = 60000) -> tuple[str, list[str]]:
    """Return inert text and discovered links; never execute scripts or fetch."""
    if type(max_bytes) is not int or not 1 <= max_bytes <= 10 * 1024 * 1024 or type(max_text) is not int or not 1 <= max_text <= 250000:
        raise ValueError("Invalid trusted HTML limit")
    if not isinstance(content, bytes) or len(content) > max_bytes:
        raise HTTPException(status_code=422, detail='Website HTML document is too large.')
    encoding = 'utf-8'
    if content.startswith((b'\xff\xfe', b'\xfe\xff')):
        encoding = 'utf-16'
    elif content.startswith(b'\xef\xbb\xbf'):
        encoding = 'utf-8-sig'
    else:
        match = re.search(br'<meta\b[^>]*\bcharset\s*=\s*[\"\']?([a-zA-Z0-9_-]+)', content[:4096], re.I)
        if match:
            declared = match.group(1).decode('ascii').lower()
            allowed = {'utf-8': 'utf-8', 'utf8': 'utf-8', 'windows-1252': 'cp1252',
                       'iso-8859-1': 'cp1252', 'latin1': 'cp1252'}
            if declared not in allowed:
                raise HTTPException(status_code=422, detail='Website HTML uses an unsupported text encoding.')
            encoding = allowed[declared]
    decoded = content.decode(encoding, errors='replace')
    parser = _MenuParser(url)
    parser.feed(decoded)
    parser.close()
    parser._finish_anchor()
    text = '\n'.join(re.sub(r'\s+', ' ', line).strip() for line in ''.join(parser.text).splitlines() if line.strip())
    if len(text) > max_text:
        raise HTTPException(status_code=422, detail=f'Website menu text exceeds the {max_text:,} character limit.')
    links = list(dict.fromkeys(target for _, target in sorted(parser.anchors, key=lambda item: -item[0])))[:8]
    return text, links
