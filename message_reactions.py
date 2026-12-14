"""Emoji reactions on chat messages (D-056).

Reactions are social only. They never touch Ready, beats or messages, are never
sent to the AI-DM, and deliberately leave saves.updated_at alone, so a reaction
does not reorder the save list or refresh a Pilot's context preview.
"""

# Keep in step with EMOJI in web/js/reactions.js.
EMOJI = ('❤️', '👍', '👎', '‼️', '😂', '🔥')


def initialize(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS message_reactions (
        save_id TEXT NOT NULL REFERENCES saves(id),
        message_id INTEGER NOT NULL REFERENCES messages(id),
        player_id TEXT NOT NULL REFERENCES players(id),
        emoji TEXT NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY(message_id, player_id, emoji))''')
    conn.execute('CREATE INDEX IF NOT EXISTS message_reactions_save ON message_reactions(save_id)')


def visible(conn, save_id):
    return [{'messageId': row['message_id'], 'playerId': row['player_id'], 'emoji': row['emoji']}
            for row in conn.execute(
                'SELECT r.message_id,r.player_id,r.emoji FROM message_reactions r JOIN messages m ON m.id=r.message_id '
                'WHERE r.save_id=? AND m.deleted_at IS NULL ORDER BY r.message_id,r.created_at,r.rowid', (save_id,))]


def change(conn, save_id, message_id, player_id, emoji, on, stamp):
    """Set one reaction on or off. Says which, not "toggle", so a retry is harmless."""
    if emoji not in EMOJI:
        raise ValueError('Choose one of the available reactions')
    if type(on) is not bool:
        raise ValueError('Say whether the reaction is on or off')
    try:
        message_id = int(message_id)
    except (TypeError, ValueError) as error:
        raise ValueError('Choose a message to react to') from error
    if not conn.execute('SELECT 1 FROM messages WHERE save_id=? AND id=? AND deleted_at IS NULL',
                        (save_id, message_id)).fetchone():
        raise ValueError('That message is no longer available')
    if on:
        conn.execute('INSERT OR IGNORE INTO message_reactions (save_id,message_id,player_id,emoji,created_at) '
                     'VALUES (?,?,?,?,?)', (save_id, message_id, player_id, emoji, stamp))
    else:
        conn.execute('DELETE FROM message_reactions WHERE save_id=? AND message_id=? AND player_id=? AND emoji=?',
                     (save_id, message_id, player_id, emoji))
