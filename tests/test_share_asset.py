"""Send to table: a Pilot posts a GM Map image into the shared chat, revealing it first."""
import base64
import json
import unittest
import urllib.error
import urllib.request

import ai
import chat_export
import server
import test_flow
import test_table_map

PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 64


class ShareAssetTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    cartridge_zip = test_flow.FlowTest.cartridge_zip
    mapped_save = test_table_map.TableMapTest.mapped_save

    def prepare(self):
        self.save_id, self.first, self.second, self.upper, self.lower = self.mapped_save()
        self.api(f'/api/saves/{self.save_id}/start', {'playerId': self.first})

    def share(self, asset_id, player=None, pilot=True):
        return self.api(f'/api/saves/{self.save_id}/assets/{asset_id}/share',
                        {'playerId': player or self.first, 'pilot': pilot})

    def refused(self, asset_id, player=None, pilot=True):
        return self.api_error(f'/api/saves/{self.save_id}/assets/{asset_id}/share',
                              {'playerId': player or self.first, 'pilot': pilot})['error']

    def visible(self, player):
        return {a['id'] for a in self.api(f'/api/saves/{self.save_id}/assets?playerId={player}')['assets']}

    def kinds(self, state, kind):
        return [e for e in state['events'] if e['kind'] == kind]

    def test_sharing_reveals_the_image_and_posts_it_without_touching_the_beat(self):
        self.prepare()
        before = self.api(f'/api/saves/{self.save_id}')
        self.assertIn('Pilot Mode', self.refused(self.upper, pilot=False))
        self.assertIn('player', self.refused(self.upper, player='stranger'))
        self.assertIn('Choose an image', self.refused('not-an-asset'))
        self.assertNotIn(self.upper, self.visible(self.second))

        state = self.share(self.upper)
        shared = self.kinds(state, server.ASSET_SHARED)
        self.assertEqual(len(shared), 1)
        self.assertEqual(json.loads(shared[0]['body']), {'assetId': self.upper, 'name': 'maps/upper.png'})
        self.assertEqual(shared[0]['player_id'], self.first)
        # Players can now open it, and it was revealed once.
        self.assertIn(self.upper, self.visible(self.second))
        self.assertEqual(len(self.kinds(state, 'asset_revealed')), 1)
        # It is a table event, not a contribution: no new message, beat or Ready change.
        self.assertEqual((len(state['messages']), state['save']['beat']),
                         (len(before['messages']), before['save']['beat']))
        self.assertEqual([p['ready'] for p in state['players']], [p['ready'] for p in before['players']])

        # Sending it again posts it again without revealing it twice.
        again = self.share(self.upper)
        self.assertEqual((len(self.kinds(again, server.ASSET_SHARED)), len(self.kinds(again, 'asset_revealed'))), (2, 1))

        # Never AI context.
        with server.LOCK, server.db() as conn:
            snapshot = server.snapshot(conn, self.save_id)
            for purpose in ('advance', 'ask'):
                self.assertNotIn(server.ASSET_SHARED, json.dumps(ai.build_context(snapshot, server.DATA, purpose=purpose)))
            exported = chat_export.export_chat(conn, self.save_id)[1].decode()
        self.assertIn('George — Shared an image', exported)
        self.assertIn('upper', exported)

    def test_an_added_map_can_be_sent_to_the_table(self):
        self.prepare()
        added = self.api(f'/api/saves/{self.save_id}/maps', {
            'playerId': self.first, 'pilot': True, 'name': 'Lower caves',
            'image': {'mime': 'image/png', 'data': base64.b64encode(PNG).decode()}})
        state = self.share(added['assetId'])
        self.assertEqual(json.loads(self.kinds(state, server.ASSET_SHARED)[0]['body'])['name'], 'Lower caves')
        self.assertIn(added['assetId'], self.visible(self.second))

    def fetch(self, path):
        with urllib.request.urlopen(self.base + path) as response:
            return response.read()

    def test_the_chat_keeps_a_shared_image_after_its_map_is_removed(self):
        self.prepare()
        added = self.api(f'/api/saves/{self.save_id}/maps', {
            'playerId': self.first, 'pilot': True, 'name': 'Lower caves',
            'image': {'mime': 'image/png', 'data': base64.b64encode(PNG).decode()}})
        shared = self.kinds(self.share(added['assetId']), server.ASSET_SHARED)[0]
        cartridge = self.kinds(self.share(self.upper), server.ASSET_SHARED)[-1]
        self.api(f'/api/saves/{self.save_id}/maps/{added["assetId"]}/remove', {'playerId': self.first, 'pilot': True})
        self.assertNotIn(added['assetId'], self.visible(self.second))
        url = f'/api/saves/{self.save_id}/shared-images/{{}}?playerId={self.second}'
        self.assertEqual(self.fetch(url.format(shared['id'])), PNG)
        self.assertEqual(self.fetch(url.format(cartridge['id'])), b'\x89PNG\r\n\x1a\nupper')
        # Only shares, only for this table's players.
        for path in (url.format(9999), f'/api/saves/{self.save_id}/shared-images/{shared["id"]}?playerId=stranger'):
            with self.assertRaises(urllib.error.HTTPError):
                self.fetch(path)


if __name__ == '__main__':
    unittest.main()
