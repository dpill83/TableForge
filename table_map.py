"""Shared table map: which revealed image the table is looking at and the objects
placed on each one. Visual aid only; never AI context.

Positions are normalized image coordinates (0..1 from the top-left corner), so
they do not depend on any viewer's zoom or screen size. Each map keeps its own
objects, and each object is stored separately. The last committed move wins.
"""
from contextlib import contextmanager
import json
import math
import threading
import time

# Each map has at most one party marker, always under this object id.
PARTY = 'party'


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


def initialize(conn):
    # Removed objects keep their row, so they can be restored.
    conn.execute('''CREATE TABLE IF NOT EXISTS map_objects (
        save_id TEXT NOT NULL, asset_id TEXT NOT NULL, id TEXT NOT NULL,
        kind TEXT NOT NULL, x REAL NOT NULL, y REAL NOT NULL, props TEXT NOT NULL DEFAULT '{}',
        created_by TEXT, updated_by TEXT, updated_at TEXT NOT NULL,
        removed_by TEXT, removed_at TEXT,
        PRIMARY KEY(save_id, asset_id, id),
        FOREIGN KEY(save_id) REFERENCES saves(id))''')
    columns = {row['name'] for row in conn.execute('PRAGMA table_info(saves)')}
    if 'table_map_asset_id' not in columns:
        # NULL: no shared map chosen yet. Older saves start that way.
        conn.execute('ALTER TABLE saves ADD COLUMN table_map_asset_id TEXT')
    if 'map_revision' not in columns:
        conn.execute('ALTER TABLE saves ADD COLUMN map_revision INTEGER NOT NULL DEFAULT 0')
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
    save = conn.execute('SELECT table_map_asset_id,map_revision FROM saves WHERE id=?', (save_id,)).fetchone()
    asset_id = save['table_map_asset_id'] if save else None
    objects, tokens = {}, {}
    for row in conn.execute(
            'SELECT o.* FROM map_objects o JOIN revealed_assets r '
            'ON r.save_id=o.save_id AND r.asset_id=o.asset_id '
            'WHERE o.save_id=? AND o.removed_at IS NULL ORDER BY o.rowid', (save_id,)):
        objects.setdefault(row['asset_id'], []).append(
            {'id': row['id'], 'kind': row['kind'], 'x': row['x'], 'y': row['y'],
             'props': json.loads(row['props']), 'updatedBy': row['updated_by'], 'updatedAt': row['updated_at']})
        if row['id'] == PARTY:
            # The party marker in the shape the current page reads.
            tokens[row['asset_id']] = {'x': row['x'], 'y': row['y'],
                                       'movedBy': row['updated_by'], 'movedAt': row['updated_at']}
    # Revisions are comparable only within one epoch (this server run, until a restore).
    return {'assetId': asset_id if _revealed(conn, save_id, asset_id) else None,
            'epoch': CHANGES.epoch, 'revision': save['map_revision'] if save else 0,
            'objects': objects, 'tokens': tokens}


def _coordinate(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError('Token position must be inside the map')
    return float(value)


def _move(conn, save_id, asset_id, player_id, payload, stamp):
    # Moves name their map, so a move made just before someone switches maps
    # lands on the map it was made on, never on the newly selected one.
    object_id = payload.get('objectId', PARTY)
    if not isinstance(object_id, str):
        raise ValueError('Choose a token on this map')
    x, y = _coordinate(payload.get('x')), _coordinate(payload.get('y'))
    row = conn.execute('SELECT removed_at FROM map_objects WHERE save_id=? AND asset_id=? AND id=?',
                       (save_id, asset_id, object_id)).fetchone()
    if row and not row['removed_at']:
        conn.execute('UPDATE map_objects SET x=?,y=?,updated_by=?,updated_at=? '
                     'WHERE save_id=? AND asset_id=? AND id=?',
                     (x, y, player_id, stamp, save_id, asset_id, object_id))
    elif row:
        raise ValueError('That token was removed from the map')
    elif object_id == PARTY:
        # Moving the party marker for the first time places it.
        conn.execute('INSERT INTO map_objects (save_id,asset_id,id,kind,x,y,created_by,updated_by,updated_at) '
                     'VALUES (?,?,?,?,?,?,?,?,?)',
                     (save_id, asset_id, PARTY, PARTY, x, y, player_id, player_id, stamp))
    else:
        raise ValueError('Choose a token on this map')
    touch(conn, save_id)


def update(conn, save_id, player_id, session_id, payload, stamp):
    """Select the shared map or move an object on a map. Any player may do either."""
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
        _move(conn, save_id, asset_id, player_id, payload, stamp)
    else:
        raise ValueError('Unknown table map action')
