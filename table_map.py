"""Shared table map: which revealed image the table is looking at and the objects
placed on each one. Visual aid only; never AI context.

Positions are normalized image coordinates (0..1 from the top-left corner), so
they do not depend on any viewer's zoom or screen size. Each map keeps its own
objects, and each object is stored separately. The last committed move wins.
"""
from contextlib import contextmanager
import hashlib
import json
import math
import re
import threading
import time

# Each map has at most one party marker, always under this object id.
PARTY = 'party'
# Pieces players add: monsters, helpers, scenery.
MARKER = 'marker'
# An area-of-effect outline. It covers ground; it decides nothing about who is on it.
SHAPE = 'shape'
SHAPES = ('circle', 'cone', 'line', 'square')
SHORTEST_FEET, LONGEST_FEET = 1, 1000
# A box or outline drawn by hand, corner by corner. Fog is a drawing players see as solid
# black and Pilots see through. It hides what is under it on screen only: the map image is
# still sent whole, so it guards against spoilers by accident, not by intent.
DRAWING = 'drawing'
DRAWINGS = ('rect', 'polygon')
FOG = 'fog'
MOST_CORNERS = 64
# A map's grid: one square's side and one corner, as fractions of the image width.
SMALLEST_SQUARE, LARGEST_SQUARE = 0.005, 0.5
# Lines TableForge can draw over a grid. They start off, as many maps print their own.
NEW_LINES = {'show': False, 'color': 'black', 'opacity': 0.5, 'width': 1, 'style': 'solid'}
LINE_STYLES = ('solid', 'dashed', 'dotted')
# Opacity is a fraction; width is in screen pixels, so lines stay as drawn at any zoom.
FAINTEST, THINNEST, THICKEST = 0.05, 0.5, 6
# One piece per player while the party is deployed. Name and portrait come from the player.
CHARACTER = 'character'
CHARACTER_ID = 'character-'
COLORS = ('gold', 'red', 'orange', 'green', 'teal', 'blue', 'purple', 'pink', 'gray', 'black')
ICONS = ('skull', 'sword', 'star', 'heart', 'flag', 'shield', 'fire', 'paw')
NEW_MARKER = {'label': '', 'color': 'gold', 'symbol': '', 'size': 1, 'locked': False}
MAX_LABEL = 40
# Badges players set by hand. They are labels only: no durations or rule effects.
CONDITIONS = ('blinded', 'charmed', 'concentrating', 'deafened', 'frightened', 'grappled', 'incapacitated',
              'invisible', 'paralyzed', 'petrified', 'poisoned', 'prone', 'restrained', 'stunned', 'unconscious')
# What the table has marked on a creature, rather than how its token is drawn.
STATUS = ('conditions', 'dead')
MAX_OBJECTS = 200
# Uploaded creature art, kept in the save. An image's id is a digest of its bytes.
MAX_IMAGES = 100
IMAGE_ID = re.compile(r'[0-9a-f]{64}')
# Positions may run a quarter of the image past each edge, to park waiting pieces.
LOWEST, HIGHEST = -0.25, 1.25
# Width of one space as a fraction of the image width, until maps have a calibrated grid.
DEFAULT_SCALE, MIN_SCALE, MAX_SCALE = 0.04, 0.01, 0.15


class Changes:
    """Wakes live map viewers. It carries no data: each viewer rereads its own save.

    Callers hold the server lock while changing the map, and viewers take that lock
    to read, so a viewer woken before the commit still reads the committed map.
    """

    def __init__(self):
        self.condition = threading.Condition()
        self.count = 0
        self.listeners = 0
        self.epoch = 0
        self._new_epoch()

    def _new_epoch(self):
        # Epochs increase, so a browser can tell a late reply from a superseded
        # database apart from news of its replacement. The clock orders restarts.
        self.epoch = max(time.time_ns() // 1_000_000, self.epoch + 1)

    @contextmanager
    def subscribe(self, limit=48):
        with self.condition:
            subscribed = self.listeners < limit
            self.listeners += int(subscribed)
        try:
            yield subscribed
        finally:
            with self.condition:
                self.listeners -= int(subscribed)

    def wake(self):
        with self.condition:
            self.count += 1
            self.condition.notify_all()

    def reset(self):
        """The database was replaced: revisions may repeat or go backwards."""
        with self.condition:
            self._new_epoch()
        self.wake()

    def wait(self, seen, timeout):
        with self.condition:
            self.condition.wait_for(lambda: self.count != seen, timeout)
            return self.count


CHANGES = Changes()


class MapPointers:
    """Live, expiring pointer positions; never written to the save or its revision."""
    TTL = 1.5

    def __init__(self, now=time.monotonic):
        self.now = now
        self.changes = Changes()
        self.points = {}
        self.version = 0
        self.epoch = CHANGES.epoch

    def _prune(self):
        if self.epoch != CHANGES.epoch:
            self.points.clear()
            self.epoch = CHANGES.epoch
        now = self.now()
        for key, (_, deadline) in list(self.points.items()):
            if deadline <= now:
                del self.points[key]

    def _snapshot(self, save_id):
        self._prune()
        return [data for (sid, _), (data, _) in self.points.items() if sid == save_id]

    def snapshot(self, save_id):
        with self.changes.condition:
            return self._snapshot(save_id)

    def update(self, save_id, player_id, asset_id, point, name, color):
        with self.changes.condition:
            self._prune()
            key = (save_id, player_id)
            if point is None:
                if key in self.points and self.points[key][0]['assetId'] == asset_id:
                    del self.points[key]
            else:
                self.version += 1
                self.points[key] = ({'playerId': player_id, 'assetId': asset_id, 'point': point,
                                     'name': name, 'color': color, 'version': self.version},
                                    self.now() + self.TTL)
            self.changes.condition.notify_all()

    def wait(self, save_id, previous, timeout=10):
        with self.changes.condition:
            end = self.now() + timeout
            while True:
                current = self._snapshot(save_id)
                if current != previous:
                    return current
                now = self.now()
                remaining = end - now
                if remaining <= 0:
                    return previous
                # Expiration itself must wake a viewer, even if the sender disappeared.
                deadlines = [deadline - now for (sid, _), (_, deadline) in self.points.items() if sid == save_id]
                self.changes.condition.wait(min([remaining, *deadlines]))


POINTERS = MapPointers()


def pointer_update(conn, save_id, payload):
    players = list(conn.execute('SELECT id,character FROM players WHERE save_id=? ORDER BY rowid', (save_id,)))
    player_id = payload.get('playerId')
    color = next((i for i, player in enumerate(players) if player['id'] == player_id), None)
    if color is None:
        raise ValueError('Select a player first')
    asset_id, point = payload.get('assetId'), payload.get('point')
    if not isinstance(asset_id, str) or not asset_id:
        raise ValueError('Choose a shared map')
    if point is not None:
        save = conn.execute('SELECT table_map_asset_id FROM saves WHERE id=?', (save_id,)).fetchone()
        if not save or save['table_map_asset_id'] != asset_id or not _revealed(conn, save_id, asset_id):
            raise ValueError('Choose the current shared map')
        if (not isinstance(point, dict) or set(point) != {'x', 'y'}
                or any(type(value) not in (int, float) or not 0 <= value <= 1 for value in point.values())):
            raise ValueError('Choose a point on the map')
    POINTERS.update(save_id, player_id, asset_id, point, players[color]['character'], color)


def initialize(conn):
    # Removed objects keep their row, so they can be restored.
    conn.execute('''CREATE TABLE IF NOT EXISTS map_objects (
        save_id TEXT NOT NULL, asset_id TEXT NOT NULL, id TEXT NOT NULL,
        kind TEXT NOT NULL, x REAL NOT NULL, y REAL NOT NULL, props TEXT NOT NULL DEFAULT '{}',
        created_by TEXT, updated_by TEXT, updated_at TEXT NOT NULL,
        removed_by TEXT, removed_at TEXT,
        PRIMARY KEY(save_id, asset_id, id),
        FOREIGN KEY(save_id) REFERENCES saves(id))''')
    # A character's marks follow the player from map to map; a marker keeps its own.
    conn.execute('''CREATE TABLE IF NOT EXISTS character_status (
        save_id TEXT NOT NULL, player_id TEXT NOT NULL, data TEXT NOT NULL,
        updated_by TEXT, updated_at TEXT NOT NULL,
        PRIMARY KEY(save_id, player_id),
        FOREIGN KEY(save_id) REFERENCES saves(id))''')
    conn.execute('''CREATE TABLE IF NOT EXISTS token_images (
        save_id TEXT NOT NULL, id TEXT NOT NULL, mime TEXT NOT NULL, image BLOB NOT NULL,
        uploaded_by TEXT, uploaded_at TEXT NOT NULL,
        PRIMARY KEY(save_id, id),
        FOREIGN KEY(save_id) REFERENCES saves(id))''')
    columns = {row['name'] for row in conn.execute('PRAGMA table_info(saves)')}
    if 'table_map_asset_id' not in columns:
        # NULL: no shared map chosen yet. Older saves start that way.
        conn.execute('ALTER TABLE saves ADD COLUMN table_map_asset_id TEXT')
    if 'map_revision' not in columns:
        conn.execute('ALTER TABLE saves ADD COLUMN map_revision INTEGER NOT NULL DEFAULT 0')
    if 'map_token_scales' not in columns:
        conn.execute("ALTER TABLE saves ADD COLUMN map_token_scales TEXT NOT NULL DEFAULT '{}'")
    if 'map_grids' not in columns:
        conn.execute("ALTER TABLE saves ADD COLUMN map_grids TEXT NOT NULL DEFAULT '{}'")
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='map_tokens'").fetchone():
        # Party positions from before map_objects. The old table stays, unread; OR IGNORE
        # keeps a later move or removal from being overwritten at the next startup.
        conn.execute('''INSERT OR IGNORE INTO map_objects
            (save_id,asset_id,id,kind,x,y,created_by,updated_by,updated_at)
            SELECT save_id,asset_id,?,?,x,y,moved_by,moved_by,moved_at FROM map_tokens''', (PARTY, PARTY))


def touch(conn, save_id):
    """Advance the map revision, in the same transaction as the change it counts."""
    conn.execute('UPDATE saves SET map_revision=map_revision+1 WHERE id=?', (save_id,))
    CHANGES.wake()


def _revealed(conn, save_id, asset_id):
    return isinstance(asset_id, str) and conn.execute(
        'SELECT 1 FROM revealed_assets WHERE save_id=? AND asset_id=?', (save_id, asset_id)).fetchone() is not None


def current(conn, save_id):
    """Player-safe map state: only revealed maps are ever referenced."""
    save = conn.execute('SELECT table_map_asset_id,map_revision,map_token_scales,map_grids FROM saves WHERE id=?',
                        (save_id,)).fetchone()
    asset_id = save['table_map_asset_id'] if save else None
    objects, tokens = {}, {}
    marks = character_status(conn, save_id)
    for row in conn.execute(
            'SELECT o.* FROM map_objects o JOIN revealed_assets r '
            'ON r.save_id=o.save_id AND r.asset_id=o.asset_id '
            'WHERE o.save_id=? AND o.removed_at IS NULL ORDER BY o.rowid', (save_id,)):
        props = json.loads(row['props'])
        if row['kind'] == CHARACTER:
            props.update(marks.get(props['playerId'], {}))
        objects.setdefault(row['asset_id'], []).append(
            {'id': row['id'], 'kind': row['kind'], 'x': row['x'], 'y': row['y'],
             'props': props, 'updatedBy': row['updated_by'], 'updatedAt': row['updated_at']})
        if row['id'] == PARTY:
            # The party marker in the shape the current page reads.
            tokens[row['asset_id']] = {'x': row['x'], 'y': row['y'],
                                       'movedBy': row['updated_by'], 'movedAt': row['updated_at']}
    scales, grids = ({key: value for key, value in json.loads(save[column] if save else '{}').items()
                      if _revealed(conn, save_id, key)} for column in ('map_token_scales', 'map_grids'))
    # Revisions are comparable only within one epoch (this server run, until a restore).
    return {'assetId': asset_id if _revealed(conn, save_id, asset_id) else None,
            'epoch': CHANGES.epoch, 'revision': save['map_revision'] if save else 0,
            'objects': objects, 'tokens': tokens, 'scales': scales, 'grids': grids}


def _coordinate(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not LOWEST <= value <= HIGHEST:
        raise ValueError('Token position must be on or beside the map')
    return float(value)


def _props(raw):
    """Validate the supplied marker fields; fields left out are not changed."""
    if not isinstance(raw, dict) or set(raw) - set(NEW_MARKER) - set(STATUS) - {'image'}:
        raise ValueError('Unknown token detail')
    props = dict(raw)
    if 'label' in props:
        if not isinstance(props['label'], str):
            raise ValueError('Token labels must be text')
        props['label'] = ' '.join(props['label'].split())
        if len(props['label']) > MAX_LABEL:
            raise ValueError(f'Token labels are limited to {MAX_LABEL} characters')
    if 'color' in props and props['color'] not in COLORS:
        raise ValueError('Choose a token color from the list')
    if 'symbol' in props:
        if not isinstance(props['symbol'], str):
            raise ValueError('Token symbols must be text')
        if props['symbol'].startswith('icon:'):
            if props['symbol'][5:] not in ICONS:
                raise ValueError('Choose a token icon from the list')
        else:
            props['symbol'] = props['symbol'].strip()
            if len(props['symbol']) > 2 or not props['symbol'].isprintable():
                raise ValueError('Token symbols are one or two characters')
    if 'size' in props and (type(props['size']) is not int or not 1 <= props['size'] <= 4):
        raise ValueError('Token size is 1 to 4 spaces')
    if 'locked' in props and type(props['locked']) is not bool:
        raise ValueError('A token is either locked or unlocked')
    if 'conditions' in props:
        chosen = props['conditions']
        if not isinstance(chosen, list) or any(item not in CONDITIONS for item in chosen):
            raise ValueError('Choose conditions from the list')
        props['conditions'] = [item for item in CONDITIONS if item in chosen]
    if 'dead' in props and type(props['dead']) is not bool:
        raise ValueError('A creature is either marked dead or not')
    # '' means no picture: the token shows its color and symbol.
    if 'image' in props and props['image'] != '' and not (
            isinstance(props['image'], str) and IMAGE_ID.fullmatch(props['image'])):
        raise ValueError('Choose an uploaded token image')
    return props


def add_image(conn, save_id, player_id, mime, data, stamp):
    """Keep one copy of an uploaded picture and name it. The server has checked its type."""
    image_id = hashlib.sha256(data).hexdigest()
    if not find_image(conn, save_id, image_id):
        if conn.execute('SELECT COUNT(*) FROM token_images WHERE save_id=?', (save_id,)).fetchone()[0] >= MAX_IMAGES:
            raise ValueError(f'A game holds up to {MAX_IMAGES} token images')
        conn.execute('INSERT INTO token_images (save_id,id,mime,image,uploaded_by,uploaded_at) VALUES (?,?,?,?,?,?)',
                     (save_id, image_id, mime, data, player_id, stamp))
    return image_id


def find_image(conn, save_id, image_id):
    return conn.execute('SELECT mime,image FROM token_images WHERE save_id=? AND id=?',
                        (save_id, image_id)).fetchone()


def image_ids(conn, save_id):
    """This game's uploaded pictures, newest first."""
    return [row['id'] for row in conn.execute(
        'SELECT id FROM token_images WHERE save_id=? ORDER BY rowid DESC', (save_id,))]


def _require_image(conn, save_id, props):
    if props.get('image') and not find_image(conn, save_id, props['image']):
        raise ValueError('Choose an uploaded token image')


def _corners(raw, shape):
    if not isinstance(raw, list) or not (len(raw) == 2 if shape == 'rect' else 3 <= len(raw) <= MOST_CORNERS):
        raise ValueError('Draw a box from corner to corner' if shape == 'rect'
                         else f'An outline has 3 to {MOST_CORNERS} corners')
    if any(not isinstance(point, list) or len(point) != 2 for point in raw):
        raise ValueError('Each corner is a point on the map')
    return [[_coordinate(x), _coordinate(y)] for x, y in raw]


def _drawing(raw, pilot):
    """Validate a new drawing's geometry and style."""
    if not isinstance(raw, dict) or set(raw) - {'opacity'} != {'shape', 'points', 'color'} or raw['shape'] not in DRAWINGS:
        raise ValueError('Choose a rectangle or a polygon')
    if raw['color'] not in (*COLORS, FOG):
        raise ValueError('Choose a color from the list')
    if raw['color'] == FOG and not pilot:
        raise ValueError('Enable Pilot Mode to draw fog')
    points = _corners(raw['points'], raw['shape'])
    if raw['shape'] == 'rect':
        (left, top), (right, bottom) = points
        if abs(right - left) < 0.002 or abs(bottom - top) < 0.002:
            raise ValueError('That box is too small to see')
        # Stored from the top-left corner, however it was dragged.
        points = [[min(left, right), min(top, bottom)], [max(left, right), max(top, bottom)]]
    elif abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]))) < 1e-6:
        raise ValueError('That outline is too small to see')
    return {'shape': raw['shape'], 'points': points, 'color': raw['color'], 'locked': False, **_fill_opacity(raw)}


def _middle(points):
    """Where a drawing's handle sits: the middle of its corners' bounds."""
    return tuple((min(point[axis] for point in points) + max(point[axis] for point in points)) / 2 for axis in (0, 1))


def _require_pilot_for(row, pilot, verb):
    if row['kind'] == DRAWING and json.loads(row['props']).get('color') == FOG and not pilot:
        raise ValueError(f'Enable Pilot Mode to {verb} fog')


def _draw(conn, save_id, asset_id, player_id, payload, stamp, pilot):
    object_id = _new_id(payload.get('objectId'))
    if _find(conn, save_id, asset_id, object_id):
        return
    props = _drawing(payload.get('props'), pilot)
    _require_room(conn, save_id, asset_id)
    x, y = _middle(props['points'])
    _insert(conn, save_id, asset_id, object_id, DRAWING, x, y, props, player_id, stamp)
    touch(conn, save_id)


def _carry_corners(conn, row, x, y):
    """Move a drawing's corners with its handle. Returns where the handle can go: a drawing
    stops whole at the edge rather than being squeezed."""
    props = json.loads(row['props'])
    xs, ys = [point[0] for point in props['points']], [point[1] for point in props['points']]
    dx = min(max(x - row['x'], LOWEST - min(xs)), HIGHEST - max(xs))
    dy = min(max(y - row['y'], LOWEST - min(ys)), HIGHEST - max(ys))
    props['points'] = [[px + dx, py + dy] for px, py in props['points']]
    conn.execute('UPDATE map_objects SET props=? WHERE save_id=? AND asset_id=? AND id=?',
                 (json.dumps(props), row['save_id'], row['asset_id'], row['id']))
    return row['x'] + dx, row['y'] + dy


def _new_id(value):
    # The page chooses ids, so a retried request cannot add a second token.
    if (not isinstance(value, str) or value == PARTY or value.startswith(CHARACTER_ID)
            or not re.fullmatch(r'[A-Za-z0-9-]{8,64}', value)):
        raise ValueError('Choose a new token id')
    return value


def _find(conn, save_id, asset_id, object_id):
    if not isinstance(object_id, str):
        return None
    return conn.execute('SELECT * FROM map_objects WHERE save_id=? AND asset_id=? AND id=?',
                        (save_id, asset_id, object_id)).fetchone()


def _marker(conn, save_id, asset_id, object_id):
    row = _find(conn, save_id, asset_id, object_id)
    if not row or row['kind'] != MARKER:
        raise ValueError('Choose a token on this map')
    if row['removed_at']:
        raise ValueError('That token was removed from the map')
    return row


def _active(conn, save_id, asset_id):
    return conn.execute('SELECT * FROM map_objects WHERE save_id=? AND asset_id=? AND removed_at IS NULL',
                        (save_id, asset_id)).fetchall()


def _require_room(conn, save_id, asset_id, adding=1):
    if len(_active(conn, save_id, asset_id)) + adding > MAX_OBJECTS:
        raise ValueError(f'A map holds up to {MAX_OBJECTS} tokens. Remove some first.')


def _scales(conn, save_id):
    return json.loads(conn.execute('SELECT map_token_scales FROM saves WHERE id=?', (save_id,)).fetchone()[0])


def _grids(conn, save_id):
    return json.loads(conn.execute('SELECT map_grids FROM saves WHERE id=?', (save_id,)).fetchone()[0])


def _within(value, low, high, message):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(message)
    return value


def _fill_opacity(props):
    if 'opacity' not in props:
        return {}
    return {'opacity': _within(props['opacity'], 0, 1, 'Choose a fill opacity from 0% to 100%')}


def _calibrate(conn, save_id, asset_id, payload):
    """Record, or forget, where a map's squares fall and how many feet one covers."""
    grid = payload.get('grid')
    grids = _grids(conn, save_id)
    if grid is not None:
        if not isinstance(grid, dict) or set(grid) != {'size', 'x', 'y', 'feet'}:
            raise ValueError('Mark a block of squares on the map')
        size = _within(grid['size'], SMALLEST_SQUARE, LARGEST_SQUARE, 'Those squares are too small or too large')
        grid = {'size': size,
                'x': _within(grid['x'], -LARGEST_SQUARE, LARGEST_SQUARE, 'That grid corner is off the map'),
                'y': _within(grid['y'], -LARGEST_SQUARE, LARGEST_SQUARE, 'That grid corner is off the map'),
                'feet': _within(grid['feet'], SHORTEST_FEET, LONGEST_FEET, 'A square covers 1 to 1000 feet')}
        # Marking the squares again keeps how their lines are drawn.
        if 'lines' in grids.get(asset_id, {}):
            grid['lines'] = grids[asset_id]['lines']
    if grids.get(asset_id) == grid:
        return
    if grid is None:
        grids.pop(asset_id, None)
    else:
        grids[asset_id] = grid
    conn.execute('UPDATE saves SET map_grids=? WHERE id=?', (json.dumps(grids), save_id))
    if grid:
        # Tokens start out one square wide; the slider can still change them.
        scales = _scales(conn, save_id)
        scales[asset_id] = min(max(grid['size'], MIN_SCALE), MAX_SCALE)
        conn.execute('UPDATE saves SET map_token_scales=? WHERE id=?', (json.dumps(scales), save_id))
    touch(conn, save_id)


def _draw_lines(conn, save_id, asset_id, payload):
    """Show or hide a map's grid lines, or change how they look. Fields left out stay."""
    grids = _grids(conn, save_id)
    if asset_id not in grids:
        raise ValueError('Set the grid on this map first')
    raw = payload.get('lines')
    if not isinstance(raw, dict) or not raw or set(raw) - set(NEW_LINES):
        raise ValueError('Grid lines change in visibility, color, opacity, thickness or style')
    if 'show' in raw and type(raw['show']) is not bool:
        raise ValueError('Grid lines are either shown or hidden')
    if 'color' in raw and raw['color'] not in ('white', *COLORS):
        raise ValueError('Choose a color from the list')
    if 'opacity' in raw:
        _within(raw['opacity'], FAINTEST, 1, 'Choose an opacity within the slider range')
    if 'width' in raw:
        _within(raw['width'], THINNEST, THICKEST, 'Choose a thickness within the slider range')
    if 'style' in raw and raw['style'] not in LINE_STYLES:
        raise ValueError('Choose solid, dashed or dotted lines')
    before = {**NEW_LINES, **grids[asset_id].get('lines', {})}
    after = {**before, **raw}
    if after == before:
        return
    grids[asset_id]['lines'] = after
    conn.execute('UPDATE saves SET map_grids=? WHERE id=?', (json.dumps(grids), save_id))
    touch(conn, save_id)


def _shape(conn, save_id, asset_id, player_id, payload, stamp):
    object_id = _new_id(payload.get('objectId'))
    if _find(conn, save_id, asset_id, object_id):
        return
    if asset_id not in _grids(conn, save_id):
        raise ValueError('Set the grid on this map first')
    x, y = _coordinate(payload.get('x')), _coordinate(payload.get('y'))
    raw = payload.get('props')
    if not isinstance(raw, dict) or set(raw) - {'opacity'} != {'shape', 'feet', 'angle', 'color'} or raw['shape'] not in SHAPES:
        raise ValueError('Choose a circle, cone, line or square')
    if raw['color'] not in COLORS:
        raise ValueError('Choose a color from the list')
    props = {'shape': raw['shape'], 'color': raw['color'],
             'feet': _within(raw['feet'], SHORTEST_FEET, LONGEST_FEET, 'A shape runs 1 to 1000 feet'),
             'angle': _within(raw['angle'], -360, 360, 'Choose a direction for the shape'), 'locked': False,
             **_fill_opacity(raw)}
    _require_room(conn, save_id, asset_id)
    _insert(conn, save_id, asset_id, object_id, SHAPE, x, y, props, player_id, stamp)
    touch(conn, save_id)


def _insert(conn, save_id, asset_id, object_id, kind, x, y, props, player_id, stamp):
    conn.execute('INSERT INTO map_objects (save_id,asset_id,id,kind,x,y,props,created_by,updated_by,updated_at) '
                 'VALUES (?,?,?,?,?,?,?,?,?,?)',
                 (save_id, asset_id, object_id, kind, x, y, json.dumps(props), player_id, player_id, stamp))


def _set_props(conn, row, props, player_id, stamp):
    conn.execute('UPDATE map_objects SET props=?,updated_by=?,updated_at=? WHERE save_id=? AND asset_id=? AND id=?',
                 (json.dumps(props), player_id, stamp, row['save_id'], row['asset_id'], row['id']))


def _move(conn, save_id, asset_id, player_id, payload, stamp, pilot=False):
    # Moves name their map, so a move made just before someone switches maps
    # lands on the map it was made on, never on the newly selected one.
    object_id = payload.get('objectId', PARTY)
    if not isinstance(object_id, str):
        raise ValueError('Choose a token on this map')
    x, y = _coordinate(payload.get('x')), _coordinate(payload.get('y'))
    row = _find(conn, save_id, asset_id, object_id)
    if object_id == PARTY and _deployed(conn, save_id, asset_id):
        raise ValueError('The party is deployed. Gather it to move the party token.')
    if row and row['removed_at']:
        raise ValueError('That token was removed from the map')
    if row:
        if json.loads(row['props']).get('locked'):
            raise ValueError('That token is locked')
        _require_pilot_for(row, pilot, 'move')
        expected = payload.get('expect')
        # Undo names where it expects the token, so it never reverses a later move.
        if expected is not None and (not isinstance(expected, dict)
                                     or (expected.get('x'), expected.get('y')) != (row['x'], row['y'])):
            raise ValueError('That token has moved since')
        if row['kind'] == DRAWING:
            x, y = _carry_corners(conn, row, x, y)
        conn.execute('UPDATE map_objects SET x=?,y=?,updated_by=?,updated_at=? '
                     'WHERE save_id=? AND asset_id=? AND id=?',
                     (x, y, player_id, stamp, save_id, asset_id, object_id))
        if row['kind'] == SHAPE:
            _keep_offset(conn, row, x, y)
        else:
            _carry_attached(conn, save_id, asset_id, object_id, x, y, player_id, stamp)
    elif object_id == PARTY:
        # Moving the party marker for the first time places it.
        _insert(conn, save_id, asset_id, PARTY, PARTY, x, y, {}, player_id, stamp)
    else:
        raise ValueError('Choose a token on this map')
    touch(conn, save_id)


def _offset(area, token):
    return [area['x'] - token['x'], area['y'] - token['y']]


def _keep_offset(conn, row, x, y):
    """An attached area moved by itself stays attached at its new distance."""
    props = json.loads(row['props'])
    token = props.get('attachedTo') and _find(conn, row['save_id'], row['asset_id'], props['attachedTo'])
    if token and not token['removed_at']:
        props['offset'] = _offset({'x': x, 'y': y}, token)
        conn.execute('UPDATE map_objects SET props=? WHERE save_id=? AND asset_id=? AND id=?',
                     (json.dumps(props), row['save_id'], row['asset_id'], row['id']))


def _carry_attached(conn, save_id, asset_id, token_id, x, y, player_id, stamp):
    """Areas attached to a token keep their place beside it when it moves. Each is put
    back at its remembered offset, so stopping at the map's edge and then undoing the
    move returns it exactly where it was."""
    for row in _active(conn, save_id, asset_id):
        props = json.loads(row['props'])
        if row['kind'] != SHAPE or props.get('attachedTo') != token_id or not props.get('offset'):
            continue
        dx, dy = props['offset']
        conn.execute('UPDATE map_objects SET x=?,y=?,updated_by=?,updated_at=? '
                     'WHERE save_id=? AND asset_id=? AND id=?',
                     (min(max(x + dx, LOWEST), HIGHEST), min(max(y + dy, LOWEST), HIGHEST),
                      player_id, stamp, save_id, asset_id, row['id']))


def _create(conn, save_id, asset_id, player_id, payload, stamp):
    object_id = _new_id(payload.get('objectId'))
    if _find(conn, save_id, asset_id, object_id):
        return
    x, y = _coordinate(payload.get('x')), _coordinate(payload.get('y'))
    props = {**NEW_MARKER, **_props(payload.get('props', {}))}
    _require_image(conn, save_id, props)
    _require_room(conn, save_id, asset_id)
    _insert(conn, save_id, asset_id, object_id, MARKER, x, y, props, player_id, stamp)
    touch(conn, save_id)


def character_status(conn, save_id):
    """What the table has marked on each character."""
    return {row['player_id']: json.loads(row['data']) for row in
            conn.execute('SELECT player_id,data FROM character_status WHERE save_id=?', (save_id,))}


def mark_character(conn, save_id, member_id, changes, player_id, stamp):
    before = character_status(conn, save_id).get(member_id, {})
    after = {**before, **changes}
    if after == before:
        return
    conn.execute('INSERT INTO character_status (save_id,player_id,data,updated_by,updated_at) VALUES (?,?,?,?,?) '
                 'ON CONFLICT(save_id,player_id) DO UPDATE SET data=excluded.data,'
                 'updated_by=excluded.updated_by,updated_at=excluded.updated_at',
                 (save_id, member_id, json.dumps(after), player_id, stamp))
    touch(conn, save_id)


def mark_token(conn, row, changes, player_id, stamp):
    before = json.loads(row['props'])
    after = {**before, **changes}
    if after != before:
        _set_props(conn, row, after, player_id, stamp)
        touch(conn, row['save_id'])


def _reshape(conn, row, player_id, payload, stamp, pilot):
    """Edit a placed area or a drawing's fill opacity."""
    if row['removed_at']:
        raise ValueError('That area was removed from the map')
    _require_pilot_for(row, pilot, 'edit')
    raw = payload.get('props')
    allowed = {'opacity'} if row['kind'] == DRAWING else {'feet', 'angle', 'color', 'attachedTo', 'opacity'}
    if not isinstance(raw, dict) or not raw or set(raw) - allowed:
        raise ValueError('A drawing changes in fill opacity' if row['kind'] == DRAWING else
                         'An area changes in size, direction, color, fill opacity or attachment')
    _fill_opacity(raw)
    if raw.get('attachedTo') is not None:
        # An area rides along with a creature or character on the same map.
        token = isinstance(raw['attachedTo'], str) and _find(conn, row['save_id'], row['asset_id'], raw['attachedTo'])
        if not token or token['removed_at'] or token['kind'] not in (MARKER, CHARACTER):
            raise ValueError('Attach the area to a token on this map')
        # Where the area sits beside its token, kept as it was drawn.
        raw = {**raw, 'offset': _offset(row, token)}
    elif 'attachedTo' in raw:
        raw = {**raw, 'offset': None}
    if 'feet' in raw:
        _within(raw['feet'], SHORTEST_FEET, LONGEST_FEET, 'A shape runs 1 to 1000 feet')
    if 'angle' in raw:
        _within(raw['angle'], -360, 360, 'Choose a direction for the shape')
    if 'color' in raw and raw['color'] not in COLORS:
        raise ValueError('Choose a color from the list')
    expected = payload.get('expect')
    # Undo names what it expects to find, so it never reverses a later change.
    before = json.loads(row['props'])
    if expected is not None and (not isinstance(expected, dict)
                                 or any(before.get(key) != value for key, value in expected.items())):
        raise ValueError('That area has changed since')
    mark_token(conn, row, raw, player_id, stamp)


def _edit(conn, save_id, asset_id, player_id, payload, stamp, pilot):
    row = _find(conn, save_id, asset_id, payload.get('objectId'))
    if row and row['kind'] in (SHAPE, DRAWING):
        return _reshape(conn, row, player_id, payload, stamp, pilot)
    if not row or row['kind'] != CHARACTER or row['removed_at']:
        row = _marker(conn, save_id, asset_id, payload.get('objectId'))
    changes = _props(payload.get('props'))
    if row['kind'] == CHARACTER:
        if set(changes) - {'locked', *STATUS}:
            raise ValueError('A character token takes its name and portrait from the player')
        marks = {key: changes.pop(key) for key in STATUS if key in changes}
        if marks:
            mark_character(conn, save_id, json.loads(row['props'])['playerId'], marks, player_id, stamp)
    _require_image(conn, save_id, changes)
    mark_token(conn, row, changes, player_id, stamp)


def _free_spot(conn, save_id, asset_id, source, step):
    """The nearest unoccupied x beside a token, to the right first."""
    # A drawing covers ground rather than standing on it.
    taken = [(row['x'], row['y']) for row in _active(conn, save_id, asset_id) if row['kind'] != DRAWING]
    for distance in range(1, MAX_OBJECTS + 1):
        for x in (source['x'] + distance * step, source['x'] - distance * step):
            if LOWEST <= x <= HIGHEST and not any(
                    abs(x - tx) < step / 2 and abs(source['y'] - ty) < step / 2 for tx, ty in taken):
                return x
    return source['x']


def _snap_grid(conn, save_id, asset_id, payload):
    """The grid to settle new pieces on, when the asking browser snaps to it."""
    return _grids(conn, save_id).get(asset_id) if payload.get('snap') is True else None


def _aspect(payload):
    # The page knows the image's shape (width over height); the server does not.
    aspect = payload.get('aspect', 1)
    if type(aspect) not in (int, float) or not math.isfinite(aspect) or not 0.05 <= aspect <= 20:
        raise ValueError('The map image shape is out of range')
    return aspect


def _on_crossing(grid, x, y, aspect):
    """Does this point stand where grid lines cross, as a token dragged there does?"""
    def near(value, corner, side):
        return abs((value - corner) / side - round((value - corner) / side)) < 1e-6
    return near(x, grid['x'], grid['size']) and near(y, grid['y'] * aspect, grid['size'] * aspect)


def _settle(grid, x, y, spaces, aspect, crossing=False):
    """The nearest place where a token this many spaces wide covers whole squares,
    or, with `crossing`, the nearest place where grid lines cross."""
    def axis(value, corner, side):
        # An odd width centers on a square, an even one on a corner.
        origin = corner + (side / 2 if spaces % 2 and not crossing else 0)
        found = origin + math.floor((value - origin) / side + 0.5) * side
        if found > HIGHEST:
            found -= side
        if found < LOWEST:
            found += side
        return found

    return (axis(x, grid['x'], grid['size']),
            axis(y, grid['y'] * aspect, grid['size'] * aspect))


def _open_square(grid, x, y, aspect, taken):
    """Settle a one-space token, moving over to the nearest square none of `taken` holds."""
    near_x, near_y = _settle(grid, x, y, 1, aspect)
    side_x, side_y = grid['size'], grid['size'] * aspect
    # Among the squares within this many of the nearest, one is free if any is.
    reach = range(-len(taken), len(taken) + 1)
    free = []
    for across in reach:
        for down in reach:
            at_x, at_y = near_x + across * side_x, near_y + down * side_y
            if (LOWEST - 1e-9 <= at_x <= HIGHEST + 1e-9 and LOWEST - 1e-9 <= at_y <= HIGHEST + 1e-9
                    and not any(abs(at_x - tx) < side_x / 2 and abs(at_y - ty) < side_y / 2 for tx, ty in taken)):
                free.append((across * across + down * down, down, across, at_x, at_y))
    if not free:
        # More characters than squares: some must share.
        return near_x, near_y
    at_x, at_y = min(free)[3:]
    return min(max(at_x, LOWEST), HIGHEST), min(max(at_y, LOWEST), HIGHEST)


def _duplicate(conn, save_id, asset_id, player_id, payload, stamp):
    object_id = _new_id(payload.get('objectId'))
    if _find(conn, save_id, asset_id, object_id):
        return
    source = _marker(conn, save_id, asset_id, payload.get('sourceId'))
    _require_room(conn, save_id, asset_id)
    original = json.loads(source['props'])
    # A copy is a fresh creature: it starts unmarked.
    props = {**{key: value for key, value in original.items() if key not in STATUS}, 'locked': False}
    if props['label']:
        # "Goblin" becomes "Goblin 1" beside its copy "Goblin 2".
        numbered = re.fullmatch(r'(.*\S) (\d{1,6})', props['label'])
        base = numbered[1] if numbered else props['label']
        pattern = re.compile(re.escape(base) + r' (\d{1,6})')
        used = [int(found[1]) for row in _active(conn, save_id, asset_id)
                if (found := pattern.fullmatch(json.loads(row['props']).get('label', '')))]
        number = max(used, default=0) + 1

        def named(n):
            return f'{base[:MAX_LABEL - len(str(n)) - 1].rstrip()} {n}'

        if not numbered:
            _set_props(conn, source, {**original, 'label': named(number)}, player_id, stamp)
            number += 1
        props['label'] = named(number)
    step = _scales(conn, save_id).get(asset_id, DEFAULT_SCALE) * props['size']
    near = {'x': source['x'], 'y': source['y']}
    grid = _snap_grid(conn, save_id, asset_id, payload)
    if grid:
        aspect = _aspect(payload)
        # A copy of a token standing where grid lines cross stands on a crossing too.
        crossing = _on_crossing(grid, near['x'], near['y'], aspect)
        near['x'], near['y'] = _settle(grid, near['x'], near['y'], props['size'], aspect, crossing)
        step = grid['size'] * props['size']
    x = _free_spot(conn, save_id, asset_id, near, step)
    _insert(conn, save_id, asset_id, object_id, MARKER, x, near['y'], props, player_id, stamp)
    touch(conn, save_id)


def _remove_or_restore(conn, save_id, asset_id, player_id, payload, stamp, pilot=False):
    ids = payload.get('objectIds')
    if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_OBJECTS:
        raise ValueError('Choose tokens on this map')
    rows = [_find(conn, save_id, asset_id, object_id) for object_id in ids]
    if any(not row or row['kind'] not in (MARKER, SHAPE, DRAWING) for row in rows):
        raise ValueError('Choose tokens on this map')
    removing = payload['op'] == 'remove'
    for row in rows:
        _require_pilot_for(row, pilot, 'remove' if removing else 'restore')
    # Tokens already in the requested state are left alone, so retries are harmless.
    changing = {row['id'] for row in rows if bool(row['removed_at']) != removing}
    if not changing:
        return
    if not removing:
        _require_room(conn, save_id, asset_id, len(changing))
    for object_id in changing:
        conn.execute('UPDATE map_objects SET removed_by=?,removed_at=?,updated_by=?,updated_at=? '
                     'WHERE save_id=? AND asset_id=? AND id=?',
                     (player_id if removing else None, stamp if removing else None, player_id, stamp,
                      save_id, asset_id, object_id))
    touch(conn, save_id)


def _rescale(conn, save_id, asset_id, payload):
    scale = payload.get('scale')
    if type(scale) not in (int, float) or not math.isfinite(scale) or not MIN_SCALE <= scale <= MAX_SCALE:
        raise ValueError('Choose a token size within the slider range')
    scales = _scales(conn, save_id)
    if scales.get(asset_id) != scale:
        scales[asset_id] = scale
        conn.execute('UPDATE saves SET map_token_scales=? WHERE id=?', (json.dumps(scales), save_id))
        touch(conn, save_id)


def _deployed(conn, save_id, asset_id):
    """The character tokens now on a map."""
    return [row for row in _active(conn, save_id, asset_id) if row['kind'] == CHARACTER]


def _detach_character_areas(conn, save_id, asset_id, character_ids, player_id, stamp):
    # Include removed areas so restoring one cannot revive an old attachment.
    rows = conn.execute('SELECT * FROM map_objects WHERE save_id=? AND asset_id=? AND kind=?',
                        (save_id, asset_id, SHAPE)).fetchall()
    for row in rows:
        props = json.loads(row['props'])
        if props.get('attachedTo') in character_ids:
            _set_props(conn, row, {**props, 'attachedTo': None, 'offset': None}, player_id, stamp)


def _put(conn, save_id, asset_id, object_id, kind, x, y, props, player_id, stamp):
    """Add an object, or bring a removed one back at a new place."""
    conn.execute('INSERT INTO map_objects (save_id,asset_id,id,kind,x,y,props,created_by,updated_by,updated_at) '
                 'VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(save_id,asset_id,id) DO UPDATE SET '
                 'x=excluded.x,y=excluded.y,props=excluded.props,updated_by=excluded.updated_by,'
                 'updated_at=excluded.updated_at,removed_by=NULL,removed_at=NULL',
                 (save_id, asset_id, object_id, kind, x, y, json.dumps(props), player_id, player_id, stamp))


def _hide(conn, row, player_id, stamp):
    conn.execute('UPDATE map_objects SET removed_by=?,removed_at=?,updated_by=?,updated_at=? '
                 'WHERE save_id=? AND asset_id=? AND id=?',
                 (player_id, stamp, player_id, stamp, row['save_id'], row['asset_id'], row['id']))


def _ring(center, count, step, aspect):
    """Positions around a point, spaced in image-width units and kept within bounds."""
    radius = 0 if count < 2 else step * max(1.8, count * 2.2 / math.tau)
    offsets = [(radius * math.cos(math.tau * i / count - math.pi / 2),
                radius * math.sin(math.tau * i / count - math.pi / 2) * aspect) for i in range(count)]

    def fitted(value, spread):
        # Slide the whole ring inward at an edge, so pieces are not piled up there.
        return min(max(value, LOWEST - min(spread)), HIGHEST - max(spread))

    x = fitted(center[0], [offset[0] for offset in offsets])
    y = fitted(center[1], [offset[1] for offset in offsets])
    return [(min(max(x + dx, LOWEST), HIGHEST), min(max(y + dy, LOWEST), HIGHEST)) for dx, dy in offsets]


def _deploy(conn, save_id, asset_id, player_id, payload, stamp):
    # Already deployed: a second press, or another player's, changes nothing.
    if _deployed(conn, save_id, asset_id):
        return
    party = _find(conn, save_id, asset_id, PARTY)
    if not party or party['removed_at']:
        raise ValueError('Place the party token first')
    aspect = _aspect(payload)
    players = [row['id'] for row in conn.execute('SELECT id FROM players WHERE save_id=? ORDER BY rowid', (save_id,))]
    _require_room(conn, save_id, asset_id, len(players) - 1)
    step = _scales(conn, save_id).get(asset_id, DEFAULT_SCALE)
    grid = _snap_grid(conn, save_id, asset_id, payload)
    if grid:
        # The ring starts at least a square wide, so most settle apart by themselves.
        step = max(step, grid['size'])
    # Earlier saves can still have areas attached to characters already gathered.
    _detach_character_areas(conn, save_id, asset_id, {CHARACTER_ID + member for member in players}, player_id, stamp)
    _hide(conn, party, player_id, stamp)
    taken = []
    for member, (x, y) in zip(players, _ring((party['x'], party['y']), len(players), step, aspect)):
        if grid:
            # Coarse squares can still draw two to one place, as at the map's edge.
            x, y = _open_square(grid, x, y, aspect, taken)
            taken.append((x, y))
        _put(conn, save_id, asset_id, CHARACTER_ID + member, CHARACTER, x, y,
             {'playerId': member, 'locked': False}, player_id, stamp)
    touch(conn, save_id)


def _gather(conn, save_id, asset_id, player_id, payload, stamp):
    characters = _deployed(conn, save_id, asset_id)
    if not characters:
        return
    x, y = (sum(row[axis] for row in characters) / len(characters) for axis in ('x', 'y'))
    grid = _snap_grid(conn, save_id, asset_id, payload)
    if grid:
        x, y = _settle(grid, x, y, 1, _aspect(payload))
    _detach_character_areas(conn, save_id, asset_id, {row['id'] for row in characters}, player_id, stamp)
    for row in characters:
        _hide(conn, row, player_id, stamp)
    _put(conn, save_id, asset_id, PARTY, PARTY, x, y, {}, player_id, stamp)
    touch(conn, save_id)


def update(conn, save_id, player_id, session_id, payload, stamp, pilot=False):
    """Select the shared map or change the objects on a map. Any player may do either,
    except that only Pilot Mode draws, moves or removes fog."""
    asset_id = payload.get('assetId')
    if not _revealed(conn, save_id, asset_id):
        raise ValueError('Choose a map that has been revealed to the party')
    op = payload.get('op')
    if op == 'select':
        changed = conn.execute('UPDATE saves SET table_map_asset_id=? WHERE id=? AND '
                               'table_map_asset_id IS NOT ?', (asset_id, save_id, asset_id)).rowcount
        if changed:
            touch(conn, save_id)
            # Choosing the map is table news; moving objects on it is not.
            conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
        if changed and session_id:
            conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) '
                         'VALUES (?,?,?,?,?,?)', (save_id, session_id, player_id, 'table_map_selected',
                                                  json.dumps({'assetId': asset_id}), stamp))
    elif op == 'move':
        _move(conn, save_id, asset_id, player_id, payload, stamp, pilot)
    elif op == 'create':
        _create(conn, save_id, asset_id, player_id, payload, stamp)
    elif op == 'update':
        _edit(conn, save_id, asset_id, player_id, payload, stamp, pilot)
    elif op == 'duplicate':
        _duplicate(conn, save_id, asset_id, player_id, payload, stamp)
    elif op in ('remove', 'restore'):
        _remove_or_restore(conn, save_id, asset_id, player_id, payload, stamp, pilot)
    elif op == 'scale':
        _rescale(conn, save_id, asset_id, payload)
    elif op == 'grid':
        _calibrate(conn, save_id, asset_id, payload)
    elif op == 'lines':
        _draw_lines(conn, save_id, asset_id, payload)
    elif op == 'shape':
        _shape(conn, save_id, asset_id, player_id, payload, stamp)
    elif op == 'draw':
        _draw(conn, save_id, asset_id, player_id, payload, stamp, pilot)
    elif op == 'deploy':
        _deploy(conn, save_id, asset_id, player_id, payload, stamp)
    elif op == 'gather':
        _gather(conn, save_id, asset_id, player_id, payload, stamp)
    else:
        raise ValueError('Unknown table map action')
