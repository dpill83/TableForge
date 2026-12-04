"""Shared turn order: the list the table keeps during a fight.

Players type every number and press every Next. TableForge rolls nothing,
removes nobody and changes no Ready state, beat or message. Never AI context.
Each fight keeps its own list; any player may change it.
"""
import json
import math
from datetime import datetime

import table_map

MAX_ENTRIES = 50
MAX_NAME = table_map.MAX_LABEL
LOWEST_NUMBER, HIGHEST_NUMBER = -100, 1000
# The optional turn limit, in seconds. It only colors the clock.
SHORTEST_LIMIT, LONGEST_LIMIT = 10, 3600
# The list is open while humans are resolving the fight.
OPEN_PHASES = ('fighting', 'reporting')
# A player's own entry, always under this id, so the party is never listed twice.
PLAYER_ID = 'character-'


def initialize(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS turn_orders (
        save_id TEXT NOT NULL, encounter_id TEXT NOT NULL, data TEXT NOT NULL,
        updated_by TEXT, updated_at TEXT NOT NULL,
        PRIMARY KEY(save_id, encounter_id),
        FOREIGN KEY(save_id) REFERENCES saves(id))''')


def _load(conn, save_id, encounter_id):
    row = conn.execute('SELECT data FROM turn_orders WHERE save_id=? AND encounter_id=?',
                       (save_id, encounter_id)).fetchone()
    if row:
        return json.loads(row['data'])
    # Round 0: the fight has a list but nobody's turn has started.
    order = {'entries': [], 'current': None, 'round': 0}
    # The table's turn limit carries into its next fight.
    last = conn.execute('SELECT data FROM turn_orders WHERE save_id=? ORDER BY updated_at DESC LIMIT 1',
                        (save_id,)).fetchone()
    limit = last and json.loads(last['data']).get('limit')
    if limit:
        order['limit'] = limit
    return order


def _follow(conn, save_id, order):
    """A turn standing for a map token shows that token's name, color and marks."""
    characters = table_map.character_status(conn, save_id)
    for entry in order['entries']:
        # A turn with no character or token behind it keeps its own marks.
        marks = entry
        row = entry['tokenId'] and table_map._find(conn, save_id, entry['assetId'], entry['tokenId'])
        if entry['playerId']:
            marks = characters.get(entry['playerId'], {})
        elif row:
            marks = props = json.loads(row['props'])
            # An unlabeled token leaves the turn the name it was given.
            entry['name'] = props.get('label') or entry['name']
            entry['color'] = props.get('color') or entry['color']
        entry['conditions'], entry['dead'] = marks.get('conditions', []), marks.get('dead', False)
    return order


def _write_token(conn, save_id, entry, changes, player_id, stamp):
    """Carry a rename or recolor from the turn order to its map token."""
    row = changes and entry['tokenId'] and table_map._find(conn, save_id, entry['assetId'], entry['tokenId'])
    if row:
        table_map._set_props(conn, row, {**json.loads(row['props']), **changes}, player_id, stamp)
        table_map.touch(conn, save_id)


def token_edited(conn, save_id, handoff, payload, stamp):
    """Have pages reload the turn order after a token it lists is renamed or marked."""
    op, props = payload.get('op'), payload.get('props')
    if op == 'duplicate':
        # Copying "Goblin" renames the original "Goblin 1".
        token_id = payload.get('sourceId')
    elif op == 'update' and isinstance(props, dict) and {'label', 'color', *table_map.STATUS} & set(props):
        token_id = payload.get('objectId')
    else:
        return
    if not handoff or handoff['phase'] not in OPEN_PHASES:
        return
    link = (payload.get('assetId'), token_id)
    if any((entry['assetId'], entry['tokenId']) == link or entry['playerId'] and entry['id'] == token_id
           for entry in _load(conn, save_id, handoff['id'])['entries']):
        conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))


def current(conn, save_id, handoff, stamp):
    """The open fight's turn order, or None when there is none to keep."""
    if not handoff or handoff['phase'] not in OPEN_PHASES:
        return None
    order = _follow(conn, save_id, _load(conn, save_id, handoff['id']))
    names = {row['id']: row['character'] for row in
             conn.execute('SELECT id,character FROM players WHERE save_id=?', (save_id,))}
    for entry in order['entries']:
        # A character's entry follows the player's current name.
        if entry['playerId']:
            entry['name'] = names.get(entry['playerId'], entry['name'])
    started = order.pop('turnStarted', None)
    if started:
        # Sent as an age, so pages need not agree with the server about the time.
        order['elapsed'] = max(0, (datetime.fromisoformat(stamp) - datetime.fromisoformat(started)).total_seconds())
    return {'encounterId': handoff['id'], **order}


def _name(value):
    if not isinstance(value, str) or not (name := ' '.join(value.split())):
        raise ValueError('Enter a name for this turn')
    if len(name) > MAX_NAME:
        raise ValueError(f'Turn names are limited to {MAX_NAME} characters')
    return name


def _number(value):
    if value is None:
        return None
    if type(value) not in (int, float) or not math.isfinite(value) or not LOWEST_NUMBER <= value <= HIGHEST_NUMBER:
        raise ValueError(f'Turn numbers run from {LOWEST_NUMBER} to {HIGHEST_NUMBER}')
    return int(value) if value == int(value) else value


def _color(value):
    if value not in table_map.COLORS:
        raise ValueError('Choose a color from the list')
    return value


def _index(order, entry_id):
    return next((i for i, entry in enumerate(order['entries']) if entry['id'] == entry_id), None)


def _place(entries, entry):
    """Highest number first; equals keep the order they arrived in; blanks go last."""
    if entry['number'] is None:
        entries.append(entry)
        return
    for i, other in enumerate(entries):
        if other['number'] is None or other['number'] < entry['number']:
            entries.insert(i, entry)
            return
    entries.append(entry)


def _require_room(order, adding=1):
    if len(order['entries']) + adding > MAX_ENTRIES:
        raise ValueError(f'A turn order holds up to {MAX_ENTRIES} entries')


def _linked(conn, save_id, link):
    """The map token a new entry stands for."""
    if not isinstance(link, dict):
        raise ValueError('Choose a token on a revealed map')
    asset_id, token_id = link.get('assetId'), link.get('tokenId')
    row = (table_map._revealed(conn, save_id, asset_id) and table_map._find(conn, save_id, asset_id, token_id))
    if not row or row['removed_at'] or row['kind'] not in (table_map.MARKER, table_map.CHARACTER):
        raise ValueError('Choose a token on a revealed map')
    return row, json.loads(row['props'])


def _add(conn, save_id, order, payload):
    entry_id = table_map._new_id(payload.get('entryId'))
    if _index(order, entry_id) is not None:
        return False  # A retried request.
    entry = {'id': entry_id, 'number': _number(payload.get('number')), 'playerId': None,
             'assetId': None, 'tokenId': None}
    link = payload.get('link')
    if link is not None:
        row, props = _linked(conn, save_id, link)
        if row['kind'] == table_map.CHARACTER:
            player_id = props['playerId']
            if any(other['playerId'] == player_id for other in order['entries']):
                return False
            entry.update(id=PLAYER_ID + player_id, playerId=player_id)
        else:
            if any((other['assetId'], other['tokenId']) == (row['asset_id'], row['id']) for other in order['entries']):
                return False
            entry.update(assetId=row['asset_id'], tokenId=row['id'])
    if entry['playerId']:
        entry.update(name='Character', color='blue')
    else:
        entry.update(name=_name(payload.get('name')), color=_color(payload.get('color', 'gray')))
    _require_room(order)
    _place(order['entries'], entry)
    return True


def _add_party(conn, save_id, order):
    listed = {entry['playerId'] for entry in order['entries']}
    missing = [row for row in conn.execute('SELECT id,character FROM players WHERE save_id=? ORDER BY rowid', (save_id,))
               if row['id'] not in listed]
    _require_room(order, len(missing))
    for row in missing:
        _place(order['entries'], {'id': PLAYER_ID + row['id'], 'name': row['character'], 'number': None,
                                  'color': 'blue', 'playerId': row['id'], 'assetId': None, 'tokenId': None})
    return bool(missing)


def _update(conn, save_id, order, player_id, payload, stamp):
    index = _index(order, payload.get('entryId'))
    if index is None:
        raise ValueError('That turn is no longer listed')
    entry = order['entries'][index]
    changed = dict(entry)
    if 'name' in payload or 'color' in payload:
        if entry['playerId']:
            raise ValueError('A character takes its name from the player')
        if 'name' in payload:
            changed['name'] = _name(payload['name'])
        if 'color' in payload:
            changed['color'] = _color(payload['color'])
    if 'number' in payload:
        changed['number'] = _number(payload['number'])
    if changed == entry:
        return False
    _write_token(conn, save_id, entry, {prop: changed[field] for field, prop in (('name', 'label'), ('color', 'color'))
                                        if changed[field] != entry[field]}, player_id, stamp)
    if changed['number'] == entry['number']:
        order['entries'][index] = changed
    else:
        del order['entries'][index]
        _place(order['entries'], changed)
    return True


def _slain(entry):
    """A marker or typed-in creature marked dead. A character always keeps a turn."""
    return entry.get('dead') and not entry['playerId']


def _seek(entries, index, round_, direction):
    """The next turn to take from a position, passing the slain: (id, round) or None."""
    for _ in entries:
        index += direction
        if not 0 <= index < len(entries):
            round_ += direction
            if round_ < 1:
                return None
            index %= len(entries)
        if not _slain(entries[index]):
            return entries[index]['id'], round_
    return None


def _mark(conn, save_id, order, player_id, payload, stamp):
    """Set conditions or death on whatever a turn stands for."""
    index = _index(order, payload.get('entryId'))
    if index is None:
        raise ValueError('That turn is no longer listed')
    entry = order['entries'][index]
    changes = table_map._props({key: payload[key] for key in table_map.STATUS if key in payload})
    if all(entry[key] == value for key, value in changes.items()):
        return False
    row = entry['tokenId'] and table_map._find(conn, save_id, entry['assetId'], entry['tokenId'])
    if entry['playerId']:
        table_map.mark_character(conn, save_id, entry['playerId'], changes, player_id, stamp)
    elif row:
        table_map.mark_token(conn, row, changes, player_id, stamp)
    entry.update(changes)
    return True


def _remove(order, payload):
    index = _index(order, payload.get('entryId'))
    if index is None:
        return False
    removed = order['entries'].pop(index)
    if removed['id'] == order['current']:
        # The turn passes to whoever followed.
        found = _seek(order['entries'], index - 1, order['round'], 1)
        if found:
            order['current'], order['round'] = found
        else:
            order.update(current=None, round=0)
    return True


def _raise_tie(order, payload):
    """Move an entry ahead of the one above it, when their numbers are equal."""
    index = _index(order, payload.get('entryId'))
    if not index:
        return False
    entries = order['entries']
    above, entry = entries[index - 1], entries[index]
    # Naming the entry being passed makes a second press, or another player's, harmless.
    if above['id'] != payload.get('aboveId') or above['number'] != entry['number']:
        return False
    entries[index - 1], entries[index] = entry, above
    return True


def _limit(order, payload):
    """Set or clear how long a turn runs before the clock turns red."""
    seconds = payload.get('seconds')
    if seconds is not None and (type(seconds) is not int or not SHORTEST_LIMIT <= seconds <= LONGEST_LIMIT):
        raise ValueError(f'A turn limit runs from {SHORTEST_LIMIT} seconds to {LONGEST_LIMIT // 60} minutes')
    if seconds == order.get('limit'):
        return False
    if seconds is None:
        del order['limit']
    else:
        order['limit'] = seconds
    return True


def _step(order, payload, direction):
    if not order['entries']:
        raise ValueError('Add someone to the turn order first')
    # The page names the turn it is leaving, so a double press cannot skip one.
    if (payload.get('from'), payload.get('round')) != (order['current'], order['round']):
        return False
    ids = [entry['id'] for entry in order['entries']]
    if order['current'] is None:
        if direction < 0:
            return False
        found = _seek(order['entries'], -1, 1, 1)
    else:
        found = _seek(order['entries'], ids.index(order['current']), order['round'], direction)
    if not found or found == (order['current'], order['round']):
        return False
    order['current'], order['round'] = found
    return True


def update(conn, save_id, handoff, player_id, payload, stamp):
    if not handoff or handoff['id'] != payload.get('handoffId'):
        raise ValueError('That fight is no longer current')
    if handoff['phase'] not in OPEN_PHASES:
        raise ValueError('The turn order is closed for this fight')
    order = _follow(conn, save_id, _load(conn, save_id, handoff['id']))
    op = payload.get('op')
    turn = (order['current'], order['round'])
    if op == 'add':
        changed = _add(conn, save_id, order, payload)
    elif op == 'party':
        changed = _add_party(conn, save_id, order)
    elif op == 'update':
        changed = _update(conn, save_id, order, player_id, payload, stamp)
    elif op == 'status':
        changed = _mark(conn, save_id, order, player_id, payload, stamp)
    elif op == 'remove':
        changed = _remove(order, payload)
    elif op == 'raise':
        changed = _raise_tie(order, payload)
    elif op == 'limit':
        changed = _limit(order, payload)
    elif op in ('next', 'back'):
        changed = _step(order, payload, 1 if op == 'next' else -1)
    else:
        raise ValueError('Unknown turn order action')
    if not changed:
        return
    # The clock starts over whenever the turn passes, however it passes.
    if (order['current'], order['round']) != turn:
        if order['current'] is None:
            order.pop('turnStarted', None)
        else:
            order['turnStarted'] = stamp
    conn.execute('INSERT INTO turn_orders (save_id,encounter_id,data,updated_by,updated_at) VALUES (?,?,?,?,?) '
                 'ON CONFLICT(save_id,encounter_id) DO UPDATE SET data=excluded.data,'
                 'updated_by=excluded.updated_by,updated_at=excluded.updated_at',
                 (save_id, handoff['id'], json.dumps(order), player_id, stamp))
    # Pages reload the save when it is marked as updated.
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
