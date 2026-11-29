"""Visible HTML text and conservative actual-anchor discovery."""
import pytest
from fastapi import HTTPException


def test_real_menu_anchors_are_same_origin_ranked_deduped_and_bounded():
    from backend.web_documents import extract_html
    content = b'''<base href="https://evil.com/"><nav><a href="../menu">Our menu</a></nav>
    <a href="/files/dinner.pdf">Dinner menu</a><a href="/menu">Duplicate</a>
    <a href="images/dinner.png"><img alt="Menu"></a>
    <a href="/login?menu=yes">Menu login</a><a href="/book/menu">Menu booking</a>
    <a href="https://other.com/menu">Menu</a><a href="//127.0.0.1/menu">Menu</a>
    <a href="https://u:p@example.com/menu">Menu</a><a href="javascript:alert(1)">Menu</a>
    <a href="data:text/plain,menu">Menu</a><a href="/menu#fragment">Menu</a>
    <a href="/about">About us</a><div hidden><a href="/hidden/menu">Menu</a></div>'''
    text, links = extract_html(content, 'https://example.com/current/home')
    assert links == ['https://example.com/files/dinner.pdf',
                     'https://example.com/current/images/dinner.png', 'https://example.com/menu']
    assert 'Our menu' not in text  # nav removed from extracted dish text, not discovery
    content = ''.join(f'<a href="/menu/{i}">Menu {i}</a>' for i in range(20)).encode()
    _, links = extract_html(content, 'https://example.com/')
    assert len(links) == 8
    assert len(set(links)) == 8


def test_decoding_and_character_budget_are_explicit():
    from backend.web_documents import extract_html
    text, _ = extract_html(b'<meta charset="windows-1252"><p>Cr\xe8me br\xfbl\xe9e $8</p>', 'https://example.com')
    assert text == 'Crème brûlée $8'
    assert len(extract_html(b'a' * 60000, 'https://example.com')[0]) == 60000
    assert extract_html(b' ' * 60001, 'https://example.com')[0] == ''
    for content in [b'a' * 60001, '<p>Menu</p>'.encode('utf-16') * 14000]:
        with pytest.raises(HTTPException) as caught:
            extract_html(content, 'https://example.com')
        assert caught.value.status_code == 422


def test_malformed_hidden_nodes_and_null_attributes_are_resilient():
    from backend.web_documents import extract_html
    text, links = extract_html(b'''<div hidden><span>Wrong $1</div><p aria-hidden>Soup &euro;8
    <p style>Tea $3</p><div aria-hidden="true"><div>Wrong $2</div></div>
    <a href="/menu" style="visibility:hidden">Hidden menu</a><p>Visible $4</p>''', 'https://example.com')
    assert 'Wrong' not in text
    assert 'Soup €8' in text
    assert 'Tea $3' in text
    assert 'Visible $4' in text
    assert links == []


def test_adjacent_inline_dish_price_cells_do_not_merge():
    from backend.web_documents import extract_html
    text, _ = extract_html(b'<div><span>Fish</span><span>$18</span></div><table><tr><td>Soup</td><td>$9</td></tr><tr><td>Tea</td><td>$3</td></tr></table>', 'https://example.com')
    assert text.splitlines() == ['Fish $18', 'Soup $9', 'Tea $3']


def test_visible_menu_text_preserves_lines_and_entities():
    from backend.web_documents import extract_html
    text, links = extract_html(b'''<html><head><title>Not a dish</title><style>.x{}</style></head>
    <nav>Home Login</nav><main><h1>Dinner &amp; drinks</h1>
    <div><span>Fish &amp; chips</span> <span>$18</span></div>
    <p>Soup<br>$9</p><script>invent menu</script><template>Fake $1</template>
    <div hidden><div>Hidden $2</div></div><p aria-hidden="true">Secret</p>
    <div style="display: none"><span>Invisible</span></div><p>Tea $3</p></main>
    <footer>Copyright</footer></html>''', 'https://example.com/dinner')
    assert text.splitlines() == ['Dinner & drinks', 'Fish & chips $18', 'Soup', '$9', 'Tea $3']
    assert links == []


def test_html_limit_applies_to_visible_menu_not_inert_assets():
    from backend.web_documents import extract_html
    html=b'<html><head><script>'+b'x'*100000+b'</script><style>'+b'x'*100000+b'</style></head><body><h1>Sample Cafe</h1><p>Rice bowl USD 12.00</p></body></html>'
    text,links=extract_html(html,'https://restaurant.example/menu')
    assert 'Rice bowl USD 12.00' in text
    assert len(text)<100 and links==[]


def test_untrusted_html_nesting_is_bounded_before_end_tag_scans():
    from backend.web_documents import extract_html
    with pytest.raises(HTTPException):
        extract_html(b'<div>'*300+b'<p>Rice bowl 12</p>'+b'</div>'*300,'https://example.com/menu')


def test_untrusted_html_tag_count_is_bounded_even_for_empty_nodes():
    from backend.web_documents import extract_html
    with pytest.raises(HTTPException):
        extract_html(b'<br>'*40000,'https://example.com/menu')


@pytest.mark.parametrize('tag', [b'</unknown>', b'<span/>', b'<br/>'])
def test_untrusted_html_all_tag_forms_share_a_token_budget(tag):
    from backend.web_documents import extract_html
    assert extract_html(tag * 30000, 'https://example.com/menu') == ('', [])
    with pytest.raises(HTTPException) as caught:
        extract_html(tag * 30001, 'https://example.com/menu')
    assert caught.value.status_code == 422
    assert caught.value.detail == 'Website HTML document is too complex.'


def test_normal_html_nesting_at_depth_limit_preserves_menu_and_links():
    from backend.web_documents import extract_html
    content = b'<div>' * 127 + b'<a href="/menu">Rice bowl $12 menu</a>' + b'</div>' * 127
    assert extract_html(content, 'https://example.com/menu') == (
        'Rice bowl $12 menu', ['https://example.com/menu'])
