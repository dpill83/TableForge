"""Maps added during play live in the save and stay hidden until revealed."""
import base64
import json
import unittest
import urllib.error
import urllib.request

import ai
import backups
import server
from test_flow import FakeProvider, FlowTest as _FlowTest
from unittest.mock import patch


PNG = b'\x89PNG\r\n\x1a\nlate-map'
JPEG = b'\xff\xd8\xff\xe0chat-map\xff\xd9'


class AddedMapTest(unittest.TestCase):
    setUp = _FlowTest.setUp
    tearDown = _FlowTest.tearDown
    api = _FlowTest.api
    api_error = _FlowTest.api_error
    ready_save = _FlowTest.ready_save

    def prepare(self):
        self.save_id = self.ready_save()
        state = self.api(f'/api/saves/{self.save_id}')
        self.first, self.second = [player['id'] for player in state['players']]
        self.path = f'/api/saves/{self.save_id}'
        return state

    def upload(self, data=PNG, mime='image/png', **extra):
        return {'playerId': self.first, 'pilot': True, 'name': 'Lower caves',
                'image': {'mime': mime, 'data': base64.b64encode(data).decode()}, **extra}

    def maps(self, player, pilot=False):
        return self.api(f'{self.path}/assets?playerId={player}' + ('&pilot=true' if pilot else ''))['assets']

    def fetch(self, url):
        with urllib.request.urlopen(self.base + url) as response:
            return response.headers['Content-Type'], response.read()

    def share_in_chat(self):
        state = self.api(self.path + '/messages', {'playerId': self.second, 'text': 'The map',
            'image': {'mime': 'image/jpeg', 'data': base64.b64encode(JPEG).decode()}})
        return state['attachments'][-1]

    def test_upload_is_hidden_until_revealed_and_survives_restart(self):
        self.prepare()
        cartridges = {p.name: p.read_bytes() for p in (server.DATA / 'cartridges').iterdir()}
        added = self.api(self.path + '/maps', self.upload())
        self.assertTrue(added['added'])
        self.assertEqual(self.maps(self.second), [])
        [hidden] = self.maps(self.first, pilot=True)
        self.assertEqual((hidden['name'], hidden['revealed'], hidden['addedBy']), ('Lower caves', False, 'George'))
        self.assertEqual(self.fetch(hidden['url']), ('image/png', PNG))
        with self.assertRaises(urllib.error.HTTPError) as denied:
            self.fetch(hidden['url'].replace('&pilot=true', ''))
        self.assertEqual(denied.exception.code, 404)
        denied.exception.close()
        self.api(f'{self.path}/assets/{added["assetId"]}/reveal', {'playerId': self.first, 'pilot': True})
        server.initialize()
        [shown] = self.maps(self.second)
        self.assertEqual(self.fetch(shown['url']), ('image/png', PNG))
        self.assertEqual({p.name: p.read_bytes() for p in (server.DATA / 'cartridges').iterdir()}, cartridges)
        kinds = [e['kind'] for e in self.api(self.path)['events']]
        self.assertEqual((kinds.count('map_added'), kinds.count('asset_revealed')), (1, 1))

    def test_chat_image_is_revealed_once_and_marked(self):
        self.prepare()
        attachment = self.share_in_chat()
        self.assertFalse(attachment['inMaps'])
        request = {'playerId': self.first, 'pilot': True, 'name': 'Dungeon', 'attachmentId': attachment['id']}
        first = self.api(self.path + '/maps', request)
        retry = self.api(self.path + '/maps', request)
        self.assertEqual((retry['assetId'], retry['added']), (first['assetId'], False))
        [shown] = self.maps(self.second)
        self.assertEqual(self.fetch(shown['url']), ('image/jpeg', JPEG))
        self.assertTrue(self.api(self.path)['attachments'][0]['inMaps'])

    def test_hidden_upload_is_not_reported_and_sharing_it_in_chat_reveals_it(self):
        self.prepare()
        added = self.api(self.path + '/maps', self.upload(JPEG, 'image/jpeg'))
        attachment = self.share_in_chat()
        self.assertFalse(attachment['inMaps'])
        promoted = self.api(self.path + '/maps', {'playerId': self.first, 'pilot': True,
            'name': 'Dungeon', 'attachmentId': attachment['id']})
        self.assertEqual(promoted['assetId'], added['assetId'])
        self.assertEqual(len(self.maps(self.second)), 1)
        self.assertTrue(self.api(self.path)['attachments'][0]['inMaps'])

    def test_added_map_works_on_the_shared_table_map(self):
        self.prepare()
        added = self.api(self.path + '/maps', self.upload())
        select = {'playerId': self.second, 'op': 'select', 'assetId': added['assetId']}
        self.assertIn('revealed', self.api_error(self.path + '/table-map', select)['error'])
        self.api(f'{self.path}/assets/{added["assetId"]}/reveal', {'playerId': self.first, 'pilot': True})
        self.api(self.path + '/table-map', select)
        state = self.api(self.path + '/table-map', {**select, 'op': 'move', 'x': 0.25, 'y': 0.75})
        self.assertEqual(state['tableMap']['assetId'], added['assetId'])
        self.assertIn(added['assetId'], state['tableMap']['tokens'])
        self.api(f'{self.path}/maps/{added["assetId"]}/remove', {'playerId': self.first, 'pilot': True})
        shared = self.api(self.path)['tableMap']
        self.assertEqual((shared['assetId'], shared['objects'], shared['tokens']), (None, {}, {}))

    def test_hidden_map_name_never_reaches_public_state(self):
        self.prepare()
        added = self.api(self.path + '/maps', self.upload(name='Secret lich vault'))
        self.assertNotIn('Secret lich vault', json.dumps(self.api(self.path)))
        self.api(f'{self.path}/maps/{added["assetId"]}/remove', {'playerId': self.first, 'pilot': True})
        self.assertNotIn('Secret lich vault', json.dumps(self.api(self.path)))

    def test_remove_then_add_again_starts_hidden(self):
        self.prepare()
        added = self.api(self.path + '/maps', self.upload())
        self.api(f'{self.path}/assets/{added["assetId"]}/reveal', {'playerId': self.first, 'pilot': True})
        self.api(f'{self.path}/maps/{added["assetId"]}/remove', {'playerId': self.first, 'pilot': True})
        self.assertEqual(self.maps(self.first, pilot=True), [])
        self.assertTrue(self.api(self.path + '/maps', self.upload())['added'])
        self.assertEqual(self.maps(self.second), [])
        self.assertEqual(len(self.maps(self.first, pilot=True)), 1)

    def test_requires_pilot_name_and_valid_image(self):
        self.prepare()
        for payload, message in [(self.upload(pilot=False), 'Pilot'), (self.upload(name=' '), 'name'),
                                 (self.upload(b'not an image'), 'invalid'),
                                 ({'playerId': self.first, 'pilot': True, 'name': 'x', 'attachmentId': 'nope'}, 'chat')]:
            self.assertIn(message, self.api_error(self.path + '/maps', payload)['error'])
        self.assertEqual(self.maps(self.first, pilot=True), [])

    def test_maps_stay_out_of_ai_context_and_follow_backup_and_delete(self):
        self.prepare()
        self.api(self.path + '/maps', self.upload(name='Secret vault'))
        fake = FakeProvider()
        with patch.object(ai, 'current_provider', return_value=fake):
            self.api(self.path + '/advance', {'beat': 1})
        self.assertNotIn('Secret vault', repr(fake.context))
        self.assertEqual(backups.create(server.DATA)['counts']['maps'], 1)
        name = self.api(self.path)['save']['name']
        self.api(self.path + '/delete', {'confirmed': True, 'confirmation': 'DELETE', 'name': name})
        with server.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM added_maps').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
