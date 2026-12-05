"""Authored loot and the party's separately recorded discoveries."""
import json
import math
import re
from decimal import ROUND_FLOOR, Decimal

RESOURCE = 'treasureItems'
EVENT = 'loot_reveal'
# Pilot-only audit of reveal metadata the runtime refused. Kept out of public snapshots.
REJECTION_EVENT = 'loot_rejections'
# Waterdeep house rules, confirmed by the owner. They deliberately differ from the 2024 book.
# Permanent items are priced by rarity. Consumables cost half of these amounts, and the party
# resells any item for half of its value. Artifacts have no standard value.
VALUES = {'common': 80, 'uncommon': 400, 'rare': 2000, 'very rare': 8000, 'legendary': 30000}
UNPRICED_RARITIES = ('artifact',)
REWARD_TYPES = ('permanent', 'consumable')
IDENTIFY_METHODS = ('identify', 'shortRest')
SECRET_METHODS = (*IDENTIFY_METHODS, 'attunement', 'event')
ID = re.compile(r'[A-Za-z0-9_-]{1,80}\Z')
MAGIC_BONUS = re.compile(r'\+\s*\d+\b')
GATED_LABELS = r'cursed?|sentience|personality|secrets?|hidden propert(?:y|ies)'
# A gated section label starts a line or a sentence: "Curse:", "Curse.", "*Curse.*", "Cursed —".
GATED_LABEL = re.compile(rf'(?:^|(?<=[.!?]))[ \t]*(?P<label>{GATED_LABELS})[ \t]*(?:[.:;]|[—–]|-(?=\s))[ \t]*',
                         re.IGNORECASE | re.MULTILINE)
CURSE_WORD = re.compile(r'\bcursed?\b', re.IGNORECASE)
GATED_WORD = re.compile(rf'\b(?:{GATED_LABELS}|sentient)\b', re.IGNORECASE)
REMOVE_CURSE = re.compile(r'\bremove[ \t]+curse\b', re.IGNORECASE)
SENTENCE = re.compile(r'(?<=[.!?;])\s+|\n+')
METHOD_NAMES = {'identify': re.compile(r'\bidentify\b', re.I), 'shortRest': re.compile(r'\bshort rests?\b', re.I)}
NEGATION = re.compile(r"\b(?:not|never|no|nothing|neither|nor|fails?|cannot|can't|doesn't|don't|won't|without)\b",
                      re.IGNORECASE)
REVEALS = re.compile(r'\b(?:reveals?|discloses?|exposes?|learns?|shows?)\b', re.IGNORECASE)
ATTUNEMENT_WORD = re.compile(r'\battun', re.IGNORECASE)
START = re.compile(r'^[ \t]*(?P<fence>```|~~~)tableforge-item-reveals[ \t]*(?:\r?\n|$)',
                   re.MULTILINE | re.IGNORECASE)
LOOT_CONTROL = re.compile(r'^[ \t]*(?:```|~~~)[ \t]*tableforge-item(?:-[a-z]*)?', re.I | re.M)
# Leak check vocabulary. Stop words carry no meaning; common narration words are too ordinary to
# identify a hidden property on their own.
STOP_WORDS = frozenset('''a an the and or of to in on at by for with from as is are was were be been being it its
this that these those you your yours their they them he she his her we our us can cannot could not no into onto
than then when while until after before each any all one two three has have had does did do will would should
may might must also only if so but nor such there here which who whom what how'''.split())
COMMON_WORDS = frozenset('''dark light end ends ended leave leaves left mark marks marked try tries tried trying
example broken break breaks hand hands time times turn turns take takes taken make makes made see sees seen look
looks feel feels felt item items creature creatures within feet foot round rounds action actions bonus minute
minutes hour hours point points roll rolls check checks once still again away back down over under more less
like just even well long short first last next same other another something nothing someone anyone use uses
used using'''.split())
# A sentence leaks gated text when it shares this many distinctive words with one gated sentence,
# or this share of that sentence's content words (and at least MIN_SHARED of them).
DISTINCTIVE_SHARED = 3
STRICT_DISTINCTIVE_SHARED = 1
OVERLAP_RATIO = 0.6
MIN_SHARED = 3
# Unpublished ordinary property sentences of at least this many words may not be quoted in prose.
PROPERTY_SENTENCE_WORDS = 4
INSTRUCTIONS = '''The authored treasure records are private reference. An item in a nearby area or treasure list
is not proof that it is visible, found, handled, or held. Keep found items separate from items a character takes.
Use the visible name in prose until a fuller identity is established. Do not invent value, powers, or additional loot.

Report new stages in order in a single fenced tableforge-item-reveals block before the final Location marker.
Use {"reveals":[{"itemId":"item-id","stage":"seen"}]}. The runtime publishes accepted details, so keep private
names, properties, prices, secrets, and bonus numbers out of prose and suggested replies until published. Sight gives
concrete physical features only. Handling lets the character feel magic without a check. Use seen and handled only
for what actually happens. Do not identify another instance because it matches one the party knows. A matching item
may look familiar, but describe it only as resembling the identified one until it is identified itself. Use the
recorded item numbers to distinguish otherwise identical items. Never use a consumed item again.

Resolve actual declared actions from the current IC contributions. For handling include sourceMessageId for the
acting character and accessible:true. When a character picks an item up or stows it in the shared bag, add
taken:true to that handled record, or send stage "taken" for an item already handled. The party can use a taken item
anywhere; any other item can be used only in the area where it was found. An accessible item in the shared bag can
be taken out and touched. A sighting, question, or hypothetical action is not access or a declaration. Clarify an
ambiguous actor or item before spending time or consuming anything.

For identification use stage "identified", sourceMessageId, accessible:true, and method "identify" or "shortRest".
For a completed Short Rest include attempt:{"startMinute":0,"elapsedMinutes":60,"interrupted":false,
"contactThroughout":true,"duringLongRest":false}. Count one item per participant during a completed 60-minute Short
Rest. Participants can work in parallel. For Identify include attempt:{"startMinute":0,"elapsedMinutes":1,
"interrupted":false,"contactThroughout":true,"casting":"spell","eligible":true}. Use casting:"ritual" and exactly
11 minutes for a ritual. Confirm the caster's access to the spell and its components and either a spell slot or ritual
eligibility. Use one item per casting with contact throughout. Count startMinute from the same beat timeline to
avoid overlapping castings and rests for one character. Separate Short Rest identification from Long Rest time.
Reveal nothing from an interrupted or unfinished attempt. A declared action can resolve when the fiction allows the
full time to elapse. Describe that elapsed time or interruption in the fiction. Identification does not attune or equip.
The runtime publishes the authored properties itself. You may name an item in prose once you report its accepted
identification in the same response.

Attuning takes its own Short Rest focused on that one item, never the rest used to identify something. Report it as
stage "attuned" with sourceMessageId, accessible:true, method "shortRest", and the same Short Rest attempt fields.

Players may experiment using the item's actual activation and attunement requirements. Ask for any needed player
roll or decision. Use stage "observed" with an observation string to record established, observable effects. When a
character uses up a consumable, use stage "consumed" and include the observed effect, if any, in observation. Drinking
an unknown dose can reveal observable effects without identifying every property. A deliberate taste of an ordinary
potion can reveal its properties with method "taste" on stage "identified". Tasting does not consume the dose. Use
sourceMessageId and accessible:true for observed, consumed, and taste. In combat aftermath use source:"combatOutcome"
and accessible:true for handling, observation or consumption established by the accepted human report.

Follow the authored specialRevealConditions. Gated sections such as a curse, sentience, or other secret stay
private. Ordinary identification never publishes them, and an observation must not describe them. Set
magicSensed:false on a handled reveal only if the item conceals magic on touch. When the authored trigger occurs,
report stage "exception" with sourceMessageId, accessible:true, triggerMet:true, and method "attunement" or "event".
The runtime checks the recorded state first: the item must already be handled, and a trigger that depends on
attunement needs that character's attunement recorded in an earlier response. It then publishes the authored gated
text. For legacy structured secrets use stage "secret" with secretId, method, triggerMet:true, sourceMessageId and
accessible:true.

If a definition is missing, the Pilot's Review Context lists the source gap. Describe only established facts and
never invent a mechanical result or price.'''


def text_field(value, limit):
    return isinstance(value, str) and 0 < len(value.strip()) <= limit and not any(
        ord(char) < 32 for char in value if char not in '\r\n\t')


def blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def valid_price(value):
    if type(value) not in (int, float):
        return False
    amount = Decimal(str(value))
    return amount.is_finite() and 0 <= amount <= 90_071_992_547_409 and amount.as_tuple().exponent >= -2


def unmarked(text):
    """Drop Markdown emphasis so "*Curse.*" and "**Curse:**" read as labels."""
    return re.sub(r'[*_]+', '', text)


def label_name(label):
    label = ' '.join(label.lower().split())
    return {'cursed': 'curse', 'secrets': 'secret', 'hidden properties': 'hidden property'}.get(label, label)


def mentions_curse(text):
    return isinstance(text, str) and bool(CURSE_WORD.search(REMOVE_CURSE.sub('', unmarked(text))))


def split_gated(properties):
    """Split authored rules into ordinary text and gated sections.

    A labelled section ("Curse:", "Curse.", "*Curse.*", "Cursed —") runs to the end of its line.
    An unlabelled sentence that calls the item cursed gates the rest of its line. When in doubt,
    more text stays private.
    """
    ordinary, sections = [], []
    for line in unmarked(properties).splitlines():
        match = GATED_LABEL.search(line)
        if match:
            before, gated = line[:match.start()], line[match.end():]
            ordinary.append(before.rstrip())
            if gated.strip():
                sections.append((label_name(match['label']), gated.strip()))
            continue
        parts = re.split(r'(?<=[.!?])\s+', line)
        cursed = next((index for index, part in enumerate(parts) if mentions_curse(part)), None)
        if cursed is None:
            ordinary.append(line)
            continue
        ordinary.append(' '.join(parts[:cursed]))
        sections.append(('curse', ' '.join(parts[cursed:]).strip()))
    text = '\n'.join(part for part in ordinary if part.strip())
    return text.strip(), sections


def condition_methods(conditions):
    """Read which identification methods an authored condition allows or excludes.

    A clause that names a method, says it reveals, and names a gated section (a curse, sentience,
    a secret) opens that section to the method. A clause that names a method with a negation and no
    gated section excludes ordinary identification by that method. Anything else changes nothing,
    so gated text stays private unless the author explicitly opens it.
    """
    allows, excludes = set(), set()
    if not isinstance(conditions, str):
        return allows, excludes
    for clause in re.split(r'(?<=[.!?;])\s+|,\s*(?:and|but)\s+|\s+but\s+', conditions):
        methods = {name for name, pattern in METHOD_NAMES.items() if pattern.search(clause)}
        if not methods:
            continue
        gated = GATED_WORD.search(REMOVE_CURSE.sub('', clause))
        if gated and REVEALS.search(clause) and not NEGATION.search(clause):
            allows |= methods
        elif not gated and NEGATION.search(clause):
            excludes |= methods
    return allows, excludes


def content_words(text):
    words = []
    for word in re.findall(r'[a-z0-9]+', text.casefold()):
        if len(word) < 3 or word in STOP_WORDS or word in COMMON_WORDS:
            continue
        for suffix in ('ing', 'ed', 'es', 'er', 's'):
            if word.endswith(suffix) and len(word) - len(suffix) >= 4:
                word = word[:-len(suffix)]
                break
        if word not in COMMON_WORDS:
            words.append(word)
    return set(words)


def sentences(text):
    return [part for part in SENTENCE.split(text or '') if part.strip()]


def name_hidden(name, public, gated):
    """Keep a true name private when it names a gated property, e.g. "Armor of Vulnerability"."""
    private = content_words(' '.join(gated))
    return bool((content_words(name) - content_words(public)) & private)


def catalog_item(record, room_number, index):
    base = record.get('concreteBaseForm')
    form = ' '.join(MAGIC_BONUS.sub('', base).split()) if text_field(base, 1000) else ''
    # Some catalog forms name the contents, e.g. "Vial of fire-resistance potion".
    form = re.sub(r'\b(vial|bottle|flask) of .+\bpotion$', r'\1 of liquid', form, flags=re.I)
    rarity = record.get('rarity')
    rarity = rarity.strip().lower() if isinstance(rarity, str) else ''
    category, reward = record.get('category'), record.get('rewardType')
    attunement = record.get('attunement')
    required = attunement.get('required') if isinstance(attunement, dict) else None
    prerequisite = attunement.get('prerequisite') if isinstance(attunement, dict) else None
    prerequisite = None if blank(prerequisite) else prerequisite
    conditions = record.get('specialRevealConditions')
    conditions = None if blank(conditions) else conditions
    properties = record.get('rulesText')
    ordinary, sections = split_gated(properties) if isinstance(properties, str) else ('', [])
    synthesized = False
    reason = None
    if conditions is None and sections:
        synthesized = True
        conditions = ('Ordinary identification does not reveal the gated sections. Disclose them only when their '
                      'effects become evident in play.')
    elif conditions is None and mentions_curse(record.get('description')):
        reason = 'its description mentions a curse that rulesText does not label'
    elif conditions is not None and not sections and isinstance(properties, str):
        reason = 'specialRevealConditions is present but rulesText labels no gated section'
    allows, excludes = condition_methods(conditions)
    missing = reason is not None or not (
        form and text_field(category, 160) and text_field(properties, 12000)
        and (rarity in VALUES or rarity in UNPRICED_RARITIES) and reward in REWARD_TYPES and type(required) is bool
        and (prerequisite is None or (required and text_field(prerequisite, 300)))
        and (conditions is None or text_field(conditions, 3000)))
    gated = [text for _, text in sections]
    return {
        'id': f'loot-{room_number}-{index}', 'catalogId': record['id'],
        'roomNumber': room_number, 'treasureIndex': index, 'visibleName': form or 'An item',
        'visibleDescription': '', 'magical': True, 'rarity': rarity,
        'unpriced': rarity in UNPRICED_RARITIES,
        'consumable': reward == 'consumable', 'potion': isinstance(category, str) and category.strip().lower() == 'potion',
        'identifiedName': record['name'], 'properties': properties, 'ordinaryProperties': ordinary,
        'gated': gated, 'gatedLabels': sorted({label for label, _ in sections}),
        'gatedRevealMethods': sorted(allows), 'excludedMethods': sorted(excludes),
        'triggerNeedsAttunement': bool(required) and bool(gated) and (
            synthesized or bool(ATTUNEMENT_WORD.search(conditions or ''))),
        'nameHidden': bool(gated) and name_hidden(record['name'], f'{form} {ordinary}', gated),
        'requiresAttunement': required, 'attunementPrerequisite': prerequisite,
        'specialRevealConditions': conditions, 'definitionMissing': missing,
        **({'missingReason': reason} if reason else {}),
    }


def is_catalog_item(item):
    return 'concreteBaseForm' in item or type(item.get('id')) is int or 'rewardType' in item


def read_report(run_data):
    """Validate an optional run-data extension.

    Returns the items indexed by local item ID, Pilot warnings, and the room slots of ignored
    records. Only permanent and consumable LootForge records are magic rewards.
    """
    if RESOURCE not in run_data:
        return {}, [], set()
    records = run_data[RESOURCE]
    if not isinstance(records, list):
        raise ValueError('treasureItems must be a list')
    rooms = {room['roomNumber']: room for room in run_data.get('rooms') or []
             if isinstance(room, dict) and type(room.get('roomNumber')) is int}
    expected = {}
    for room_number, room in rooms.items():
        names = room.get('treasure', [])
        if not isinstance(names, list) or any(not text_field(name, 160) for name in names):
            raise ValueError(f'Area {room_number} treasure must list item names')
        expected.update({(room_number, index): name for index, name in enumerate(names)})
    items, slots, warnings, ignored = {}, set(), [], set()
    reserved = {(item.get('roomNumber'), item.get('treasureIndex')) for item in records if isinstance(item, dict)
                and type(item.get('roomNumber')) is int and type(item.get('treasureIndex')) is int}
    legacy = False

    def bind(item, name):
        room_number, index = item.get('roomNumber'), item.get('treasureIndex')
        if 'roomNumber' in item and 'treasureIndex' in item:
            return room_number, index
        matches = [(number, pos) for (number, pos), label in expected.items()
                   if (number, pos) not in slots | reserved and label.casefold() == name.casefold()
                   and ('roomNumber' not in item or number == room_number)
                   and ('treasureIndex' not in item or pos == index)]
        if not matches or len({number for number, _ in matches}) > 1:
            return None
        return matches[0]

    for item in records:
        if not isinstance(item, dict):
            raise ValueError('Each treasure item must be an object')
        item_id, room_number, index = (item.get(k) for k in ('id', 'roomNumber', 'treasureIndex'))
        if is_catalog_item(item):
            name = item.get('name')
            label = name.strip() if isinstance(name, str) and name.strip() else f'LootForge item {item_id}'
            reward = item.get('rewardType')
            if reward not in REWARD_TYPES:
                slot = bind(item, name) if isinstance(name, str) else None
                if slot in expected and slot not in slots:
                    slots.add(slot)
                    ignored.add(slot)
                shown = 'missing' if reward is None else repr(reward)[:40]
                warnings.append(f'{label[:160]}: rewardType {shown} is not a magic reward, so TableForge ignores '
                                'this LootForge record.')
                continue
            if type(item_id) is not int or item_id < 0 or not text_field(name, 160):
                raise ValueError('A LootForge item needs its catalog ID and name')
            slot = bind(item, name)
            if slot is None:
                raise ValueError(f'{name} needs an unambiguous room treasure binding')
            room_number, index = slot
            item = catalog_item(item, room_number, index)
            item_id = item['id']
        else:
            legacy = True
        if not isinstance(item_id, str) or not ID.fullmatch(item_id) or item_id in items:
            raise ValueError('Treasure item IDs must be unique and use letters, digits, hyphens or underscores')
        slot = (room_number, index)
        if type(room_number) is not int or type(index) is not int or slot not in expected or slot in slots:
            raise ValueError(f'Treasure item {item_id} must match one unique room treasure entry')
        label = f'Area {room_number}, {rooms[room_number]["treasure"][index]}'
        if 'catalogId' in item:
            items[item_id] = item
            slots.add(slot)
            continue
        if not all(text_field(item.get(key), limit) for key, limit in (
            ('visibleName', 160), ('visibleDescription', 1000), ('source', 240)
        )) or type(item.get('magical')) is not bool:
            raise ValueError(f'{label} needs a visible name, description, source and magical status')
        magic_on_sight = item.get('magicOnSight', False)
        if type(magic_on_sight) is not bool or (magic_on_sight and not item['magical']):
            raise ValueError(f'{label} has an invalid magicOnSight flag')
        price = item.get('valueGp')
        unpriced = item.get('unpriced', False)
        if type(unpriced) is not bool or (price is not None and (not valid_price(price) or unpriced)):
            raise ValueError(f'{label} has an invalid price')
        if item['magical']:
            rarity = item.get('rarity')
            if not text_field(rarity, 160) or not isinstance(item.get('consumable'), bool) or (
                price is not None or unpriced == (rarity in VALUES)
            ):
                raise ValueError(f'{label} needs a supported rarity and consumable flag, or an explicit unpriced rarity')
            if not text_field(item.get('identifiedName'), 160) or not text_field(item.get('properties'), 3000) or (
                type(item.get('requiresAttunement')) is not bool
            ):
                raise ValueError(f'{label} needs its identified name, properties and attunement requirement')
        elif price is None and not unpriced:
            raise ValueError(f'{label} needs a mundane valueGp or an explicit unpriced flag')
        secrets = item.get('secrets', [])
        if not isinstance(secrets, list) or any(not isinstance(secret, dict) or not all(
            text_field(secret.get(key), limit) for key, limit in (('id', 80), ('trigger', 800), ('description', 1800))
        ) or not ID.fullmatch(secret['id']) or not isinstance(secret.get('revealOn'), list)
            or not secret['revealOn'] or any(method not in SECRET_METHODS for method in secret['revealOn'])
            for secret in secrets):
            raise ValueError(f'{label} has invalid secret descriptions or reveal triggers')
        if len({secret['id'] for secret in secrets}) != len(secrets):
            raise ValueError(f'{label} repeats a secret ID')
        items[item_id] = item
        slots.add(slot)
    # Legacy item lists must describe every named treasure. LootForge lists may cover some or none.
    if expected.keys() - slots and legacy:
        room_number, index = min(expected.keys() - slots)
        raise ValueError(f'Area {room_number} is missing details for {rooms[room_number]["treasure"][index]}')
    return items, warnings, ignored


def read_items(run_data):
    """Validate an optional run-data extension and index it by local item ID."""
    return read_report(run_data)[0]


def missing_definitions(rooms, items, ignored=()):
    defined = {(item['roomNumber'], item['treasureIndex']) for item in items.values()
               if not item.get('definitionMissing')}
    reasons = {(item['roomNumber'], item['treasureIndex']): item['missingReason'] for item in items.values()
               if item.get('missingReason')}
    return [f'Area {room["roomNumber"]}: {", ".join(missing)}' for room in rooms
            if isinstance(room.get('treasure'), list)
            and (missing := [str(name) + (f' ({reasons[(room["roomNumber"], index)]})'
                                          if (room['roomNumber'], index) in reasons else '')
                            for index, name in enumerate(room['treasure'])
                            if (room['roomNumber'], index) not in defined
                            and (room['roomNumber'], index) not in ignored])]


def history(events):
    for event in events:
        if event['kind'] == EVENT:
            payload = json.loads(event['body'])
            for reveal in payload['reveals']:
                yield reveal, payload.get('messageId')


def published(events):
    facts = {}
    for reveal, _ in history(events):
        facts.setdefault(reveal['itemId'], {})[reveal['key']] = reveal['text']
    return facts


def recorded(events):
    """The small amount of state reveals depend on, per item: who attuned, and Short Rest claims."""
    attuned, rests = {}, set()
    for reveal, _ in history(events):
        if reveal.get('attunedBy'):
            attuned[reveal['itemId']] = reveal['attunedBy']
        if rest := reveal.get('rest'):
            rests.add((rest.get('playerId'), rest.get('messageId')))
    return attuned, rests


def journal(events):
    rows = {}
    for reveal, message_id in history(events):
        row = rows.setdefault(reveal['itemId'], {
            'id': reveal['itemId'], 'number': reveal.get('number'), 'details': [], 'status': 'Seen',
        })
        row['details'].append({'text': reveal['text'], 'messageId': message_id})
        if reveal['key'] in ('handled', 'identified', 'attuned', 'consumed'):
            row['status'] = reveal['key'].title()
    return list(rows.values())


def public_context(events):
    return [{'number': row['number'], 'status': row['status'],
             'facts': [entry['text'] for entry in row['details']]} for row in journal(events)]


def has_private_details(items, learned):
    for item in items:
        known = learned.get(item['id'], {})
        stage = 'identified' if item['magical'] else 'handled'
        if stage not in known or item.get('specialRevealConditions') or any(
            'secret-' + secret['id'] not in known for secret in item.get('secrets', [])
        ):
            return True
    return False


def extract(text):
    start = START.search(text)
    if not start:
        if LOOT_CONTROL.search(text):
            raise ValueError('The AI-DM returned unfinished loot reveal metadata. Retry the beat.')
        return text, []
    end = re.compile(r'^[ \t]*' + start['fence'] + r'[ \t]*\r?$', re.MULTILINE).search(text, start.end())
    if not end:
        raise ValueError('The AI-DM returned unfinished loot reveal metadata. Retry the beat.')
    rest = text[end.end():]
    if LOOT_CONTROL.search(rest) or LOOT_CONTROL.search(text[:start.start()]):
        raise ValueError('The AI-DM returned more than one loot reveal block. Retry the beat.')
    try:
        records = json.loads(text[start.end():end.start()])['reveals']
        if isinstance(records, list) and len(records) <= 100:
            return text[:start.start()].rstrip() + '\n' + rest.lstrip(), records
    except (KeyError, ValueError, TypeError):
        pass
    raise ValueError('The AI-DM returned invalid loot reveal metadata. Retry the beat.')


def table_value(item):
    if item.get('unpriced') or item.get('rarity') in UNPRICED_RARITIES:
        return None
    if item['magical']:
        return Decimal(VALUES[item['rarity']]) / (2 if item['consumable'] else 1)
    return Decimal(str(item['valueGp']))


def resale_value(amount):
    """Half the value, rounded down to a whole copper piece."""
    return (amount / 2).quantize(Decimal('0.01'), rounding=ROUND_FLOOR)


def price_text(item):
    amount = table_value(item)
    if amount is None:
        return 'No standard value is listed.'
    return f'Table value {amount.normalize():,f} gp. Sale value {resale_value(amount).normalize():,f} gp.'


def attempt_window(record, method=None):
    attempt = record.get('attempt')
    method = method or record.get('method')
    if not isinstance(attempt, dict) or attempt.get('interrupted') is not False or (
        attempt.get('contactThroughout') is not True
    ):
        return None, 'the attempt was interrupted, unfinished, or lacked contact throughout'
    start, elapsed = attempt.get('startMinute'), attempt.get('elapsedMinutes')
    if type(start) is not int or type(elapsed) is not int or start < 0:
        return None, 'the attempt needs whole-minute startMinute and elapsedMinutes'
    if method == 'shortRest':
        if elapsed < 60:
            return None, 'a Short Rest needs at least 60 minutes'
        if attempt.get('duringLongRest') is not False:
            return None, 'a Short Rest needs duringLongRest:false'
    else:
        required = {'spell': 1, 'ritual': 11}.get(str(attempt.get('casting')))
        if required is None:
            return None, 'Identify needs casting "spell" or "ritual"'
        if elapsed != required:
            return None, f'Identify cast as a {attempt.get("casting")} takes exactly {required} minute' + (
                's' if required > 1 else '')
        if attempt.get('eligible') is not True:
            return None, 'the caster was not confirmed eligible to cast Identify'
    return (start, start + elapsed), None


def words(text):
    return ' ' + ' '.join(re.findall(r'\w+', text.casefold())) + ' '


def gated_text(item, known):
    """Authored hidden text for an item that the party has not yet learned."""
    texts = [secret['description'] for secret in item.get('secrets', [])
             if 'secret-' + secret['id'] not in known]
    if 'gated' not in known and not item.get('definitionMissing'):
        texts += item.get('gated', [])
    return texts


def leaks(text, item, known, strict=False):
    """Does text restate a hidden sentence of this item, even reworded?

    Each sentence of text is compared with each gated sentence. It leaks when it shares
    DISTINCTIVE_SHARED distinctive words (gated words that are not common narration words and do not
    appear in the item's public description or ordinary properties), or at least OVERLAP_RATIO of the
    gated sentence's content words (and MIN_SHARED of them). Three specific words from one hidden
    sentence rarely meet by chance in narration, while a paraphrase usually keeps its concrete nouns
    and verbs. A strict check, for an observation about this very item, needs only
    STRICT_DISTINCTIVE_SHARED distinctive word and also refuses the word "curse" while a curse is
    hidden; a refused observation is simply left out. Pure synonyms that share no words cannot be
    caught this way.
    """
    hidden = gated_text(item, known)
    if not hidden or not isinstance(text, str):
        return False
    public = content_words(' '.join([item.get('visibleName', ''), item.get('visibleDescription', ''),
                                     item.get('ordinaryProperties', '') if item.get('gated')
                                     else item.get('properties') or '',
                                     'requires attunement attuned attune' if item.get('requiresAttunement') else '']))
    profiles = []
    for passage in hidden:
        for sentence in sentences(unmarked(passage)):
            content = content_words(sentence)
            if content:
                profiles.append((content, content - public))
    if strict and mentions_curse(text) and any(mentions_curse(passage) for passage in hidden):
        return True
    limit = STRICT_DISTINCTIVE_SHARED if strict else DISTINCTIVE_SHARED
    for sentence in sentences(unmarked(text)):
        found = content_words(sentence)
        for content, distinctive in profiles:
            shared = found & content
            if len(found & distinctive) >= limit or (
                len(shared) >= MIN_SHARED and len(shared) >= math.ceil(OVERLAP_RATIO * len(content))
            ):
                return True
    return False


def premature_disclosure(text, items, events, pending=()):
    """Does public prose reveal a name or hidden detail that is not published, even in this response?"""
    known = published(events)
    for reveal in pending:
        known.setdefault(reveal['itemId'], {})[reveal['key']] = reveal['text']
    revealed = [words(detail) for stages in known.values() for detail in stages.values()]
    public = words(text)
    for item in items:
        mine = known.get(item['id'], {})
        if leaks(text, item, mine):
            return True
        private = []
        name = item.get('identifiedName')
        if name and words(name) != words(item['visibleName']):
            private.append(name)
        properties = item.get('ordinaryProperties') if item.get('gated') else item.get('properties')
        if properties and not item.get('definitionMissing') and 'identified' not in mine:
            # Each authored sentence is private on its own, so one quoted power cannot slip through.
            # Very short sentences ("Drink it.") are too ordinary to count.
            private.append(properties)
            private += [sentence for sentence in sentences(unmarked(properties))
                        if len(words(sentence).split()) >= PROPERTY_SENTENCE_WORDS]
        if any((phrase := words(candidate)).strip() and phrase in public
               and not any(phrase in fact for fact in revealed) for candidate in private):
            return True
    return False


def identification(item, name, properties, method):
    prerequisite = item.get('attunementPrerequisite')
    required = item['requiresAttunement']
    attunement = {'required': required, **({'prerequisite': prerequisite} if prerequisite else {})}
    requirement = f'Requires attunement ({prerequisite}).' if prerequisite else 'Requires attunement.'
    identity = None if item.get('nameHidden') else item['identifiedName']
    description = name if identity is None else f'{name} is {identity}'
    value = table_value(item)
    body = f' {properties}' if properties else ''
    text = f'{description}.{body} {requirement if required else "No attunement required."} {price_text(item)}'
    return text, {'name': identity, 'properties': properties, 'attunement': attunement, 'method': method,
                  'tableValueGp': float(value) if value is not None else None,
                  'resaleValueGp': float(resale_value(value)) if value is not None else None}


def resolve(records, items, events, locations, contributions, combat_outcome=False, rejected=None):
    """Validate the AI-DM's reveal metadata against recorded state and return accepted reveals.

    Each refused record is appended to rejected, when given, with a short reason for the Pilot.
    """
    known = published(events)
    before = {item_id: set(stages) for item_id, stages in known.items()}
    attuned, rests = recorded(events)
    numbers = {row['id']: row['number'] for row in journal(events) if row['number'] is not None}
    next_number = max(numbers.values(), default=0) + 1
    reveals = []
    short_rests, identified, windows = set(), set(), []
    rejected = rejected if rejected is not None else []

    def refuse(record, reason):
        entry = {'reason': reason}
        if isinstance(record, dict):
            for key in ('itemId', 'stage', 'method', 'sourceMessageId'):
                value = record.get(key)
                if isinstance(value, (str, int)) and not isinstance(value, bool):
                    entry[key] = value if isinstance(value, int) else value[:80]
            if entry.get('itemId') in numbers:
                entry['number'] = numbers[entry['itemId']]
        rejected.append(entry)

    def rest_claim(record, actor, method):
        window, problem = attempt_window(record, method)
        if problem:
            return None, problem
        if method == 'shortRest' and actor in short_rests:
            return None, 'this character already used this Short Rest for another item'
        if method == 'shortRest' and (actor, record.get('sourceMessageId')) in rests:
            return None, 'this declaration already backed a recorded Short Rest'
        start, end = window
        if any(start < other_end and other_start < end and actor == other_actor
               for other_actor, other_start, other_end in windows):
            return None, 'it overlaps another attempt by the same character'
        return window, None

    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get('itemId'), str):
            refuse(record, 'the record is not an object with an itemId')
            continue
        item_id = record['itemId']
        item = items.get(item_id)
        previous = known.get(item_id, {})
        stage = record.get('stage')
        if not item:
            refuse(record, 'no item with this ID is in the current focus')
            continue
        if 'consumed' in previous:
            refuse(record, 'the item was already consumed')
            continue
        carried = 'taken' in previous
        present = item['roomNumber'] in locations
        if not previous and not present:
            refuse(record, 'the item is not in an area the party occupies')
            continue
        message_id = record.get('sourceMessageId')
        actor = contributions.get(message_id) if type(message_id) is int else None
        human_outcome = (combat_outcome and record.get('source') == 'combatOutcome'
                         and stage in ('handled', 'taken', 'observed', 'consumed'))
        if stage != 'seen':
            if 'seen' not in previous:
                refuse(record, 'the item has not been seen')
                continue
            if record.get('accessible') is not True:
                refuse(record, 'the record does not confirm access')
                continue
            if not (actor or human_outcome):
                refuse(record, 'it cites no current IC contribution or accepted combat report')
                continue
            if not (present or carried):
                refuse(record, 'the item was left in another area and the party has not taken it')
                continue
        number = numbers.get(item_id)
        if stage == 'seen' and 'seen' not in previous and 'catalogId' in item and number is None:
            number = numbers[item_id] = next_number
            next_number += 1
        name = item['visibleName'] + (f' (item {number})' if number is not None else '')
        method = record.get('method')
        observation = record.get('observation')
        detail = None
        properties = None
        extra = {}
        if stage == 'handled' and 'handled' in previous and record.get('taken') is True:
            # A pickup reported on an already handled item still records possession.
            stage = 'taken'
        take = stage == 'handled' and record.get('taken') is True and 'taken' not in previous
        if stage == 'seen':
            description = item['visibleDescription']
            detail = f'{name}. {description}' if description else f'{name}.'
        elif stage == 'handled':
            if item.get('specialRevealConditions') and record.get('magicSensed') is False:
                detail = f'{name}. Examined by touch.'
            elif item.get('definitionMissing') or item.get('specialRevealConditions'):
                detail = f'{name}. It feels magical.'
            elif item['magical']:
                detail = f'{name}. It feels magical. Cast Identify or focus on it while touching it for a Short Rest to learn its properties.'
            else:
                detail = f'{name}. It feels like ordinary gear. {price_text(item)}'
        elif stage == 'taken':
            if 'handled' not in previous:
                refuse(record, 'report handled with taken:true for an item not yet handled')
                continue
            detail = f'{name}. Carried by the party.'
        elif stage == 'identified':
            if 'handled' not in previous:
                refuse(record, 'the item has not been handled')
                continue
            if not item['magical']:
                refuse(record, 'ordinary gear needs no identification')
                continue
            if item.get('definitionMissing'):
                refuse(record, 'the item definition is missing or incomplete')
                continue
            if method == 'taste':
                potion = item.get('potion', item.get('identifiedName', '').lower().startswith('potion of '))
                if not potion or not item['consumable']:
                    refuse(record, 'only a potion can be identified by taste')
                    continue
            elif method in IDENTIFY_METHODS:
                if method in item.get('excludedMethods', ()):
                    refuse(record, f'the authored condition excludes {method} identification')
                    continue
                window, problem = rest_claim(record, actor, method)
                if problem:
                    refuse(record, problem)
                    continue
                windows.append((actor, *window))
                if method == 'shortRest':
                    short_rests.add(actor)
                    extra['rest'] = {'playerId': actor, 'messageId': message_id}
            else:
                refuse(record, 'identification needs method identify, shortRest, or taste')
                continue
            # Authored text only: gated sections never pass through ordinary identification.
            ordinary = item['ordinaryProperties'] if item.get('gated') else item['properties']
            detail, properties = identification(item, name, ordinary, method)
            identified.add((item_id, method, message_id))
        elif stage == 'attuned':
            if 'handled' not in previous:
                refuse(record, 'the item has not been handled')
                continue
            if item.get('requiresAttunement') is not True:
                refuse(record, 'the item does not require attunement')
                continue
            if item_id in attuned or 'attuned' in previous:
                refuse(record, 'attunement to this item is already recorded')
                continue
            if not actor:
                refuse(record, 'attunement needs a current IC contribution')
                continue
            window, problem = rest_claim(record, actor, 'shortRest')
            if problem:
                refuse(record, problem)
                continue
            windows.append((actor, *window))
            short_rests.add(actor)
            extra.update(rest={'playerId': actor, 'messageId': message_id}, attunedBy=actor)
            detail = f'{name}. Attuned.'
        elif stage == 'secret':
            if record.get('triggerMet') is not True:
                refuse(record, 'the record does not confirm the trigger')
                continue
            secret = next((s for s in item.get('secrets', []) if s['id'] == record.get('secretId')), None)
            if not secret or method not in secret['revealOn'] or (
                method in IDENTIFY_METHODS and (item_id, method, message_id) not in identified
            ):
                refuse(record, 'the authored secret does not allow this trigger')
                continue
            stage = 'secret-' + secret['id']
            detail = f'{name}. {secret["description"]}'
        elif stage == 'exception':
            if not item.get('gated') or item.get('definitionMissing'):
                refuse(record, 'the item has no authored gated section')
                continue
            if record.get('triggerMet') is not True or not actor:
                refuse(record, 'the trigger needs triggerMet:true and a current IC contribution')
                continue
            if 'handled' not in before.get(item_id, ()):
                refuse(record, 'the item was not handled in an earlier response')
                continue
            if method in IDENTIFY_METHODS:
                if method not in item.get('gatedRevealMethods', ()) or (item_id, method, message_id) not in identified:
                    refuse(record, f'the authored condition does not let {method} reveal the gated section')
                    continue
            elif method in ('attunement', 'event'):
                if (method == 'attunement' or item.get('triggerNeedsAttunement')) and attuned.get(item_id) != actor:
                    refuse(record, "the trigger needs this character's attunement recorded in an earlier response")
                    continue
            else:
                refuse(record, 'a gated trigger needs method attunement or event')
                continue
            stage = 'gated'
            detail = f'{name}. {" ".join(item["gated"])}'
        elif stage in ('observed', 'consumed'):
            if 'handled' not in previous:
                refuse(record, 'the item has not been handled')
                continue
            if item.get('definitionMissing'):
                refuse(record, 'the item definition is missing or incomplete')
                continue
            if stage == 'consumed' and not item.get('consumable'):
                refuse(record, 'only a consumable can be used up')
                continue
            if text_field(observation, 1800):
                if leaks(observation, item, previous, strict=True):
                    refuse(record, 'the observation describes a hidden property; it was left out')
                    if stage == 'observed':
                        continue
                else:
                    detail = f'{name}. {observation.strip()}'
            if stage == 'consumed':
                detail = f'{detail or name + "."} Consumed.'
        else:
            refuse(record, 'unknown stage')
            continue
        if stage == 'observed' and detail:
            if detail in previous.values():
                continue
            stage = 'observed-' + str(1 + sum(key.startswith('observed-') for key in previous))
        if not detail or stage in previous:
            # A repeated stage is already true, so it is not refused.
            continue
        known[item_id] = {**previous, stage: detail}
        reveal = {'itemId': item_id, 'key': stage, 'text': detail, **extra}
        if stage == 'seen' and number is not None:
            reveal['number'] = number
        if properties:
            reveal['identification'] = properties
        reveals.append(reveal)
        if take:
            known[item_id]['taken'] = f'{name}. Carried by the party.'
            reveals.append({'itemId': item_id, 'key': 'taken', 'text': known[item_id]['taken']})
    return reveals
