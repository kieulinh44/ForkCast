"""Strict public inputs and strict untrusted-model preference output."""
from typing import Annotated, Literal
from pydantic import Field, field_validator
from .models import StrictModel, Revision, Feedback

Identifier = Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,80}$')]

class PersonalizationVersion(StrictModel):
    state_revision: Revision
    personalization_revision: Revision

class AnalyzePreferences(PersonalizationVersion):
    apply: bool = False
    review_id: Identifier | None = None

class ReviewFields(PersonalizationVersion):
    dish: Annotated[str, Field(max_length=200)]
    restaurant_name: Annotated[str, Field(max_length=200)] = ''
    rating: Annotated[int, Field(ge=1, le=5)]
    notes: Annotated[str, Field(max_length=5000)]
    photo: Annotated[str, Field(max_length=700000)] | None = None

    @field_validator('photo')
    @classmethod
    def valid_photo(cls, value):
        return Feedback.valid_photo(value)

class CreateReview(ReviewFields):
    item_id: Identifier | None = None
    menu_revision: Revision | None = None

class PreferenceEdit(PersonalizationVersion):
    term: Annotated[str, Field(min_length=1, max_length=120)]
    polarity: Literal['like','avoid']
    status: Literal['suggested','confirmed']

class Evidence(StrictModel):
    review_id: Identifier
    quote: Annotated[str, Field(min_length=1, max_length=500)]

class Proposal(StrictModel):
    term: Annotated[str, Field(min_length=1, max_length=120)]
    polarity: Literal['like','avoid']
    evidence: Annotated[list[Evidence], Field(min_length=1, max_length=20)]

class Proposals(StrictModel):
    preferences: Annotated[list[Proposal], Field(max_length=5)]
