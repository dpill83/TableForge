"""Local TableForge server. Start with: python3 server.py"""
import argparse
import base64
import binascii
import hashlib
import http.client
import io
import json
import mimetypes
import os
import re
import queue
import socket
import sqlite3
import threading
import time
import uuid
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import ai
import character_voices
import adventure_records
import combat
import build_info
import backups
import campaign_handoff
import chat_export
import metering
import scene_images
import module_context
import cartridge_geometry
import narration_choices
import narration_pacing
from narration_stream import NarrationPreviews, contains_control, preview_text
import opening_flow
import message_reactions
import pending_messages
import runtime_prompts
import table_map
import turn_order
import travel_offer
import adventure_end
import treasure
import passive_discovery
import public_questions
import character_imports
import party_inventory
import read_aloud
import table_speaker
import facts
import chapters
import rewards
import save_maps
from local_config import load_env

ROOT = Path(__file__).resolve().parent
load_env(ROOT / '.env')
WEB = ROOT / "web"
STATBLOCK_SITE = ROOT / "tools" / "statblockforge" / "site"
STATBLOCK_PREFIX = "/tools/statblockforge/"
NOTIFICATION_SOUND_TYPES = {'.wav': 'audio/wav', '.mp3': 'audio/mpeg', '.ogg': 'audio/ogg', '.m4a': 'audio/mp4'}


def notification_sounds():
    """Sound files the host placed in web/sounds for AI-DM notifications."""
    folder = WEB / 'sounds'
    if not folder.is_dir():
        return []
    # Files in a subfolder are listed as "Folder/name.mp3" so the picker can group them.
    found = (f.relative_to(folder).as_posix() for f in folder.rglob('*')
             if f.is_file() and f.suffix.lower() in NOTIFICATION_SOUND_TYPES
             and not any(part.startswith('.') for part in f.relative_to(folder).parts))
    return sorted(found, key=lambda name: (name.count('/'), name.lower()))


def notification_sound_renames(sounds):
    """Resolve saved browser choices through the host's local rename map."""
    try:
        renames = json.loads((WEB / 'sounds' / 'renames.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(renames, dict):
        return {}
    available = set(sounds)
    return {
        old: new for old, new in renames.items()
        if old not in available and isinstance(new, str) and new in available
    }


DATA = Path(os.environ.get("TABLEFORGE_DATA", ROOT / "data"))
LOCK = threading.RLock()
# A GM Map image a Pilot sent to the shared chat. Shown to the table; never AI context.
ASSET_SHARED = 'asset_shared'
# save_id -> 'advance' | 'ask' | 'summary' | 'summary-advance' while the AI-DM is generating.
GENERATING = {}
# save_id -> threading.Event for a running automatic summary; it never holds GENERATING.
AUTO_SUMMARY = {}
ADVENTURE_RECORD_WORKERS = set()
AUTO_SUMMARIES = True
AUTO_SUMMARY_WAIT = 120
AUTO_SUMMARY_ROUNDS = 6
# save_id -> {player_id: monotonic expiry}; presence only, never saved.
TYPING = {}
TYPING_SECONDS = 6
# save_id -> temporary full payload captures; audit metadata is persisted separately.
AI_REQUEST_LOGS = {}
NARRATION_PREVIEWS = NarrationPreviews()
READ_ALOUD_VOICES = read_aloud.RecentVoices()
TABLE_SPEAKERS = table_speaker.TableSpeakers()
COMBAT_GENERATION_TIMEOUT = 180
MAX_REQUEST = 32 * 1024 * 1024
# Keep ZIP uploads below the public proxy's request limit without base64 overhead.
MAX_CARTRIDGE_BYTES = 90 * 1024 * 1024
MAX_UNPACKED_CARTRIDGE_BYTES = 512 * 1024 * 1024
MAX_PORTRAIT_BYTES = 5 * 1024 * 1024
MAX_CHARACTER_NAME = 80
MAX_CHAT_IMAGE_BYTES = 20 * 1024 * 1024
MAX_CHAT_IMAGES = 4
# Keeps a full message (base64 JSON) under the request limit.
MAX_CHAT_IMAGES_TOTAL_BYTES = 40 * 1024 * 1024
CHAT_IMAGES_TABLE = '''CREATE TABLE IF NOT EXISTS {name} (
                id TEXT PRIMARY KEY, save_id TEXT NOT NULL,
                message_id INTEGER NOT NULL, player_id TEXT NOT NULL,
                mime TEXT NOT NULL, image BLOB NOT NULL, created_at TEXT NOT NULL,
                position INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY(save_id) REFERENCES saves(id),
                FOREIGN KEY(message_id) REFERENCES messages(id),
                FOREIGN KEY(player_id) REFERENCES players(id)
            )'''
PORTRAIT_SIGNATURES = {
    'image/png': lambda data: data.startswith(b'\x89PNG\r\n\x1a\n'),
    'image/jpeg': lambda data: data.startswith(b'\xff\xd8\xff') and data.endswith(b'\xff\xd9'),
    'image/webp': lambda data: data.startswith(b'RIFF') and data[8:12] == b'WEBP',
}
ASSET_MIMES = {'image/png', 'image/jpeg', 'image/webp'}
REQUIRED = ("module.md", "run-data.json", runtime_prompts.RESOURCE)
OPTIONAL = ("cast.json", "cast.md", "continuity.json", "scenes.json", "music-cues.json", "map-art-brief.md")
RESOURCE_KEYS = {
    'module.md': 'module', 'run-data.json': 'runData',
    runtime_prompts.RESOURCE: 'stage3Prompt',
    'cast.json': 'cast', 'cast.md': 'castMarkdown',
    'continuity.json': 'continuity', 'scenes.json': 'scenes',
    'music-cues.json': 'musicCues', 'map-art-brief.md': 'mapArtBrief',
}


class StaleBeat(ValueError):
    """A contribution was drafted for a beat the table has already left."""

    def __init__(self, beat):
        super().__init__('The AI-DM continued while you were writing. Review your message before sending it.')
        self.beat = beat


def utc():
    return datetime.now(timezone.utc).isoformat()


def chat_image_payloads(payload):
    """The images a chat request carries, in order: `images`, or an older client's single `image`."""
    if payload.get('images') is not None:
        if not isinstance(payload['images'], list):
            raise ValueError('Choose a PNG, JPEG, or WebP image up to 20 MB')
        return payload['images']
    return [] if payload.get('image') is None else [payload['image']]


def decode_chat_images(payload):
    """Return [(mime, bytes), ...] in attachment order; [] when the message has no images."""
    images = chat_image_payloads(payload)
    if len(images) > MAX_CHAT_IMAGES:
        raise ValueError(f'Attach up to {MAX_CHAT_IMAGES} images per message')
    decoded = []
    for image in images:
        if not isinstance(image, dict):
            raise ValueError('Choose a PNG, JPEG, or WebP image up to 20 MB')
        mime, encoded = image.get('mime'), image.get('data')
        if mime not in PORTRAIT_SIGNATURES or not isinstance(encoded, str) or len(encoded) > ((MAX_CHAT_IMAGE_BYTES + 2) // 3) * 4:
            raise ValueError('Choose a PNG, JPEG, or WebP image up to 20 MB')
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError('Image data is invalid') from error
        if not data or len(data) > MAX_CHAT_IMAGE_BYTES or not PORTRAIT_SIGNATURES[mime](data):
            raise ValueError('Image data is invalid')
        decoded.append((mime, data))
    if sum(len(data) for _, data in decoded) > MAX_CHAT_IMAGES_TOTAL_BYTES:
        raise ValueError('Attached images must total 40 MB or less')
    return decoded


def stored_chat_images(conn, message_id):
    return [(row['mime'], row['image']) for row in conn.execute(
        'SELECT mime,image FROM chat_images WHERE message_id=? ORDER BY position', (message_id,))]


def insert_chat_images(conn, save_id, message_id, player_id, images):
    stamp = utc()
    for position, (mime, data) in enumerate(images):
        conn.execute('INSERT INTO chat_images (id,save_id,message_id,player_id,mime,image,created_at,position) '
                     'VALUES (?,?,?,?,?,?,?,?)', (str(uuid.uuid4()), save_id, message_id, player_id, mime, data, stamp, position))


@contextmanager
def db():
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATA / "tableforge.sqlite3")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize():
    with db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS cartridges (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, source TEXT NOT NULL,
                resources TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS saves (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, cartridge_id TEXT NOT NULL,
                mode TEXT NOT NULL DEFAULT 'normal', beat INTEGER NOT NULL DEFAULT 1,
                opening_stage TEXT NOT NULL DEFAULT 'exploration',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                FOREIGN KEY(cartridge_id) REFERENCES cartridges(id)
            );
            CREATE TABLE IF NOT EXISTS players (
                id TEXT PRIMARY KEY, save_id TEXT NOT NULL, name TEXT NOT NULL,
                character TEXT NOT NULL, ready INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY(save_id) REFERENCES saves(id)
            );
            CREATE TABLE IF NOT EXISTS party_inventory (
                save_id TEXT PRIMARY KEY REFERENCES saves(id), body TEXT NOT NULL, revision TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS character_imports (
                player_id TEXT PRIMARY KEY REFERENCES players(id),
                save_id TEXT NOT NULL REFERENCES saves(id),
                profile TEXT NOT NULL, revision TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS player_portraits (
                player_id TEXT PRIMARY KEY, save_id TEXT NOT NULL,
                mime TEXT NOT NULL, image BLOB NOT NULL, updated_at TEXT NOT NULL,
                FOREIGN KEY(player_id) REFERENCES players(id),
                FOREIGN KEY(save_id) REFERENCES saves(id)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT, save_id TEXT NOT NULL,
                player_id TEXT, kind TEXT NOT NULL, name TEXT NOT NULL,
                body TEXT NOT NULL, created_at TEXT NOT NULL,
                FOREIGN KEY(save_id) REFERENCES saves(id)
            );
            CREATE TABLE IF NOT EXISTS pilot_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT, save_id TEXT NOT NULL,
                player_id TEXT, kind TEXT NOT NULL, name TEXT NOT NULL,
                body TEXT NOT NULL, created_at TEXT NOT NULL,
                FOREIGN KEY(save_id) REFERENCES saves(id)
            );
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY, save_id TEXT NOT NULL, number INTEGER NOT NULL,
                started_at TEXT NOT NULL, ended_at TEXT, ended_by TEXT,
                participants TEXT NOT NULL, UNIQUE(save_id, number),
                FOREIGN KEY(save_id) REFERENCES saves(id)
            );
            CREATE TABLE IF NOT EXISTS session_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, save_id TEXT NOT NULL,
                session_id TEXT NOT NULL, player_id TEXT, kind TEXT NOT NULL,
                body TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
                FOREIGN KEY(save_id) REFERENCES saves(id),
                FOREIGN KEY(session_id) REFERENCES sessions(id)
            );
            CREATE TABLE IF NOT EXISTS checkpoints (
                id INTEGER PRIMARY KEY AUTOINCREMENT, save_id TEXT NOT NULL,
                session_id TEXT NOT NULL UNIQUE, beat INTEGER NOT NULL,
                mode TEXT NOT NULL, last_message_id INTEGER,
                ready TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
                FOREIGN KEY(save_id) REFERENCES saves(id),
                FOREIGN KEY(session_id) REFERENCES sessions(id)
            );
            CREATE TABLE IF NOT EXISTS summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT, save_id TEXT NOT NULL,
                through_message_id INTEGER NOT NULL, based_on INTEGER,
                body TEXT NOT NULL, player_id TEXT, created_at TEXT NOT NULL,
                FOREIGN KEY(save_id) REFERENCES saves(id),
                FOREIGN KEY(based_on) REFERENCES summaries(id)
            );
            CREATE TABLE IF NOT EXISTS ai_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                save_id TEXT NOT NULL, session_id TEXT NOT NULL,
                purpose TEXT NOT NULL, model TEXT NOT NULL,
                input_tokens INTEGER, cached_tokens INTEGER NOT NULL DEFAULT 0,
                cache_write_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER, total_tokens INTEGER,
                estimated_cost_usd REAL, service_tier TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(save_id) REFERENCES saves(id),
                FOREIGN KEY(session_id) REFERENCES sessions(id)
            );
            CREATE TABLE IF NOT EXISTS ai_requests (
                id TEXT PRIMARY KEY, save_id TEXT NOT NULL, session_id TEXT NOT NULL,
                purpose TEXT NOT NULL, provider TEXT NOT NULL,
                configured_model TEXT, requested_model TEXT, reported_model TEXT,
                routing TEXT, status TEXT NOT NULL,
                started_at TEXT NOT NULL, finished_at TEXT, error TEXT,
                FOREIGN KEY(save_id) REFERENCES saves(id),
                FOREIGN KEY(session_id) REFERENCES sessions(id)
            );
            CREATE INDEX IF NOT EXISTS ai_requests_save ON ai_requests(save_id, started_at);
            CREATE TABLE IF NOT EXISTS party_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT, save_id TEXT NOT NULL,
                category TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
                created_by TEXT, created_at TEXT NOT NULL,
                updated_by TEXT, updated_at TEXT NOT NULL, removed_at TEXT, removed_by TEXT,
                FOREIGN KEY(save_id) REFERENCES saves(id)
            );
            CREATE TABLE IF NOT EXISTS revealed_assets (
                save_id TEXT NOT NULL, asset_id TEXT NOT NULL, path TEXT NOT NULL,
                media_type TEXT NOT NULL, revealed_by TEXT, revealed_at TEXT NOT NULL,
                PRIMARY KEY(save_id, asset_id),
                FOREIGN KEY(save_id) REFERENCES saves(id)
            );
            CREATE TABLE IF NOT EXISTS narration_prompts (
                sha256 TEXT PRIMARY KEY, snapshot TEXT NOT NULL
            );
        """)
        conn.execute(CHAT_IMAGES_TABLE.format(name='chat_images'))
        # Messages once held at most one image (message_id was UNIQUE). Rebuild those tables
        # so a message can carry several; existing images keep position 0.
        if any(index['unique'] and index['origin'] == 'u' for index in conn.execute('PRAGMA index_list(chat_images)')):
            conn.execute('DROP TABLE IF EXISTS chat_images_multi')
            conn.execute(CHAT_IMAGES_TABLE.format(name='chat_images_multi'))
            conn.execute('INSERT INTO chat_images_multi (id,save_id,message_id,player_id,mime,image,created_at,position) '
                         'SELECT id,save_id,message_id,player_id,mime,image,created_at,0 FROM chat_images')
            conn.execute('DROP TABLE chat_images')
            conn.execute('ALTER TABLE chat_images_multi RENAME TO chat_images')
        conn.execute('CREATE INDEX IF NOT EXISTS chat_images_message ON chat_images(message_id,position)')
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(party_notes)')}
        for name, definition in [('revision', 'INTEGER NOT NULL DEFAULT 1'),
                                 ('client_key', 'TEXT'), ('mutation_id', 'TEXT')]:
            if name not in columns:
                conn.execute(f'ALTER TABLE party_notes ADD COLUMN {name} {definition}')
        conn.execute('CREATE UNIQUE INDEX IF NOT EXISTS party_note_client ON party_notes(save_id,client_key) '
                     'WHERE client_key IS NOT NULL')
        public_questions.initialize(conn, utc())
        facts.initialize(conn)
        chapters.initialize(conn)
        rewards.initialize(conn)
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(pilot_messages)')}
        if 'thread_player_id' not in columns:
            # NULL retains the old shared archive without guessing reply ownership.
            conn.execute('ALTER TABLE pilot_messages ADD COLUMN thread_player_id TEXT REFERENCES players(id)')
        conn.execute('CREATE INDEX IF NOT EXISTS pilot_thread ON pilot_messages(save_id,thread_player_id,id)')
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(ai_requests)')}
        if 'player_id' not in columns:
            conn.execute('ALTER TABLE ai_requests ADD COLUMN player_id TEXT REFERENCES players(id)')
        if 'summary_draft_receipt' not in columns:
            conn.execute('ALTER TABLE ai_requests ADD COLUMN summary_draft_receipt TEXT')
        # Diagnostics: the provider's raw reply, and the transcript message it produced.
        if 'response_text' not in columns:
            conn.execute('ALTER TABLE ai_requests ADD COLUMN response_text TEXT')
        if 'message_id' not in columns:
            conn.execute('ALTER TABLE ai_requests ADD COLUMN message_id INTEGER')
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(summaries)')}
        if 'combat_report_ids' not in columns:
            conn.execute("ALTER TABLE summaries ADD COLUMN combat_report_ids TEXT NOT NULL DEFAULT '[]'")
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(ai_usage)')}
        if 'request_id' not in columns:
            conn.execute('ALTER TABLE ai_usage ADD COLUMN request_id TEXT REFERENCES ai_requests(id)')
        conn.execute('CREATE UNIQUE INDEX IF NOT EXISTS ai_usage_request ON ai_usage(request_id) '
                     'WHERE request_id IS NOT NULL')
        # A restarted host must not claim an interrupted provider request is still sending.
        conn.execute("UPDATE ai_requests SET status='interrupted',finished_at=?,error=? WHERE status='sending'",
                     (utc(), 'Host restarted before request completion was recorded',))
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(saves)')}
        if 'narration_prompt_id' not in columns:
            conn.execute('ALTER TABLE saves ADD COLUMN narration_prompt_id TEXT REFERENCES narration_prompts(sha256)')
            legacy_id = runtime_prompts.store(conn, runtime_prompts.legacy_snapshot())
            conn.execute('UPDATE saves SET narration_prompt_id=?', (legacy_id,))
        if 'resource_bindings' not in columns:
            conn.execute('ALTER TABLE saves ADD COLUMN resource_bindings TEXT')
        if 'adventure_title' not in columns:
            conn.execute('ALTER TABLE saves ADD COLUMN adventure_title TEXT')
        if 'format_version' not in columns:
            conn.execute('ALTER TABLE saves ADD COLUMN format_version INTEGER NOT NULL DEFAULT 1')
        if 'arrival_connection_id' not in columns:
            conn.execute('ALTER TABLE saves ADD COLUMN arrival_connection_id TEXT')
        if 'location' not in columns:
            # NULL means the party has not yet reached the site (approach).
            conn.execute('ALTER TABLE saves ADD COLUMN location INTEGER')
        if 'opening_stage' not in columns:
            # Old saves, including untouched saves, keep their prior behavior.
            # Only newly created saves with authored opening setups use stages.
            conn.execute("ALTER TABLE saves ADD COLUMN opening_stage TEXT NOT NULL DEFAULT 'exploration'")
        if 'action_lead_in' not in columns:
            # Narration briefly retells each player's declared action for read-aloud listeners.
            conn.execute('ALTER TABLE saves ADD COLUMN action_lead_in INTEGER NOT NULL DEFAULT 1')
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(messages)')}
        if 'session_id' not in columns:
            conn.execute('ALTER TABLE messages ADD COLUMN session_id TEXT')
        if 'image_id' not in columns:
            conn.execute('ALTER TABLE messages ADD COLUMN image_id TEXT')
        if 'request_id' not in columns:
            # Client-minted per contribution so a retried send can never post twice.
            conn.execute('ALTER TABLE messages ADD COLUMN request_id TEXT')
        if 'choices_json' not in columns:
            conn.execute('ALTER TABLE messages ADD COLUMN choices_json TEXT')
        conn.execute('CREATE UNIQUE INDEX IF NOT EXISTS messages_request ON messages(save_id, request_id) '
                     'WHERE request_id IS NOT NULL')
        pending_messages.initialize(conn)
        message_reactions.initialize(conn)
        character_voices.initialize(conn)
        scene_images.initialize(conn)
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(player_portraits)')}
        for name, kind in (('source_mime', 'TEXT'), ('source_image', 'BLOB'), ('crop_json', 'TEXT')):
            if name not in columns:
                conn.execute(f'ALTER TABLE player_portraits ADD COLUMN {name} {kind}')
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(cartridges)')}
        if 'content_hash' not in columns:
            conn.execute('ALTER TABLE cartridges ADD COLUMN content_hash TEXT')
        for cartridge in list(conn.execute('SELECT id FROM cartridges WHERE content_hash IS NULL')):
            path = DATA / 'cartridges' / (cartridge['id'] + '.zip')
            if path.is_file():
                try:
                    fingerprint = content_fingerprint(read_archive(path.read_bytes()))
                    conn.execute('UPDATE cartridges SET content_hash=? WHERE id=?', (fingerprint, cartridge['id']))
                except (OSError, ValueError, zipfile.BadZipFile):
                    pass
        for save in list(conn.execute('SELECT id,created_at FROM saves WHERE NOT EXISTS (SELECT 1 FROM sessions WHERE sessions.save_id=saves.id)')):
            session_id = str(uuid.uuid4())
            participants = [row['id'] for row in conn.execute('SELECT id FROM players WHERE save_id=? ORDER BY rowid', (save['id'],))]
            conn.execute('INSERT INTO sessions (id,save_id,number,started_at,participants) VALUES (?,?,?,?,?)',
                         (session_id, save['id'], 1, save['created_at'], json.dumps(participants)))
            conn.execute('UPDATE messages SET session_id=? WHERE save_id=? AND session_id IS NULL', (session_id, save['id']))

        combat.initialize(conn, utc())
        adventure_records.initialize(conn)
        table_map.initialize(conn)
        turn_order.initialize(conn)
        save_maps.initialize(conn)


def uploaded_image(payload, noun):
    """The type and bytes of a small PNG, JPEG or WebP sent as base64."""
    mime, encoded = payload.get('mime'), payload.get('data')
    if (not isinstance(mime, str) or mime not in PORTRAIT_SIGNATURES or not isinstance(encoded, str)
            or len(encoded) > ((MAX_PORTRAIT_BYTES + 2) // 3) * 4):
        raise ValueError('Choose a PNG, JPEG, or WebP image up to 5 MB')
    try:
        image = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError(f'{noun} image data is invalid') from error
    if not image or len(image) > MAX_PORTRAIT_BYTES or not PORTRAIT_SIGNATURES[mime](image):
        raise ValueError(f'{noun} image data is invalid')
    return mime, image


def package_manifest(files):
    candidates = [name for name in files if Path(name.replace('\\', '/')).name.lower() == 'manifest.json']
    if not candidates:
        return {}, None
    if len(candidates) > 1:
        raise ValueError('Cartridge contains multiple manifest.json files')
    path = candidates[0]
    try:
        manifest = json.loads(files[path].decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError('manifest.json is not valid UTF-8 JSON') from error
    if not isinstance(manifest, dict):
        raise ValueError('manifest.json must contain an object')
    if manifest.get('format') != 'tableforge-adventure' or type(manifest.get('formatVersion')) is not int or manifest['formatVersion'] != 1:
        raise ValueError('Unsupported cartridge format or formatVersion')
    if not isinstance(manifest.get('resources'), dict):
        raise ValueError('manifest.json resources must contain an object')
    return manifest, path


def package_assets(files, manifest=None, manifest_path=None):
    """Return inert image assets declared by the cartridge manifest."""
    if manifest is None:
        manifest, manifest_path = package_manifest(files)
    declared = manifest.get('assets', [])
    if not isinstance(declared, list):
        raise ValueError('manifest.json assets must contain an array')
    prefix = manifest_path.rsplit('/', 1)[0] + '/' if manifest_path and '/' in manifest_path else ''
    assets, seen = [], set()
    for item in declared:
        if not isinstance(item, dict) or not isinstance(item.get('path'), str) or item.get('mediaType') not in ASSET_MIMES:
            raise ValueError('manifest.json has an invalid image asset')
        candidate = item['path'].replace('\\', '/')
        if candidate not in files and prefix + candidate in files:
            candidate = prefix + candidate
        if candidate not in files:
            raise ValueError('manifest.json image asset is not in the cartridge')
        asset_id = hashlib.sha256(candidate.encode()).hexdigest()[:16]
        if candidate in seen:
            raise ValueError('manifest.json contains a duplicate image asset')
        seen.add(candidate)
        assets.append({'id': asset_id, 'path': candidate, 'mediaType': item['mediaType']})
    return assets


def scene_reference_assets(files):
    """Cartridge artwork usable as an illustration reference, including PNGs not declared in a manifest."""
    assets = []
    for path, data in sorted(files.items()):
        mime = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
                '.webp': 'image/webp'}.get(Path(path).suffix.lower())
        if mime and len(data) <= MAX_PORTRAIT_BYTES and PORTRAIT_SIGNATURES[mime](data):
            assets.append({'id': hashlib.sha256(path.encode()).hexdigest()[:16],
                           'path': path, 'mediaType': mime})
    return assets


def validate_bindings(files, resources, require_manifest=True):
    if not isinstance(resources, dict) or any(key not in RESOURCE_KEYS for key in resources):
        raise ValueError('Invalid resource bindings')
    manifest, manifest_path = package_manifest(files)
    assets = package_assets(files, manifest, manifest_path)
    bindings = {}
    missing = ['manifest.json'] if require_manifest and not manifest_path else []
    invalid = {}
    warnings = {}
    if manifest_path and not str(manifest.get('title') or '').strip():
        invalid['manifest.json'] = 'Manifest needs a title'
    for role in REQUIRED + OPTIONAL:
        path = resources.get(role)
        if path == '':
            path = None
        if path is not None and not isinstance(path, str):
            raise ValueError(f'Invalid binding for {role}')
        bindings[role] = path
        if path is None:
            if role in REQUIRED and (require_manifest or role != runtime_prompts.RESOURCE):
                missing.append(role)
        elif path not in files:
            invalid[role] = 'File is not in the cartridge'
    run_data = None
    prompt_path = bindings[runtime_prompts.RESOURCE]
    if prompt_path in files:
        try:
            runtime_prompts.read_source(files[prompt_path])
        except ValueError as error:
            invalid[runtime_prompts.RESOURCE] = str(error)
    module_path = bindings['module.md']
    run_path = bindings['run-data.json']
    if module_path in files:
        try:
            files[module_path].decode('utf-8')
        except UnicodeDecodeError:
            invalid['module.md'] = 'Module must be UTF-8 text'
    if run_path in files:
        try:
            run_data = json.loads(files[run_path].decode('utf-8'))
            if not isinstance(run_data, dict):
                raise ValueError('Run data must contain a JSON object')
            rooms = run_data.get('rooms')
            if rooms is not None and (not isinstance(rooms, list) or any(
                    not isinstance(room, dict) or type(room.get('roomNumber')) is not int for room in rooms)):
                raise ValueError('Run data rooms must be an array of objects with integer roomNumber values')
            geometry_errors = cartridge_geometry.validate(run_data)
            if geometry_errors:
                invalid['run-data.json'] = 'Invalid cartridge geometry: ' + '; '.join(geometry_errors)
            party = run_data.get('party')
            if party is not None and not isinstance(party, list):
                raise ValueError('Run data party must be an array')
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            invalid['run-data.json'] = 'Run data must contain a UTF-8 JSON object'
    for role in module_context.OPTIONAL_JSON:
        path = bindings[role]
        if path in files:
            try:
                json.loads(files[path].decode('utf-8'))
            except (UnicodeDecodeError, json.JSONDecodeError):
                invalid[role] = 'File must contain valid UTF-8 JSON'
    for role in module_context.OPTIONAL_TEXT:
        path = bindings[role]
        if path in files:
            try:
                files[path].decode('utf-8')
            except UnicodeDecodeError:
                invalid[role] = 'File must contain UTF-8 text'
    if module_path in files and run_data and 'module.md' not in invalid and 'run-data.json' not in invalid:
        try:
            adventure = module_context.Adventure(files[module_path].decode('utf-8'), run_data)
        except ValueError as error:
            invalid['run-data.json'] = str(error)
        else:
            if adventure.treasure_warnings:
                warnings['run-data.json'] = ' '.join(adventure.treasure_warnings)
            if adventure.rooms and not adventure.focused:
                absent = sorted(set(adventure.rooms) - set(adventure.area_sections))
                warnings['module.md'] = ('Full module will be sent because these run-data rooms have no matching '
                                         'Area headings: ' + ', '.join(map(str, absent)))
    setup_players = []
    if run_data:
        for character in run_data.get('party') or []:
            name = str(character.get('name') or '').strip() if isinstance(character, dict) else ''
            if name:
                setup_players.append({'player': '', 'character': name})
    title = str(manifest.get('title') or '').strip()
    if not title and run_data:
        title = str(run_data.get('title') or run_data.get('adventureTitle') or run_data.get('adventureName') or '').strip()
    return {'title': title or 'Untitled Adventure', 'resources': bindings,
            'missing': missing, 'invalid': invalid, 'warnings': warnings, 'manifest': manifest_path,
            'setupPlayers': setup_players, 'assets': assets}


def inspect_cartridge(files):
    manifest, manifest_path = package_manifest(files)
    names = {}
    for path in files:
        names.setdefault(Path(path.replace('\\', '/')).name.lower(), []).append(path)
    bindings = {}
    declared = manifest.get('resources', {})
    prefix = manifest_path.rsplit('/', 1)[0] + '/' if manifest_path and '/' in manifest_path else ''
    for role in REQUIRED + OPTIONAL:
        key = RESOURCE_KEYS[role]
        if key in declared:
            path = declared[key]
            if path is not None and not isinstance(path, str):
                raise ValueError(f'manifest.json has an invalid {key} binding')
            candidate = path.replace('\\', '/') if path else None
            if candidate and candidate not in files and prefix + candidate in files:
                candidate = prefix + candidate
        else:
            matches = names.get(role, [])
            if role == runtime_prompts.RESOURCE:
                matches = [path for name, paths in names.items()
                           if name == role or re.fullmatch(r'stage3-run-prompt-v\d+\.\d+\.\d+\.md', name)
                           for path in paths]
            candidate = matches[0] if len(matches) == 1 else None
        bindings[role] = candidate
    return {**validate_bindings(files, bindings), 'files': sorted(files)}


def read_archive(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if len(archive.infolist()) > 500:
            raise ValueError('Too many files in cartridge')
        if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED_CARTRIDGE_BYTES:
            raise ValueError('Unpacked cartridge is too large')
        files = {}
        for item in archive.infolist():
            if item.is_dir():
                continue
            path = Path(item.filename.replace('\\', '/'))
            if path.is_absolute() or '..' in path.parts or item.file_size > MAX_UNPACKED_CARTRIDGE_BYTES:
                raise ValueError('Unsafe cartridge entry')
            if item.filename in files:
                raise ValueError('Duplicate cartridge entry')
            files[item.filename] = archive.read(item)
        return files


def content_fingerprint(files):
    digest = hashlib.sha256()
    for name, content in sorted(files.items()):
        encoded = name.replace('\\', '/').encode('utf-8')
        digest.update(len(encoded).to_bytes(4, 'big'))
        digest.update(encoded)
        digest.update(len(content).to_bytes(8, 'big'))
        digest.update(hashlib.sha256(content).digest())
    return digest.hexdigest()


def stored_cartridge_files(cartridge_id):
    path = DATA / 'cartridges' / (cartridge_id + '.zip')
    if not path.is_file():
        raise ValueError('Locate the cartridge for this save')
    return read_archive(path.read_bytes())


def bound_artifacts(state, roles=('run-data.json', 'module.md')):
    """Read viewer inputs from this save's cartridge bindings."""
    files = stored_cartridge_files(state['cartridge']['id'])
    bindings = state['cartridge']['resources']
    artifacts = {}
    for role in roles:
        path = bindings.get(role)
        if path and path in files:
            artifacts[role] = {'path': path, 'text': files[path].decode('utf-8')}
        else:
            artifacts[role] = {'path': path, 'text': None}
    return {'artifacts': artifacts}


def bound_cast(state):
    """Read the bound cast and the stat blocks it can reference."""
    files = stored_cartridge_files(state['cartridge']['id'])
    bindings = state['cartridge']['resources']
    path = bindings.get('cast.json')
    if not path or path not in files:
        return {'path': path, 'text': None}
    try:
        run_data = json.loads(files.get(bindings.get('run-data.json'), b'{}'))
    except ValueError:
        run_data = {}
    stat_blocks = run_data.get('statBlocks') if isinstance(run_data, dict) else None
    return {
        'path': path, 'text': files[path].decode('utf-8'),
        'statBlocks': stat_blocks if isinstance(stat_blocks, list) else [],
    }


def cartridge_monsters(state):
    """List the cartridge's StatblockForge .monster files so Pilot can hand one to a player."""
    files = stored_cartridge_files(state['cartridge']['id'])
    monsters = []
    for path, content in files.items():
        if not path.lower().endswith('.monster'):
            continue
        try:
            text = content.decode('utf-8-sig')
            parsed = json.loads(text)
        except ValueError:
            continue
        stem = Path(path.replace('\\', '/')).stem
        name = parsed.get('name') if isinstance(parsed, dict) else None
        name = name.strip() if isinstance(name, str) and name.strip() else stem
        monsters.append({'name': name, 'path': path, 'text': text})
    monsters.sort(key=lambda monster: (monster['name'].casefold(), monster['path']))
    return {'monsters': monsters}


def bound_scenes(state):
    """Read the scenes resource bound to this save's mounted cartridge."""
    files = stored_cartridge_files(state['cartridge']['id'])
    path = state['cartridge']['resources'].get('scenes.json')
    if not path or path not in files:
        return {'path': path, 'text': None}
    return {'path': path, 'text': files[path].decode('utf-8')}


def unpack_payload(payload):
    kind = payload.get('kind')
    if kind == 'zip':
        raw = payload.get('_zip_bytes')
        if not isinstance(raw, bytes):
            raw = base64.b64decode(payload.get('data') or '', validate=True)
        if len(raw) > MAX_CARTRIDGE_BYTES:
            raise ValueError("Cartridge is too large (90 MB maximum)")
        return read_archive(raw), raw
    if kind == 'files':
        files = {item['name']: base64.b64decode(item['data'] or '', validate=True) for item in payload.get('files', [])}
        if sum(map(len, files.values())) > MAX_REQUEST:
            raise ValueError('Cartridge is too large (32 MB maximum)')
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for name, content in files.items():
                path = Path(name)
                if path.is_absolute() or '..' in path.parts:
                    raise ValueError('Unsafe cartridge entry')
                archive.writestr(name, content)
        return files, stream.getvalue()
    raise ValueError('Choose a ZIP file or a folder')


def active_session(conn, save_id):
    return conn.execute('SELECT * FROM sessions WHERE save_id=? AND ended_at IS NULL ORDER BY number DESC LIMIT 1',
                        (save_id,)).fetchone()


def start_session(conn, save_id):
    if active_session(conn, save_id):
        return
    AI_REQUEST_LOGS.pop(save_id, None)
    number = conn.execute('SELECT COALESCE(MAX(number),0)+1 FROM sessions WHERE save_id=?', (save_id,)).fetchone()[0]
    participants = [row['id'] for row in conn.execute('SELECT id FROM players WHERE save_id=? ORDER BY rowid', (save_id,))]
    conn.execute('INSERT INTO sessions (id,save_id,number,started_at,participants) VALUES (?,?,?,?,?)',
                 (str(uuid.uuid4()), save_id, number, utc(), json.dumps(participants)))
    if number > 1:
        conn.execute('UPDATE players SET ready=0 WHERE save_id=?', (save_id,))
        combat.sync_ready(conn, save_id)
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))


def save_profile(conn, save_id, player_id, payload):
    player = require_player(snapshot(conn, save_id), player_id)
    if payload.get('playerId') != player_id:
        raise ValueError('You can rename only your own character')
    if 'character' in payload:
        name = ' '.join(str(payload.get('character') or '').split())
        if not name or len(name) > MAX_CHARACTER_NAME:
            raise ValueError(f'Enter a character name of 1 to {MAX_CHARACTER_NAME} characters')
        if name != player['character']:
            session = active_session(conn, save_id)
            if not session:
                raise ValueError('Start a session before renaming a character')
            stamp = utc()
            conn.execute('UPDATE players SET character=? WHERE id=?', (name, player_id))
            # Sent messages keep the name they were spoken under; this
            # shared line records the reveal for the table and the AI-DM.
            conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) VALUES (?,?,?,?,?,?)',
                         (save_id, session['id'], player_id, 'character_rename',
                          f"{player['character']} is now known as {name}.", stamp))
            conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
    if 'portrait' in payload:
        portrait = payload['portrait']
        if not isinstance(portrait, dict):
            raise ValueError('Choose a portrait image')
        if portrait.get('remove') is True:
            conn.execute('DELETE FROM player_portraits WHERE player_id=? AND save_id=?', (player_id, save_id))
        else:
            mime, image = uploaded_image(portrait, 'Portrait')
            source_mime = source_image = crop_json = None
            if 'source' in portrait or 'crop' in portrait:
                source, crop = portrait.get('source'), portrait.get('crop')
                limits = {'x': (0, 1), 'y': (0, 1), 'zoom': (1, 4)}
                if not isinstance(source, dict) or not isinstance(crop, dict) or any(
                    type(crop.get(key)) not in (int, float) or not low <= crop[key] <= high
                    for key, (low, high) in limits.items()
                ):
                    raise ValueError('Choose a valid portrait image and crop')
                source_mime, source_image = uploaded_image(source, 'Full portrait')
                crop_json = json.dumps({key: crop[key] for key in limits})
            conn.execute('''INSERT INTO player_portraits
                            (player_id,save_id,mime,image,updated_at,source_mime,source_image,crop_json)
                            VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(player_id) DO UPDATE SET
                            mime=excluded.mime,image=excluded.image,updated_at=excluded.updated_at,
                            source_mime=excluded.source_mime,source_image=excluded.source_image,
                            crop_json=excluded.crop_json''',
                         (player_id, save_id, mime, image, utc(), source_mime, source_image, crop_json))
        conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
    if 'import' in payload:
        change = payload['import']
        if not isinstance(change, dict) or change.get('op') not in ('save', 'toggle', 'remove'):
            raise ValueError('Choose a character import action')
        character_imports.handle(conn, save_id, player_id, {**change, 'playerId': player_id}, utc())


def require_player(state, player_id):
    player = next((item for item in state['players'] if item['id'] == player_id), None)
    if not player:
        raise ValueError('Select a player first')
    return player


def snapshot(conn, save_id, pilot_player_id=None):
    save = conn.execute('SELECT * FROM saves WHERE id=?', (save_id,)).fetchone()
    if not save:
        raise ValueError('Save not found')
    if save['format_version'] != 1:
        raise ValueError('Unsupported save format version')
    cartridge = conn.execute('SELECT * FROM cartridges WHERE id=?', (save['cartridge_id'],)).fetchone()
    resources = json.loads(save['resource_bindings']) if save['resource_bindings'] else json.loads(cartridge['resources'])
    sessions = [dict(row) for row in conn.execute('SELECT * FROM sessions WHERE save_id=? ORDER BY number', (save_id,))]
    for session in sessions:
        session['participants'] = json.loads(session['participants'])
    checkpoint = conn.execute('SELECT * FROM checkpoints WHERE save_id=? ORDER BY id DESC LIMIT 1', (save_id,)).fetchone()
    checkpoint = dict(checkpoint) if checkpoint else None
    if checkpoint:
        checkpoint['ready'] = json.loads(checkpoint['ready'])
    players = [dict(row) for row in conn.execute(
        'SELECT p.*, ci.profile AS import_profile FROM players p LEFT JOIN character_imports ci '
        'ON ci.player_id=p.id AND ci.save_id=p.save_id WHERE p.save_id=? ORDER BY p.rowid', (save_id,))]
    summary = conn.execute(
        'SELECT s.*, p.character AS player_character FROM summaries s LEFT JOIN players p ON p.id=s.player_id '
        'WHERE s.save_id=? ORDER BY s.id DESC LIMIT 1', (save_id,)).fetchone()
    portraits = {row['player_id']: row for row in conn.execute(
        'SELECT player_id,updated_at,crop_json FROM player_portraits WHERE save_id=?', (save_id,))}
    for player in players:
        import_profile = player.pop('import_profile')
        if import_profile is not None:
            player['characterImport'] = character_imports.portrait_status(json.loads(import_profile))
        portrait = portraits.get(player['id'])
        path = f'/api/saves/{save_id}/players/{player["id"]}'
        version = quote(portrait['updated_at'], safe='') if portrait else None
        player['portraitUrl'] = f'{path}/portrait?v={version}' if portrait else None
        player['portraitCrop'] = json.loads(portrait['crop_json']) if portrait and portrait['crop_json'] else None
        player['portraitSourceUrl'] = f'{path}/portrait-source?v={version}' if player['portraitCrop'] else None
    # A deleted pending message stays in the save but is gone from play and from the AI-DM.
    messages = [dict(row) for row in conn.execute('SELECT * FROM messages WHERE save_id=? AND deleted_at IS NULL '
                                                  'ORDER BY id', (save_id,))]
    shared_maps = save_maps.shared_attachments(conn, save_id)
    questions = public_questions.visible(conn, save_id)
    for message in messages:
        message['choices'] = json.loads(message.pop('choices_json') or 'null')
        if message['id'] in questions:
            message['ooc'] = questions[message['id']]
    # Refused loot metadata is a Pilot audit, read only by Review Context.
    events = [dict(row) for row in conn.execute('SELECT * FROM session_events WHERE save_id=? AND kind NOT IN (?,?) '
                                                'ORDER BY id', (save_id, *treasure.PILOT_EVENTS))]
    result = {
        'save': dict(save),
        'combat': combat.current(conn, save_id),
        'tableMap': table_map.current(conn, save_id),
        'turnOrder': turn_order.current(conn, save_id, combat.current(conn, save_id), utc()),
        'cartridge': {'id': cartridge['id'], 'title': save['adventure_title'] or cartridge['title'],
                      'resources': resources, 'available': (DATA / 'cartridges' / (cartridge['id'] + '.zip')).is_file()},
        'players': players,
        'messages': messages,
        # Kept out of `messages` so no AI-DM context can pick them up.
        'reactions': message_reactions.visible(conn, save_id),
        'pilot': private_ask_messages(conn, save_id, pilot_player_id) if pilot_player_id else [],
        'sessions': sessions,
        'events': events,
        'checkpoint': checkpoint,
        'summary': {**summary, 'combat_report_ids': json.loads(summary['combat_report_ids'])} if summary else None,
        'facts': facts.visible(conn, save_id),
        'rewards': rewards.visible(conn, save_id),
        'chapters': chapters.visible(conn, dict(save)),
        'adventureRecords': adventure_records.visible(conn, save_id),
        'lootJournal': treasure.journal(events),
        'chapterSuggestion': json.loads(save['chapter_suggestion']) if save['chapter_suggestion'] else None,
        'notes': [dict(row) for row in conn.execute(
            'SELECT id,category,title,body,created_by,created_at,updated_by,updated_at,revision,client_key FROM party_notes '
            'WHERE save_id=? AND removed_at IS NULL ORDER BY category, title COLLATE NOCASE, id', (save_id,))],
        'activity': activity(save_id),
        'sceneImageGenerating': conn.execute(
            "SELECT 1 FROM scene_images WHERE save_id=? AND status='generating'", (save_id,)
        ).fetchone() is not None,
        'mapAdditions': True,
        'attachments': [{'id': row['id'], 'messageId': row['message_id'], 'mime': row['mime'], 'position': row['position'],
                         'inMaps': row['id'] in shared_maps}
                        for row in conn.execute(
                            'SELECT c.id,c.message_id,c.mime,c.position FROM chat_images c JOIN messages m ON m.id=c.message_id '
                            'WHERE c.save_id=? AND m.deleted_at IS NULL ORDER BY c.message_id,c.position',
                            (save_id,))],
        'images': scene_images.list_images(conn, save_id, shared_only=True),
        'imageSettings': scene_images.settings(),
        'imageUsage': {
            'session': metering.image_summary(conn, 'WHERE session_id=?', (sessions[-1]['id'],)) if sessions else metering.image_summary(conn, 'WHERE 0'),
            'save': metering.image_summary(conn, 'WHERE save_id=?', (save_id,)),
        },
        'usage': {
            'session': metering.summary(conn, 'WHERE session_id=?', (sessions[-1]['id'],)) if sessions else metering.summary(conn, 'WHERE 0'),
            'save': metering.summary(conn, 'WHERE save_id=?', (save_id,)),
            'pricingAsOf': metering.PRICING_AS_OF,
            'pricingUrl': metering.PRICING_URL,
        },
    }
    # Before the first AI-DM narration the play screen shows a Start Adventure card.
    # startPrompt is the request it sends, shown read-only for transparency.
    result['started'] = ai.adventure_started(result)
    if not result['started']:
        try:
            kind = runtime_prompts.for_save(conn, save_id)['kind']
        except ValueError:
            kind = None
        result['startPrompt'] = ai.default_start_request(result, kind)
    return result


def typing_players(save_id):
    now = time.monotonic()
    typing = {pid: expiry for pid, expiry in TYPING.get(save_id, {}).items() if expiry > now}
    TYPING[save_id] = typing
    return sorted(typing)


def narration_stream_enabled():
    return os.environ.get('TABLEFORGE_STREAM_NARRATION') == '1'


def activity(save_id):
    result = {'aiDm': GENERATING.get(save_id), 'typing': typing_players(save_id)}
    if narration_stream_enabled():
        result['narrationStream'] = True
    if read_aloud.port() is not None:
        result['readAloud'] = True
        speaker = TABLE_SPEAKERS.current(save_id)
        if speaker:
            result['tableSpeaker'] = speaker
    return result


def private_ask_messages(conn, save_id, player_id):
    return [dict(row) for row in conn.execute(
        'SELECT * FROM pilot_messages WHERE save_id=? AND thread_player_id=? ORDER BY id',
        (save_id, player_id))]


def request_log(conn, save_id, player_id, pilot):
    state = snapshot(conn, save_id)
    require_player(state, player_id)
    if pilot is not True:
        raise ValueError('Enable Pilot Mode to view AI request details')
    captures = {entry['id']: entry for entry in AI_REQUEST_LOGS.get(save_id, [])}
    entries = []
    rows = conn.execute('''SELECT r.*,s.number AS session_number,
        u.input_tokens,u.cached_tokens,u.cache_write_tokens,u.output_tokens,u.total_tokens,u.estimated_cost_usd,
        u.service_tier
        FROM ai_requests r JOIN sessions s ON s.id=r.session_id
        LEFT JOIN ai_usage u ON u.request_id=r.id WHERE r.save_id=? ORDER BY r.rowid''', (save_id,))
    for row in rows:
        if row['purpose'] == 'ask' and row['player_id'] != player_id:
            continue
        entry = {
            'id': row['id'], 'sessionId': row['session_id'], 'sessionNumber': row['session_number'],
            'purpose': row['purpose'], 'provider': row['provider'],
            'configuredModel': row['configured_model'], 'requestedModel': row['requested_model'],
            'reportedModel': row['reported_model'], 'model': row['requested_model'],
            'routing': metering.routing_metadata(json.loads(row['routing'])) if row['routing'] else None,
            'status': row['status'], 'startedAt': row['started_at'], 'finishedAt': row['finished_at'],
            'error': row['error'], **metering.request_usage(row),
        }
        capture = captures.get(row['id'], {})
        entry['payload'] = capture.get('payload')
        entry['responseText'] = row['response_text']
        entry['messageId'] = row['message_id']
        entries.append(entry)
    # Earlier usage rows only know the model used for metering. Do not invent a route
    # or treat that model as proof of what OpenAI was asked for or reported.
    for row in conn.execute('''SELECT u.*,s.number AS session_number FROM ai_usage u
            JOIN sessions s ON s.id=u.session_id WHERE u.save_id=? AND u.request_id IS NULL''', (save_id,)):
        if row['purpose'] == 'ask':
            continue  # Legacy Ask usage has no reliable conversation owner.
        entries.append({
            'id': f'usage-{row["id"]}', 'sessionId': row['session_id'], 'sessionNumber': row['session_number'],
            'purpose': row['purpose'], 'provider': 'openai', 'model': row['model'],
            'configuredModel': None, 'requestedModel': None, 'reportedModel': None,
            'routing': None, 'legacy': True, 'status': 'complete', 'startedAt': row['created_at'],
            'finishedAt': None, 'error': None, 'payload': None, **metering.request_usage(row),
        })
    return {'entries': sorted(entries, key=lambda entry: entry['startedAt'])}


def latest_ai_message(conn, save_id):
    row = conn.execute("SELECT MAX(id) AS id FROM messages WHERE save_id=? AND kind='ai'", (save_id,)).fetchone()
    return row['id']


# Session events a published AI-DM message can leave behind, keyed by messageId in their body.
DIAGNOSTIC_EVENTS = (treasure.EVENT, treasure.REJECTION_EVENT, treasure.AUDIT_EVENT, passive_discovery.EVENT,
                     'ready_override')


def message_diagnostics(conn, save_id, player_id, pilot, message_id):
    """Pilot-only trace of one AI-DM message: the raw reply, what TableForge did with it, and failed attempts.

    The raw reply holds hidden metadata (item records, room observers), so this stays behind Pilot Mode."""
    state = snapshot(conn, save_id)
    require_player(state, player_id)
    if pilot is not True:
        raise ValueError('Enable Pilot Mode to inspect AI-DM messages')
    message = conn.execute("SELECT id,session_id,body,created_at,choices_json FROM messages WHERE save_id=? AND id=? AND kind='ai'",
                           (save_id, message_id)).fetchone()
    if not message:
        raise ValueError('AI-DM message not found')

    def request_entry(row):
        return {'id': row['id'], 'purpose': row['purpose'], 'status': row['status'], 'provider': row['provider'],
                'model': row['reported_model'] or row['requested_model'] or row['configured_model'],
                'startedAt': row['started_at'], 'finishedAt': row['finished_at'], 'error': row['error'],
                'responseText': row['response_text']}

    request = conn.execute('SELECT * FROM ai_requests WHERE save_id=? AND message_id=?',
                           (save_id, message_id)).fetchone()
    previous = conn.execute("SELECT created_at FROM messages WHERE save_id=? AND kind='ai' AND id<? "
                            'ORDER BY id DESC LIMIT 1', (save_id, message_id)).fetchone()
    # Table requests that ended without publishing, between the previous narration and this one.
    failed = conn.execute(
        "SELECT * FROM ai_requests WHERE save_id=? AND purpose='advance' AND message_id IS NULL "
        "AND status IN ('failed','interrupted') AND started_at>? AND started_at<=? ORDER BY rowid",
        (save_id, previous['created_at'] if previous else '', message['created_at'])).fetchall()
    events = conn.execute(
        f"SELECT kind,body FROM session_events WHERE save_id=? AND kind IN ({','.join('?' * len(DIAGNOSTIC_EVENTS))}) "
        "AND json_valid(body) AND json_extract(body,'$.messageId')=? ORDER BY id",
        (save_id, *DIAGNOSTIC_EVENTS, message_id)).fetchall()
    reveals, refused, audits, notices, other = [], [], [], [], []
    for event in events:
        body = json.loads(event['body'])
        if event['kind'] == treasure.EVENT:
            reveals += body.get('reveals', [])
        elif event['kind'] == treasure.REJECTION_EVENT:
            refused += body.get('rejected', [])
        elif event['kind'] == treasure.AUDIT_EVENT:
            audits += body.get('audits', [])
        elif event['kind'] == passive_discovery.EVENT:
            notices += body.get('notices', [])
        else:
            other.append({'kind': event['kind'], 'body': body})
    added = [f"{notice['character']}: {notice['notice']}" for notice in notices] + treasure.transcript_details(reveals)
    return {'messageId': message_id, 'body': message['body'], 'createdAt': message['created_at'],
            'request': request_entry(request) if request else None,
            'failedAttempts': [request_entry(row) for row in failed],
            'addedLines': added, 'itemRecords': reveals, 'refusedRecords': refused, 'itemAudits': audits,
            'observations': notices, 'otherEvents': other,
            'voiceDecisions': character_voices.diagnostics(conn, save_id, message_id, read_aloud_text(message))}


def fail_combat_resume(conn, save_id, context):
    handoff_id = (context.get('combatResume') or {}).get('id')
    if handoff_id:
        conn.execute("UPDATE combat_handoffs SET phase='failed' WHERE id=? AND phase='resuming'", (handoff_id,))
        conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))


def claim_combat_resume(conn, save_id, payload, retry):
    """Save a submitted outcome, or claim a failed one for retry, and mark it resuming.
    Returns the handoff id, or None when this request is a duplicate with nothing to do."""
    state = snapshot(conn, save_id)
    player = require_player(state, payload.get('playerId'))
    handoff = state.get('combat')
    if not handoff or payload.get('handoffId') != handoff['id']:
        raise ValueError('This combat handoff is no longer current')
    session = active_session(conn, save_id)
    if not session or not state['cartridge']['available']:
        raise ValueError('Start a session and locate the cartridge before resuming')
    if retry:
        if handoff['phase'] != 'failed':
            # Retries delivered after success or while running are harmless.
            return None
    else:
        try:
            request_id = str(uuid.UUID(str(payload.get('requestId'))))
        except ValueError as error:
            raise ValueError('A valid combat request ID is required') from error
        if handoff['request_id']:
            if handoff['request_id'] == request_id and handoff['player_id'] != player['id']:
                raise ValueError('This combat request belongs to another player')
            return None
        combat.require_editor(handoff, payload)
        outcome = str(payload.get('text') or '').strip()
        if payload.get('skip') or not outcome or len(outcome) > 20000:
            raise ValueError('Combat outcome must contain 1 to 20,000 characters; skipping is unavailable')
    if save_id in GENERATING:
        raise ValueError('The AI-DM is already responding')
    if not retry:
        conn.execute("""UPDATE combat_handoffs SET outcome=?,draft=?,skipped=0,player_id=?,
            request_id=?,override=0,revision=revision+1 WHERE id=?""",
            (outcome, outcome, player['id'], request_id, handoff['id']))
        record_combat_evidence(conn, save_id, session['id'], player['id'], handoff['id'], 'combat_outcome', outcome)
        conn.execute('UPDATE players SET ready=0 WHERE save_id=?', (save_id,))
    conn.execute("UPDATE combat_handoffs SET phase='resuming' WHERE id=?", (handoff['id'],))
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
    return handoff['id']


def check_advance(conn, save_id, state, payload):
    """Reject an Advance that cannot run; returns the Pilot who overrode Ready, if any."""
    initiator = None
    if not state['cartridge']['available']:
        raise ValueError('Locate the cartridge before advancing')
    if not active_session(conn, save_id):
        raise ValueError('Start the next session before advancing')
    if state['save']['mode'] != 'normal' or combat.pending(state.get('combat')):
        raise ValueError('Resume combat explicitly')
    if payload.get('override'):
        # An override is a Pilot decision; the table should always be able to see who made it.
        initiator = require_player(state, payload.get('playerId'))
    elif not all(p['ready'] for p in state['players']):
        raise ValueError('Waiting for all players to be Ready')
    if payload.get('beat') is not None and int(payload['beat']) != state['save']['beat']:
        raise ValueError('This beat has already advanced')
    if save_id in GENERATING:
        raise ValueError('The AI-DM is already responding')
    return initiator


def character_context(conn, state, data_dir, **options):
    shared = character_imports.shared(conn, state)
    context = ai.build_context(dict(state, sharedCharacters=shared), data_dir, **options)
    if context['purpose'] == 'ask':
        pilot = context.get('pilot') or []
        party_inventory.attach(conn, state['save']['id'], context, pilot[-1]['body'] if pilot else '')
    return context


def begin_advance(conn, save_id, payload):
    state = snapshot(conn, save_id)
    initiator = check_advance(conn, save_id, state, payload)
    beat = state['save']['beat']
    context = character_context(conn, state, DATA)
    GENERATING[save_id] = 'advance'
    if payload.get('override'):
        # Kept outside the provider context and saved only if the advance is published.
        context = {**context, 'override': {
            'playerId': initiator['id'], 'beat': beat,
            'ready': {p['id']: bool(p['ready']) for p in state['players']},
            'waitingOn': [p['id'] for p in state['players'] if not p['ready']],
        }}
    return context


def begin_start(conn, save_id, payload):
    """Start engine: the first AI-DM narration, sent with optional table notes."""
    state = snapshot(conn, save_id)
    if not state['cartridge']['available']:
        raise ValueError('Locate the cartridge before starting the adventure')
    if not active_session(conn, save_id):
        raise ValueError('Start the next session before playing')
    if state['started']:
        raise ValueError('The adventure has already begun')
    if state['save']['mode'] != 'normal' or combat.pending(state.get('combat')):
        raise ValueError('Leave combat before starting the adventure')
    player = require_player(state, payload.get('playerId'))
    notes = str(payload.get('notes') or '').strip()
    if len(notes) > ai.START_NOTES_LIMIT:
        raise ValueError(f'Starting notes are limited to {ai.START_NOTES_LIMIT:,} characters')
    if payload.get('beat') is not None and int(payload['beat']) != state['save']['beat']:
        raise ValueError('This beat has already advanced')
    if save_id in GENERATING:
        raise ValueError('The AI-DM is already responding')
    context = character_context(conn, state, DATA, start_notes=notes)
    GENERATING[save_id] = 'advance'
    return context, {'playerId': player['id'], 'notes': notes}


def begin_ask(conn, save_id, payload):
    state = snapshot(conn, save_id)
    if not state['cartridge']['available']:
        raise ValueError('Locate the cartridge before asking the AI-DM')
    if not active_session(conn, save_id):
        raise ValueError('Start the next session before playing')
    player = require_player(state, payload.get('playerId'))
    if payload.get('pilot') is not True:
        raise ValueError('Enable Pilot Mode to ask the AI-DM')
    body = str(payload.get('text', '')).strip()
    if not body or len(body) > 20000:
        raise ValueError('Message must contain 1 to 20,000 characters')
    if save_id in GENERATING:
        raise ValueError('The AI-DM is already responding')
    conn.execute(
        'INSERT INTO pilot_messages (save_id,player_id,thread_player_id,kind,name,body,created_at) VALUES (?,?,?,?,?,?,?)',
        (save_id, player['id'], player['id'], 'pilot', player['name'], body, utc()),
    )
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
    context = character_context(conn, snapshot(conn, save_id, player['id']), DATA, purpose='ask')
    GENERATING[save_id] = 'ask'
    return context


def begin_wrapup(conn, save_id, payload):
    """Start the end-of-adventure wrap-up. One AI request; it publishes a table event, not narration."""
    state = snapshot(conn, save_id)
    if not state['cartridge']['available']:
        raise ValueError('Locate the cartridge before wrapping up the adventure')
    if not active_session(conn, save_id):
        raise ValueError('Start a session before wrapping up the adventure')
    require_player(state, payload.get('playerId'))
    if payload.get('pilot') is not True:
        raise ValueError('Enable Pilot Mode to wrap up the adventure')
    if state['save']['mode'] == 'combat' or (state.get('combat') and state['combat']['phase'] != 'complete'):
        raise ValueError('Finish the fight before wrapping up the adventure')
    if not any(m['kind'] == 'ai' for m in state['messages']):
        raise ValueError('Play some of the adventure before wrapping it up')
    if save_id in GENERATING:
        raise ValueError('The AI-DM is already responding')
    base = ai.build_context(state, DATA, purpose='ask')
    GENERATING[save_id] = 'wrapup'
    return adventure_end.context(base, state)


def publish_wrapup(conn, save_id, text, player_id):
    text, reward_changes = rewards.take_markers(str(text or ''))
    text = text.strip()
    if not text:
        raise ValueError('The AI-DM returned an empty wrap-up. Try again.')
    session = active_session(conn, save_id)
    stamp = utc()
    event_id = conn.execute(
        'INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) VALUES (?,?,?,?,?,?)',
        (save_id, session['id'], player_id, adventure_end.WRAPUP,
         json.dumps({'text': text[:adventure_end.WRAPUP_LIMIT]}), stamp)).lastrowid
    # The epilogue may hand over earned rewards; only payments count, so a wrap-up cannot add or cancel one.
    paid = [change for change in reward_changes if change.get('status') == 'paid']
    if paid:
        rewards.apply_ai(conn, save_id, paid, 'wrapup', event_id, stamp)
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
    return snapshot(conn, save_id)


def record_travel_plan(conn, save_id, payload):
    """Save, or clear, the Pilot's travel itinerary as shared context for the AI-DM."""
    state = snapshot(conn, save_id)
    player = require_player(state, payload.get('playerId'))
    if payload.get('pilot') is not True:
        raise ValueError('Enable Pilot Mode to send a travel itinerary')
    session = active_session(conn, save_id)
    if not session:
        raise ValueError('Start a session before sending a travel itinerary')
    if payload.get('clear') is True:
        if not ai.travel_plan(state):
            raise ValueError('There is no travel itinerary to clear')
        kind, body = 'travel_plan_clear', 'Travel itinerary cleared.'
    else:
        text = str(payload.get('text') or '').strip()
        if not text or len(text) > 12000:
            raise ValueError('Travel itinerary must contain 1 to 12,000 characters')
        kind, body = 'travel_plan', ai.TRAVEL_LABEL + text
    stamp = utc()
    conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) VALUES (?,?,?,?,?,?)',
                 (save_id, session['id'], player['id'], kind, body, stamp))
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
    return snapshot(conn, save_id)


def loot_review(conn, save_id):
    """Pilot-only loot audit for Review Context: refused records and accepted gated reveals this session.

    Each entry says whether it needs the Pilot's attention: an event-triggered gated reveal (the fiction
    is the AI-DM's judgment) and the refusals from the latest beat. Attunements, reveals an
    identification opened, and older refusals are routine and listed for reference.
    """
    session = active_session(conn, save_id)
    scope, params = ('AND session_id=?', (session['id'],)) if session else ('', ())
    rows = conn.execute(f'SELECT kind,body FROM session_events WHERE save_id=? AND kind IN (?,?) {scope} '
                        'ORDER BY id DESC', (save_id, *treasure.PILOT_EVENTS, *params)).fetchall()
    beat = conn.execute('SELECT beat FROM saves WHERE id=?', (save_id,)).fetchone()['beat']
    refused, audits = [], []
    for row in rows:
        body = json.loads(row['body'])
        if row['kind'] == treasure.REJECTION_EVENT:
            # Published narration records the beat it answered (now beat - 1); a rejected one, the current beat.
            latest = isinstance(body.get('beat'), int) and body['beat'] >= beat - 1
            refused += [{**entry, 'beat': body.get('beat'), 'attention': latest} for entry in body.get('rejected', [])]
        else:
            audits += [{**entry, 'beat': body.get('beat'),
                        'attention': entry.get('kind') == 'gated' and entry.get('method') == 'event'}
                       for entry in body.get('audits', [])]
    return {'rejectedReveals': {'rejected': refused[:treasure.REVIEW_LIMIT], 'total': len(refused)},
            'revealAudits': audits[:treasure.REVIEW_LIMIT], 'lootCorrections': loot_corrections(conn, save_id)}


def correct_loot_place(conn, save_id, payload):
    """A Pilot's correction of where a discovered numbered item is: carried, or left in an area.

    It cites a shared chat message and records who made it. It is appended as its own event, so the
    earlier loot records stay as they were; later AI-DM records for the item are checked against it.
    """
    state = snapshot(conn, save_id)
    player = require_player(state, payload.get('playerId'))
    if payload.get('pilot') is not True:
        raise ValueError('Enable Pilot Mode to correct where an item is')
    if save_id in GENERATING:
        raise ValueError('Wait for the AI-DM to finish before correcting an item')
    session = active_session(conn, save_id)
    if not session:
        raise ValueError('Start a session before correcting an item')
    if not state['cartridge']['available']:
        raise ValueError('Locate the cartridge to correct where an item is')
    message = next((m for m in state['messages'] if m['id'] == payload.get('sourceMessageId')), None)
    if message is None:
        raise ValueError('Choose the chat message that shows where the item is')
    reveal = treasure.correct_place(state['events'], payload.get('itemId'), payload.get('place'),
                                    adventure_for(state).rooms, payload.get('revision'))
    stamp = utc()
    reveal.update(sourceMessageId=message['id'], playerId=player['id'], playerName=player['name'],
                  character=player['character'], beat=state['save']['beat'], createdAt=stamp)
    conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) VALUES (?,?,?,?,?,?)',
                 (save_id, session['id'], player['id'], treasure.CORRECTION_EVENT, json.dumps(reveal), stamp))
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
    return snapshot(conn, save_id)


def loot_corrections(conn, save_id):
    """Every Pilot location correction, newest first, with the message each one cites."""
    rows = conn.execute('SELECT body FROM session_events WHERE save_id=? AND kind=? ORDER BY id DESC',
                        (save_id, treasure.CORRECTION_EVENT)).fetchall()
    corrections = []
    for row in rows[:treasure.REVIEW_LIMIT]:
        body = json.loads(row['body'])
        message = conn.execute('SELECT name,body FROM messages WHERE id=? AND save_id=?',
                               (body.get('sourceMessageId'), save_id)).fetchone()
        corrections.append({key: body.get(key) for key in ('itemId', 'name', 'text', 'place', 'sourceMessageId',
                                                           'playerId', 'playerName', 'character', 'beat', 'createdAt')}
                           | {'citedName': message['name'] if message else None,
                              'citedText': (message['body'] or '')[:600] if message else None})
    return corrections


def record_rejected_narration(conn, save_id, beat, error):
    """Narration refused for an unpublished item detail still leaves a Pilot audit entry."""
    session = active_session(conn, save_id)
    if not session:
        return
    conn.execute('INSERT INTO session_events (save_id,session_id,kind,body,created_at) VALUES (?,?,?,?,?)',
                 (save_id, session['id'], treasure.REJECTION_EVENT, json.dumps({
                     'messageId': None, 'beat': beat, 'rejectedNarration': True, 'rejected': [{
                         'itemId': error.item_id, 'stage': 'narration',
                         'reason': 'the narration disclosed an unpublished detail of this item, so it was not '
                                   'published and the beat must be retried'}, *error.refused]}), utc()))


def context_preview(conn, save_id, player_id=None, pilot=False):
    """The exact provider payload the next advance would send, with everything left out."""
    state = snapshot(conn, save_id)
    if not state['cartridge']['available']:
        raise ValueError('Locate the cartridge to review AI context')
    context = character_context(conn, state, DATA)
    report = context['report']
    if report['treasureRecordCount']:
        if not pilot:
            raise ValueError('Enable Pilot Mode to review private item context')
        require_player(state, player_id)
        report.update(loot_review(conn, save_id))
    update, update_error = None, None
    try:
        candidate, _ = cartridge_prompt_for(state)
        if candidate['sha256'] != report['narrationPrompt']['sha256']:
            update = candidate
    except ValueError as error:
        update_error = str(error)
    return {'purpose': context['purpose'], 'beat': context['beat'], 'mode': state['save']['mode'],
            'runtime': ai.runtime_status(), 'messages': ai.chat_messages(context), 'report': report,
            'summary': state['summary'], 'promptUpdate': update, 'promptUpdateError': update_error}


def upgrade_narration_prompt(conn, state, session, payload):
    if payload.get('pilot') is not True or payload.get('confirm') is not True:
        raise ValueError('Review and confirm the AI-DM prompt upgrade in Pilot Mode')
    player = require_player(state, payload.get('playerId'))
    current = runtime_prompts.for_save(conn, state['save']['id'])
    candidate, bindings = cartridge_prompt_for(state)
    if payload.get('fromSha256') != current['sha256'] or payload.get('toSha256') != candidate['sha256']:
        raise ValueError('The AI-DM prompt changed. Review the prompt upgrade again')
    if current['sha256'] == candidate['sha256']:
        return
    prompt_id = runtime_prompts.store(conn, candidate)
    stamp = utc()
    conn.execute('UPDATE saves SET narration_prompt_id=?,resource_bindings=?,updated_at=? WHERE id=?',
                 (prompt_id, json.dumps(bindings), stamp, state['save']['id']))
    conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) VALUES (?,?,?,?,?,?)',
                 (state['save']['id'], session['id'], player['id'], 'prompt_upgrade',
                  json.dumps({'from': runtime_prompts.metadata(current), 'to': runtime_prompts.metadata(candidate)}), stamp))


def cartridge_prompt_for(state):
    files = stored_cartridge_files(state['cartridge']['id'])
    bindings = dict(state['cartridge']['resources'])
    # Saves from before cartridge prompts have no binding for this resource.
    if runtime_prompts.RESOURCE not in bindings:
        bindings[runtime_prompts.RESOURCE] = inspect_cartridge(files)['resources'][runtime_prompts.RESOURCE]
    return runtime_prompts.cartridge_snapshot(files, bindings), bindings


def begin_summary(conn, save_id, payload):
    state = snapshot(conn, save_id)
    if not active_session(conn, save_id):
        raise ValueError('Start the next session before summarizing')
    require_player(state, payload.get('playerId'))
    if save_id in GENERATING:
        raise ValueError('The AI-DM is already responding')
    context = ai.build_summary_context(state)
    context['basedOn'] = state['summary']['id'] if state['summary'] else None
    GENERATING[save_id] = 'summary'
    return context


def store_summary(conn, state, body, based_on, through, player_id, *, combat_report_ids=()):
    """Save a summary unless a newer one won the race. player_id None means automatic."""
    body = str(body or '').strip()
    if not body or len(body) > 20000:
        raise ValueError('Summary must contain 1 to 20,000 characters')
    current = state['summary']
    if based_on != (current['id'] if current else None):
        raise ValueError('Another summary was saved first. Draft a new summary from the latest one.')
    history, _ = ai.split_beat(state['messages'])
    if not any(message['id'] == through for message in history):
        raise ValueError('Summaries can only cover completed beats')
    covered = ai.effective_summary(state)
    if covered and through <= covered['through_message_id']:
        raise ValueError('This history is already summarized')
    limit = ai.summary_limit(state)
    if limit is not None and through > limit:
        # A chapter closed meanwhile; its recap covers this stretch instead.
        raise ValueError('A chapter ended inside this history. Draft a new summary.')
    save_id = state['save']['id']
    summary_id = conn.execute('''INSERT INTO summaries
        (save_id,through_message_id,based_on,body,player_id,created_at,combat_report_ids)
        VALUES (?,?,?,?,?,?,?)''',
        (save_id, through, based_on, body, player_id, utc(), json.dumps(combat_report_ids))).lastrowid
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
    return summary_id


def save_summary(conn, save_id, payload):
    state = snapshot(conn, save_id)
    player = require_player(state, payload.get('playerId'))
    based_on = payload.get('basedOn')
    through = int(payload.get('throughMessageId'))
    receipt = conn.execute('''SELECT summary_draft_receipt FROM ai_requests
        WHERE id=? AND save_id=? AND purpose='summary' AND status='complete' ''',
        (payload.get('draftRequestId'), save_id)).fetchone()
    combat_report_ids = ()
    if receipt and receipt['summary_draft_receipt']:
        draft = json.loads(receipt['summary_draft_receipt'])
        if (draft['playerId'], draft['basedOn'], draft['throughMessageId']) == (player['id'], based_on, through):
            combat_report_ids = draft['combatReportIds']
    store_summary(conn, state, payload.get('text'), based_on, through, player['id'],
                  combat_report_ids=combat_report_ids)


def auto_summary_context(conn, save_id, threshold):
    """Context for the next automatic memory job: a finished chapter's recap first,
    otherwise a rolling summary once unsummarized chat reached `threshold`."""
    state = snapshot(conn, save_id)
    session = active_session(conn, save_id)
    kind = ai.memory_due(state, threshold) if session else None
    if kind == 'recap':
        return ai.build_recap_context(state, chapters.pending_recap(state['chapters'])), session['id']
    if kind != 'summary':
        return None, None
    context = ai.build_summary_context(state, with_facts=True)
    context['basedOn'] = state['summary']['id'] if state['summary'] else None
    return context, session['id']


def generate_summary(save_id, session_id, context, *, purpose='summary', validate=None):
    """Send a background memory request over the summary route, with audit and metering."""
    audit_id = str(uuid.uuid4())
    runtime = ai.runtime_status()
    with LOCK, db() as conn:
        conn.execute('''INSERT INTO ai_requests
            (id,save_id,session_id,purpose,provider,configured_model,status,started_at)
            VALUES (?,?,?,?,?,?,?,?)''',
            (audit_id, save_id, session_id, purpose, runtime['provider'], runtime['model'], 'sending', utc()))
    try:
        generated = ai.current_provider(DATA).generate(context)
        text = str(generated or '').strip()
        if not text:
            raise ValueError('The background response came back empty')
    except Exception:
        with LOCK, db() as conn:
            conn.execute("UPDATE ai_requests SET status='failed',finished_at=?,error=? WHERE id=?",
                         (utc(), 'Campaign handoff request failed' if purpose == campaign_handoff.PURPOSE else
                          'Adventure record request failed' if validate else 'Automatic summary failed', audit_id))
        raise
    invalid = None
    result = text
    if validate:
        try:
            result = validate(text)
        except ValueError as error:
            invalid = error
    with LOCK, db() as conn:
        if isinstance(generated, ai.GeneratedText):
            values = metering.record(generated.model or 'unknown', generated.usage, generated.service_tier)
            conn.execute('''INSERT INTO ai_usage
                (save_id,session_id,purpose,model,input_tokens,cached_tokens,cache_write_tokens,
                 output_tokens,total_tokens,estimated_cost_usd,service_tier,created_at,request_id)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (save_id, session_id, purpose, *values, utc(), audit_id))
            conn.execute('''UPDATE ai_requests SET configured_model=COALESCE(?,configured_model),
                requested_model=?,reported_model=?,routing=? WHERE id=?''',
                (generated.configured_model, generated.requested_model, generated.reported_model,
                 json.dumps(generated.routing) if generated.routing is not None else None, audit_id))
        conn.execute('UPDATE ai_requests SET status=?,finished_at=?,error=? WHERE id=?',
                     ('failed' if invalid else 'complete', utc(), str(invalid) if invalid else None, audit_id))
    if invalid:
        raise invalid
    return result


def record_combat_evidence(conn, save_id, session_id, player_id, handoff_id, kind, body):
    event_id = conn.execute('''INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at,combat_id)
                               VALUES (?,?,?,?,?,?,?)''',
                            (save_id, session_id, player_id, kind, body, utc(), handoff_id)).lastrowid
    ref = adventure_records.source(conn, save_id, 'event', event_id)
    adventure_records.associate_combat(conn, save_id, handoff_id, ref)
    adventure_records.enqueue(conn, save_id, 'event', event_id)


def schedule_adventure_records(save_id):
    """Keep one background consumer per save. The persisted queue survives a restart."""
    with LOCK:
        if save_id in ADVENTURE_RECORD_WORKERS:
            return None
        ADVENTURE_RECORD_WORKERS.add(save_id)

    def work():
        drained = False
        try:
            while True:
                with LOCK, db() as conn:
                    jobs, refs, context = adventure_records.batch(conn, save_id)
                    if not jobs:
                        if conn.execute("SELECT 1 FROM adventure_record_jobs WHERE save_id=? AND state='pending'",
                                        (save_id,)).fetchone():
                            continue
                        drained = True
                        return
                    session_id = next(iter(refs.values()))['session_id']
                    if session_id is None:
                        session_id = conn.execute('SELECT id FROM sessions WHERE save_id=? ORDER BY number LIMIT 1',
                                                  (save_id,)).fetchone()['id']
                try:
                    observations = generate_summary(
                        save_id, session_id, context, purpose=adventure_records.PURPOSE,
                        validate=lambda text: adventure_records.parse_observations(text, refs, context))
                    with LOCK, db() as conn:
                        adventure_records.apply(conn, save_id, observations)
                        adventure_records.finish(conn, save_id, jobs, 'done')
                        conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
                except Exception:
                    with LOCK, db() as conn:
                        adventure_records.finish(conn, save_id, jobs, 'failed')
                        conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
        finally:
            with LOCK:
                ADVENTURE_RECORD_WORKERS.discard(save_id)
                if drained:
                    with db() as conn:
                        if conn.execute("SELECT 1 FROM adventure_record_jobs WHERE save_id=? AND state='pending'",
                                        (save_id,)).fetchone():
                            schedule_adventure_records(save_id)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def resume_adventure_records():
    with LOCK, db() as conn:
        saves = conn.execute("SELECT DISTINCT save_id FROM adventure_record_jobs WHERE state='pending'").fetchall()
    for save in saves:
        schedule_adventure_records(save['save_id'])


def summarize_now(save_id, threshold):
    """Write one automatic summary if due. True when saved, False when it lost a race,
    None when nothing was due or another automatic summary is already running."""
    with LOCK:
        if save_id in AUTO_SUMMARY:
            return None
        with db() as conn:
            context, session_id = auto_summary_context(conn, save_id, threshold)
        if not context:
            return None
        done = AUTO_SUMMARY[save_id] = threading.Event()
    try:
        text, operations = facts.extract(generate_summary(save_id, session_id, context))
        with LOCK, db() as conn:
            try:
                if context.get('recap'):
                    chapters.store_recap(conn, context['chapterId'], text, None, utc(),
                                         combat_report_ids=context['combatReportIds'])
                    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
                    summary_id = None
                else:
                    summary_id = store_summary(conn, snapshot(conn, save_id), text, context['basedOn'],
                                               context['throughMessageId'], None,
                                               combat_report_ids=context['combatReportIds'])
            except ValueError:
                return False  # A Pilot edit or newer summary won; never overwrite it.
            # Applied only alongside the summary that proposed them, under the same lock.
            facts.apply_summary(conn, save_id, operations, summary_id, utc())
        return True
    finally:
        with LOCK:
            AUTO_SUMMARY.pop(save_id, None)
        done.set()


def schedule_summary(save_id, check=True):
    """After a narration, condense older chat in the background once it reaches the soft limit.
    Never holds the AI-DM lock, so Ready and Advance keep working while it runs.
    Callers inside an uncommitted request pass check=False; the job checks once that commits."""
    if not AUTO_SUMMARIES:
        return None
    if check:
        with LOCK:
            if save_id in AUTO_SUMMARY:
                return None
            with db() as conn:
                if not ai.memory_due(snapshot(conn, save_id)):
                    return None

    def work():
        try:
            # A recap can leave a rolling summary due, or the reverse; finish a few in a row.
            for _ in range(4):
                if not summarize_now(save_id, ai.TRANSCRIPT_SOFT):
                    break
        except Exception:
            pass  # Recorded as a failed request; the Advance fallback retries when it matters.
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def ensure_memory(save_id, payload, guard=None, retry_hint='Advance again to retry.'):
    """Before narration at the normal cap, wait for a summary so chat is not dropped.
    If summarizing fails, narration still sends everything up to the ceiling.
    guard(conn, state) rejects narration that could not run; Advance checks Ready by default."""
    if not AUTO_SUMMARIES:
        return
    if guard is None:
        def guard(conn, state):
            check_advance(conn, save_id, state, payload)
    with LOCK, db() as conn:
        state = snapshot(conn, save_id)
        if (ai.unsummarized_chars(state['messages'], ai.effective_summary(state)) < ai.TRANSCRIPT_CAP
                or not ai.memory_due(state, ai.TRANSCRIPT_CAP)):
            return
        # Only make the table wait for an Advance that would otherwise go ahead.
        guard(conn, state)
        GENERATING[save_id] = 'summary-advance'
        running = AUTO_SUMMARY.get(save_id)
    try:
        if running:
            running.wait(AUTO_SUMMARY_WAIT)
        # One request covers at most SUMMARY_INPUT_CAP characters, so an older save with a
        # large backlog needs several. Stop when the history fits, a job fails, or none is due.
        for _ in range(AUTO_SUMMARY_ROUNDS):
            with LOCK, db() as conn:
                state = snapshot(conn, save_id)
                if (ai.unsummarized_chars(state['messages'], ai.effective_summary(state)) < ai.TRANSCRIPT_CAP
                        or not ai.memory_due(state, ai.TRANSCRIPT_CAP)):
                    break
            try:
                if summarize_now(save_id, ai.TRANSCRIPT_CAP) is not True:
                    break
            except Exception:
                break
    finally:
        with LOCK:
            if GENERATING.get(save_id) == 'summary-advance':
                GENERATING.pop(save_id, None)
    # However the catch-up ended, never narrate while uncovered chat would be left out.
    with LOCK, db() as conn:
        state = snapshot(conn, save_id)
        if ai.unsummarized_chars(state['messages'], ai.effective_summary(state)) >= ai.TRANSCRIPT_CEILING:
            raise ValueError('Summarizing the adventure did not finish, so the AI-DM did not respond. '
                             'Nothing was lost. ' + retry_hint)


def set_adventure_goal(conn, state, payload):
    """A Pilot marks the adventure's main goal met, or clears a mistaken mark. Attributed; changes no beat."""
    player = require_player(state, payload.get('playerId'))
    if payload.get('pilot') is not True:
        raise ValueError('Enable Pilot Mode to change the adventure goal')
    met = payload.get('met')
    if type(met) is not bool:
        raise ValueError('Say whether the main goal is met')
    save_id = state['save']['id']
    if save_id in GENERATING:
        raise ValueError('Wait for the AI-DM to finish before changing the adventure goal')
    if met == adventure_end.goal_met(state):
        return
    session = active_session(conn, save_id)
    if not session:
        raise ValueError('Start a session before changing the adventure goal')
    stamp = utc()
    conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) VALUES (?,?,?,?,?,?)',
                 (save_id, session['id'], player['id'], adventure_end.GOAL_MET if met else adventure_end.GOAL_CLEARED,
                  json.dumps({'source': 'pilot'}), stamp))
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))


def change_chapters(conn, state, payload):
    """Pilot chapter actions: end the current chapter, dismiss a suggestion, or edit a recap."""
    player = require_player(state, payload.get('playerId'))
    if payload.get('pilot') is not True:
        raise ValueError('Enable Pilot Mode to change chapters')
    save_id, stamp, action = state['save']['id'], utc(), payload.get('action')
    if action == 'end':
        listed = state['chapters']
        if payload.get('number') != chapters.current(listed)['number']:
            raise ValueError('That chapter already ended')
        if save_id in GENERATING:
            raise ValueError('Wait for the AI-DM to finish before ending the chapter')
        if state['save']['mode'] != 'normal' or combat.pending(state.get('combat')):
            raise ValueError('Finish the fight before ending the chapter')
        # The chapter ends with the latest narration; the open beat belongs to the next one.
        narrated = [m['id'] for m in state['messages'] if m['kind'] == 'ai']
        chapters.close(conn, state['save'], max(narrated) if narrated else None,
                       payload.get('title'), player['id'], payload.get('source') or 'pilot', stamp)
    elif action == 'dismiss':
        conn.execute('UPDATE saves SET chapter_suggestion=NULL WHERE id=?', (save_id,))
    elif action == 'recap':
        revision = payload.get('revision')
        if type(revision) is not int:
            raise ValueError('Recap edits require the revision you opened')
        chapters.store_recap(conn, payload.get('chapterId'), payload.get('recap'), player['id'], stamp, revision)
    else:
        raise ValueError('Unknown chapter action')
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))


NOTE_CATEGORIES = ('npc', 'location', 'world')


class NoteConflict(ValueError):
    pass


def save_note(conn, state, payload):
    """Shared party notes (NPCs, Locations, Notes): any player may add, edit, or remove.
    Every edit is revision-checked and idempotent so concurrent editors never silently overwrite."""
    player = require_player(state, payload.get('playerId'))
    save_id, stamp = state['save']['id'], utc()
    note_id = payload.get('id')
    existing = None
    if note_id is not None:
        existing = conn.execute('SELECT * FROM party_notes WHERE id=? AND save_id=?', (note_id, save_id)).fetchone() if type(note_id) is int else None
        if existing is None:
            raise ValueError('This note no longer exists')
    mutation = payload.get('mutationId')
    if not isinstance(mutation, str) or not 1 <= len(mutation) <= 100:
        raise ValueError('Notes require a mutationId for safe retries')
    if existing:
        if existing['mutation_id'] == mutation:
            return
        if existing['removed_at'] or type(payload.get('revision')) is not int or payload['revision'] != existing['revision']:
            raise NoteConflict('This note changed or was deleted. Your draft has been kept.')
    else:
        key = payload.get('clientKey')
        if not isinstance(key, str) or not 1 <= len(key) <= 100:
            raise ValueError('New Notes require a clientKey for safe retries')
        previous = conn.execute('SELECT * FROM party_notes WHERE save_id=? AND client_key=?', (save_id, key)).fetchone()
        if previous:
            if previous['removed_at'] or previous['mutation_id'] != mutation:
                raise NoteConflict('This note changed or was deleted. Your draft has been kept.')
            return
    if payload.get('remove') is True:
        if note_id is None:
            raise ValueError('Choose a note to remove')
        # Kept in the save as history; it just stops appearing in reference views.
        conn.execute('UPDATE party_notes SET removed_at=?,removed_by=?,revision=revision+1,mutation_id=? WHERE id=?', (stamp, player['id'], mutation, note_id))
    else:
        category = payload.get('category', existing['category'] if existing else None)
        title = str(payload.get('title') or '').strip()
        body = str(payload.get('body') or '')
        if category not in NOTE_CATEGORIES:
            raise ValueError('Choose NPCs, Locations, or Notes')
        if not title or len(title) > 200:
            raise ValueError('Note title must contain 1 to 200 characters')
        if len(body) > 10000:
            raise ValueError('Note text must be 10,000 characters or less')
        if note_id is None:
            conn.execute('INSERT INTO party_notes (save_id,category,title,body,created_by,created_at,updated_by,updated_at,client_key,mutation_id) '
                         'VALUES (?,?,?,?,?,?,?,?,?,?)', (save_id, category, title, body, player['id'], stamp, player['id'], stamp,
                                                       payload.get('clientKey'), mutation))
        else:
            conn.execute('UPDATE party_notes SET category=?,title=?,body=?,updated_by=?,updated_at=?,revision=revision+1,mutation_id=? WHERE id=?',
                         (category, title, body, player['id'], stamp, mutation, note_id))
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))


def adventure_for(state):
    cartridge = state['cartridge']
    return module_context.load(DATA, cartridge['id'], cartridge['resources'])


def illustration_references(state, files, source, pilot):
    """Cartridge artwork offered as references for illustrating one narration.

    Every player may use artwork of cast members named in the selected or preceding
    public AI-DM narration. Only Pilot Mode sees the rest, which may show NPCs
    and places the party has not found.
    """
    try:
        cast = json.loads(files.get(state['cartridge']['resources'].get('cast.json'), b'null'))
    except ValueError:
        cast = None
    names = scene_images.cast_names(cast)
    named = set()
    if source:
        narration = [line for kind, line in scene_images.recent_scene_lines(state['messages'], source['id'])
                     if kind == 'ai']
        narration.append(source['body'])
        named = scene_images.named_cast('\n'.join(narration), names)
    offered = []
    for asset in scene_reference_assets(files):
        name = scene_images.suggest_name(asset['path'], names)
        in_scene = name in named
        if pilot or in_scene:
            offered.append({**asset, 'name': name, 'inScene': in_scene, 'isCastMember': name in names})
    return offered


def share_scene_image(conn, save_id, session, player, image_id, stamp):
    conn.execute('''INSERT INTO messages (save_id,session_id,player_id,kind,name,body,created_at,image_id)
                    VALUES (?,?,?,?,?,?,?,?)''',
                 (save_id, session['id'], player['id'], 'image', player['character'],
                  'Scene illustration · Inspired by an AI-DM narration. Illustrative, not authoritative.', stamp, image_id))
    conn.execute("UPDATE scene_images SET status='shared',shared_at=?,shared_by=?,resolved_by=? WHERE id=?",
                 (stamp, player['id'], player['id'], image_id))


def scene_base_choices(state, files, source, pilot):
    """What the dialog shows about authored scenes: labels only, never the authored text."""
    options, default = scene_bases(state, files, source, pilot) if source else ([], None)
    return {'sceneBases': [{'id': o['id'], 'label': o['label'], 'current': o['current']} for o in options] if pilot else [],
            'sceneBase': default['id'] if default else None}


def tracked_room(state, source):
    """The party's tracked room when illustrating the latest narration, else None (see scene_location)."""
    location = state['save'].get('location')
    latest = next((m for m in reversed(state['messages']) if m['kind'] == 'ai'), None)
    return location if location is not None and source and latest and latest['id'] == source['id'] else None


def authored_scene_document(state, files):
    path = state['cartridge']['resources'].get('scenes.json')
    try:
        return json.loads(files[path]) if path and path in files else None
    except ValueError:
        return None


def scene_bases(state, files, source, pilot):
    """Authored scenes.json views an illustration may start from, and the default one.

    Everyone gets the tracked room's arrival view by default: it shows the room the party is
    standing in. Pilot Mode may also pick later moments and other rooms, which can show what
    the party has not seen, for instance when tracking lags behind the narration.
    Returns (options, default); each option is {'id', 'label', 'prompt', 'current'}.
    """
    document = authored_scene_document(state, files)
    if document is None:
        return [], None
    current = tracked_room(state, source)
    rooms = scene_images.authored_rooms(document)
    if current in rooms:
        rooms = [current] + [room for room in rooms if room != current]
    if not pilot:
        rooms = [current] if current in rooms else []
    try:
        adventure = adventure_for(state)
        name = adventure.area_name
    except Exception:  # A missing module only loses the friendlier area names.
        name = lambda room: f'Area {room}'
    options, default = [], None
    for room in rooms:
        for view in scene_images.authored_scenes(document, room):
            if not pilot and not (room == current and view['safe']):
                continue
            label = name(room) + (': arrival view' if view['id'] == 'reveal1' else
                                  ': later moment' + (f' ({view["trigger"]})' if view['trigger'] else ''))
            option = {'id': f'{room}:{view["id"]}', 'label': label, 'prompt': view['prompt'], 'current': room == current}
            options.append(option)
            if default is None and room == current and view['safe']:
                default = option
    return options, default


def scene_location(state, source):
    """The tracked area name for an illustration of the latest narration, else None.

    The tracked location describes now, so an older narration gets no label; its
    setting comes from the conversation before it instead.
    """
    location = state['save'].get('location')
    latest = next((m for m in reversed(state['messages']) if m['kind'] == 'ai'), None)
    if location is None or not latest or latest['id'] != source['id']:
        return None
    try:
        return adventure_for(state).area_name(location)
    except Exception:  # A missing or unreadable cartridge only loses the label.
        return None


def set_location(conn, state, location, player_id, source, arrival=None, arrival_marked=False):
    """Move the party's tracked location; every change is kept as a session event."""
    previous = state['save'].get('arrival_connection_id')
    if source == 'pilot' or location is None:
        arrival = None
    elif arrival_marked:
        if not cartridge_geometry.arrival_endpoint(adventure_for(state).run_data, location, arrival):
            arrival = None
    elif location == state['save']['location']:
        arrival = previous
    if location == state['save']['location'] and arrival == previous:
        return
    session = active_session(conn, state['save']['id'])
    opening_stage = state['save'].get('opening_stage')
    if source == 'pilot' and location is not None and opening_stage in opening_flow.GUIDANCE:
        # A deliberate Pilot location correction takes precedence over the
        # automated opening. The Pilot can skip straight to a keyed area.
        opening_stage = 'exploration'
    conn.execute('UPDATE saves SET location=?, arrival_connection_id=?, opening_stage=?, updated_at=? WHERE id=?',
                 (location, arrival, opening_stage, utc(), state['save']['id']))
    conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) VALUES (?,?,?,?,?,?)',
                 (state['save']['id'], session['id'], player_id, 'location',
                  json.dumps({'location': location, 'source': source,
                              **({'arrivalConnectionId': arrival} if arrival is not None or previous is not None else {})}), utc()))


def publish_advance(conn, save_id, text, override=None, accepted_combat_outcome=False, start=None,
                    *, streamed=False, ending_combat=False, treasure_items=(), passive_entry=None):
    session = active_session(conn, save_id)
    state = snapshot(conn, save_id)
    text, reveal_requests = treasure.extract(text)
    text, room_observers = passive_discovery.extract(text)
    text, combat_started = combat.extract(text)
    # Aftermath narration ends the fight it reports. A fresh initiative call here would
    # reopen the handoff the table just closed, so discard it and publish a neutral prompt.
    repeated_combat = ending_combat and combat_started
    if repeated_combat:
        combat_started = False
    speakers, dialogue = [], {}
    text, choices = narration_choices.extract(text, state['players'], state['save']['beat'] + 1,
                                             speakers=speakers, dialogue=dialogue)
    dialogue_source = text
    if combat_started:
        choices = None
    arrival_marked, arrival = module_context.take_arrival(text)
    text, marked, location = module_context.take_marker(text)
    text, suggested_chapter = chapters.take_marker(text)
    text, travel_destination = travel_offer.take_marker(text)
    text, ending = adventure_end.take_marker(text)
    text, goal_met = adventure_end.take_goal_marker(text)
    text, reward_changes = rewards.take_markers(text)
    if combat_started or repeated_combat:
        ending = False
    if repeated_combat:
        reward_changes = []  # The discarded narration handed nothing over.
    # A win is recorded once; the opening cannot win the adventure, and a fight starting means it is not over.
    if (combat_started or repeated_combat or adventure_end.goal_met(state)
            or state['save'].get('opening_stage') in opening_flow.GUIDANCE):
        goal_met = False
    # The offer only points at the travel tool; a fight or an itinerary already sent makes it moot.
    if combat_started or repeated_combat or ai.travel_plan(state):
        travel_destination = None
    if repeated_combat:
        # The discarded narration cannot move the party, suggest a chapter, or advance the opening.
        arrival_marked, arrival, marked, location, suggested_chapter = False, None, False, None, None
    opening_stage = state['save'].get('opening_stage')
    next_opening_stage = opening_stage
    if opening_stage in opening_flow.GUIDANCE and not repeated_combat:
        first = (state['save']['beat'] == 1 and not any(
            message['kind'] == 'ai' for message in state['messages']))
        # Hypothetical OOC questions cannot authorize travel or site entry.
        _, contributed = ai.split_beat([m for m in state['messages'] if m['kind'] != 'ooc'])
        adventure = adventure_for(state)
        text, next_opening_stage = opening_flow.prepare(
            text, opening_stage, first=first,
            has_player_input=bool(contributed) or accepted_combat_outcome,
            require_opening_contract=opening_flow.supported(adventure.run_data),
        )
        if marked and location is not None and not (
                opening_stage == 'arrival' and next_opening_stage == 'exploration'):
            raise ValueError('The AI-DM entered the site before the players did. '
                             'No narration was published. Retry the beat.')
    if repeated_combat:
        text, choices = combat.ENDED_FALLBACK, None
    if not text:
        raise ValueError('The AI-DM returned an empty response')
    if passive_discovery.OBSERVER_PREFIX in text.lower():
        raise ValueError('The AI-DM returned unfinished room observer metadata. Retry the beat.')
    public_prose = narration_choices.public_body(text, choices, state['players'])
    if passive_entry and passive_discovery.premature_disclosure(
            public_prose,
            passive_entry['rooms'], None if room_observers else state['save'].get('location')):
        raise ValueError('The AI-DM included a hidden observation before TableForge checked it. Retry the beat.')
    reveals, refused, audits = [], [], []
    if reveal_requests and treasure_items and not repeated_combat:
        _, contributed = ai.split_beat([m for m in state['messages'] if m['kind'] != 'ooc'])
        cited = {m['id']: m for m in contributed if not ending_combat and m['kind'] == 'player' and m['player_id']}
        contributions = {message_id: m['player_id'] for message_id, m in cited.items()}
        locations = {state['save'].get('location'), location if marked else None}
        reveals = treasure.resolve(reveal_requests, {item['id']: item for item in treasure_items},
                                   state['events'], locations, contributions, accepted_combat_outcome, refused,
                                   audits, {message_id: m['body'] or '' for message_id, m in cited.items()})
        for audit in audits:
            message = cited.get(audit['sourceMessageId'])
            audit.update(character=message['name'] if message else None,
                         citedText=(message['body'] or '')[:600] if message else None)
    elif reveal_requests:
        refused = [{'reason': 'no item records were in the AI-DM context for this response'}]
    # Prose may use details this same response publishes, such as the name of an item it identifies.
    if treasure_items and (leaked := treasure.premature_disclosure(public_prose, treasure_items, state['events'],
                                                                   reveals)):
        raise treasure.DisclosureRejected(leaked, refused)
    narration_pacing.validate_public_narration(text)
    notices = []
    if passive_entry and marked and room_observers and location in passive_entry['rooms']:
        notices = passive_discovery.resolve(
            passive_entry['rooms'][location], room_observers, passive_entry['roster'],
            passive_discovery.published(state['events']))
    if notices or reveals:
        lines = text.splitlines()
        decision = next((index for index, line in enumerate(lines) if
                         narration_pacing.DECISION_LINE.match(line.strip())), len(lines))
        if decision == len(lines) and lines[-1].strip().endswith('?') and (len(lines) == 1 or not lines[-2].strip()):
            decision -= 1
        observations = [f"**{narration_choices.markdown_text(notice['character'])}**\n\n{notice['notice']}"
                        for notice in notices]
        prose, notes = treasure.place_notes('\n'.join(lines[:decision]).strip(),
                                            treasure.transcript_entries(reveals),
                                            {item['id']: item for item in treasure_items or []})
        details = '\n\n'.join(observations + notes)
        text = '\n\n'.join(part for part in (prose, details, '\n'.join(lines[decision:]).strip()) if part)
    text = narration_choices.public_body(text, choices, state['players'])
    if streamed and contains_control(text):
        raise ValueError('The AI-DM returned unfinished control metadata. Retry the beat.')
    if marked:
        adventure = adventure_for(state)
        if adventure.focused and adventure.valid(location):
            set_location(conn, state, location, None, 'ai-dm', arrival, arrival_marked)
    stamp = utc()
    message_id = conn.execute(
        'INSERT INTO messages (save_id,session_id,kind,name,body,created_at,choices_json) VALUES (?,?,?,?,?,?,?)',
        (save_id, session['id'], 'ai', 'AI-DM', text, stamp, json.dumps(choices) if choices else None),
    ).lastrowid
    if speakers or dialogue:
        try:
            cast = ai.cast_identity(adventure_for(state).optional_resources.get('cast.json'))
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            cast = []
        spoken = read_aloud_text({'body': text, 'choices_json': json.dumps(choices)})
        character_voices.save(conn, save_id, message_id, spoken, dialogue_source, speakers, state['players'], cast,
                              dialogue=dialogue)
    if reveals:
        conn.execute('INSERT INTO session_events (save_id,session_id,kind,body,created_at) VALUES (?,?,?,?,?)',
                     (save_id, session['id'], treasure.EVENT,
                      json.dumps({'messageId': message_id, 'reveals': reveals}), stamp))
    if refused:
        conn.execute('INSERT INTO session_events (save_id,session_id,kind,body,created_at) VALUES (?,?,?,?,?)',
                     (save_id, session['id'], treasure.REJECTION_EVENT,
                      json.dumps({'messageId': message_id, 'beat': state['save']['beat'], 'rejected': refused}),
                      stamp))
    if audits:
        conn.execute('INSERT INTO session_events (save_id,session_id,kind,body,created_at) VALUES (?,?,?,?,?)',
                     (save_id, session['id'], treasure.AUDIT_EVENT,
                      json.dumps({'messageId': message_id, 'beat': state['save']['beat'], 'audits': audits}), stamp))
    if goal_met:
        conn.execute('INSERT INTO session_events (save_id,session_id,kind,body,created_at) VALUES (?,?,?,?,?)',
                     (save_id, session['id'], adventure_end.GOAL_MET,
                      json.dumps({'messageId': message_id, 'source': 'ai-dm'}), stamp))
    if ending:
        conn.execute('INSERT INTO session_events (save_id,session_id,kind,body,created_at) VALUES (?,?,?,?,?)',
                     (save_id, session['id'], adventure_end.SUGGESTED, json.dumps({'messageId': message_id}), stamp))
    if reward_changes:
        rewards.apply_ai(conn, save_id, reward_changes, 'ai-dm', message_id, stamp)
    if travel_destination:
        conn.execute('INSERT INTO session_events (save_id,session_id,kind,body,created_at) VALUES (?,?,?,?,?)',
                     (save_id, session['id'], travel_offer.EVENT,
                      json.dumps({'messageId': message_id, 'destination': travel_destination}), stamp))
    if notices:
        conn.execute('INSERT INTO session_events (save_id,session_id,kind,body,created_at) VALUES (?,?,?,?,?)',
                     (save_id, session['id'], passive_discovery.EVENT,
                      json.dumps({'messageId': message_id, 'notices': notices}), stamp))
    if override:
        conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) VALUES (?,?,?,?,?,?)',
                     (save_id, session['id'], override['playerId'], 'ready_override',
                      json.dumps({'beat': override['beat'], 'messageId': message_id,
                                  'ready': override['ready'], 'waitingOn': override['waitingOn']}), stamp))
    if start:
        # Saved only with the narration it produced, attributed to whoever started.
        conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) VALUES (?,?,?,?,?,?)',
                     (save_id, session['id'], start['playerId'], 'adventure_start', start['notes'], stamp))
    conn.execute('UPDATE saves SET beat=beat+1, opening_stage=?, updated_at=? WHERE id=?',
                 (next_opening_stage, utc(), save_id))
    if opening_stage in opening_flow.GUIDANCE and next_opening_stage == 'exploration':
        # Entering the site ends the prologue; this narration opens Chapter 2.
        earlier = [m['id'] for m in state['messages']]
        if earlier:
            chapters.close(conn, state['save'], max(earlier), None, None, 'opening', stamp)
    elif suggested_chapter and opening_stage not in opening_flow.GUIDANCE:
        listed = chapters.visible(conn, state['save'])
        conn.execute('UPDATE saves SET chapter_suggestion=? WHERE id=?', (json.dumps(
            {'title': suggested_chapter, 'number': chapters.current(listed)['number'] + 1,
             'messageId': message_id}), save_id))
    conn.execute('UPDATE players SET ready=0 WHERE save_id=?', (save_id,))
    if combat_started:
        handoff_id = combat.start(conn, save_id, session['id'], None, stamp)
        conn.execute('UPDATE combat_handoffs SET started_message_id=? WHERE id=?', (message_id, handoff_id))
        ref = adventure_records.source(conn, save_id, 'message', message_id)
        adventure_records.associate_combat(conn, save_id, handoff_id, ref)
    adventure_records.enqueue(conn, save_id, 'message', message_id)
    return snapshot(conn, save_id)


def read_aloud_text(message):
    """The words Read Aloud speaks for a saved narration, or None when it has none to speak."""
    choices = json.loads(message['choices_json'] or 'null')
    text = read_aloud.spoken_text(narration_choices.prose_for_read_aloud(message['body'], choices))
    if len(text) > read_aloud.MAX_TEXT or not any(c.isalnum() for c in text):
        return None
    return text


def prepare_read_aloud(save_id):
    """Start audio for the newest narration in the voices this table has played lately,
    so pressing Read Aloud usually plays at once. Tables that never use it cost nothing."""
    port = read_aloud.port()
    if port is None:
        return
    with LOCK, db() as conn:
        message = conn.execute("SELECT id,body,choices_json FROM messages WHERE save_id=? AND kind='ai' "
                               "ORDER BY id DESC LIMIT 1", (save_id,)).fetchone()
        if not message:
            return
        voices = READ_ALOUD_VOICES.claim(save_id, message['id'])
        text = read_aloud_text(message) if voices else None
        script = (character_voices.script(conn, save_id, message['id'], text)
                  if text and any(full for _, full in voices) else [])
    if text is None:
        return

    def request():
        for voice, full in voices:
            read_aloud.prepare(port, text, voice, script if full else [])

    threading.Thread(target=request, daemon=True).start()


def publish_ask(conn, save_id, text, player_id):
    conn.execute(
        'INSERT INTO pilot_messages (save_id,thread_player_id,kind,name,body,created_at) VALUES (?,?,?,?,?,?)',
        (save_id, player_id, 'ai', 'AI-DM', text, utc()),
    )
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
    return snapshot(conn, save_id, player_id)


def answer_public_question(save_id, request_id, token, context, session_id):
    """A question never owns the narration lock or publishes through advance."""
    results = queue.Queue(maxsize=1)
    audit_id = str(uuid.uuid4())
    def generate():
        try:
            provider = ai.current_provider(DATA)
            results.put((provider.generate(context), None))
        except Exception as error:
            results.put((None, error))
    try:
        runtime = ai.runtime_status()
        with LOCK, db() as conn:
            conn.execute('''INSERT INTO ai_requests
                (id,save_id,session_id,purpose,provider,configured_model,status,started_at)
                VALUES (?,?,?,?,?,?,?,?)''',
                (audit_id, save_id, session_id, 'ooc', runtime['provider'], runtime['model'], 'sending', utc()))
        threading.Thread(target=generate, daemon=True).start()
        generated, error = results.get(timeout=public_questions.TIMEOUT)
        if error:
            raise error
        text = str(generated or '').strip()
        if not text:
            raise ValueError('Empty answer')
        with LOCK, db() as conn:
            if not public_questions.finish(conn, request_id, token, text):
                return
            conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
            if isinstance(generated, ai.GeneratedText):
                values = metering.record(generated.model or 'unknown', generated.usage, generated.service_tier)
                conn.execute('''INSERT INTO ai_usage
                    (save_id,session_id,purpose,model,input_tokens,cached_tokens,cache_write_tokens,
                     output_tokens,total_tokens,estimated_cost_usd,service_tier,created_at,request_id)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                    (save_id, session_id, 'ooc', *values, utc(), audit_id))
                conn.execute('''UPDATE ai_requests SET configured_model=COALESCE(?,configured_model),
                    requested_model=?,reported_model=?,routing=? WHERE id=?''',
                    (generated.configured_model, generated.requested_model, generated.reported_model,
                     json.dumps(generated.routing) if generated.routing is not None else None, audit_id))
            conn.execute("UPDATE ai_requests SET status='complete',finished_at=? WHERE id=?", (utc(), audit_id))
    except Exception:
        with LOCK, db() as conn:
            public_questions.finish(conn, request_id, token)
            conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
            conn.execute("UPDATE ai_requests SET status='failed',finished_at=?,error=? WHERE id=?",
                         (utc(), 'Public question failed; retry is available', audit_id))


def reveal_asset(conn, state, player, asset_id, stamp):
    """Show a cartridge image or added map to every player. Returns its name, or raises."""
    save_id = state['save']['id']
    if asset_id.startswith(save_maps.PREFIX):
        found = save_maps.find(conn, save_id, asset_id)
        if save_maps.reveal(conn, save_id, asset_id, player['id'], stamp):
            record_map_event(conn, save_id, player['id'], 'asset_revealed', asset_id, stamp)
        return found['name']
    assets = {asset['id']: asset for asset in package_assets(stored_cartridge_files(state['cartridge']['id']))}
    asset = assets.get(asset_id)
    if not asset:
        raise ValueError('Choose an image from this cartridge')
    changed = conn.execute('INSERT OR IGNORE INTO revealed_assets '
                           '(save_id,asset_id,path,media_type,revealed_by,revealed_at) VALUES (?,?,?,?,?,?)',
                           (save_id, asset_id, asset['path'], asset['mediaType'], player['id'], stamp)).rowcount
    if changed:
        session = active_session(conn, save_id)
        conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) '
                     'VALUES (?,?,?,?,?,?)',
                     (save_id, session['id'], player['id'], 'asset_revealed',
                      json.dumps({'assetId': asset_id, 'path': asset['path']}), stamp))
        table_map.touch(conn, save_id)
        conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
    return asset['path']


def share_asset(conn, save_id, asset_id, payload):
    """Post a GM Map image into the shared chat, revealing it first. A table event: it is not a
    player contribution, changes no Ready state or beat, and is never sent to the AI-DM."""
    state = snapshot(conn, save_id)
    player = require_player(state, payload.get('playerId'))
    if payload.get('pilot') is not True:
        raise ValueError('Enable Pilot Mode to send an image to the table')
    session = active_session(conn, save_id)
    if not session:
        raise ValueError('Start a session before sending an image to the table')
    stamp = utc()
    name = reveal_asset(conn, state, player, asset_id, stamp)
    conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) VALUES (?,?,?,?,?,?)',
                 (save_id, session['id'], player['id'], ASSET_SHARED,
                  json.dumps({'assetId': asset_id, 'name': name}), stamp))
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
    return snapshot(conn, save_id)


def shared_image(conn, save_id, event_id, player_id):
    """The picture a table share showed. Chat history keeps it after the map leaves Maps or is hidden again."""
    state = snapshot(conn, save_id)
    require_player(state, player_id)
    event = conn.execute('SELECT body FROM session_events WHERE id=? AND save_id=? AND kind=?',
                         (event_id, save_id, ASSET_SHARED)).fetchone()
    if not event:
        return None
    asset_id = json.loads(event['body'])['assetId']
    added = conn.execute('SELECT mime,image FROM added_maps WHERE save_id=? AND id=?', (save_id, asset_id)).fetchone()
    if added:
        return added['mime'], added['image']
    files = stored_cartridge_files(state['cartridge']['id'])
    asset = next((item for item in package_assets(files) if item['id'] == asset_id), None)
    return (asset['mediaType'], files[asset['path']]) if asset and asset['path'] in files else None


def record_map_event(conn, save_id, player_id, kind, map_id, stamp):
    # Every client receives session events, so a map is named only once it is revealed.
    detail = {'assetId': map_id}
    if kind == 'asset_revealed':
        detail['path'] = conn.execute('SELECT name FROM added_maps WHERE id=?', (map_id,)).fetchone()['name']
    # Maps can be prepared between sessions, when there is no session to log against.
    session = active_session(conn, save_id)
    if session:
        conn.execute('INSERT INTO session_events (save_id,session_id,player_id,kind,body,created_at) '
                     'VALUES (?,?,?,?,?,?)',
                     (save_id, session['id'], player_id, kind,
                      json.dumps(detail), stamp))
    table_map.touch(conn, save_id)
    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))


def add_map(conn, save_id, payload):
    """Add an uploaded image, or one already shared in chat, to this save's Maps."""
    player = require_player(snapshot(conn, save_id), payload.get('playerId'))
    if payload.get('pilot') is not True:
        raise ValueError('Enable Pilot Mode to add a map')
    name = save_maps.clean_name(payload.get('name'))
    attachment_id = payload.get('attachmentId')
    if attachment_id is not None:
        row = conn.execute('SELECT mime,image FROM chat_images WHERE save_id=? AND id=?',
                           (save_id, str(attachment_id))).fetchone()
        if not row:
            raise ValueError('Choose an image shared in this chat')
        mime, data = row['mime'], row['image']
        attachment_id = str(attachment_id)
    else:
        images = decode_chat_images(payload)
        if len(images) != 1:
            raise ValueError('Choose a PNG, JPEG, or WebP image up to 20 MB')
        mime, data = images[0]
    stamp = utc()
    map_id, changed, revealed = save_maps.add(conn, save_id, player['id'], name, mime, data, stamp, attachment_id)
    if changed:
        record_map_event(conn, save_id, player['id'], 'map_added', map_id, stamp)
    if revealed:
        record_map_event(conn, save_id, player['id'], 'asset_revealed', map_id, stamp)
    return {'assetId': map_id, 'added': changed}


class Handler(BaseHTTPRequestHandler):
    def respond(self, value, code=200):
        body = json.dumps(value).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        length = int(self.headers.get('Content-Length', '0'))
        if self.headers.get_content_type() == 'application/zip':
            path = urlparse(self.path).path
            if path != '/api/cartridges' and not re.fullmatch(r'/api/saves/[^/]+/locate-cartridge', path):
                raise ValueError('ZIP uploads are only supported for cartridges')
            if length <= 0 or length > MAX_CARTRIDGE_BYTES:
                raise ValueError('Choose a ZIP cartridge up to 90 MB')
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError('ZIP upload was interrupted; select the file again')
            return {'kind': 'zip', '_zip_bytes': raw}
        if length > MAX_REQUEST * 2 or length < 0:
            raise ValueError('Request too large')
        return json.loads(self.rfile.read(length))

    def stream_narration(self, save_id):
        if not narration_stream_enabled():
            return self.respond({'error': 'Live narration is disabled.'}, 404)
        with LOCK, db() as conn:
            exists = conn.execute('SELECT 1 FROM saves WHERE id=?', (save_id,)).fetchone()
        if not exists:
            return self.respond({'error': 'This playthrough is no longer available.'}, 404)

        with NARRATION_PREVIEWS.subscribe() as subscribed:
            if not subscribed:
                return self.respond({'error': 'Too many live narration viewers.'}, 503)
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Connection', 'close')
            self.end_headers()
            # An observer never owns the generation. A slow or lost connection can leave independently.
            self.connection.settimeout(5)
            previous = object()
            try:
                while True:
                    data = NARRATION_PREVIEWS.wait(save_id, previous, 10)
                    if data is previous:
                        frame = b': heartbeat\n\n'
                    else:
                        previous = data
                        frame = f'data: {json.dumps(data)}\n\n'.encode('utf-8')
                    self.wfile.write(frame)
                    self.wfile.flush()
            except OSError:
                pass

    def map_state(self, save_id):
        """The player-safe table map, or None once the save is gone."""
        with LOCK, db() as conn:
            if not conn.execute('SELECT 1 FROM saves WHERE id=?', (save_id,)).fetchone():
                return None
            return table_map.current(conn, save_id)

    def get_map(self, save_id):
        state = self.map_state(save_id)
        if state is None:
            return self.respond({'error': 'This playthrough is no longer available.', 'code': 'save_unavailable'}, 404)
        return self.respond(state)

    def stream_map(self, save_id):
        if self.map_state(save_id) is None:
            return self.get_map(save_id)
        changes = table_map.CHANGES
        with changes.subscribe() as subscribed:
            if not subscribed:
                return self.respond({'error': 'Too many live map viewers.'}, 503)
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.connection.settimeout(5)
            sent = None
            try:
                while True:
                    # Count first: a change made during the read wakes the next wait.
                    seen = changes.count
                    state = self.map_state(save_id)
                    version = state and (state['epoch'], state['revision'])
                    if state is None or version != sent:
                        sent = version
                        self.wfile.write(f'data: {json.dumps(state)}\n\n'.encode('utf-8'))
                        self.wfile.flush()
                    if state is None:
                        return
                    while changes.wait(seen, 10) == seen:
                        self.wfile.write(b': heartbeat\n\n')
                        self.wfile.flush()
            except OSError:
                pass

    def map_pointers(self, save_id, stream=False):
        player_id = parse_qs(urlparse(self.path).query).get('playerId', [None])[0]
        with LOCK, db() as conn:
            if not conn.execute('SELECT 1 FROM players WHERE save_id=? AND id=?', (save_id, player_id)).fetchone():
                return self.respond({'error': 'Join this table to see map pointers.'}, 403)
        pointers = table_map.POINTERS
        if not stream:
            return self.respond(pointers.snapshot(save_id))
        with pointers.changes.subscribe() as subscribed:
            if not subscribed:
                return self.respond({'error': 'Too many live map pointer viewers.'}, 503)
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Accel-Buffering', 'no')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.connection.settimeout(5)
            previous = None
            try:
                while True:
                    current = pointers.wait(save_id, previous)
                    if current == previous:
                        frame = b': heartbeat\n\n'
                    else:
                        previous = current
                        frame = f'data: {json.dumps(current)}\n\n'.encode('utf-8')
                    self.wfile.write(frame)
                    self.wfile.flush()
            except OSError:
                pass

    def stream_read_aloud(self, save_id, message_id, player_id, voice=None, full=False):
        port = read_aloud.port()
        if port is None:
            return self.respond({'error': 'Read Aloud is disabled.'}, 404)
        if voice is not None and voice not in read_aloud.VOICES:
            return self.respond({'error': 'Choose an available Read Aloud voice.'}, 400)
        with LOCK, db() as conn:
            player = conn.execute('SELECT 1 FROM players WHERE save_id=? AND id=?',
                                  (save_id, player_id)).fetchone()
            if not player:
                return self.respond({'error': 'Join this table to use Read Aloud.'}, 403)
            message = conn.execute("SELECT body,choices_json FROM messages WHERE save_id=? AND id=? AND kind='ai'",
                                   (save_id, message_id)).fetchone()
            text = read_aloud_text(message) if message else None
            script = character_voices.script(conn, save_id, message_id, text) if full and text else []
        if not message:
            return self.respond({'error': 'Choose a saved AI-DM message.'}, 404)
        if text is None:
            return self.respond({'error': 'This narration cannot be read aloud.'}, 422)
        READ_ALOUD_VOICES.record(save_id, (voice, full))
        return self.stream_read_aloud_text(port, text, voice, script)

    def preview_read_aloud(self, voice):
        port = read_aloud.port()
        if port is None:
            return self.respond({'error': 'Read Aloud is disabled.'}, 404)
        if voice is not None and voice not in read_aloud.VOICES:
            return self.respond({'error': 'Choose an available Read Aloud voice.'}, 400)
        return self.stream_read_aloud_text(port, read_aloud.PREVIEW_TEXT, voice)

    def stream_read_aloud_text(self, port, text, voice, script=None):
        try:
            upstream, audio = read_aloud.connect(port, text, voice, script)
        except (OSError, http.client.HTTPException):
            return self.respond({'error': 'Read Aloud is unavailable. Try again in a moment.'}, 503)
        try:
            with audio:
                if (audio.status != 200 or audio.getheader('Content-Type') != 'audio/mpeg'
                        or not (audio.chunked or audio.length and 0 < audio.length <= read_aloud.MAX_AUDIO)):
                    return self.respond({'error': 'Read Aloud is unavailable. Try again in a moment.'}, 503)
                try:
                    read_aloud.send_audio(self, read_aloud.audio_chunks(audio),
                                          length=None if audio.chunked else audio.length)
                except (OSError, http.client.HTTPException, ValueError):
                    # Close an interrupted media response without sending a success terminator.
                    pass
        finally:
            upstream.close()

    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        try:
            parts = path.strip('/').split('/')
            if path == '/api/read-aloud/preview':
                return self.preview_read_aloud(parse_qs(url.query).get('voice', [None])[0])
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'narration':
                return self.stream_narration(parts[2])
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'map':
                return self.get_map(parts[2])
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'map-events':
                return self.stream_map(parts[2])
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] in ('map-pointers', 'map-pointer-events'):
                return self.map_pointers(parts[2], stream=parts[3] == 'map-pointer-events')
            if len(parts) == 5 and parts[:2] == ['api', 'saves'] and parts[3] == 'read-aloud':
                query = parse_qs(url.query)
                return self.stream_read_aloud(parts[2], parts[4], query.get('playerId', [None])[0],
                                              query.get('voice', [None])[0], query.get('cast') == ['1'])
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'chat.md':
                with LOCK, db() as conn:
                    filename, content = chat_export.export_chat(conn, parts[2])
                self.send_response(200)
                self.send_header('Content-Type', 'text/markdown; charset=utf-8')
                self.send_header('Content-Disposition', "attachment; filename=\"TableForge-chat.md\"; filename*=UTF-8''" + quote(filename, safe=''))
                self.send_header('Content-Length', str(len(content)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                return self.wfile.write(content)
            if path == '/api/image-models':
                # Outside the database lock: the first call after a while asks the provider.
                models, listed = scene_images.available_models()
                return self.respond({'models': models, 'default': models[0], 'listed': listed,
                                     'qualities': list(scene_images.QUALITIES), 'quality': scene_images.QUALITY})
            if len(parts) in (4, 5) and parts[:2] == ['api', 'saves'] and parts[3] == 'image-references':
                return self.get_image_references(parts)
            if len(parts) in (4, 5) and parts[:2] == ['api', 'saves'] and parts[3] == 'images':
                return self.get_images(parts)
            if len(parts) in (4, 5) and parts[:2] == ['api', 'saves'] and parts[3] == 'assets':
                return self.get_assets(parts)
            if len(parts) == 5 and parts[:2] == ['api', 'saves'] and parts[3] == 'shared-images':
                query = parse_qs(urlparse(self.path).query)
                with LOCK, db() as conn:
                    found = (shared_image(conn, parts[2], int(parts[4]), query.get('playerId', [None])[0])
                             if parts[4].isdigit() else None)
                if not found:
                    return self.send_error(404)
                media_type, image = found
                self.send_response(200)
                self.send_header('Content-Type', media_type)
                self.send_header('Content-Length', str(len(image)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                self.wfile.write(image)
                return
            if (len(parts) == 6 and parts[:2] == ['api', 'saves'] and parts[3] == 'players'
                    and parts[5] in ('portrait', 'portrait-source')):
                source = parts[5] == 'portrait-source'
                fields = 'source_mime AS mime,source_image AS image' if source else 'mime,image'
                with LOCK, db() as conn:
                    portrait = conn.execute(f'SELECT {fields},updated_at FROM player_portraits WHERE save_id=? AND player_id=?',
                                            (parts[2], parts[4])).fetchone()
                if not portrait or portrait['image'] is None:
                    return self.send_error(404)
                if source and parse_qs(url.query).get('v', [portrait['updated_at']])[0] != portrait['updated_at']:
                    return self.send_error(404)
                image = portrait['image']
                self.send_response(200)
                self.send_header('Content-Type', portrait['mime'])
                self.send_header('Content-Length', str(len(image)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                return self.wfile.write(image)
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'token-images':
                with LOCK, db() as conn:
                    return self.respond({'images': table_map.image_ids(conn, parts[2])})
            if len(parts) == 5 and parts[:2] == ['api', 'saves'] and parts[3] == 'token-images':
                with LOCK, db() as conn:
                    picture = table_map.find_image(conn, parts[2], parts[4])
                if not picture:
                    return self.send_error(404)
                self.send_response(200)
                self.send_header('Content-Type', picture['mime'])
                self.send_header('Content-Length', str(len(picture['image'])))
                # The address names these exact bytes, so a browser may keep them.
                self.send_header('Cache-Control', 'private, max-age=31536000, immutable')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                return self.wfile.write(picture['image'])
            if len(parts) == 5 and parts[:2] == ['api', 'saves'] and parts[3] == 'attachments':
                return self.get_attachment(parts[2], parts[4])
            if path == '/api/runtime':
                info = ai.runtime_status()
                voices = read_aloud.available_voices(info)
                if voices:
                    info['readAloudVoices'] = voices
                sounds = notification_sounds()
                info['notificationSounds'] = sounds
                info['notificationSoundRenames'] = notification_sound_renames(sounds)
                return self.respond(info)
            if path == '/api/version':
                return self.respond(build_info.status())
            if path == '/api/backups':
                return self.respond({'backups': backups.listing(DATA), 'folder': str(backups.directory(DATA).resolve())})
            if len(parts) == 3 and parts[:2] == ['api', 'backups']:
                content = backups.path_for(DATA, parts[2]).read_bytes()
                self.send_response(200)
                self.send_header('Content-Type', 'application/vnd.sqlite3')
                self.send_header('Content-Disposition', f'attachment; filename="{parts[2]}"')
                self.send_header('Content-Length', str(len(content)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                return self.wfile.write(content)
            if path == '/api/usage':
                with LOCK, db() as conn:
                    return self.respond({'usage': metering.summary(conn),
                                         'imageUsage': metering.image_summary(conn),
                                         'pricingAsOf': metering.PRICING_AS_OF,
                                         'pricingUrl': metering.PRICING_URL})
            if path == '/api/saves':
                with LOCK, db() as conn:
                    rows = conn.execute('''
                        SELECT s.id,s.name,s.updated_at,s.cartridge_id,
                               COALESCE(s.adventure_title,c.title) AS title,
                               (SELECT number FROM sessions WHERE save_id=s.id ORDER BY number DESC LIMIT 1) AS session_number,
                               (SELECT ended_at FROM sessions WHERE save_id=s.id ORDER BY number DESC LIMIT 1) AS session_ended_at
                        FROM saves s JOIN cartridges c ON c.id=s.cartridge_id ORDER BY s.updated_at DESC
                    ''').fetchall()
                    saves = []
                    for row in rows:
                        item = dict(row)
                        item['cartridgeAvailable'] = (DATA / 'cartridges' / (item['cartridge_id'] + '.zip')).is_file()
                        saves.append(item)
                    return self.respond({'saves': saves})
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'context':
                query = parse_qs(urlparse(self.path).query)
                with LOCK, db() as conn:
                    return self.respond(context_preview(conn, parts[2], query.get('playerId', [None])[0],
                                                        query.get('pilot') == ['true']))
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'ask':
                query = parse_qs(urlparse(self.path).query)
                with LOCK, db() as conn:
                    state = snapshot(conn, parts[2])
                    player = require_player(state, query.get('playerId', [None])[0])
                    if query.get('pilot', ['false'])[0] != 'true':
                        raise ValueError('Enable Pilot Mode to view your Ask AI-DM conversation')
                    return self.respond({'pilot': private_ask_messages(conn, parts[2], player['id'])})
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'request-log':
                query = parse_qs(urlparse(self.path).query)
                with LOCK, db() as conn:
                    return self.respond(request_log(conn, parts[2], query.get('playerId', [None])[0],
                                                    query.get('pilot', ['false'])[0] == 'true'))
            if len(parts) == 6 and parts[:2] == ['api', 'saves'] and parts[3] == 'messages' and parts[5] == 'diagnostics':
                query = parse_qs(urlparse(self.path).query)
                if not parts[4].isdigit():
                    raise ValueError('AI-DM message not found')
                with LOCK, db() as conn:
                    return self.respond(message_diagnostics(conn, parts[2], query.get('playerId', [None])[0],
                                                            query.get('pilot', ['false'])[0] == 'true',
                                                            int(parts[4])))
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'artifacts':
                query = parse_qs(urlparse(self.path).query)
                with LOCK, db() as conn:
                    state = snapshot(conn, parts[2])
                    require_player(state, query.get('playerId', [None])[0])
                    if query.get('pilot', ['false'])[0] != 'true':
                        raise ValueError('Enable Pilot Mode to view cartridge artifacts')
                    if 'role' in query:
                        if query['role'] != ['music-cues.json']:
                            raise ValueError('Unsupported viewer artifact')
                        return self.respond(bound_artifacts(state, ('music-cues.json',)))
                    return self.respond(bound_artifacts(state))
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'character-voices':
                query = parse_qs(url.query)
                with LOCK, db() as conn:
                    require_player(snapshot(conn, parts[2]), query.get('playerId', [None])[0])
                    if query.get('pilot') != ['true']:
                        raise ValueError('Enable Pilot Mode to manage character voices')
                    return self.respond(character_voices.roster(conn, parts[2]))
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'cast':
                query = parse_qs(urlparse(self.path).query)
                with LOCK, db() as conn:
                    state = snapshot(conn, parts[2])
                    require_player(state, query.get('playerId', [None])[0])
                    if query.get('pilot', ['false'])[0] != 'true':
                        raise ValueError('Enable Pilot Mode to view the cartridge cast')
                    return self.respond(bound_cast(state))
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'monsters':
                query = parse_qs(urlparse(self.path).query)
                with LOCK, db() as conn:
                    state = snapshot(conn, parts[2])
                    require_player(state, query.get('playerId', [None])[0])
                    if query.get('pilot', ['false'])[0] != 'true':
                        raise ValueError('Enable Pilot Mode to open cartridge monsters')
                    return self.respond(cartridge_monsters(state))
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'scenes':
                query = parse_qs(urlparse(self.path).query)
                with LOCK, db() as conn:
                    state = snapshot(conn, parts[2])
                    require_player(state, query.get('playerId', [None])[0])
                    if query.get('pilot', ['false'])[0] != 'true':
                        raise ValueError('Enable Pilot Mode to view cartridge scenes')
                    return self.respond(bound_scenes(state))
            if path.startswith('/api/saves/'):
                with LOCK, db() as conn:
                    if not conn.execute('SELECT 1 FROM saves WHERE id=?', (path.rsplit('/', 1)[-1],)).fetchone():
                        return self.respond({'error': 'This playthrough is no longer available.', 'code': 'save_unavailable'}, 404)
                    return self.respond(snapshot(conn, path.rsplit('/', 1)[-1]))
            asset = '/index.html' if path == '/' else path
            asset = unquote(asset)
            asset_root = WEB
            if asset.startswith(STATBLOCK_PREFIX):
                asset = asset.removeprefix(STATBLOCK_PREFIX)
                asset_root = STATBLOCK_SITE
            file = (asset_root / asset.lstrip('/')).resolve()
            # A browser may still ask for a sound by its old name; rename paths are relative to web/sounds.
            sounds = (WEB / 'sounds').resolve()
            if file.is_relative_to(sounds) and file.suffix.lower() in NOTIFICATION_SOUND_TYPES and not file.exists():
                renamed = notification_sound_renames(notification_sounds()).get(file.relative_to(sounds).as_posix())
                if renamed and (sounds / renamed).resolve().is_relative_to(sounds):
                    file = (sounds / renamed).resolve()
            if not file.is_relative_to(asset_root) or not file.is_file():
                return self.send_error(404)
            content = file.read_bytes()
            if file == WEB / 'index.html':
                content = content.replace(b'__TABLEFORGE_UI_BUILD__', build_info.ui_build().encode('ascii'))
            mime = {'.html':'text/html', '.css':'text/css', '.js':'text/javascript', '.svg':'image/svg+xml'}.get(file.suffix, 'application/octet-stream')
            if asset_root == STATBLOCK_SITE:
                mime = mimetypes.guess_type(file.name)[0] or mime
            audio = NOTIFICATION_SOUND_TYPES.get(file.suffix.lower())
            self.send_response(200)
            self.send_header('Content-Type', audio or mime + '; charset=utf-8')
            self.send_header('Content-Length', str(len(content)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(content)
        except (ValueError, KeyError) as error:
            self.respond({'error': str(error)}, 400)

    def do_POST(self):
        try:
            payload = self.body()
            path = urlparse(self.path).path
            parts = path.strip('/').split('/')
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'map-pointer':
                with LOCK, db() as conn:
                    table_map.pointer_update(conn, parts[2], payload)
                return self.respond({'ok': True})
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'delete':
                return self.handle_delete_save(parts[2], payload)
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'images':
                return self.handle_image(parts[2], payload)
            if len(parts) == 6 and parts[:2] == ['api', 'saves'] and parts[3] == 'images' and parts[5] in ('share', 'discard'):
                return self.resolve_image(parts[2], parts[4], parts[5], payload)
            if len(parts) == 6 and parts[:2] == ['api', 'saves'] and parts[3] == 'messages' and parts[5] in ('edit', 'delete'):
                return self.handle_message_change(parts[2], parts[4], parts[5], payload)
            if len(parts) == 6 and parts[:2] == ['api', 'saves'] and parts[3] == 'messages' and parts[5] == 'reaction':
                return self.handle_reaction(parts[2], parts[4], payload)
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'advance':
                return self.handle_advance(parts[2], payload)
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'start':
                return self.handle_start(parts[2], payload)
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] in ('combat-outcome', 'combat-retry'):
                return self.handle_combat_resume(parts[2], payload, parts[3] == 'combat-retry')
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'combat-report':
                with LOCK, db() as conn:
                    state = snapshot(conn, parts[2])
                    require_player(state, payload.get('playerId'))
                    if not active_session(conn, parts[2]):
                        raise ValueError('Start a session before reporting')
                    combat.edit(conn, parts[2], payload)
                    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), parts[2]))
                    return self.respond(snapshot(conn, parts[2]))
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'combat-correction':
                return self.handle_combat_correction(parts[2], payload)
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'adventure-records':
                return self.handle_adventure_records(parts[2], payload)
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'travel-plan':
                with LOCK, db() as conn:
                    return self.respond(record_travel_plan(conn, parts[2], payload))
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'ask':
                return self.handle_ask(parts[2], payload)
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'campaign-handoff':
                with LOCK, db() as conn:
                    state = snapshot(conn, parts[2])
                    require_player(state, payload.get('playerId'))
                    if payload.get('pilot') is not True:
                        raise ValueError('Enable Pilot Mode to review campaign history')
                    if not adventure_end.wrapped_up(state):
                        raise ValueError('Wrap up the adventure before creating a campaign handoff')
                    if not state['cartridge']['available']:
                        raise ValueError('Locate the cartridge to include its open thread')
                    context = campaign_handoff.consolidation_context(state, adventure_for(state).run_data)
                    wrap = next(event for event in reversed(state['events']) if event['kind'] == adventure_end.WRAPUP)
                try:
                    draft = generate_summary(parts[2], wrap['session_id'], context, purpose=campaign_handoff.PURPOSE,
                                             validate=lambda text: campaign_handoff.consolidate(text, context['source']))
                except Exception as error:
                    raise ValueError('Could not prepare the campaign handoff. Reopen Campaign handoff to try again.') from error
                return self.respond(draft)
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'wrap-up':
                return self.handle_wrapup(parts[2], payload)
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'public-question':
                return self.handle_public_question(parts[2], payload)
            if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'summary-draft':
                return self.handle_summary_draft(parts[2], payload)
            if path == '/api/backups':
                with LOCK:
                    return self.respond(backups.create(DATA), 201)
            if len(parts) == 4 and parts[:2] == ['api', 'backups'] and parts[3] == 'verify':
                with LOCK:
                    return self.respond(backups.inspect(DATA, backups.path_for(DATA, parts[2])))
            if len(parts) == 4 and parts[:2] == ['api', 'backups'] and parts[3] == 'restore':
                return self.handle_restore(parts[2])
            with LOCK, db() as conn:
                if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'party-inventory':
                    state = snapshot(conn, parts[2])
                    player = require_player(state, payload.get('playerId'))
                    return self.respond(party_inventory.handle(conn, state, player, payload, utc(), adventure_for))
                if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'token-images':
                    # Art for creature tokens: like the map, any player's, at any time.
                    save_id = parts[2]
                    if not conn.execute('SELECT 1 FROM players WHERE id=? AND save_id=?',
                                        (payload.get('playerId'), save_id)).fetchone():
                        raise ValueError('Choose a player in this save')
                    mime, image = uploaded_image(payload, 'Token')
                    return self.respond({'id': table_map.add_image(conn, save_id, payload['playerId'], mime, image, utc())})
                if len(parts) == 6 and parts[:2] == ['api', 'saves'] and parts[3] == 'players':
                    save_id, player_id, section = parts[2], parts[4], parts[5]
                    if section == 'ddb':
                        return self.respond(character_imports.handle(conn, save_id, player_id, payload, utc()))
                    if section in ('portrait', 'character', 'profile'):
                        if section == 'portrait':
                            payload = {'playerId': player_id, 'portrait': payload}
                        elif section == 'character':
                            payload = {'playerId': payload.get('playerId'), 'character': payload.get('character')}
                        save_profile(conn, save_id, player_id, payload)
                        return self.respond(snapshot(conn, save_id))
                if path == '/api/cartridges':
                    files, raw = unpack_payload(payload)
                    info = inspect_cartridge(files)
                    cartridge_id = hashlib.sha256(raw or b''.join(k.encode()+v for k,v in sorted(files.items()))).hexdigest()
                    conn.execute('INSERT OR IGNORE INTO cartridges (id,title,source,resources,created_at,content_hash) VALUES (?,?,?,?,?,?)',
                                 (cartridge_id, info['title'], payload.get('kind', 'zip'),
                                  json.dumps(info['resources']), utc(), content_fingerprint(files)))
                    conn.execute('UPDATE cartridges SET content_hash=COALESCE(content_hash,?) WHERE id=?',
                                 (content_fingerprint(files), cartridge_id))
                    # Keep authored bytes outside the mutable save database.
                    if raw:
                        directory = DATA / 'cartridges'
                        directory.mkdir(parents=True, exist_ok=True)
                        (directory / (cartridge_id + '.zip')).write_bytes(raw)
                    return self.respond({'id':cartridge_id, **info})
                if len(parts) == 4 and parts[:2] == ['api', 'cartridges'] and parts[3] == 'validate':
                    cartridge = conn.execute('SELECT id FROM cartridges WHERE id=?', (parts[2],)).fetchone()
                    if not cartridge:
                        raise ValueError('Choose a valid cartridge first')
                    files = stored_cartridge_files(parts[2])
                    return self.respond(validate_bindings(files, payload.get('resources')))
                if path == '/api/saves':
                    cartridge = conn.execute('SELECT title,resources FROM cartridges WHERE id=?', (payload.get('cartridgeId'),)).fetchone()
                    if not cartridge:
                        raise ValueError('Choose a valid cartridge first')
                    files = stored_cartridge_files(payload['cartridgeId'])
                    selected = payload.get('resources', json.loads(cartridge['resources']))
                    info = validate_bindings(files, selected)
                    if info['missing']:
                        raise ValueError('Cartridge is missing required files: ' + ', '.join(info['missing']))
                    if info['invalid']:
                        raise ValueError('Invalid cartridge bindings: ' + ', '.join(f'{key}: {message}' for key, message in info['invalid'].items()))
                    roster = payload.get('players') or []
                    if not roster or any(not str(p.get('name', '')).strip() or not str(p.get('character', '')).strip() for p in roster):
                        raise ValueError('Every player needs a name and character')
                    save_id = str(uuid.uuid4())
                    prompt_id = runtime_prompts.store(conn, runtime_prompts.cartridge_snapshot(files, info['resources']))
                    run_data = json.loads(files[info['resources']['run-data.json']].decode('utf-8'))
                    opening_stage = 'establishing' if opening_flow.supported(run_data) else 'exploration'
                    stamp = utc()
                    conn.execute('INSERT INTO saves (id,name,cartridge_id,created_at,updated_at,resource_bindings,adventure_title,narration_prompt_id,opening_stage) VALUES (?,?,?,?,?,?,?,?,?)',
                                 (save_id, str(payload.get('name') or info['title']).strip(), payload['cartridgeId'], stamp, stamp,
                                   json.dumps(info['resources']), info['title'], prompt_id, opening_stage))
                    for player in roster:
                        conn.execute('INSERT INTO players (id,save_id,name,character) VALUES (?,?,?,?)', (str(uuid.uuid4()), save_id, player['name'].strip(), player['character'].strip()))
                    start_session(conn, save_id)
                    return self.respond(snapshot(conn, save_id), 201)
                if len(parts) == 6 and parts[:2] == ['api', 'saves'] and parts[3] == 'assets' and parts[5] == 'reveal':
                    save_id, asset_id = parts[2], parts[4]
                    state = snapshot(conn, save_id)
                    player = require_player(state, payload.get('playerId'))
                    if payload.get('pilot') is not True:
                        raise ValueError('Enable Pilot Mode to reveal a map')
                    reveal_asset(conn, state, player, asset_id, utc())
                    return self.respond({'revealed': True, 'assetId': asset_id})
                if len(parts) == 6 and parts[:2] == ['api', 'saves'] and parts[3] == 'assets' and parts[5] == 'share':
                    return self.respond(share_asset(conn, parts[2], parts[4], payload))
                if len(parts) == 4 and parts[:2] == ['api', 'saves'] and parts[3] == 'maps':
                    return self.respond(add_map(conn, parts[2], payload))
                if len(parts) == 6 and parts[:2] == ['api', 'saves'] and parts[3] == 'maps' and parts[5] == 'remove':
                    save_id, map_id = parts[2], parts[4]
                    player = require_player(snapshot(conn, save_id), payload.get('playerId'))
                    if payload.get('pilot') is not True:
                        raise ValueError('Enable Pilot Mode to remove a map')
                    stamp = utc()
                    save_maps.remove(conn, save_id, map_id, player['id'], stamp)
                    record_map_event(conn, save_id, player['id'], 'map_removed', map_id, stamp)
                    return self.respond({'removed': True, 'assetId': map_id})
                if len(parts) != 4 or parts[:2] != ['api', 'saves']:
                    return self.send_error(404)
                save_id, action = parts[2:]
                if action == 'typing':
                    player_id = payload.get('playerId')
                    if not conn.execute('SELECT 1 FROM players WHERE id=? AND save_id=?', (player_id, save_id)).fetchone():
                        raise ValueError('Choose a player in this save')
                    typing = TYPING.setdefault(save_id, {})
                    if payload.get('typing'):
                        typing[player_id] = time.monotonic() + TYPING_SECONDS
                    else:
                        typing.pop(player_id, None)
                    return self.respond(activity(save_id))
                if action == 'table-speaker':
                    # One device in a shared room reads new narration aloud for everyone.
                    player_id = payload.get('playerId')
                    if not conn.execute('SELECT 1 FROM players WHERE id=? AND save_id=?', (player_id, save_id)).fetchone():
                        raise ValueError('Choose a player in this save')
                    if read_aloud.port() is None:
                        raise ValueError('Read Aloud is disabled.')
                    TABLE_SPEAKERS.change(save_id, player_id, payload.get('device'), payload.get('action'))
                    return self.respond(activity(save_id))
                state = snapshot(conn, save_id)
                request_id = None
                chat_images = decode_chat_images(payload) if action == 'messages' else []
                if action == 'messages' and payload.get('requestId') is not None:
                    try:
                        request_id = str(uuid.UUID(str(payload['requestId'])))
                    except ValueError as error:
                        raise ValueError('A valid message request ID is required') from error
                    sent = conn.execute('SELECT id,player_id,body FROM messages WHERE save_id=? AND request_id=?',
                                        (save_id, request_id)).fetchone()
                    if sent:
                        stored = [data for _, data in stored_chat_images(conn, sent['id'])]
                        incoming = [data for _, data in chat_images]
                        # A retry of a send that already landed: report the table as it is now.
                        if (sent['player_id'] != payload.get('playerId')
                                or sent['body'] != str(payload.get('text', '')).strip()
                                or stored != incoming):
                            raise ValueError('This message request was already used for a different message')
                        return self.respond(snapshot(conn, save_id))
                if action == 'notes':
                    save_note(conn, state, payload)
                    return self.respond(snapshot(conn, save_id))
                if action == 'chapters':
                    change_chapters(conn, state, payload)
                    result = snapshot(conn, save_id)
                    schedule_summary(save_id, check=False)  # A finished chapter gets its recap right away.
                    return self.respond(result)
                if action == 'adventure-goal':
                    set_adventure_goal(conn, state, payload)
                    return self.respond(snapshot(conn, save_id))
                if action == 'rewards':
                    player = require_player(state, payload.get('playerId'))
                    if payload.get('pilot') is not True:
                        raise ValueError('Enable Pilot Mode to change rewards')
                    rewards.pilot_change(conn, save_id, player['id'], payload, utc())
                    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
                    return self.respond(snapshot(conn, save_id))
                if action == 'loot-correction':
                    return self.respond(correct_loot_place(conn, save_id, payload))
                if action == 'facts':
                    player = require_player(state, payload.get('playerId'))
                    if payload.get('pilot') is not True:
                        raise ValueError('Enable Pilot Mode to change facts')
                    facts.pilot_change(conn, save_id, player['id'], payload, utc())
                    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
                    return self.respond(snapshot(conn, save_id))
                if action == 'table-map':
                    # A visual aid: allowed during generation and combat.
                    player = require_player(state, payload.get('playerId'))
                    session = active_session(conn, save_id)
                    table_map.update(conn, save_id, player['id'], session['id'] if session else None, payload, utc(),
                                     payload.get('pilot') is True)
                    turn_order.token_edited(conn, save_id, combat.current(conn, save_id), payload, utc())
                    # Pages loaded before live map updates expect the whole snapshot.
                    if payload.get('reply') == 'map':
                        return self.respond(table_map.current(conn, save_id))
                    return self.respond(snapshot(conn, save_id))
                if action == 'turn-order':
                    # The table's own list, kept while humans resolve the fight.
                    player = require_player(state, payload.get('playerId'))
                    turn_order.update(conn, save_id, combat.current(conn, save_id), player['id'], payload, utc())
                    return self.respond(snapshot(conn, save_id))
                if save_id in GENERATING:
                    raise ValueError('The AI-DM is already responding')
                if action == 'locate-cartridge':
                    cartridge = conn.execute('SELECT content_hash FROM cartridges WHERE id=?', (state['cartridge']['id'],)).fetchone()
                    files, raw = unpack_payload(payload)
                    expected = cartridge['content_hash']
                    if expected and content_fingerprint(files) != expected:
                        raise ValueError('This package does not match the save cartridge')
                    if not expected and hashlib.sha256(raw).hexdigest() != state['cartridge']['id']:
                        raise ValueError('This older save requires its original cartridge package')
                    validation = validate_bindings(files, state['cartridge']['resources'], require_manifest=False)
                    if any(role in validation['missing'] for role in REQUIRED) or validation['invalid']:
                        raise ValueError('The package cannot satisfy the saved resource bindings')
                    directory = DATA / 'cartridges'
                    directory.mkdir(parents=True, exist_ok=True)
                    target = directory / (state['cartridge']['id'] + '.zip')
                    temporary = directory / (state['cartridge']['id'] + '.' + uuid.uuid4().hex + '.tmp')
                    try:
                        temporary.write_bytes(raw)
                        os.replace(temporary, target)
                    finally:
                        temporary.unlink(missing_ok=True)
                    return self.respond(snapshot(conn, save_id))
                if action == 'start-session':
                    if not state['cartridge']['available']:
                        raise ValueError('Locate the cartridge before continuing')
                    require_player(state, payload.get('playerId'))
                    start_session(conn, save_id)
                    return self.respond(snapshot(conn, save_id))
                session = active_session(conn, save_id)
                if not session:
                    raise ValueError('Start the next session before playing')
                if action == 'narration-prompt':
                    upgrade_narration_prompt(conn, state, session, payload)
                    return self.respond(snapshot(conn, save_id))
                if action == 'end-session':
                    require_player(state, payload.get('playerId'))
                    note = str(payload.get('note') or '').strip()
                    if len(note) > 10000:
                        raise ValueError('Session note must be 10,000 characters or less')
                    last_message = conn.execute('SELECT MAX(id) FROM messages WHERE save_id=?', (save_id,)).fetchone()[0]
                    ready = {player['id']: bool(player['ready']) for player in state['players']}
                    stamp = utc()
                    conn.execute('INSERT INTO checkpoints (save_id,session_id,beat,mode,last_message_id,ready,note,created_at) VALUES (?,?,?,?,?,?,?,?)',
                                 (save_id, session['id'], state['save']['beat'], state['save']['mode'],
                                  last_message, json.dumps(ready), note, stamp))
                    conn.execute('UPDATE sessions SET ended_at=?,ended_by=? WHERE id=?',
                                 (stamp, payload['playerId'], session['id']))
                    conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
                    AI_REQUEST_LOGS.pop(save_id, None)
                    return self.respond(snapshot(conn, save_id))
                if action == 'location':
                    player = require_player(state, payload.get('playerId'))
                    location = payload.get('location')
                    if location is not None and type(location) is not int:
                        raise ValueError('Choose a location from the list')
                    if not state['cartridge']['available']:
                        raise ValueError('Locate the cartridge before changing location')
                    adventure = adventure_for(state)
                    if not adventure.focused or not adventure.valid(location):
                        raise ValueError('Choose a location from the list')
                    set_location(conn, state, location, player['id'], 'pilot')
                    return self.respond(snapshot(conn, save_id))
                if action == 'character-voices':
                    player = require_player(state, payload.get('playerId'))
                    if payload.get('pilot') is not True:
                        raise ValueError('Enable Pilot Mode to manage character voices')
                    character_voices.change(conn, save_id, payload, player['id'])
                    return self.respond(character_voices.roster(conn, save_id))
                if action == 'summaries':
                    save_summary(conn, save_id, payload)
                    return self.respond(snapshot(conn, save_id))
                if action in ('messages', 'ready') and state['save']['mode'] == 'normal' and combat.pending(state.get('combat')):
                    raise ValueError('Wait for the combat aftermath or retry it')
                if action == 'messages':
                    if state['save']['mode'] == 'combat':
                        raise ValueError('Combat is at the table; use Ask AI-DM in Pilot Mode')
                    player = require_player(state, payload.get('playerId'))
                    body = str(payload.get('text', '')).strip()
                    if len(body) > 20000:
                        raise ValueError('Message must contain 1 to 20,000 characters')
                    if not body and not chat_images:
                        raise ValueError('Message must contain 1 to 20,000 characters')
                    # Drafts carry the beat they were started in so they never slip into a later one.
                    if payload.get('beat') is not None and int(payload['beat']) != state['save']['beat']:
                        raise StaleBeat(state['save']['beat'])
                    inserted = conn.execute(
                        'INSERT INTO messages (save_id,session_id,player_id,kind,name,body,created_at,request_id) VALUES (?,?,?,?,?,?,?,?)',
                        (save_id, session['id'], player['id'], 'player', player['character'], body, utc(), request_id))
                    insert_chat_images(conn, save_id, inserted.lastrowid, player['id'], chat_images)
                    # Sending only opts into readiness when this client has auto-ready on.
                    # Otherwise preserve readiness, including an earlier explicit Ready.
                    if payload.get('autoReady') is True:
                        conn.execute('UPDATE players SET ready=1 WHERE id=?', (player['id'],))
                    TYPING.get(save_id, {}).pop(player['id'], None)
                elif action == 'ready':
                    player = require_player(state, payload.get('playerId'))
                    handoff = state.get('combat')
                    if combat.pending(handoff):
                        raise ValueError('Combat reporting replaces Ready during combat')
                    conn.execute('UPDATE players SET ready=? WHERE id=?', (int(bool(payload.get('ready'))), player['id']))
                    combat.sync_ready(conn, save_id)
                elif action == 'mode':
                    mode = payload.get('mode')
                    if mode != 'combat' or state['save']['mode'] != 'normal':
                        raise ValueError('Record a combat outcome to resume normal play')
                    player_id = payload.get('playerId')
                    if player_id is not None:
                        require_player(state, player_id)
                    handoff_id = combat.start(conn, save_id, session['id'], player_id, utc())
                    adventure_records.associate_combat(conn, save_id, handoff_id)
                    # Combat start is a clean break: condense while the table fights in person.
                    schedule_summary(save_id, check=False)
                else:
                    return self.send_error(404)
                conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
                return self.respond(snapshot(conn, save_id))
        except NoteConflict as error:
            self.respond({'error': str(error), 'code': 'note_conflict'}, 409)
        except facts.FactConflict as error:
            self.respond({'error': str(error), 'code': 'fact_conflict'}, 409)
        except rewards.RewardConflict as error:
            self.respond({'error': str(error), 'code': 'reward_conflict'}, 409)
        except adventure_records.RecordConflict as error:
            self.respond({'error': str(error), 'code': 'adventure_record_conflict'}, 409)
        except treasure.CorrectionConflict as error:
            self.respond({'error': str(error), 'code': 'loot_correction_conflict'}, 409)
        except StaleBeat as error:
            self.respond({'error': str(error), 'code': 'stale_beat', 'beat': error.beat}, 409)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError, zipfile.BadZipFile, UnicodeDecodeError) as error:
            self.respond({'error': str(error)}, 400)
        except (OSError, sqlite3.Error) as error:
            if urlparse(self.path).path.startswith('/api/backups'):
                return self.respond({'error': f'Backup storage failed: {error}'}, 500)
            raise

    def get_attachment(self, save_id, attachment_id):
        with LOCK, db() as conn:
            row = conn.execute('SELECT c.mime,c.image FROM chat_images c JOIN messages m ON m.id=c.message_id '
                               'WHERE c.save_id=? AND c.id=? AND m.deleted_at IS NULL',
                               (save_id, attachment_id)).fetchone()
            if not row:
                return self.send_error(404)
            content = row['image']
            mime = row['mime']
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(content)

    def get_images(self, parts):
        save_id = parts[2]
        with LOCK, db() as conn:
            player_id = parse_qs(urlparse(self.path).query).get('playerId', [None])[0]
            if len(parts) == 4:
                player = require_player(snapshot(conn, save_id), player_id)
                # Drafts and failures stay with the player who asked; everyone sees that one is generating.
                images = [image for image in scene_images.list_images(conn, save_id)
                          if image['player_id'] == player['id'] or image['status'] in ('generating', 'shared')]
                return self.respond({'images': images, 'settings': scene_images.settings()})
            row = conn.execute('SELECT status,image,player_id FROM scene_images WHERE save_id=? AND id=?',
                               (save_id, parts[4])).fetchone()
            if not row or row['status'] not in ('draft', 'shared') or not row['image']:
                return self.send_error(404)
            if row['status'] == 'draft':
                if require_player(snapshot(conn, save_id), player_id)['id'] != row['player_id']:
                    return self.send_error(404)
            content = row['image']
        self.send_response(200)
        self.send_header('Content-Type', 'image/jpeg')
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(content)

    def get_assets(self, parts):
        save_id = parts[2]
        query = parse_qs(urlparse(self.path).query)
        player_id = query.get('playerId', [None])[0]
        pilot = query.get('pilot', ['false'])[0] == 'true'
        with LOCK, db() as conn:
            state = snapshot(conn, save_id)
            require_player(state, player_id)
            files = stored_cartridge_files(state['cartridge']['id'])
            assets = package_assets(files)
            revealed = {row['asset_id'] for row in conn.execute(
                'SELECT asset_id FROM revealed_assets WHERE save_id=?', (save_id,))}
            for item in save_maps.listing(conn, save_id):
                assets.append({'id': item['id'], 'path': item['name'], 'name': item['name'],
                               'mediaType': item['mime'], 'added': True,
                               'addedBy': item['added_by_character'], 'addedAt': item['added_at']})
            if len(parts) == 4:
                visible = assets if pilot else [asset for asset in assets if asset['id'] in revealed]
                return self.respond({'canAddMaps': True, 'assets': [{**asset, 'revealed': asset['id'] in revealed,
                    'url': f'/api/saves/{save_id}/assets/{asset["id"]}?playerId={quote(player_id)}'
                           + ('&pilot=true' if pilot else '')} for asset in visible]})
            asset = next((item for item in assets if item['id'] == parts[4]), None)
            if not asset or (not pilot and asset['id'] not in revealed):
                return self.send_error(404)
            image = (save_maps.find(conn, save_id, asset['id'])['image'] if asset.get('added')
                     else files[asset['path']])
            media_type = asset['mediaType']
        self.send_response(200)
        self.send_header('Content-Type', media_type)
        self.send_header('Content-Length', str(len(image)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(image)

    def get_image_references(self, parts):
        save_id = parts[2]
        query = parse_qs(urlparse(self.path).query)
        player_id = query.get('playerId', [None])[0]
        pilot = query.get('pilot', ['false'])[0] == 'true'
        source_id = query.get('sourceMessageId', [''])[0]
        with LOCK, db() as conn:
            state = snapshot(conn, save_id)
            require_player(state, player_id)
            source = next((m for m in state['messages'] if str(m['id']) == source_id and m['kind'] == 'ai'), None)
            if not pilot and not source:
                raise ValueError('Choose an AI-DM narration from this save.')
            files = stored_cartridge_files(state['cartridge']['id'])
            assets = illustration_references(state, files, source, pilot)
            if len(parts) == 4:
                suffix = (f'&sourceMessageId={source["id"]}' if source else '') + ('&pilot=true' if pilot else '')
                return self.respond({
                    'assets': [{**asset, 'url': f'/api/saves/{save_id}/image-references/{asset["id"]}'
                                f'?playerId={quote(player_id)}{suffix}'} for asset in assets],
                    # The tracked area name comes from the cartridge, so only Pilot Mode sees it here.
                    'location': scene_location(state, source) if pilot and source else None,
                    **scene_base_choices(state, files, source, pilot)})
            asset = next((asset for asset in assets if asset['id'] == parts[4]), None)
            if not asset:
                return self.send_error(404)
            image = files[asset['path']]
        self.send_response(200)
        self.send_header('Content-Type', asset['mediaType'])
        self.send_header('Content-Length', str(len(image)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(image)

    def handle_image(self, save_id, payload):
        # Checked before the lock: an uncached model list asks the provider.
        model, quality = scene_images.choose(payload.get('model'), payload.get('quality'))
        with LOCK, db() as conn:
            state = snapshot(conn, save_id)
            player = require_player(state, payload.get('playerId'))
            pilot = payload.get('pilot') is True
            auto_share = payload.get('autoShare') is True
            try:
                image_id = str(uuid.UUID(payload.get('requestId', '')))
            except (ValueError, TypeError, AttributeError) as error:
                raise ValueError('A valid image request ID is required.') from error
            existing = conn.execute('SELECT save_id,player_id FROM scene_images WHERE id=?', (image_id,)).fetchone()
            if existing:
                if existing['save_id'] != save_id or existing['player_id'] != player['id']:
                    raise ValueError('This image request belongs to another player or save.')
                return self.respond({'images': scene_images.list_images(conn, save_id)})
            session = active_session(conn, save_id)
            if not session:
                raise ValueError('Start the next session before illustrating a scene.')
            settings = scene_images.settings()
            if not settings['enabled']:
                raise ValueError('Configure TABLEFORGE_OPENAI_API_KEY on the server to illustrate scenes.')
            if conn.execute("SELECT 1 FROM scene_images WHERE save_id=? AND status='generating'", (save_id,)).fetchone():
                raise ValueError('A scene image is already generating for this table.')
            source = next((m for m in state['messages'] if m['id'] == payload.get('sourceMessageId') and m['kind'] == 'ai'), None)
            if not source:
                raise ValueError('Choose an AI-DM narration from this save.')
            direction = payload.get('direction', '')
            if not isinstance(direction, str) or len(direction) > 2000:
                raise ValueError('Visual direction must be at most 2,000 characters.')
            if len(source['body']) > 60000:
                raise ValueError('This narration is too long to illustrate in one request.')
            character_ids = payload.get('characterIds', [])
            npc_refs = payload.get('npcReferences', [])
            if (not isinstance(character_ids, list) or not all(isinstance(item, str) for item in character_ids)
                    or len(set(character_ids)) != len(character_ids) or not isinstance(npc_refs, list)
                    or len(character_ids) + len(npc_refs) > scene_images.MAX_REFERENCES):
                raise ValueError('Choose at most 8 distinct character references.')
            camera = payload.get('camera')
            if camera is not None and camera not in scene_images.CAMERAS:
                raise ValueError('Choose a camera: party view, over the shoulder, or wide shot.')
            if camera == 'pov' and character_ids:
                raise ValueError('Party view keeps player characters off-camera. Choose another camera to include them.')
            if camera in ('shoulder', 'wide') and not character_ids:
                raise ValueError('Choose at least one player character for this camera.')
            references, characters, npcs = [], [], []
            for character_id in character_ids:
                character = require_player(state, character_id)
                portrait = conn.execute('''SELECT COALESCE(source_mime,mime) AS mime,
                                                  COALESCE(source_image,image) AS image
                                           FROM player_portraits WHERE save_id=? AND player_id=?''',
                                        (save_id, character_id)).fetchone()
                if not portrait:
                    raise ValueError('Upload a portrait for each selected player character first.')
                characters.append(character['character'])
                references.append({'label': character['character'], 'mime': portrait['mime'], 'data': portrait['image']})
            if npc_refs:
                files = stored_cartridge_files(state['cartridge']['id'])
                assets = {asset['id']: asset for asset in illustration_references(state, files, source, pilot)}
                seen = set()
                for ref in npc_refs:
                    if (not isinstance(ref, dict) or not isinstance(ref.get('assetId'), str)
                            or not isinstance(ref.get('name'), str) or not 1 <= len(ref['name'].strip()) <= 100):
                        raise ValueError('Choose NPC artwork and enter its character name (up to 100 characters).')
                    asset = assets.get(ref['assetId'])
                    if not asset or ref['assetId'] in seen:
                        raise ValueError('Choose distinct NPC artwork from this cartridge.')
                    seen.add(ref['assetId'])
                    # Pilot Mode may correct a guessed name; other players use the cast name.
                    label = ref['name'].strip() if pilot else asset['name']
                    references.append({'label': label, 'mime': asset['mediaType'], 'data': files[asset['path']]})
                    reference_type = ref.get('referenceType')
                    if reference_type is not None and reference_type not in ('npc', 'artwork'):
                        raise ValueError('Choose NPC or artwork reference.')
                    # A Pilot can explicitly cast any image, including artwork absent from cast.json.
                    is_npc = reference_type == 'npc' if pilot and reference_type else asset['isCastMember']
                    if is_npc:
                        npcs.append(label)
            if sum(len(ref['data']) for ref in references) > scene_images.MAX_REFERENCE_BYTES:
                raise ValueError('Selected reference images exceed 20 MB. Choose fewer images.')
            # Omitted: the tracked room's arrival view, if any. 'none': narration only. Else a Pilot's pick.
            base_id, base = payload.get('sceneBase'), None
            if base_id != 'none':
                options, default = scene_bases(state, stored_cartridge_files(state['cartridge']['id']), source, pilot)
                chosen = default if base_id is None else next((o for o in options if o['id'] == base_id), None)
                if base_id is not None and not chosen:
                    raise ValueError('That cartridge scene is not available. Reopen Illustrate Scene.')
                base = chosen['prompt'] if chosen else None
            prompt = scene_images.prompt_for(source['body'], direction.strip(), references, characters,
                                            [member['character'] for member in state['players']],
                                            scene_images.recent_setting(state['messages'], source['id']),
                                            scene_location(state, source), camera, base, npcs=npcs)
            conn.execute('''INSERT INTO scene_images
                (id,save_id,session_id,player_id,source_message_id,direction,prompt,model,quality,size,status,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                (image_id, save_id, session['id'], player['id'], source['id'], direction.strip(), prompt,
                 model, quality, settings['size'], 'generating', utc()))
        # Keep the request outside the database lock and the AI-DM generation lock.
        try:
            generated = (scene_images.generate(prompt, model, references, quality=quality) if references
                         else scene_images.generate(prompt, model, quality=quality))
            with LOCK, db() as conn:
                conn.execute("""UPDATE scene_images SET status='draft',image=?,model=?,usage=?,estimated_cost_usd=?,completed_at=?
                                WHERE id=?""", (generated.data, generated.model, json.dumps(generated.usage),
                                metering.image_cost(generated.model, generated.usage), utc(), image_id))
                # Auto share posts the picture as soon as it is ready. If the session
                # ended meanwhile, it stays a private draft instead.
                session = active_session(conn, save_id) if auto_share else None
                if session:
                    share_scene_image(conn, save_id, session, player, image_id, utc())
                conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
        except Exception as error:
            message = str(error) if isinstance(error, ValueError) else 'The image could not be saved or generated. Check provider usage before retrying.'
            with LOCK, db() as conn:
                conn.execute("UPDATE scene_images SET status='failed',error=? WHERE id=?", (message, image_id))
                conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
            raise ValueError(message) from error
        with LOCK, db() as conn:
            result = {'images': scene_images.list_images(conn, save_id)}
        return self.respond(result)

    def resolve_image(self, save_id, image_id, action, payload):
        with LOCK, db() as conn:
            state = snapshot(conn, save_id)
            player = require_player(state, payload.get('playerId'))
            row = conn.execute('SELECT * FROM scene_images WHERE save_id=? AND id=?', (save_id, image_id)).fetchone()
            if not row:
                raise ValueError('Scene image not found.')
            if row['player_id'] != player['id']:
                raise ValueError('Only the player who generated this draft can share or discard it.')
            target = 'shared' if action == 'share' else 'discarded'
            if row['status'] == target:
                return self.respond({'images': scene_images.list_images(conn, save_id)})
            if row['status'] != 'draft' and not (action == 'discard' and row['status'] == 'failed'):
                raise ValueError('This scene image is no longer awaiting review.')
            stamp = utc()
            if action == 'share':
                session = active_session(conn, save_id)
                if not session:
                    raise ValueError('Start the next session before sharing an image.')
                share_scene_image(conn, save_id, session, player, image_id, stamp)
            else:
                conn.execute("UPDATE scene_images SET status='discarded',image=NULL,resolved_by=? WHERE id=?", (player['id'], image_id))
            conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
            result = {'images': scene_images.list_images(conn, save_id)}
        return self.respond(result)

    def run_generation(self, save_id, begin, publish, payload, *, allow_preview=False):
        with LOCK, db() as conn:
            context = begin(conn, save_id, payload)
            if context is None:
                return self.respond(snapshot(conn, save_id))
            session = active_session(conn, save_id)
            request_entry = {'id': str(uuid.uuid4()), 'sessionId': session['id'],
                             'purpose': context.get('purpose', 'advance'), 'startedAt': utc(),
                             'status': 'sending', 'error': None}
        attempt = request_entry['id']
        streaming = False

        def record_usage(conn, generated):
            session = active_session(conn, save_id)
            if not session:
                raise ValueError('Start the next session before playing')
            values = metering.record(generated.model or 'unknown', generated.usage, generated.service_tier)
            conn.execute('''INSERT INTO ai_usage
                (save_id,session_id,purpose,model,input_tokens,cached_tokens,cache_write_tokens,
                 output_tokens,total_tokens,estimated_cost_usd,service_tier,created_at,request_id)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (save_id, session['id'], context['purpose'], *values, utc(), attempt))
            conn.execute('''UPDATE ai_requests SET configured_model=COALESCE(?,configured_model),
                requested_model=COALESCE(?,requested_model),reported_model=?,routing=COALESCE(?,routing)
                WHERE id=?''', (generated.configured_model, generated.requested_model, generated.reported_model,
                                json.dumps(generated.routing) if generated.routing is not None else None, attempt))

        try:
            provider = ai.current_provider(DATA)
            runtime = ai.runtime_status()
            provider_name = ('openai' if isinstance(provider, ai.OpenAIProvider) else runtime['provider'])
            configured_model = getattr(provider, 'model', runtime['model'])
            with LOCK, db() as conn:
                conn.execute('''INSERT INTO ai_requests
                    (id,save_id,session_id,purpose,provider,configured_model,status,started_at,player_id)
                    VALUES (?,?,?,?,?,?,?,?,?)''',
                    (request_entry['id'], save_id, session['id'], request_entry['purpose'],
                     provider_name, configured_model, 'sending', request_entry['startedAt'],
                     payload.get('playerId') if request_entry['purpose'] == 'ask' else None))

            def capture_metadata(metadata):
                with LOCK, db() as conn:
                    conn.execute('''UPDATE ai_requests SET configured_model=?,requested_model=?,routing=?
                        WHERE id=?''', (metadata['configuredModel'], metadata['requestedModel'],
                                        json.dumps(metadata['routing']), request_entry['id']))

            def capture_request(body):
                with LOCK, db() as conn:
                    model = json.loads(body).get('model', runtime['model'])
                    request_entry.update(provider=provider_name, model=model)
                    conn.execute('UPDATE ai_requests SET requested_model=? WHERE id=?',
                                 (model, request_entry['id']))
                    if context.get('purpose') in ('advance', 'ask'):
                        request_entry['payload'] = body
                        AI_REQUEST_LOGS.setdefault(save_id, []).append(request_entry)

            streaming = (allow_preview and narration_stream_enabled()
                         and isinstance(provider, (ai.OpenAIProvider, ai.MockProvider)))
            combat_deadline = (time.monotonic() + COMBAT_GENERATION_TIMEOUT
                               if context.get('combatResume') else None)
            if streaming:
                NARRATION_PREVIEWS.start(save_id, attempt, session['id'], context['beat'])
            draft = ''
            visible = ''
            last_update = 0

            def capture_text(delta):
                nonlocal draft, visible, last_update
                if context.get('passiveEntry') or context.get('privateLoot'):
                    # Publish these scenes after hidden observations and item reveals have been checked.
                    return
                now = time.monotonic()
                if combat_deadline is not None and now >= combat_deadline:
                    return
                draft += delta
                if now - last_update < 0.1:
                    return
                safe = preview_text(draft)
                if safe and safe != visible:
                    NARRATION_PREVIEWS.update(save_id, attempt, safe)
                    visible, last_update = safe, now

            def generate():
                callbacks = {'on_text': capture_text} if streaming else {}
                if isinstance(provider, ai.OpenAIProvider):
                    if streaming and combat_deadline is not None:
                        callbacks['narration_deadline'] = combat_deadline
                    return provider.generate(context, on_request=capture_request, on_metadata=capture_metadata,
                                             **callbacks)
                elif isinstance(provider, ai.MockProvider):
                    capture_metadata({'configuredModel': configured_model, 'requestedModel': configured_model,
                                      'routing': ai.routing_state(False)})
                    return provider.generate(context, on_request=capture_request, **callbacks)
                else:
                    return provider.generate(context)
            if combat_deadline is not None:
                results = queue.Queue(maxsize=1)
                def worker():
                    try:
                        results.put((generate(), None))
                    except Exception as error:
                        results.put((None, error))
                threading.Thread(target=worker, daemon=True).start()
                try:
                    generated, generation_error = results.get(timeout=max(0, combat_deadline - time.monotonic()))
                    if time.monotonic() >= combat_deadline:
                        raise queue.Empty
                except queue.Empty:
                    raise ValueError('Aftermath narration stalled; the outcome is saved. Retry aftermath.')
                if generation_error:
                    raise generation_error
            else:
                generated = generate()
            text = str(generated or '').strip()
            if not text:
                raise ValueError('The AI-DM returned an empty response')
        except Exception as error:
            with LOCK:
                try:
                    with db() as conn:
                        request_entry['status'] = 'failed'
                        request_entry['error'] = str(error)
                        # Preserve provider usage for a completed but truncated stream.
                        if isinstance(error, ai.RejectedNarration) and error.generation.usage is not None:
                            record_usage(conn, error.generation)
                        conn.execute("UPDATE ai_requests SET status='failed',finished_at=?,error=? WHERE id=?",
                                     (utc(), 'AI provider request failed', attempt))
                        fail_combat_resume(conn, save_id, context)
                finally:
                    GENERATING.pop(save_id, None)
                    if streaming:
                        NARRATION_PREVIEWS.finish(save_id, attempt)
            if isinstance(error, ValueError):
                raise
            raise ValueError(f'AI-DM request failed: {error}') from error
        with LOCK:
            message_id = None
            try:
                with db() as conn:
                    if isinstance(generated, ai.GeneratedText):
                        record_usage(conn, generated)
                    # Keep the raw reply even if publishing rejects it, so Pilot diagnostics can show why.
                    conn.execute("UPDATE ai_requests SET status='complete',finished_at=?,response_text=? WHERE id=?",
                                 (utc(), text, request_entry['id']))
                # Provider usage is billable even if saving the narration later fails.
                # Commit the audit before publishing so it remains useful in that case.
                with db() as conn:
                    if streaming or request_entry['purpose'] == 'advance':
                        # Streamed or not, narration publishes only for the beat and session it was asked for.
                        saved_beat = conn.execute('SELECT beat FROM saves WHERE id=?', (save_id,)).fetchone()
                        session = active_session(conn, save_id)
                        if (not saved_beat or saved_beat['beat'] != context['beat'] or not session or
                                session['id'] != request_entry['sessionId']):
                            raise ValueError('This narration is no longer for the current beat.')
                    latest_ai = latest_ai_message(conn, save_id)
                    if streaming:
                        result = publish(conn, save_id, text, streamed=True)
                    elif context.get('purpose') == 'summary':
                        result = publish(conn, save_id, text, request_id=attempt)
                    else:
                        result = publish(conn, save_id, text)
                    published_ai = latest_ai_message(conn, save_id)
                    if published_ai != latest_ai:
                        conn.execute('UPDATE ai_requests SET message_id=? WHERE id=?',
                                     (published_ai, request_entry['id']))
                if streaming:
                    message_id = result['messages'][-1]['id']
                request_entry['status'] = 'complete'
                request_entry['finishedAt'] = utc()
            except Exception as failure:
                with db() as conn:
                    conn.execute("UPDATE ai_requests SET status='failed',finished_at=?,error=? WHERE id=?",
                                 (utc(), 'AI response received; saving failed', request_entry['id']))
                    fail_combat_resume(conn, save_id, context)
                    if isinstance(failure, treasure.DisclosureRejected):
                        record_rejected_narration(conn, save_id, context.get('beat'), failure)
                raise
            finally:
                GENERATING.pop(save_id, None)
                if streaming:
                    NARRATION_PREVIEWS.finish(save_id, attempt, message_id)
            result['activity'] = activity(save_id)
        if context.get('purpose') == 'advance':
            # Every published narration is a beat boundary: a clean point to condense.
            schedule_summary(save_id)
            schedule_adventure_records(save_id)
        prepare_read_aloud(save_id)
        return self.respond(result)

    def handle_adventure_records(self, save_id, payload):
        action = payload.get('action')
        with LOCK, db() as conn:
            player = require_player(snapshot(conn, save_id), payload.get('playerId'))
            stamp = utc()
            if action == 'scan':
                if payload.get('pilot') is not True:
                    raise ValueError('Enable Pilot Mode to scan earlier play')
                adventure_records.scan_history(conn, save_id)
            elif action == 'retry':
                adventure_records.retry(conn, save_id)
            elif action in ('edit', 'remove'):
                adventure_records.player_change(conn, save_id, player['id'], payload, stamp)
            else:
                raise ValueError('Choose an adventure record action')
            conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
            result = snapshot(conn, save_id)
        if action in ('scan', 'retry'):
            schedule_adventure_records(save_id)
        return self.respond(result)

    def handle_delete_save(self, save_id, payload):
        with LOCK:
            if payload.get('confirmed') is not True or payload.get('confirmation') != 'DELETE':
                raise ValueError('Confirm deletion and type DELETE exactly')
            if save_id in GENERATING or save_id in AUTO_SUMMARY or save_id in ADVENTURE_RECORD_WORKERS:
                raise ValueError('Wait for the AI-DM to finish before deleting this playthrough')
            with db() as conn:
                save = conn.execute('SELECT name FROM saves WHERE id=?', (save_id,)).fetchone()
                if not save:
                    return self.respond({'error': 'This playthrough is no longer available.', 'code': 'save_unavailable'}, 404)
                if payload.get('name') != save['name']:
                    raise ValueError('The playthrough name changed. Close this dialog and select it again.')
                if conn.execute("SELECT 1 FROM scene_images WHERE save_id=? AND status='generating'", (save_id,)).fetchone():
                    raise ValueError('Wait for the scene illustration to finish before deleting this playthrough')
                if conn.execute("SELECT 1 FROM public_questions WHERE save_id=? AND status='pending'", (save_id,)).fetchone():
                    raise ValueError('Wait for public AI-DM answers before deleting this playthrough')
            try:
                backup = backups.create(DATA, label='before-delete')
                with db() as conn:
                    conn.execute('BEGIN IMMEDIATE')
                    conn.execute('PRAGMA defer_foreign_keys=ON')
                    # All save-owned tables use save_id. Unknown future tables fail closed.
                    known = {'players', 'player_portraits', 'character_imports', 'party_inventory', 'messages', 'chat_images', 'pilot_messages',
                             'sessions', 'session_events', 'checkpoints', 'summaries', 'ai_usage',
                             'ai_requests', 'party_notes', 'revealed_assets', 'scene_images', 'combat_handoffs',
                             'map_tokens', 'map_objects', 'turn_orders', 'character_status', 'token_images', 'public_questions', 'facts', 'fact_changes', 'chapters',
                             'rewards', 'reward_changes', 'added_maps', 'adventure_records', 'adventure_record_changes', 'adventure_record_jobs',
                             'message_revisions', 'message_reactions', 'character_voices', 'speech_scripts'}
                    for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
                        table = row['name']
                        quoted = '"' + table.replace('"', '""') + '"'
                        if not any(column['name'] == 'save_id' for column in conn.execute(f'PRAGMA table_info({quoted})')):
                            continue
                        if table not in known:
                            raise ValueError('Unknown save data; update TableForge before deleting this playthrough')
                        conn.execute(f'DELETE FROM {quoted} WHERE save_id=?', (save_id,))
                    conn.execute('DELETE FROM saves WHERE id=?', (save_id,))
                    if conn.execute('PRAGMA foreign_key_check').fetchone():
                        raise ValueError('Database relationship check failed; deletion rolled back')
            except (OSError, sqlite3.Error) as error:
                return self.respond({'error': 'Unable to back up or delete this playthrough. No deletion was committed.'}, 500)
            TYPING.pop(save_id, None)
            TABLE_SPEAKERS.forget(save_id)
            AI_REQUEST_LOGS.pop(save_id, None)
            table_map.CHANGES.wake()
            return self.respond({'deleted': save_id, 'backup': backup['name']})

    def handle_restore(self, name):
        with LOCK:
            if GENERATING or AUTO_SUMMARY or ADVENTURE_RECORD_WORKERS:
                raise ValueError('Wait for the AI-DM to finish before restoring a backup')
            with db() as conn:
                if conn.execute("SELECT 1 FROM scene_images WHERE status='generating'").fetchone():
                    raise ValueError('Wait for the scene illustration to finish before restoring a backup')
            result = backups.restore(DATA, name)
            TYPING.clear()
            TABLE_SPEAKERS.forget()
            AI_REQUEST_LOGS.clear()
            NARRATION_PREVIEWS.clear()
            # Bring an older backup's schema up to date, then prove the live database matches it.
            initialize()
            table_map.CHANGES.reset()
            live = backups.inspect(DATA, DATA / backups.DATABASE)
            if live['counts'] != result['expected']['counts']:
                raise ValueError('The restored database does not match the backup. '
                                 f'Your previous data is kept in {result["safetyBackup"]}.')
        resume_adventure_records()
        return self.respond({**result, 'live': live})

    def handle_message_change(self, save_id, message_id, action, payload):
        """Edit or delete one of your own messages before the AI-DM answers it."""
        with LOCK, db() as conn:
            state = snapshot(conn, save_id)
            player = require_player(state, payload.get('playerId'))
            # Advance takes its context snapshot under this same lock, so a change lands
            # wholly before the AI-DM reads the beat or is refused.
            if save_id in GENERATING:
                raise ValueError('The AI-DM is already responding')
            if not active_session(conn, save_id):
                raise ValueError('Start the next session before playing')
            if state['save']['mode'] != 'normal' or combat.pending(state.get('combat')):
                raise ValueError('Messages cannot be changed during combat')
            message = pending_messages.require_pending(conn, save_id, message_id, player['id'])
            stamp = utc()
            if action == 'delete':
                pending_messages.delete(conn, save_id, message, player['id'], stamp)
                changed = True
            else:
                has_images = conn.execute('SELECT 1 FROM chat_images WHERE message_id=?', (message['id'],)).fetchone()
                changed = pending_messages.edit(conn, save_id, message, player['id'], payload.get('text'),
                                                bool(has_images), stamp)
            if changed:
                # Ready means finished input; a changed contribution needs a fresh Ready.
                conn.execute('UPDATE players SET ready=0 WHERE id=?', (player['id'],))
                conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (stamp, save_id))
            return self.respond(snapshot(conn, save_id))

    def handle_reaction(self, save_id, message_id, payload):
        """React to any message at any time: combat, narration and closed sessions do not matter."""
        with LOCK, db() as conn:
            player = conn.execute('SELECT id FROM players WHERE save_id=? AND id=?',
                                  (save_id, payload.get('playerId'))).fetchone()
            if not player:
                raise ValueError('Select a player first')
            message_reactions.change(conn, save_id, message_id, player['id'], payload.get('emoji'),
                                     payload.get('on'), utc())
            return self.respond({'reactions': message_reactions.visible(conn, save_id)})

    def handle_advance(self, save_id, payload):
        ensure_memory(save_id, payload)
        override = {}

        treasure_items = []
        passive_entry = {}

        def begin(conn, save_id, payload):
            context = begin_advance(conn, save_id, payload)
            override.update(context.pop('override', {}))
            treasure_items.extend(context.get('treasureItems', []))
            passive_entry.update(context.get('passiveEntry', {}))
            return context

        def publish(conn, save_id, text, *, streamed=False):
            return publish_advance(conn, save_id, text, override or None, streamed=streamed,
                                   treasure_items=treasure_items, passive_entry=passive_entry)

        return self.run_generation(save_id, begin, publish, payload, allow_preview=True)

    def handle_start(self, save_id, payload):
        start = {}
        treasure_items = []
        passive_entry = {}

        def begin(conn, save_id, payload):
            context, details = begin_start(conn, save_id, payload)
            start.update(details)
            treasure_items.extend(context.get('treasureItems', []))
            passive_entry.update(context.get('passiveEntry', {}))
            return context

        def publish(conn, save_id, text, *, streamed=False):
            return publish_advance(conn, save_id, text, start=start, streamed=streamed,
                                   treasure_items=treasure_items, passive_entry=passive_entry)

        return self.run_generation(save_id, begin, publish, payload, allow_preview=True)

    def handle_combat_resume(self, save_id, payload, retry=False):
        # 1. Save the outcome (or claim a failed one for retry) before any AI work.
        with LOCK, db() as conn:
            handoff_id = claim_combat_resume(conn, save_id, payload, retry)
            if handoff_id is None:
                # A duplicate submission, or a retry delivered after success or while running.
                return self.respond(snapshot(conn, save_id))
        if not retry:
            schedule_adventure_records(save_id)
        accepted = {}
        treasure_items = []
        passive_entry = {}

        def still_claimed(conn, state):
            handoff = state.get('combat')
            if not handoff or handoff['id'] != handoff_id or handoff['phase'] != 'resuming':
                raise ValueError('This combat handoff is no longer current')
            if save_id in GENERATING:
                raise ValueError('The AI-DM is already responding')

        def begin(conn, save_id, payload):
            state = snapshot(conn, save_id)
            still_claimed(conn, state)
            context = character_context(conn, state, DATA)
            treasure_items.extend(context.get('treasureItems', []))
            passive_entry.update(context.get('passiveEntry', {}))
            resume = context.get('combatResume') or {}
            accepted['outcome'] = bool(resume.get('outcome') and not resume.get('skipped'))
            GENERATING[save_id] = 'advance'
            return context

        def publish(conn, save_id, text, *, streamed=False):
            # Commit completion and narration together.
            conn.execute("UPDATE combat_handoffs SET phase='complete' WHERE id=?", (handoff_id,))
            conn.execute("UPDATE saves SET mode='normal' WHERE id=?", (save_id,))
            result = publish_advance(conn, save_id, text, accepted_combat_outcome=accepted['outcome'],
                                     streamed=streamed, ending_combat=True, treasure_items=treasure_items,
                                     passive_entry=passive_entry)
            message_id = result['messages'][-1]['id']
            conn.execute('UPDATE combat_handoffs SET message_id=? WHERE id=?', (message_id, handoff_id))
            return snapshot(conn, save_id)

        try:
            # 2. The same memory catch-up as Advance, so older chat is not dropped.
            ensure_memory(save_id, payload, guard=still_claimed,
                          retry_hint='Use Retry aftermath to try again.')
            # 3. Narrate the aftermath.
            return self.run_generation(save_id, begin, publish, payload, allow_preview=True)
        except Exception:
            # The saved outcome stays; any player can Retry aftermath with it.
            with LOCK, db() as conn:
                fail_combat_resume(conn, save_id, {'combatResume': {'id': handoff_id}})
            raise

    def handle_combat_correction(self, save_id, payload):
        def begin(conn, save_id, payload):
            state = snapshot(conn, save_id)
            handoff = state.get('combat')
            if not handoff or handoff['id'] != payload.get('handoffId') or handoff['phase'] != 'complete':
                raise ValueError('Choose the completed combat outcome to correct')
            text = str(payload.get('text') or '').strip()
            if not text or len(text) > 19000:
                raise ValueError('Enter a correction of 1 to 19,000 characters')
            labeled = 'Combat outcome correction (keep the original report; do not replay the aftermath): ' + text
            context = begin_ask(conn, save_id, {**payload, 'text': labeled})
            session = active_session(conn, save_id)
            record_combat_evidence(conn, save_id, session['id'], payload['playerId'], handoff['id'], 'combat_correction', labeled)
            # The worker takes LOCK after this request commits the shared correction.
            schedule_adventure_records(save_id)
            # Rebuild after recording so this correction is also in operational context.
            return character_context(conn, snapshot(conn, save_id, payload['playerId']), DATA, purpose='ask')
        def publish(conn, save_id, text):
            return publish_ask(conn, save_id, text, payload['playerId'])
        return self.run_generation(save_id, begin, publish, payload)

    def handle_wrapup(self, save_id, payload):
        def publish(conn, save_id, text):
            return publish_wrapup(conn, save_id, text, payload['playerId'])

        return self.run_generation(save_id, begin_wrapup, publish, payload)

    def handle_ask(self, save_id, payload):
        def publish(conn, save_id, text):
            return publish_ask(conn, save_id, text, payload['playerId'])

        return self.run_generation(save_id, begin_ask, publish, payload)

    def handle_public_question(self, save_id, payload):
        with LOCK, db() as conn:
            state = snapshot(conn, save_id)
            player = require_player(state, payload.get('playerId'))
            request_id = str(uuid.UUID(str(payload.get('requestId'))))
            existing = conn.execute('SELECT * FROM public_questions WHERE id=?', (request_id,)).fetchone()
            body = re.sub(r'^OOC:\s*', '', str(payload.get('text') or '').strip(), flags=re.I).strip()
            images = decode_chat_images(payload)
            if existing:
                message = conn.execute('SELECT body FROM messages WHERE id=?', (existing['message_id'],)).fetchone()
                if existing['save_id'] != save_id or existing['player_id'] != player['id']:
                    raise ValueError('This question belongs to another player')
                # Transcript retries need only the ID. Draft retries must match the accepted content.
                if 'text' in payload:
                    if body != message['body'] or images != stored_chat_images(conn, existing['message_id']):
                        raise ValueError('This request ID was already used for another question')
            else:
                session = active_session(conn, save_id)
                if not session:
                    raise ValueError('Start a session before asking a question')
                if not body or len(body) > 20000:
                    raise ValueError('Question must contain 1 to 20,000 characters')
                source = next((m['id'] for m in reversed(state['messages']) if m['kind'] == 'ai'), None)
                question_context = public_questions.context(
                    state, body, chat_image_payloads(payload), character=player['character'])
                party_inventory.attach(conn, save_id, question_context, body)
                question_context['sharedCharacters'] = list(character_imports.shared(conn, state).values())
                inserted = conn.execute('INSERT INTO messages (save_id,session_id,player_id,kind,name,body,created_at,request_id) VALUES (?,?,?,?,?,?,?,?)',
                    (save_id, session['id'], player['id'], 'ooc', player['character'], body, utc(), request_id))
                insert_chat_images(conn, save_id, inserted.lastrowid, player['id'], images)
                conn.execute('''INSERT INTO public_questions
                    (id,save_id,player_id,message_id,session_id,beat,source_message_id,context,status)
                    VALUES (?,?,?,?,?,?,?,?,?)''',
                    (request_id, save_id, player['id'], inserted.lastrowid, session['id'], state['save']['beat'], source,
                     json.dumps(question_context), 'failed'))
            work = public_questions.claim(conn, request_id)
            conn.execute('UPDATE saves SET updated_at=? WHERE id=?', (utc(), save_id))
            result = snapshot(conn, save_id)
        if work:
            threading.Thread(target=answer_public_question, args=(save_id, request_id, *work), daemon=True).start()
        return self.respond(result)

    def handle_summary_draft(self, save_id, payload):
        # Drafts are returned for Pilot review; nothing is saved until they choose to keep it.
        drafted = {}

        def begin(conn, save_id, payload):
            drafted.update(begin_summary(conn, save_id, payload))
            return drafted

        def publish(conn, save_id, text, *, request_id):
            receipt = {key: drafted[key] for key in ('basedOn', 'throughMessageId', 'combatReportIds')}
            receipt['playerId'] = payload['playerId']
            conn.execute('UPDATE ai_requests SET summary_draft_receipt=? WHERE id=?',
                         (json.dumps(receipt), request_id))
            return {'draft': text, 'basedOn': drafted['basedOn'], 'messageCount': len(drafted['messages']),
                    'fromMessageId': drafted['fromMessageId'], 'throughMessageId': drafted['throughMessageId'],
                    'draftRequestId': request_id}

        return self.run_generation(save_id, begin, publish, payload)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    initialize()
    resume_adventure_records()
    print(f'TableForge: http://{args.host}:{args.port}', flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
