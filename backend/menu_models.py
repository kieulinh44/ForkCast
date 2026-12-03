"""Strict editable menu and revision-bearing workflow inputs."""
import math
import re
from typing import Annotated
from pydantic import Field, field_validator, model_validator
from .models import StrictModel, Revision


CATALOG_LIMIT = 500
EXTRACTION_BATCH_LIMIT = 40

def partial_import_warning(menu):
    """Describe only the server-validated extraction count, not the website total."""
    summary = menu.get('import_summary')
    if isinstance(summary, dict):
        if summary.get('status') == 'partial':
            return ('Partial import: some source pages or batches were unreadable, unfinished, or exceeded a safe limit. '
                    'Recommendations use only the successfully imported saved dishes; check the source for missing sections.')
        return None
    count = menu.get('extracted_item_count')
    if type(count) is int and 40 < count <= 200:
        return (f'Partial menu: only the first 40 of {count} verified extracted dishes are available. '
                'This is not guaranteed to be the total number of dishes on the website. '
                'Recommendations use only the saved dishes; check the source menu for others.')
    return None

class MenuItem(StrictModel):
    id: Annotated[str, Field(min_length=1, max_length=80, pattern=r'^[A-Za-z0-9_-]+$')] | None = None
    name: Annotated[str, Field(min_length=1, max_length=200)]
    description: Annotated[str, Field(max_length=2000)] = ''
    category: str | None = Field(default=None, max_length=120, exclude_if=lambda value: not value)
    price: float | None = None
    price_note: Annotated[str, Field(max_length=300)] = ''

    @field_validator('name')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('Name required')
        return value.strip()

    @field_validator('price', mode='before')
    @classmethod
    def valid_price(cls, value):
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or value < 0):
            raise ValueError('Invalid price')
        return value

class MenuInput(StrictModel):
    restaurant_name: Annotated[str, Field(max_length=200)] = ''
    currency: Annotated[str, Field(pattern=r'^[A-Z]{3}$')] | None = None
    items: Annotated[list[MenuItem], Field(min_length=1, max_length=CATALOG_LIMIT)]

    @model_validator(mode='after')
    def unique_ids(self):
        ids = [item.id for item in self.items if item.id is not None]
        if len(ids) != len(set(ids)):
            raise ValueError('Duplicate IDs')
        return self

class WorkflowVersion(StrictModel):
    menu_revision: Revision
    state_revision: Revision

class PutMenu(WorkflowVersion):
    menu: MenuInput
    manual_replacement: bool = False

class ExtractMenu(WorkflowVersion):
    image_data: Annotated[str | list[str], Field(max_length=30_000_000)]

    @field_validator('image_data')
    @classmethod
    def actual_image(cls,value):
        from .images import validate_image
        values = [value] if isinstance(value, str) else value
        if not values or len(values) > 6:
            raise ValueError('Up to six menu photos are supported')
        return [validate_image(item) for item in values] if isinstance(value, list) else validate_image(value)

class UploadMenu(WorkflowVersion):
    filename: Annotated[str, Field(min_length=1, max_length=255)]
    file_data: Annotated[str, Field(max_length=14_000_000)]

    @field_validator('file_data')
    @classmethod
    def valid_pdf(cls, value):
        import base64, binascii
        if not value.startswith('data:application/pdf;base64,'):
            raise ValueError('PDF required')
        try:
            data = base64.b64decode(value.split(',', 1)[1], validate=True)
        except (ValueError, binascii.Error):
            raise ValueError('Invalid PDF') from None
        if not data.startswith(b'%PDF-') or len(data) > 10 * 1024 * 1024:
            raise ValueError('Invalid PDF')
        return value

class PhotoItem(MenuItem):
    id: None = None

class PhotoMenu(MenuInput):
    items: Annotated[list[PhotoItem], Field(max_length=40)]

class ImportMenu(WorkflowVersion):
    url: Annotated[str, Field(min_length=1, max_length=2048)]

    @field_validator('url')
    @classmethod
    def valid_import_url(cls, value):
        from .models import State
        return State.valid_url(value)
