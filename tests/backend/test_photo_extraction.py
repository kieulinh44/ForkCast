import json
import httpx
from backend.check_endpoints import red_png
from backend.config import Settings, Service
from backend.pipeline import extract_photo_facts


def test_large_photo_response_is_capped_with_a_warning(tmp_path):
    items = [{'name': f'Dish {index}', 'description': 'Visible description', 'price': index + 1, 'price_note': ''} for index in range(67)]
    def respond(request):
        return httpx.Response(200, json={'model': 'vision-test', 'choices': [
            {'finish_reason': 'stop', 'message': {'content': json.dumps({'restaurant_name': 'Two Hands', 'currency': None, 'items': items})}}
        ]})
    menu = extract_photo_facts(
        Settings(db_path=tmp_path / 'photo.db', vision=Service('https://example.invalid/v1', 'key', 'vision-test')),
        red_png(), transport=httpx.MockTransport(respond),
    )
    assert menu['restaurant_name'] == 'Two Hands'
    assert len(menu['items']) == 40
    assert menu['extracted_item_count'] == 67
    assert menu['items'][0]['price'] == 1
    assert menu['items'][-1]['price'] == 40
