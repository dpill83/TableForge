"""Build identity must distinguish a running process from replaced files."""
import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import build_info
import server


class BuildInfoTest(unittest.TestCase):
    def test_version_counts_features_and_other_changes(self):
        base = build_info.BASE_COMMIT

        def version(head, *commits):
            log = ''.join(f'{sha}\x1f{parents}\x1f{message}\x1e\n' for sha, parents, message in commits)
            return build_info.count_version(head, log)

        major, minor = build_info.MAJOR, build_info.BASE_MINOR
        fix = ('fix', base, 'Fix a typo')
        # A merge is one change, marked by any commit it brought in.
        work = ('work', 'fix', 'Add a tool\n\nRelease: feature\n')
        merge = ('merge', 'fix work', 'Merge pull request')
        later = ('later', 'merge', 'Mention Release: feature in passing')
        self.assertEqual(version(base), f'{major}.{minor}.0')
        self.assertEqual(version('fix', fix), f'{major}.{minor}.1')
        self.assertEqual(version('merge', merge, work, fix), f'{major}.{minor + 1}.0')
        self.assertEqual(version('later', later, merge, work, fix), f'{major}.{minor + 1}.1')
        self.assertIsNone(version('elsewhere'))

    def test_version_without_usable_git_history(self):
        unknown = str(build_info.MAJOR)
        with tempfile.TemporaryDirectory() as folder, patch.object(build_info, 'ROOT', Path(folder)):
            with patch.object(build_info, 'git') as git:
                self.assertEqual(build_info.release_version(), unknown)
                git.assert_not_called()
                (Path(folder) / '.git').mkdir()
                git.return_value = 'true'
                self.assertEqual(build_info.release_version(), unknown)
                git.side_effect = FileNotFoundError('git')
                self.assertEqual(build_info.release_version(), unknown)

    def test_changes_and_cross_platform_line_endings(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(build_info, 'ROOT', Path(folder)):
            root = Path(folder)
            (root / 'web').mkdir()
            (root / 'prompts').mkdir()
            code = root / 'server.py'
            code.write_bytes(b'original\r\n')
            page = root / 'web' / 'index.html'
            page.write_bytes(b'page\n')
            running = build_info.server_build()
            code.write_bytes(b'original\n')
            self.assertEqual(running, build_info.server_build())
            with patch.object(build_info, 'RUNNING_SERVER_BUILD', running):
                before = build_info.status()
                self.assertFalse(before['restartRequired'])
                (root / '.env').write_text('private config')
                self.assertEqual(before, build_info.status())
                code.write_text('updated code')
                after = build_info.status()
                self.assertTrue(after['restartRequired'])
                self.assertEqual(after['serverBuild'], running)
                self.assertNotEqual(after['installedServerBuild'], running)
                self.assertEqual(after['uiBuild'], before['uiBuild'])
                page.write_text('updated UI')
                self.assertNotEqual(build_info.status()['uiBuild'], before['uiBuild'])

    def test_http_version_and_loaded_page_identity(self):
        http = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            base = f'http://127.0.0.1:{http.server_port}'
            with urllib.request.urlopen(base + '/api/version') as response:
                self.assertEqual(response.headers['Cache-Control'], 'no-store')
                info = json.load(response)
            self.assertEqual(info['serverBuild'], build_info.RUNNING_SERVER_BUILD)
            with urllib.request.urlopen(base + '/') as response:
                page = response.read().decode('utf-8')
            self.assertNotIn('__TABLEFORGE_UI_BUILD__', page)
            self.assertIn(f'name="tableforge-ui-build" content="{info["uiBuild"]}"', page)
        finally:
            http.shutdown()
            http.server_close()
            thread.join()
