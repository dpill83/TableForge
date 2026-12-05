"""Authored loot and the party's separately recorded discoveries."""
import json
import re
from decimal import Decimal

RESOURCE = 'treasureItems'
EVENT = 'loot_reveal'
VALUES = {'common': 80, 'uncommon': 400, 'rare': 2000, 'very rare': 8000, 'legendary': 30000, 'artifact': 50000}
IDENTIFY_METHODS = ('identify', 'shortRest')
SECRET_METHODS = (*IDENTIFY_METHODS, 'attunement', 'event')
ID = re.compile(r'[A-Za-z0-9_-]{1,80}\Z')
MAGIC_BONUS = re.compile(r'\+\s*\d+\b')
SECRET_SECTION = re.compile(r'^\s*(curse|sentience|personality|secret|hidden property)\s*[.:—-]\s*(.+)', re.I)
START = re.compile(r'^[ \t]*(?P<fence>```|~~~)tableforge-item-reveals[ \t]*(?:\r?\n|$)',
                   re.MULTILINE | re.IGNORECASE)
LOOT_CONTROL = re.compile(r'^[ \t]*(?:```|~~~)[ \t]*tableforge-item(?:-[a-z]*)?', re.I | re.M)
INSTRUCTIONS = '''The authored treasure records are private reference. An item in a nearby area or treasure list
is not proof that it is visible, found, handled, or held. Keep found items separate from items a character takes.
Use the visible name in prose until a fuller identity is established. Do not invent value, powers, or additional loot.

Report new stages in order in a single fenced tableforge-item-reveals block before the final Location marker.
Use {"reveals":[{"itemId":"item-id","stage":"seen"}]}. The runtime publishes accepted details, so keep private
names, properties, prices, secrets, and bonus numbers out of prose and suggested replies until published. Sight gives
concrete physical features only. Handling lets the character feel magic without a check. Use seen and handled only
for what actually happens. Do not identify another instance because it matches one the party knows. Use the recorded
item numbers to distinguish otherwise identical items. Never use a consumed item again.

Resolve actual declared actions from the current IC contributions. For handling include sourceMessageId for the
acting character and accessible:true. An accessible item in the shared bag can be taken out and touched. A sighting,
question, or hypothetical action is not access or a declaration. Clarify an ambiguous actor or item before spending
time or consuming anything.

For identification use stage "identified", sourceMessageId, accessible:true, and method "identify" or "shortRest".
For a completed Short Rest include attempt:{"startMinute":0,"elapsedMinutes":60,"interrupted":false,
"contactThroughout":true,"duringLongRest":false}. Count one item per participant during a completed 60-minute Short
Rest. Participants can work in parallel. For Identify include attempt:{"startMinute":0,"elapsedMinutes":1,
"interrupted":false,"contactThroughout":true,"casting":"spell","eligible":true}. Use casting:"ritual" and 11 minutes
for a ritual. Confirm the caster's access to the spell and its components and either a spell slot or ritual
eligibility. Use one item per casting with contact throughout. Count startMinute from the same beat timeline to
avoid overlapping castings and rests for one character. Separate Short Rest identification from Long Rest time.
Reveal nothing from an interrupted or unfinished attempt. A declared action can resolve when the fiction allows the
full time to elapse. Describe that elapsed time or interruption in the fiction. Identification does not attune or equip.

Players may experiment using the item's actual activation and attunement requirements. Ask for any needed player
roll or decision. Use stage "observed" with an observation string to record established, observable effects. When a
character uses up a consumable, use stage "consumed" and include the observed effect, if any, in observation. Drinking
an unknown dose can reveal observable effects without identifying every property. A deliberate taste of an ordinary
potion can reveal its properties with method "taste" on stage "identified". Tasting does not consume the dose. Use
sourceMessageId and accessible:true for observed, consumed, and taste. In combat aftermath use source:"combatOutcome"
and accessible:true for handling, observation or consumption established by the accepted human report.

Follow the authored specialRevealConditions. The runtime keeps the raw rules and name private when this field is
present. Set magicSensed:false on a handled reveal only if the item conceals magic on touch. For ordinary identification
use stage "identified" with conditionMet:true and learned containing only the properties allowed by this method. Use
complete:true only if ordinary identification is complete, even when another secret stays gated. Omit identification
for an excluded method. Use stage "exception" with learned and triggerMet:true after the authored trigger occurs. Give
sourceMessageId, accessible:true, and method "event", "attunement", or the method of an accepted identification of the
same item in this narration. Include a gated detail in learned only after its specific trigger. For legacy structured
secrets use stage "secret" with secretId, method, triggerMet:true, sourceMessageId and accessible:true.

If a definition is missing, the Pilot's Review Context lists the source gap. Describe only established facts and
never invent a mechanical result or price.'''


def text_field(value, limit):
    return isinstance(value, str) and 0 < len(value.strip()) <= limit and not any(
        ord(char) < 32 for char in value if char not in '\r\n\t')


def valid_price(value):
    if type(value) not in (int, float):
        return False
    amount = Decimal(str(value))
    return amount.is_finite() and 0 <= amount <= 90_071_992_547_409 and amount.as_tuple().exponent >= -2


def secret_sections(properties):
    for part in re.split(r'\n|(?<=[.!?])\s+', properties.replace('*', '')):
        if match := SECRET_SECTION.match(part):
            yield match[1].lower(), match[2]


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
    conditions = record.get('specialRevealConditions')
    properties = record.get('rulesText')
    if conditions in (None, '') and isinstance(properties, str) and any(
        section == 'curse' for section, _ in secret_sections(properties)
    ):
        conditions = ('Ordinary identification does not reveal the curse. Disclose it only when its effects '
                      'become evident in play.')
    missing = not (form and text_field(category, 160) and text_field(properties, 12000)
                   and rarity in VALUES and reward in ('permanent', 'consumable') and type(required) is bool
                   and (prerequisite is None or (required and text_field(prerequisite, 300)))
                   and (conditions in (None, '') or text_field(conditions, 3000)))
    return {
        'id': f'loot-{room_number}-{index}', 'catalogId': record['id'],
        'roomNumber': room_number, 'treasureIndex': index, 'visibleName': form or 'An item',
        'visibleDescription': '', 'magical': True, 'rarity': rarity,
        'consumable': reward == 'consumable', 'potion': isinstance(category, str) and category.strip().lower() == 'potion',
        'identifiedName': record['name'], 'properties': properties, 'requiresAttunement': required,
        'attunementPrerequisite': prerequisite, 'specialRevealConditions': conditions,
        'definitionMissing': missing,
    }


def is_catalog_item(item):
    return 'concreteBaseForm' in item or type(item.get('id')) is int or 'rewardType' in item


def read_items(run_data):
    """Validate an optional run-data extension and index it by local item ID."""
    if RESOURCE not in run_data:
        return {}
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
    items, slots = {}, set()
    reserved = {(item.get('roomNumber'), item.get('treasureIndex')) for item in records if isinstance(item, dict)
                and type(item.get('roomNumber')) is int and type(item.get('treasureIndex')) is int}
    catalog = False
    for item in records:
        if not isinstance(item, dict):
            raise ValueError('Each treasure item must be an object')
        item_id, room_number, index = (item.get(k) for k in ('id', 'roomNumber', 'treasureIndex'))
        if is_catalog_item(item):
            catalog = True
            name = item.get('name')
            if type(item_id) is not int or item_id < 0 or not text_field(name, 160):
                raise ValueError('A LootForge item needs its catalog ID and name')
            if 'roomNumber' not in item or 'treasureIndex' not in item:
                matches = [(number, pos) for (number, pos), label in expected.items()
                           if (number, pos) not in slots | reserved and label.casefold() == name.casefold()
                           and ('roomNumber' not in item or number == room_number)
                           and ('treasureIndex' not in item or pos == index)]
                if not matches or (len({number for number, _ in matches}) > 1):
                    raise ValueError(f'{name} needs an unambiguous room treasure binding')
                room_number, index = matches[0]
            item = catalog_item(item, room_number, index)
            item_id = item['id']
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
                price is not None or unpriced == (rarity in (VALUES.keys() - {'artifact'}))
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
    if expected.keys() - slots and not catalog:
        room_number, index = min(expected.keys() - slots)
        raise ValueError(f'Area {room_number} is missing details for {rooms[room_number]["treasure"][index]}')
    return items


def missing_definitions(rooms, items):
    defined = {(item['roomNumber'], item['treasureIndex']) for item in items.values()
               if not item.get('definitionMissing')}
    return [f'Area {room["roomNumber"]}: {", ".join(missing)}' for room in rooms
            if isinstance(room.get('treasure'), list)
            and (missing := [str(name) for index, name in enumerate(room['treasure'])
                            if (room['roomNumber'], index) not in defined])]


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


def journal(events):
    rows = {}
    for reveal, message_id in history(events):
        row = rows.setdefault(reveal['itemId'], {
            'id': reveal['itemId'], 'number': reveal.get('number'), 'details': [], 'status': 'Seen',
        })
        row['details'].append({'text': reveal['text'], 'messageId': message_id})
        if reveal['key'] in ('handled', 'identified', 'consumed'):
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
    if item.get('unpriced'):
        return None
    if item['magical']:
        return Decimal(VALUES[item['rarity']]) / (2 if item['consumable'] else 1)
    return Decimal(str(item['valueGp']))


def price_text(item):
    amount = table_value(item)
    if amount is None:
        return 'No standard value is listed.'
    return f'Table value {amount.normalize():,f} gp. Sale value {(amount / 2).normalize():,f} gp.'


def attempt_window(record):
    attempt = record.get('attempt')
    if not isinstance(attempt, dict) or attempt.get('interrupted') is not False or (
        attempt.get('contactThroughout') is not True
    ):
        return None
    start, elapsed = attempt.get('startMinute'), attempt.get('elapsedMinutes')
    if type(start) is not int or type(elapsed) is not int or start < 0:
        return None
    if record['method'] == 'shortRest':
        if elapsed < 60 or attempt.get('duringLongRest') is not False:
            return None
    else:
        required = {'spell': 1, 'ritual': 11}.get(str(attempt.get('casting')))
        if elapsed != required or attempt.get('eligible') is not True:
            return None
    return start, start + elapsed


def words(text):
    return ' ' + ' '.join(re.findall(r'\w+', text.casefold())) + ' '


def hidden_details(item):
    for secret in item.get('secrets', []):
        description = secret['description']
        yield description
        if match := SECRET_SECTION.match(description):
            yield match[2]
    if item.get('specialRevealConditions') and not item.get('definitionMissing'):
        yield item['specialRevealConditions']
        yield from (description for _, description in secret_sections(item['properties']))


def disclose(text, candidates, known):
    public = words(text)
    already_known = [words(detail) for detail in known]
    return any((phrase := words(candidate)).strip() and phrase in public
               and not any(phrase in fact for fact in already_known) for candidate in candidates)


def premature_disclosure(text, items, events):
    known = published(events)
    revealed = [detail for stages in known.values() for detail in stages.values()]
    for item in items:
        private = list(hidden_details(item))
        name = item.get('identifiedName')
        if name and words(name) != words(item['visibleName']):
            private.append(name)
        properties = item.get('properties')
        if properties and not item.get('definitionMissing'):
            private.append(properties)
        if disclose(text, private, revealed):
            return True
    return False


def identification(item, name, properties, method):
    prerequisite = item.get('attunementPrerequisite')
    required = item['requiresAttunement']
    attunement = {'required': required, **({'prerequisite': prerequisite} if prerequisite else {})}
    requirement = f'Requires attunement ({prerequisite}).' if prerequisite else 'Requires attunement.'
    identity = None if item.get('specialRevealConditions') else item['identifiedName']
    description = name if identity is None else f'{name} is {identity}'
    value = table_value(item)
    text = f'{description}. {properties} {requirement if required else "No attunement required."} {price_text(item)}'
    return text, {'name': identity, 'properties': properties, 'attunement': attunement, 'method': method,
                  'tableValueGp': float(value) if value is not None else None,
                  'resaleValueGp': float(value / 2) if value is not None else None}


def resolve(records, items, events, locations, contributions, combat_outcome=False):
    known = published(events)
    numbers = {row['id']: row['number'] for row in journal(events) if row['number'] is not None}
    next_number = max(numbers.values(), default=0) + 1
    reveals = []
    short_rests, identified, windows = set(), set(), []
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get('itemId'), str):
            continue
        item_id = record['itemId']
        item = items.get(item_id)
        previous = known.get(item_id, {})
        stage = record.get('stage')
        if not item or 'consumed' in previous or (not previous and item['roomNumber'] not in locations):
            continue
        message_id = record.get('sourceMessageId')
        actor = contributions.get(message_id) if type(message_id) is int else None
        human_outcome = (combat_outcome and record.get('source') == 'combatOutcome'
                         and stage in ('handled', 'observed', 'consumed'))
        if stage != 'seen' and ('seen' not in previous or record.get('accessible') is not True
                                or not (actor or human_outcome)):
            continue
        number = numbers.get(item_id)
        if stage == 'seen' and 'seen' not in previous and 'catalogId' in item and number is None:
            number = numbers[item_id] = next_number
            next_number += 1
        name = item['visibleName'] + (f' (item {number})' if number is not None else '')
        method = record.get('method')
        observation = record.get('observation')
        learned = record.get('learned')
        detail = None
        properties = None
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
        elif stage == 'identified' and 'handled' in previous and item['magical'] and not item.get('definitionMissing'):
            if method == 'taste':
                potion = item.get('potion', item.get('identifiedName', '').lower().startswith('potion of '))
                if not potion or not item['consumable']:
                    continue
            elif method in IDENTIFY_METHODS:
                window = attempt_window(record)
                if not window or (method == 'shortRest' and actor in short_rests):
                    continue
                start, end = window
                if any(start < other_end and other_start < end and actor == other_actor
                       for other_actor, other_start, other_end in windows):
                    continue
                windows.append((actor, start, end))
                if method == 'shortRest':
                    short_rests.add(actor)
            else:
                continue
            if item.get('specialRevealConditions'):
                if record.get('conditionMet') is not True or not text_field(learned, 3000) or (
                    disclose(learned, hidden_details(item), previous.values())
                ):
                    continue
                if record.get('complete') is not True:
                    stage = 'observed'
                    detail = f'{name}. {learned.strip()}'
            if detail is None:
                detail, properties = identification(item, name, learned.strip() if item.get('specialRevealConditions')
                                                    else item['properties'], method)
            identified.add((item_id, method, message_id))
        elif stage == 'secret' and record.get('triggerMet') is True:
            secret = next((s for s in item.get('secrets', []) if s['id'] == record.get('secretId')), None)
            if secret and method in secret['revealOn'] and (
                method not in IDENTIFY_METHODS or (item_id, method, message_id) in identified
            ):
                stage = 'secret-' + secret['id']
                detail = f'{name}. {secret["description"]}'
        elif stage == 'exception' and item.get('specialRevealConditions') and record.get('triggerMet') is True:
            if text_field(learned, 3000) and (method in ('attunement', 'event')
                    or (method in IDENTIFY_METHODS and (item_id, method, message_id) in identified)):
                stage = 'observed'
                detail = f'{name}. {learned.strip()}'
        elif stage in ('observed', 'consumed') and 'handled' in previous and not item.get('definitionMissing'):
            if stage == 'consumed' and not item.get('consumable'):
                continue
            if text_field(observation, 1800) and not disclose(observation, hidden_details(item), previous.values()):
                detail = f'{name}. {observation.strip()}'
            if stage == 'consumed':
                detail = f'{detail or name + "."} Consumed.'
        if stage == 'observed' and detail:
            if detail in previous.values():
                continue
            stage = 'observed-' + str(1 + sum(key.startswith('observed-') for key in previous))
        if detail and stage not in previous:
            known[item_id] = {**previous, stage: detail}
            reveal = {'itemId': item_id, 'key': stage, 'text': detail}
            if stage == 'seen' and number is not None:
                reveal['number'] = number
            if properties:
                reveal['identification'] = properties
            reveals.append(reveal)
    return reveals
