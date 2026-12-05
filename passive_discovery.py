"""Authored room-entry notices resolved against the party's passive Perception."""
import json
import re


EVENT = 'passive_discovery'
PASSIVE_DC = re.compile(r'(?:Passive (?:Wisdom \()?Perception\)?(?: score)? (?:DC |of )?(?P<first>[1-9]\d{0,2})'
                        r'|DC (?P<second>[1-9]\d{0,2}) Passive (?:Wisdom \()?Perception\)?)'
                        r'(?: on (?:room )?entry)?\.?', re.IGNORECASE)
TRAP_DC = re.compile(r'(?:DC (?P<dc>[1-9]\d{0,2}) Wisdom \(Perception\)|'
                     r'Passive Perception DC (?P<passive>[1-9]\d{0,2}))'
                     r' to (?:notice|spot|see) (?P<cue>[^.;!?\r\n]{1,180})\.?', re.IGNORECASE)
CONDITIONAL = re.compile(r'\b(?:if|unless|while|when|after|before|only|advantage|disadvantage|requires|or DC)\b',
                         re.IGNORECASE)
OBSERVER = re.compile(r'^\s*\[\[tableforge-room-observers:\s*([^\r\n]*?)\]\][ \t]*$',
                      re.IGNORECASE | re.MULTILINE)
OBSERVER_PREFIX = '[[tableforge-room-observers'
TRAP_HEADING = re.compile(r'^[ \t]*(?:#+[ \t]+(?:Trap|Hazard)\b|(?:[-*][ \t]+)?\**(?:Trap|Hazard)\**[ \t]*:)',
                          re.IGNORECASE)

INSTRUCTIONS = '''TableForge resolves authored passive notices in the listed areas. This overrides the
Stage 3 instruction to compare passive scores yourself for those notices. Leave their discovery out of
your prose, alternatives, and suggested actions, even if a source mentions private mechanics. TableForge
will insert the earned observation for the actual entrant after checking eligibility and the DC.
On entering one of the listed areas, resolve the declared actions up to the new viewpoint. Before the
final Location line, emit [[tableforge-room-observers: <JSON array of player IDs>]]. Include only
listed contributors whose own declared action places them in that area this beat and in a position to
notice a subtle feature without modifying their authored passive score. A plan, question, remaining
outside, or lack of a contribution is insufficient. Never infer the entire party entered.
Emit no observer marker unless the reply ends in the area those characters just entered. This can be
the current party area if a character is just now joining the others there. Keep the marker out of public prose.
Continue to handle declared active searches, checks and actually triggered hazards under the normal rules.'''


def read(rooms):
    """Recognize explicit passive clues and unqualified Stage 3 trap spot DCs."""
    notices = {}
    for number, room in rooms.items():
        found = []
        clues = room.get('clues')
        for index, clue in enumerate(clues if isinstance(clues, list) else []):
            if not isinstance(clue, dict):
                continue
            rule = PASSIVE_DC.fullmatch(str(clue.get('discovery', '')).strip())
            said = clue.get('says')
            if rule and isinstance(said, str) and said.strip():
                found.append({'id': f'{number}:clue:{index}', 'dc': int(rule['first'] or rule['second']),
                              'notice': said.strip(), 'clueIndex': index})
        trap = room.get('trap')
        if isinstance(trap, dict):
            rule = TRAP_DC.fullmatch(str(trap.get('detection') or trap.get('detect') or '').strip())
            if rule and not CONDITIONAL.search(rule['cue']):
                found.append({'id': f'{number}:trap', 'dc': int(rule['dc'] or rule['passive']),
                              'notice': 'You notice ' + rule['cue'].strip() + '.', 'trap': True})
        if found:
            notices[number] = found
    return notices


def scores(players, party):
    """Use an authored score only for a unique matching saved character."""
    names = {}
    for member in party:
        if isinstance(member, dict) and isinstance(member.get('name'), str):
            names.setdefault(' '.join(member['name'].casefold().split()), []).append(member.get('passivePerception'))
    result = {}
    for player in players:
        name = ' '.join(player['character'].casefold().split())
        values = names.get(name, [])
        if len(values) == 1 and type(values[0]) is int and values[0] > 0:
            result[player['id']] = {'character': player['character'], 'score': values[0]}
    return result


def published(events):
    latest = {}
    for event in events:
        if event['kind'] == EVENT:
            body = json.loads(event['body'])
            for notice in body['notices']:
                latest[notice['id']] = {**notice, 'messageId': body['messageId']}
    return latest


def pending(notices, learned):
    return {number: remaining for number, records in notices.items()
            if (remaining := [record for record in records if record['id'] not in learned])}


def project_room(room, pending_records, *, entering):
    obscured = {r['clueIndex'] for r in pending_records if 'clueIndex' in r}
    projected = dict(room)
    if obscured:
        projected['clues'] = [clue for index, clue in enumerate(room.get('clues') or []) if index not in obscured]
    if entering and any(record.get('trap') for record in pending_records):
        projected.pop('trap', None)
    return projected


def project_section(text, records, room, *, entering):
    clues = [room['clues'][record['clueIndex']] for record in records if 'clueIndex' in record]
    expressions = [normalized_words(value)
                   for clue in clues for value in (clue.get('says'), clue.get('means'), clue.get('deduction'))
                   if isinstance(value, str) and value.strip()]
    hide_trap = entering and any(record.get('trap') for record in records)
    paragraphs = re.split(r'(\n[ \t]*\n)', text)
    return ''.join(part for part in paragraphs
                   if not (hide_trap and TRAP_HEADING.match(part))
                   and not any(value in normalized_words(part) for value in expressions))


def project_resources(resources, pending_rooms):
    scenes = resources.get('scenes.json')
    if not isinstance(scenes, dict) or not isinstance(scenes.get('scenes'), list):
        return resources
    projected = [
        {key: value for key, value in scene.items() if key != 'reveal2'}
        if isinstance(scene, dict) and scene.get('roomNumber') in pending_rooms else scene
        for scene in scenes['scenes']
    ]
    return {**resources, 'scenes.json': {**scenes, 'scenes': projected}}


def extract(text):
    markers = OBSERVER.findall(text)
    cleaned = OBSERVER.sub('', text).rstrip()
    if len(markers) != 1:
        return cleaned, set()
    try:
        observers = json.loads(markers[0])
    except ValueError:
        return cleaned, set()
    return cleaned, {player for player in observers if isinstance(player, str)} if isinstance(observers, list) else set()


def normalized_words(text):
    return ' '.join(re.findall(r'\w+', text.casefold()))


def premature_disclosure(text, rooms, current_room):
    """Catch verbatim notices, including ones proposed in structured choices."""
    normalized = ' ' + normalized_words(text) + ' '
    return any(' ' + phrase + ' ' in normalized
               for number, records in rooms.items() for record in records
               if not record.get('trap') or number != current_room
               if (phrase := normalized_words(record['notice'])))


def resolve(records, entrants, roster, learned):
    observers = sorted((roster[player] for player in entrants if player in roster),
                       key=lambda player: (-player['score'], player['character']))
    if not observers:
        return []
    observer = observers[0]
    return [{**observer, 'id': record['id'], 'dc': record['dc'], 'notice': record['notice']}
            for record in records if record['id'] not in learned and observer['score'] >= record['dc']]
