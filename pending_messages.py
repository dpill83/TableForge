"""Players revise their own messages until the AI-DM starts the next beat.

A message is pending while it sits after the latest AI-DM narration. Once a
beat is narrated its messages are history and never change again.

Nothing is destroyed: an edit keeps the text it replaced, and a delete only
hides the message. Neither the replaced text nor a deleted message is shown to
players or sent to the AI-DM.
"""

MAX_BODY = 20000


def initialize(conn):
    columns = {row['name'] for row in conn.execute('PRAGMA table_info(messages)')}
    if 'edited_at' not in columns:
        conn.execute('ALTER TABLE messages ADD COLUMN edited_at TEXT')
    if 'deleted_at' not in columns:
        conn.execute('ALTER TABLE messages ADD COLUMN deleted_at TEXT')
    conn.execute('''CREATE TABLE IF NOT EXISTS message_revisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, save_id TEXT NOT NULL REFERENCES saves(id),
        message_id INTEGER NOT NULL REFERENCES messages(id), player_id TEXT NOT NULL,
        action TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL)''')
    conn.execute('CREATE INDEX IF NOT EXISTS message_revisions_message ON message_revisions(message_id)')


def require_pending(conn, save_id, message_id, player_id):
    """The message a player may still change, or a ValueError saying why not."""
    try:
        message_id = int(message_id)
    except (TypeError, ValueError) as error:
        raise ValueError('Choose a message to change') from error
    message = conn.execute('SELECT * FROM messages WHERE save_id=? AND id=? AND deleted_at IS NULL',
                           (save_id, message_id)).fetchone()
    if not message or message['kind'] != 'player':
        raise ValueError('That message can no longer be changed')
    if message['player_id'] != player_id:
        raise ValueError('You can change only your own messages')
    narrated = conn.execute("SELECT MAX(id) FROM messages WHERE save_id=? AND kind='ai'", (save_id,)).fetchone()[0]
    if narrated is not None and message_id < narrated:
        raise ValueError('The AI-DM has already answered that message')
    return message


def edit(conn, save_id, message, player_id, text, has_images, stamp):
    body = str(text or '').strip()
    if len(body) > MAX_BODY or (not body and not has_images):
        raise ValueError('Message must contain 1 to 20,000 characters')
    if body == message['body']:
        return False
    conn.execute('INSERT INTO message_revisions (save_id,message_id,player_id,action,body,created_at) VALUES (?,?,?,?,?,?)',
                 (save_id, message['id'], player_id, 'edit', message['body'], stamp))
    conn.execute('UPDATE messages SET body=?,edited_at=? WHERE id=?', (body, stamp, message['id']))
    return True


def delete(conn, save_id, message, player_id, stamp):
    conn.execute('INSERT INTO message_revisions (save_id,message_id,player_id,action,body,created_at) VALUES (?,?,?,?,?,?)',
                 (save_id, message['id'], player_id, 'delete', message['body'], stamp))
    conn.execute('UPDATE messages SET deleted_at=? WHERE id=?', (stamp, message['id']))
