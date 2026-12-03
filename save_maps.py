"""Maps added during play.

They belong to the save, not the cartridge: the mounted package stays untouched
and other playthroughs of it never see them. Visibility uses revealed_assets, as
cartridge images do, so the shared table map treats both alike.
"""
import hashlib
import uuid

PREFIX = 'added-'
MAX_NAME = 80


def initialize(conn):
    conn.execute('''
        CREATE TABLE IF NOT EXISTS added_maps (
            id TEXT PRIMARY KEY, save_id TEXT NOT NULL, name TEXT NOT NULL,
            mime TEXT NOT NULL, image BLOB NOT NULL, sha256 TEXT NOT NULL,
            source_attachment_id TEXT, added_by TEXT NOT NULL, added_at TEXT NOT NULL,
            removed_by TEXT, removed_at TEXT,
            UNIQUE(save_id, sha256),
            FOREIGN KEY(save_id) REFERENCES saves(id),
            FOREIGN KEY(added_by) REFERENCES players(id),
            FOREIGN KEY(removed_by) REFERENCES players(id)
        )''')


def clean_name(value):
    name = ' '.join(str(value or '').split())
    if not name or len(name) > MAX_NAME:
        raise ValueError(f'Enter a map name of 1 to {MAX_NAME} characters')
    return name


def listing(conn, save_id):
    return [dict(row) for row in conn.execute(
        'SELECT m.id,m.name,m.mime,m.added_at,p.character AS added_by_character '
        'FROM added_maps m JOIN players p ON p.id=m.added_by '
        'WHERE m.save_id=? AND m.removed_at IS NULL ORDER BY m.rowid', (save_id,))]


def find(conn, save_id, map_id):
    row = conn.execute('SELECT * FROM added_maps WHERE save_id=? AND id=? AND removed_at IS NULL',
                       (save_id, map_id)).fetchone()
    if not row:
        raise ValueError('That map is no longer in this save')
    return row


def shared_attachments(conn, save_id):
    """Chat images already visible in the party's Maps. Never reports hidden maps."""
    return {row['source_attachment_id'] for row in conn.execute(
        'SELECT m.source_attachment_id FROM added_maps m JOIN revealed_assets r '
        'ON r.save_id=m.save_id AND r.asset_id=m.id '
        'WHERE m.save_id=? AND m.source_attachment_id IS NOT NULL AND m.removed_at IS NULL', (save_id,))}


def add(conn, save_id, player_id, name, mime, data, stamp, attachment_id=None):
    """Store a map once per save and return (id, changed, newly_revealed).

    An upload starts hidden. A chat image is revealed at once because the table
    has already seen it. Repeating either, including a retried request, reuses
    the stored map.
    """
    digest = hashlib.sha256(data).hexdigest()
    from_chat = attachment_id is not None
    row = conn.execute('SELECT * FROM added_maps WHERE save_id=? AND sha256=?', (save_id, digest)).fetchone()
    if not row:
        map_id = PREFIX + uuid.uuid4().hex[:16]
        conn.execute(
            'INSERT INTO added_maps (id,save_id,name,mime,image,sha256,source_attachment_id,added_by,added_at) '
            'VALUES (?,?,?,?,?,?,?,?,?)',
            (map_id, save_id, name, mime, data, digest, attachment_id, player_id, stamp))
        return map_id, True, from_chat and reveal(conn, save_id, map_id, player_id, stamp)
    changed = False
    if row['removed_at']:
        # Adding a removed map again starts over, including its visibility.
        conn.execute('UPDATE added_maps SET name=?,added_by=?,added_at=?,source_attachment_id=?,'
                     'removed_by=NULL,removed_at=NULL WHERE id=?',
                     (name, player_id, stamp, attachment_id, row['id']))
        changed = True
    elif from_chat and row['source_attachment_id'] != attachment_id:
        conn.execute('UPDATE added_maps SET source_attachment_id=? WHERE id=?', (attachment_id, row['id']))
        changed = True
    revealed = from_chat and reveal(conn, save_id, row['id'], player_id, stamp)
    return row['id'], changed or revealed, revealed


def reveal(conn, save_id, map_id, player_id, stamp):
    row = find(conn, save_id, map_id)
    return conn.execute('INSERT OR IGNORE INTO revealed_assets (save_id,asset_id,path,media_type,revealed_by,revealed_at) '
                        'VALUES (?,?,?,?,?,?)', (save_id, map_id, row['name'], row['mime'], player_id, stamp)).rowcount > 0


def remove(conn, save_id, map_id, player_id, stamp):
    """Take a map out of Maps. The row stays, like a removed party note."""
    find(conn, save_id, map_id)
    conn.execute('UPDATE added_maps SET removed_by=?,removed_at=? WHERE id=?', (player_id, stamp, map_id))
    conn.execute('DELETE FROM revealed_assets WHERE save_id=? AND asset_id=?', (save_id, map_id))
