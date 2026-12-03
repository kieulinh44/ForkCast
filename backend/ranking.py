"""Deterministic conflict filters and server-composed, menu-sourced results.

These conservative common-term mappings are NOT a complete allergy/diet check.
"""
from decimal import Decimal, InvalidOperation
import re
from typing import Annotated, Literal
from pydantic import Field, ValidationError
from fastapi import HTTPException
from .models import StrictModel

ALLERGENS = {
    'peanut': ('peanut','groundnut'),
    'tree nut': ('almond','walnut','cashew','hazelnut','pecan','pistachio','macadamia','brazil nut','pine nut'),
    'milk': ('milk','butter','ghee','cheese','cream','yogurt','yoghurt','whey','casein','paneer'),
    'egg': ('egg','mayonnaise','mayo','aioli'),
    'wheat': ('wheat','flour','bread','breadcrumbs','pasta','couscous','seitan'),
    'soy': ('soy','soya','tofu','edamame','tempeh','miso'),
    'sesame': ('sesame','tahini'),
    'fish': ('fish','salmon','tuna','cod','anchovy','trout','haddock','sardine','tilapia'),
    'shellfish': ('shellfish','shrimp','prawn','crab','lobster','crayfish','scallop','oyster','mussel','clam'),
}
MEAT = ('chicken','beef','pork','bacon','ham','lamb','duck','turkey','veal','venison','sausage','chorizo','prosciutto','pepperoni','gelatin','lard','meat')
FISH = ALLERGENS['fish'] + ALLERGENS['shellfish']
GLUTEN = ALLERGENS['wheat'] + ('gluten','barley','rye','malt','bulgur','farro')
ALCOHOL = ('wine','beer','rum','whiskey','whisky','vodka','bourbon','brandy','alcohol')
BASE_CAUTION = 'Confirm ingredients and cross-contact with restaurant staff before ordering; menu text does not establish allergy safety.'
LIMITATION = 'Common conflict checks are incomplete. Missing ingredients, free-text restrictions, and religious compliance remain unverified; confirm with staff.'


def mentions(text, words):
    return any(re.search(r'(?<!\w)' + re.escape(word) + r'(?:s|es)?(?!\w)', text, re.I) for word in words)


def budget_value(profile):
    raw = profile.get('budget','').strip()
    if not raw:
        return None
    if not re.fullmatch(r'\d+(?:\.\d+)?', raw):
        return None
    try:
        value = Decimal(raw)
        return value if value.is_finite() and value >= 0 else None
    except InvalidOperation:
        return None


def budget_status(menu, item, profile):
    if not profile.get('budget','').strip():
        return 'not_set'
    if budget_value(profile) is None or item['price'] is None or menu['currency'] is None or menu['currency'] != profile.get('currency','USD'):
        return 'unknown'
    return 'within_budget'


def conflict_reason(item, profile):
    text = item['name'] + '\n' + item['description']
    allergies = profile.get('allergies','').lower()
    for category, aliases in ALLERGENS.items():
        triggers = (category,) + aliases
        if category == 'milk': triggers += ('dairy','lactose')
        if category == 'tree nut': triggers += ('nuts',)
        if mentions(allergies,triggers) and mentions(text,aliases):
            return 'Known allergy conflict in menu text: ' + category
    # Explicit non-major/free-text allergens still match their named ingredient.
    for token in re.findall(r'[a-z]+(?:[- ][a-z]+)?',allergies):
        if token not in {'none','no','allergy','allergies','allergic','to','and','or'} and mentions(text,(token,)):
            return 'Known allergy conflict in menu text'
    dietary = profile.get('dietary','').lower()
    if mentions(dietary,('vegan',)) and mentions(text,MEAT + FISH + ALLERGENS['milk'] + ALLERGENS['egg'] + ('honey',)):
        return 'Known vegan conflict in menu text'
    if mentions(dietary,('vegetarian',)) and mentions(text,MEAT + FISH):
        return 'Known vegetarian conflict in menu text'
    if mentions(dietary,('pescatarian','pescetarian')) and mentions(text,MEAT):
        return 'Known pescatarian conflict in menu text'
    if re.search(r'gluten[ -]?free|celiac|coeliac',dietary) and mentions(text,GLUTEN):
        return 'Known gluten restriction conflict in menu text'
    if re.search(r'(dairy|lactose)[ -]?free',dietary) and mentions(text,ALLERGENS['milk']):
        return 'Known dairy restriction conflict in menu text'
    if mentions(dietary,('halal',)) and mentions(text,('pork','bacon','ham','lard','prosciutto','pepperoni') + ALCOHOL):
        return 'Known halal requirement conflict in menu text; certification is unverified'
    if mentions(dietary,('kosher',)) and (mentions(text,('pork','bacon','ham','lard') + ALLERGENS['shellfish']) or (mentions(text,MEAT) and mentions(text,ALLERGENS['milk']))):
        return 'Known kosher requirement conflict in menu text; certification is unverified'
    dislikes = re.findall(r'[a-z]+',profile.get('dislikes','').lower())
    for term in dislikes:
        if term in {'none','no','and','or','dislike','dislikes','avoid','please','i'}:
            continue
        singular = term[:-1] if term.endswith('s') and len(term)>3 else term
        if mentions(text,(term,singular)):
            return 'Known dislike conflict in menu text'
    return None


def eligible_items(menu, profile):
    eligible, excluded = [], []
    budget = budget_value(profile)
    for item in menu['items']:
        reason = conflict_reason(item,profile)
        if not reason and budget is not None and budget_status(menu,item,profile) == 'within_budget' and Decimal(str(item['price'])) > budget:
            reason = 'Listed price exceeds saved per-dish budget in the same currency'
        if reason:
            excluded.append({'item_id':item['id'],'name':item['name'],'reason':reason})
        else:
            eligible.append(item)
    return eligible, excluded

SHORTLIST_LIMIT = 40


def learned_matches(item, state, polarity):
    """Literal menu-text matches to server-supplied, confirmed soft tastes."""
    text = item['name'] + '\n' + item['description']
    return [p for p in state.get('confirmed_preferences', [])
            if p.get('polarity') == polarity and p.get('status', 'confirmed') == 'confirmed'
            and isinstance(p.get('term'), str) and p['term'].strip()
            and mentions(text, (p['term'].strip(),))]


def _lexical_score(item, state):
    """Literal relevance only, not inference or a safety/ingredient judgment.

    Scan craving, mood, favorites and spice against saved name/description/category.
    Whole-phrase hits earn four times a token hit; name > category > description.
    Repeated query tokens do not increase their weight. No text is enriched.
    """
    normalize = lambda text: ' '.join(re.findall(r'\w+', text.casefold()))
    profile = state.get('profile', {})
    queries = [state.get('craving', ''), state.get('mood', ''),
               profile.get('favorites', ''), profile.get('spice', '')]
    phrases = {normalize(query) for query in queries if query}
    phrases.discard('')
    tokens = {token for phrase in phrases for token in phrase.split()}
    score = 0
    for field, weight in (('name', 6), ('category', 3), ('description', 2)):
        text = ' ' + normalize(item.get(field) or '') + ' '
        score += weight * sum(' ' + token + ' ' in text for token in tokens)
        score += 4 * weight * sum(' ' + phrase + ' ' in text for phrase in phrases)
    return score + 12 * len(learned_matches(item, state, 'like')) - 8 * len(learned_matches(item, state, 'avoid'))


def _spread(values):
    """Stable endpoint-first, breadth-first midpoint sampling of the whole list."""
    if len(values) <= 2:
        return list(values)
    result = [values[0], values[-1]]
    intervals = [(1, len(values) - 2)]
    while intervals:
        following = []
        for left, right in intervals:
            if left > right:
                continue
            middle = (left + right) // 2
            result.append(values[middle])
            following.extend(((left, middle - 1), (middle + 1, right)))
        intervals = following
    return result


def shortlist_items(eligible, state):
    """Retrieve from ALL eligible dishes, without truncating saved menu facts.

    Small menus preserve their order. Large menus reserve up to 20 slots for
    positive lexical scores (descending); equal scores use whole-list sampling.
    Remaining slots round-robin categories, prioritizing scores within each and
    sampling ties across their entire stored order, endpoints before midpoints.
    Category order itself is sampled the same way, so many categories cannot
    silently reduce retrieval to the first sections. No model/safety inference.
    """
    if len(eligible) <= SHORTLIST_LIMIT:
        return list(eligible)
    scored = [(item, _lexical_score(item, state)) for item in eligible]
    tiers = {}
    categories = {}
    for item, score in scored:
        tiers.setdefault(score, []).append(item)
        category = (item.get('category') or '').strip().casefold()
        categories.setdefault(category, {}).setdefault(score, []).append(item)
    selected = []
    for score in sorted(tiers, reverse=True):
        if score <= 0:
            break
        selected.extend(_spread(tiers[score])[:SHORTLIST_LIMIT // 2 - len(selected)])
        if len(selected) == SHORTLIST_LIMIT // 2:
            break
    seen = {item['id'] for item in selected}
    queues = []
    for category in _spread(list(categories)):
        groups = categories[category]
        queue = [item for score in sorted(groups, reverse=True)
                 for item in _spread(groups[score]) if item['id'] not in seen]
        queues.append(iter(queue))
    while len(selected) < SHORTLIST_LIMIT:
        added = False
        for queue in queues:
            item = next(queue, None)
            if item is not None:
                selected.append(item)
                added = True
                if len(selected) == SHORTLIST_LIMIT:
                    break
        if not added:
            break
    return selected


class Selection(StrictModel):
    item_id: Annotated[str, Field(min_length=1,max_length=80)]
    evidence: Annotated[str, Field(min_length=1,max_length=2000)]
    match_tags: Annotated[list[Literal['craving','favorites','spice','learned']], Field(max_length=4)] = []

class Selections(StrictModel):
    selections: Annotated[list[Selection], Field(max_length=3)]


def allowed_match_tags(item, state):
    """Use the same per-dish tag permissions for prompting and validation."""
    profile = state.get('profile', {})
    tags = ['craving'] if state.get('craving', '').strip() or state.get('mood', '').strip() else []
    tags.extend(tag for tag in ('favorites', 'spice') if profile.get(tag, '').strip())
    if learned_matches(item, state, 'like'):
        tags.append('learned')
    return tags


def build_recommendations(menu, state, selected, excluded, *, shortlist_ids=None):
    try:
        parsed = Selections.model_validate(selected)
        ids = [entry.item_id for entry in parsed.selections]
        if len(ids) != len(set(ids)):
            raise ValueError('Duplicate IDs')
        allowed, _ = eligible_items(menu,state.get('profile',{}))
        # Pipeline passes the exact IDs sent upstream, including an empty set.
        # Direct callers use the same deterministic retrieval contract.
        if shortlist_ids is None:
            shortlist_ids = {item['id'] for item in shortlist_items(allowed, state)}
        by_id = {item['id']:item for item in allowed if item['id'] in shortlist_ids}
        result = []
        profile = state.get('profile',{})
        for entry in parsed.selections:
            item = by_id[entry.item_id]
            if not entry.evidence.strip() or not (entry.evidence in item['name'] or entry.evidence in item['description']):
                raise ValueError('Evidence mismatch')
            if len(entry.match_tags) != len(set(entry.match_tags)):
                raise ValueError('Duplicate tags')
            if not set(entry.match_tags).issubset(allowed_match_tags(item, state)):
                raise ValueError('Unsupported context tag')
            reason = 'Menu evidence: “' + entry.evidence + '”.'
            phrases = {'craving':'saved craving','favorites':'saved favorites','spice':'saved spice preference','learned':'confirmed learned taste preferences'}
            if entry.match_tags:
                reason += ' Ranked for your ' + ', '.join(phrases[tag] for tag in entry.match_tags) + '.'
            cautions = [BASE_CAUTION]
            for preference in learned_matches(item, state, 'avoid'):
                cautions.append('Menu text mentions your confirmed avoid term “' + preference['term'] + '”; this is a soft taste preference, not a safety rule.')
            status = budget_status(menu,item,profile)
            if status == 'unknown':
                cautions.append('Budget cannot be verified: price, currency, or saved budget is unknown or currencies differ; no currency conversion is performed.')
            if item['price'] is None:
                cautions.append('Listed price is unknown; confirm with staff.')
            if menu['currency'] is None:
                cautions.append('Menu currency is unknown; confirm with staff.')
            if item.get('price_note'):
                cautions.append('Menu price note: ' + item['price_note'])
            result.append({'item_id':item['id'],'name':item['name'],'description':item['description'],'price':item['price'],'currency':menu['currency'],'reason':reason,'evidence':entry.evidence,'budget_status':status,'cautions':cautions})
        return {'items':result,'message':'' if result else 'No matching dishes were selected from the reviewed menu. No substitutes were invented.','excluded':excluded,'warnings':[LIMITATION]}
    except (ValidationError, ValueError, KeyError, TypeError):
        raise HTTPException(502,'AI service returned an invalid selection') from None
