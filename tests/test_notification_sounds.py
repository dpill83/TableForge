"""Host notification sound files: listing, audio serving, and renamed paths."""
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

import server


class NotificationSoundTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.web = Path(temp.name).resolve()
        sounds = self.web / 'sounds'
        (sounds / 'Fantasy').mkdir(parents=True)
        (sounds / 'Apps').mkdir()
        (sounds / 'top.mp3').write_bytes(b'top')
        (sounds / 'Fantasy' / 'new.mp3').write_bytes(b'fantasy')
        (sounds / 'Apps' / 'ping.wav').write_bytes(b'ping')
        (self.web / 'secret.mp3').write_bytes(b'outside')
        (sounds / 'renames.json').write_text(json.dumps({
            'old.mp3': 'Fantasy/new.mp3',
            'Apps/old-ping.wav': 'Apps/ping.wav',
            'Fantasy/older.mp3': 'top.mp3',
            'escape.mp3': '../secret.mp3',
        }), encoding='utf-8')
        web = patch.object(server, 'WEB', self.web)
        web.start()
        self.addCleanup(web.stop)
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def get(self, path):
        with urllib.request.urlopen(f'http://127.0.0.1:{self.http.server_port}{path}') as response:
            return response.headers['Content-Type'], response.read()

    def status(self, path):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.get(path)
        return caught.exception.code

    def test_lists_subfolder_sounds_after_top_level_ones(self):
        self.assertEqual(server.notification_sounds(), ['top.mp3', 'Apps/ping.wav', 'Fantasy/new.mp3'])

    def test_serves_sounds_as_audio(self):
        self.assertEqual(self.get('/sounds/Apps/ping.wav'), ('audio/wav', b'ping'))
        self.assertEqual(self.get('/sounds/top.mp3'), ('audio/mpeg', b'top'))

    def test_old_names_follow_renames_into_and_out_of_subfolders(self):
        self.assertEqual(self.get('/sounds/old.mp3')[1], b'fantasy')
        self.assertEqual(self.get('/sounds/Apps/old-ping.wav')[1], b'ping')
        self.assertEqual(self.get('/sounds/Fantasy/older.mp3')[1], b'top')

    def test_renames_cannot_leave_the_sounds_folder(self):
        self.assertNotIn('escape.mp3', server.notification_sound_renames(server.notification_sounds()))
        self.assertEqual(self.status('/sounds/escape.mp3'), 404)


if __name__ == '__main__':
    unittest.main()
