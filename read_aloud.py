"""Read narration and voice previews through a loopback speech service."""
import http.client
import json
import os
import re
import threading
import time

from narration_stream import contains_control, preview_text

MAX_TEXT = 24_000
MAX_AUDIO = 12 * 1024 * 1024
# Longest wait the speech service allows between audio chunks, as clips take turns.
STALL_TIMEOUT = 30
CHUNK_SIZE = 8192
# English speaker IDs in sherpa-onnx kokoro-multi-lang-v1_0. Keep IDs explicit
# so changing menu order never changes which speaker reads a saved preference.
VOICE_GROUPS = {
    'American English · Female': {
        'alloy': 0, 'aoede': 1, 'bella': 2, 'heart': 3, 'jessica': 4, 'kore': 5,
        'nicole': 6, 'nova': 7, 'river': 8, 'sarah': 9, 'sky': 10,
    },
    'American English · Male': {
        'adam': 11, 'echo': 12, 'eric': 13, 'fenrir': 14, 'liam': 15,
        'michael': 16, 'onyx': 17, 'puck': 18, 'santa': 19,
    },
    'British English · Female': {'alice': 20, 'emma': 21, 'isabella': 22, 'lily': 23},
    'British English · Male': {'daniel': 24, 'fable': 25, 'george': 26, 'lewis': 27},
}
VOICES = {name: (speaker, group) for group, members in VOICE_GROUPS.items()
          for name, speaker in members.items()}
PREVIEW_TEXT = 'Your lantern flickers as you hear water running beyond the archway.'


def port():
    value = os.environ.get('TABLEFORGE_KOKORO_PORT', '')
    return int(value) if re.fullmatch(r'[0-9]{1,5}', value) and 0 < int(value) <= 65535 else None


def spoken_text(body):
    text = body.replace('\r\n', '\n').replace('\r', '\n')
    # Older buffered saves may still contain control metadata. Retain public
    # prose on both sides of a complete marker and drop any unfinished tail.
    text = re.sub(r'^[ \t]*(\x60{3,}|~{3,})[ \t]*tableforge[^\n]*\n.*?(?:^\1[ \t]*$|\Z)',
                  '', text, flags=re.I | re.M | re.S)
    text = re.sub(r'\[\[\s*tableforge[^\]\n]*\]\]|\[\s*(?:opening|location|chapter)\s*:[^\]\n]*\]',
                  '', text, flags=re.I)
    if contains_control(text):
        text = preview_text(text)
    text = re.sub(r'!?\[([^\]\n]+)\]\((?:https?://|mailto:)[^\s)]+\)', r'\1', text, flags=re.I)
    text = re.sub(r'^[ \t]*(?:#{1,6}[ \t]+|>[ \t]?|[-*+][ \t]+|\d+[.)][ \t]+)',
                  '', text, flags=re.M)
    text = re.sub(r'^[ \t]*(?:[~\x60]{3,}.*|[|:\- \t]+)$', '', text, flags=re.M)
    text = re.sub(r'(?<!\\)([*_~]{1,2}|\x60)(?=\S)(.+?)(?<=\S)\1', r'\2', text)
    text = re.sub(r'\\([\\\x60*_{}\[\]()#+.!>~|\-])', r'\1', text)
    return re.sub(r'[ \t]*\|[ \t]*', ', ', text).strip()


def available_voices(runtime):
    service_port = port()
    if service_port is None:
        return []
    conn = http.client.HTTPConnection('127.0.0.1', service_port, timeout=1)
    try:
        conn.request('GET', '/voices')
        with conn.getresponse() as response:
            if response.status != 200:
                return []
            supported = json.loads(response.read(512))
            if not isinstance(supported, list):
                return []
            runtime['characterVoices'] = response.getheader('X-TableForge-Character-Voices') == '1'
            return [{'id': voice, 'label': voice.capitalize(), 'group': group}
                    for voice, (_, group) in VOICES.items()
                    if voice in supported]
    except (OSError, http.client.HTTPException, ValueError):
        return []
    finally:
        conn.close()


class RecentVoices:
    """Voices each table has played lately, so new narration can be prepared in them.
    None stands for the table default voice. Kept in memory only."""

    WINDOW = 3 * 60 * 60

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.used = {}
        self.prepared = {}

    def record(self, save_id, voice):
        with self.lock:
            self.used.setdefault(save_id, {})[voice] = self.clock()

    def claim(self, save_id, message_id):
        """Most recently used voices first, once per message; [] when nobody listens lately."""
        with self.lock:
            cutoff = self.clock() - self.WINDOW
            voices = {voice: at for voice, at in self.used.get(save_id, {}).items() if at >= cutoff}
            self.used[save_id] = voices
            if not voices or self.prepared.get(save_id) == message_id:
                return []
            self.prepared[save_id] = message_id
            return sorted(voices, key=voices.get, reverse=True)


def prepare(service_port, text, voice=None, script=None):
    """Ask the speech service to make audio ahead of a click. True when it accepted."""
    conn = http.client.HTTPConnection('127.0.0.1', service_port, timeout=2)
    try:
        conn.request('POST', '/prepare' if voice is None else '/prepare/' + voice,
                     json.dumps({'text': text, 'script': script or []}).encode(),
                     {'Content-Type': 'application/json', 'Connection': 'close'})
        with conn.getresponse() as response:
            response.read(512)
            return response.status == 202
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def connect(service_port, text, voice=None, script=None):
    # The socket timeout covers waits between chunks too, so it must outlast the service's
    # own stall limit. The service sends a response within 12 seconds either way.
    conn = http.client.HTTPConnection('127.0.0.1', service_port, timeout=STALL_TIMEOUT + 5)
    try:
        path = '/speech' if voice is None else '/speech/' + voice
        conn.request('POST', path, json.dumps({'text': text, 'script': script or []}).encode(),
                     {'Content-Type': 'application/json', 'Connection': 'close'})
        return conn, conn.getresponse()
    except BaseException:
        conn.close()
        raise


def audio_chunks(response):
    received = 0
    while chunk := response.read1(CHUNK_SIZE):
        received += len(chunk)
        if received > MAX_AUDIO:
            raise ValueError('Audio exceeded the size limit')
        yield chunk
    if response.length not in (None, 0):
        raise http.client.IncompleteRead(b'')


def send_audio(handler, chunks, *, length=None):
    """Send audio with an explicit terminator only after successful synthesis."""
    previous_timeout = handler.connection.gettimeout()
    handler.connection.settimeout(10)
    handler.protocol_version = 'HTTP/1.1'
    handler.close_connection = True
    try:
        handler.send_response(200)
        handler.send_header('Content-Type', 'audio/mpeg')
        handler.send_header('Cache-Control', 'no-store')
        handler.send_header('X-Content-Type-Options', 'nosniff')
        handler.send_header('Connection', 'close')
        if length is None:
            handler.send_header('Transfer-Encoding', 'chunked')
        else:
            handler.send_header('Content-Length', str(length))
        handler.end_headers()
        for chunk in chunks:
            if length is None:
                handler.wfile.write(f'{len(chunk):x}\r\n'.encode() + chunk + b'\r\n')
            else:
                handler.wfile.write(chunk)
            handler.wfile.flush()
        if length is None:
            handler.wfile.write(b'0\r\n\r\n')
    finally:
        handler.connection.settimeout(previous_timeout)
