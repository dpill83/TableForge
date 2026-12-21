"""Shared table map: reveal-gated map choice and the objects on each map."""
import base64
import json
import math
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

import ai
import backups
import server
import table_map
import test_flow


class TableMapTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    cartridge_zip = test_flow.FlowTest.cartridge_zip

    def mapped_save(self):
        manifest = {'format': 'tableforge-adventure', 'formatVersion': 1, 'title': 'Mapped', 'resources': {},
                    'assets': [{'path': 'maps/upper.png', 'mediaType': 'image/png'},
                               {'path': 'maps/lower.png', 'mediaType': 'image/png'}]}
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps(manifest), 'module.md': '# Mapped',
            'run-data.json': json.dumps({'adventureName': 'Mapped'}),
            'maps/upper.png': b'\x89PNG\r\n\x1a\nupper', 'maps/lower.png': b'\x89PNG\r\n\x1a\nlower'})
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'name': 'Our game', 'players': [
            {'name': 'Dan', 'character': 'George'}, {'name': 'Dani', 'character': 'Ethereal'}]})
        save_id = save['save']['id']
        first, second = [p['id'] for p in save['players']]
        assets = self.api(f'/api/saves/{save_id}/assets?playerId={first}&pilot=true')['assets']
        upper, lower = (next(a['id'] for a in assets if a['path'] == f'maps/{name}.png') for name in ('upper', 'lower'))
        return save_id, first, second, upper, lower

    def reveal(self, save_id, player, asset_id):
        self.api(f'/api/saves/{save_id}/assets/{asset_id}/reveal', {'playerId': player, 'pilot': True})

    def test_any_player_shares_a_revealed_map_and_moves_its_token(self):
        save_id, first, second, upper, lower = self.mapped_save()
        path = f'/api/saves/{save_id}/table-map'
        self.assertEqual(self.api(f'/api/saves/{save_id}')['tableMap'],
                         {'assetId': None, 'epoch': table_map.CHANGES.epoch, 'revision': 0,
                          'objects': {}, 'tokens': {}, 'scales': {}, 'grids': {}})
        # Unrevealed cartridge images cannot be shared or marked, even by a Pilot.
        for op in ({'op': 'select'}, {'op': 'move', 'x': 0.5, 'y': 0.5}):
            self.assertIn('revealed', self.api_error(path, {'playerId': first, 'assetId': upper, 'pilot': True, **op})['error'])
        self.reveal(save_id, first, upper)
        self.assertIn('player', self.api_error(path, {'playerId': 'stranger', 'assetId': upper, 'op': 'select'})['error'])

        # No Pilot Mode needed for an already revealed map.
        selected = self.api(path, {'playerId': second, 'assetId': upper, 'op': 'select'})
        self.assertEqual(selected['tableMap']['assetId'], upper)
        self.api(path, {'playerId': first, 'assetId': upper, 'op': 'select'})
        events = [e for e in self.api(f'/api/saves/{save_id}')['events'] if e['kind'] == 'table_map_selected']
        self.assertEqual([(e['player_id'], json.loads(e['body'])['assetId']) for e in events], [(second, upper)])

        for bad in ({'x': 1.5, 'y': 0.2}, {'x': -0.3, 'y': 0.2}, {'x': True, 'y': 0.2}, {'x': '0.5', 'y': 0.2}, {'x': 0.5}):
            self.assertIn('beside the map', self.api_error(path, {'playerId': first, 'assetId': upper, 'op': 'move', **bad})['error'])
        self.assertIn('Unknown', self.api_error(path, {'playerId': first, 'assetId': upper, 'op': 'erase'})['error'])

        before = self.api(f'/api/saves/{save_id}')
        moved = self.api(path, {'playerId': first, 'assetId': upper, 'op': 'move', 'x': 0.25, 'y': 0.75})
        self.assertEqual({k: moved['tableMap']['tokens'][upper][k] for k in ('x', 'y', 'movedBy')},
                         {'x': 0.25, 'y': 0.75, 'movedBy': first})
        # Moving a token is not a table change, so pages do not reload the chat for it.
        self.assertEqual(moved['save']['updated_at'], before['save']['updated_at'])
        for key in ('messages', 'players', 'checkpoint'):
            self.assertEqual(moved[key], before[key])
        self.assertEqual(moved['save']['beat'], before['save']['beat'])

        # Last committed move wins and is attributed.
        later = self.api(path, {'playerId': second, 'assetId': upper, 'op': 'move', 'x': 1, 'y': 0})
        self.assertEqual({k: later['tableMap']['tokens'][upper][k] for k in ('x', 'y', 'movedBy')},
                         {'x': 1.0, 'y': 0.0, 'movedBy': second})

        # Each map keeps its own position; switching back restores the first.
        self.reveal(save_id, first, lower)
        self.api(path, {'playerId': first, 'assetId': lower, 'op': 'select'})
        both = self.api(path, {'playerId': first, 'assetId': lower, 'op': 'move', 'x': 0.5, 'y': 0.5})
        self.assertEqual(both['tableMap']['assetId'], lower)
        self.assertEqual((both['tableMap']['tokens'][upper]['x'], both['tableMap']['tokens'][lower]['x']), (1.0, 0.5))
        # A late move for the previous map stays on that map.
        late = self.api(path, {'playerId': second, 'assetId': upper, 'op': 'move', 'x': 0.1, 'y': 0.1})
        self.assertEqual((late['tableMap']['tokens'][upper]['x'], late['tableMap']['tokens'][lower]['x']), (0.1, 0.5))
        self.assertEqual(late['tableMap']['assetId'], lower)

        # A restart keeps the shared map and both positions.
        server.initialize()
        resumed = self.api(f'/api/saves/{save_id}')['tableMap']
        self.assertEqual(resumed, late['tableMap'])

        # Visual aid only: never part of the AI-DM's context.
        with server.LOCK, server.db() as conn:
            state = server.snapshot(conn, save_id)
            for purpose in ('advance', 'ask'):
                self.assertNotIn(lower, json.dumps(ai.build_context(state, server.DATA, purpose=purpose)))

    def test_token_moves_while_the_ai_dm_is_responding(self):
        save_id, first, _, upper, _ = self.mapped_save()
        self.reveal(save_id, first, upper)
        server.GENERATING[save_id] = True
        try:
            moved = self.api(f'/api/saves/{save_id}/table-map', {'playerId': first, 'assetId': upper, 'op': 'move', 'x': 0.4, 'y': 0.6})
        finally:
            server.GENERATING.pop(save_id, None)
        self.assertEqual(moved['tableMap']['tokens'][upper]['y'], 0.6)

    def test_deleting_a_save_removes_its_map_state(self):
        save_id, first, _, upper, _ = self.mapped_save()
        self.reveal(save_id, first, upper)
        path = f'/api/saves/{save_id}/table-map'
        self.api(path, {'playerId': first, 'assetId': upper, 'op': 'select'})
        self.api(path, {'playerId': first, 'assetId': upper, 'op': 'move', 'x': 0.5, 'y': 0.5})
        self.api(f'/api/saves/{save_id}/delete', {'confirmed': True, 'confirmation': 'DELETE', 'name': 'Our game'})
        with server.db() as conn:
            self.assertIsNone(conn.execute('SELECT 1 FROM map_objects WHERE save_id=?', (save_id,)).fetchone())

    def test_revision_counts_map_changes_only(self):
        save_id, first, _, upper, lower = self.mapped_save()
        path = f'/api/saves/{save_id}/table-map'
        revision = lambda: self.api(f'/api/saves/{save_id}')['tableMap']['revision']
        self.reveal(save_id, first, upper)
        self.assertEqual(revision(), 1)
        self.reveal(save_id, first, upper)
        self.api_error(path, {'playerId': first, 'assetId': lower, 'op': 'select'})
        self.api_error(path, {'playerId': first, 'assetId': upper, 'op': 'move', 'x': 2, 'y': 0})
        self.assertEqual(revision(), 1)
        self.api(path, {'playerId': first, 'assetId': upper, 'op': 'select'})
        self.api(path, {'playerId': first, 'assetId': upper, 'op': 'select'})
        self.assertEqual(revision(), 2)
        self.api(path, {'playerId': first, 'assetId': upper, 'op': 'move', 'x': 0.5, 'y': 0.5})
        self.assertEqual(revision(), 3)

    def test_moves_name_an_object_and_default_to_the_party(self):
        save_id, first, second, upper, _ = self.mapped_save()
        self.reveal(save_id, first, upper)
        path = f'/api/saves/{save_id}/table-map'
        move = {'playerId': first, 'assetId': upper, 'op': 'move', 'x': 0.2, 'y': 0.3}
        for unknown in ('goblin', '', None, 7):
            self.assertIn('token', self.api_error(path, {**move, 'objectId': unknown})['error'])
        self.assertEqual(self.api(f'/api/saves/{save_id}')['tableMap']['objects'], {})
        placed = self.api(path, {**move, 'objectId': 'party'})['tableMap']
        self.assertEqual([(o['id'], o['kind'], o['x'], o['props'], o['updatedBy']) for o in placed['objects'][upper]],
                         [('party', 'party', 0.2, {}, first)])
        moved = self.api(path, {**move, 'playerId': second, 'x': 0.9})['tableMap']
        self.assertEqual([(o['x'], o['updatedBy']) for o in moved['objects'][upper]], [(0.9, second)])
        self.assertEqual(moved['tokens'][upper]['x'], 0.9)
        # A removed object stays stored, is not sent to players, and cannot be moved.
        with server.LOCK, server.db() as conn:
            conn.execute("UPDATE map_objects SET removed_at='then' WHERE save_id=?", (save_id,))
        self.assertIn('removed', self.api_error(path, move)['error'])
        gone = self.api(f'/api/saves/{save_id}')['tableMap']
        self.assertEqual((gone['objects'], gone['tokens']), ({}, {}))

    def test_objects_follow_the_maps_visibility(self):
        save_id, first, _, upper, _ = self.mapped_save()
        self.reveal(save_id, first, upper)
        self.api(f'/api/saves/{save_id}/table-map',
                 {'playerId': first, 'assetId': upper, 'op': 'move', 'x': 0.2, 'y': 0.3})
        with server.LOCK, server.db() as conn:
            conn.execute('DELETE FROM revealed_assets WHERE save_id=?', (save_id,))
        hidden = self.api(f'/api/saves/{save_id}')['tableMap']
        self.assertEqual((hidden['objects'], hidden['tokens']), ({}, {}))

    def test_older_party_positions_migrate_once_including_from_a_backup(self):
        save_id, first, second, upper, _ = self.mapped_save()
        self.reveal(save_id, first, upper)
        # A database from before map_objects.
        with server.LOCK, server.db() as conn:
            conn.execute('DROP TABLE map_objects')
            conn.execute('ALTER TABLE saves DROP COLUMN map_revision')
            conn.execute('CREATE TABLE map_tokens (save_id TEXT NOT NULL, asset_id TEXT NOT NULL, '
                         'x REAL NOT NULL, y REAL NOT NULL, moved_by TEXT, moved_at TEXT NOT NULL, '
                         'PRIMARY KEY(save_id, asset_id), FOREIGN KEY(save_id) REFERENCES saves(id))')
            conn.execute('INSERT INTO map_tokens VALUES (?,?,?,?,?,?)', (save_id, upper, 0.25, 0.75, first, 'then'))
        old = backups.create(server.DATA, label='old')
        server.initialize()
        expected = {'x': 0.25, 'y': 0.75, 'movedBy': first, 'movedAt': 'then'}
        self.assertEqual(self.api(f'/api/saves/{save_id}')['tableMap']['tokens'], {upper: expected})

        # A later move is not overwritten by the next startup.
        path = f'/api/saves/{save_id}/table-map'
        self.api(path, {'playerId': second, 'assetId': upper, 'op': 'move', 'x': 0.5, 'y': 0.5})
        server.initialize()
        self.assertEqual(self.api(f'/api/saves/{save_id}')['tableMap']['tokens'][upper]['x'], 0.5)

        self.api(f'/api/backups/{old["name"]}/restore', {'confirmed': True, 'confirmation': 'RESTORE'})
        self.assertEqual(self.api(f'/api/saves/{save_id}')['tableMap']['tokens'], {upper: expected})

        # Deletion clears the old table along with the new one.
        self.api(f'/api/saves/{save_id}/delete', {'confirmed': True, 'confirmation': 'DELETE', 'name': 'Our game'})
        with server.db() as conn:
            for table in ('map_tokens', 'map_objects'):
                self.assertIsNone(conn.execute(f'SELECT 1 FROM {table} WHERE save_id=?', (save_id,)).fetchone())

    def shared(self):
        """A save with one revealed, selected map."""
        save_id, first, _, upper, _ = self.mapped_save()
        self.reveal(save_id, first, upper)
        self.api(f'/api/saves/{save_id}/table-map', {'playerId': first, 'assetId': upper, 'op': 'select'})
        move = {'playerId': first, 'assetId': upper, 'op': 'move', 'reply': 'map', 'x': 0.5, 'y': 0.5}
        return save_id, first, upper, move

    def stream(self, save_id):
        response = urllib.request.urlopen(f'{self.base}/api/saves/{save_id}/map-events', timeout=5)
        self.addCleanup(response.close)
        self.assertEqual(response.headers.get_content_type(), 'text/event-stream')
        return response

    def frame(self, response):
        while True:
            line = response.readline()
            self.assertTrue(line, 'The map stream ended early')
            if line.startswith(b'data: '):
                return json.loads(line[6:])

    def test_map_state_can_be_read_alone_and_actions_can_reply_with_it(self):
        save_id, _, upper, move = self.shared()
        before = self.api(f'/api/saves/{save_id}')
        replied = self.api(f'/api/saves/{save_id}/table-map', move)
        self.assertEqual(replied, self.api(f'/api/saves/{save_id}/map'))
        self.assertEqual((replied['revision'], replied['tokens'][upper]['x']), (before['tableMap']['revision'] + 1, 0.5))
        self.assertEqual(self.api(f'/api/saves/{save_id}')['save']['updated_at'], before['save']['updated_at'])
        # A page loaded before live updates still gets the snapshot it expects.
        legacy = {key: value for key, value in move.items() if key != 'reply'}
        self.assertIn('messages', self.api(f'/api/saves/{save_id}/table-map', legacy))
        self.assertEqual(self.api_error('/api/saves/missing/map')['code'], 'save_unavailable')

    def test_stream_sends_the_map_then_each_change(self):
        save_id, first, upper, move = self.shared()
        watching = self.stream(save_id)
        start = self.frame(watching)
        self.assertEqual(start, self.api(f'/api/saves/{save_id}/map'))
        # Table activity that leaves the map alone sends nothing.
        self.api(f'/api/saves/{save_id}/ready', {'playerId': first, 'ready': True})
        self.api(f'/api/saves/{save_id}/table-map', move)
        changed = self.frame(watching)
        self.assertEqual((changed['revision'], changed['tokens'][upper]['x']), (start['revision'] + 1, 0.5))

    def test_live_pointers_are_independent_of_the_map_and_combat(self):
        save_id, first, second, upper, lower = self.mapped_save()
        self.reveal(save_id, first, upper)
        self.api(f'/api/saves/{save_id}/table-map', {'playerId': first, 'assetId': upper, 'op': 'select'})
        self.api(f'/api/saves/{save_id}/mode', {'playerId': first, 'mode': 'combat'})
        before = self.api(f'/api/saves/{save_id}')
        endpoint = f'/api/saves/{save_id}/map-pointer'
        query = f'/api/saves/{save_id}/map-pointers?playerId={second}'
        watching = urllib.request.urlopen(f'{self.base}/api/saves/{save_id}/map-pointer-events?playerId={second}', timeout=5)
        self.addCleanup(watching.close)
        self.assertEqual(self.frame(watching), [])
        first_point = {'playerId': first, 'assetId': upper, 'point': {'x': .2, 'y': .8}}
        self.api(endpoint, first_point)
        frame = self.frame(watching)
        self.assertEqual((frame[0]['point'], frame[0]['name'], frame[0]['color']), (first_point['point'], 'George', 0))
        self.api(endpoint, {**first_point, 'point': {'x': .7, 'y': .3}})
        self.assertEqual(self.frame(watching)[0]['point'], {'x': .7, 'y': .3})
        self.api(endpoint, {'playerId': second, 'assetId': upper, 'point': {'x': .1, 'y': .4}})
        frame = self.frame(watching)
        self.assertEqual({(p['playerId'], p['color']) for p in frame}, {(first, 0), (second, 1)})
        self.api(endpoint, {**first_point, 'point': None})
        self.assertEqual([p['playerId'] for p in self.frame(watching)], [second])
        # If a player loses the connection without releasing, the stream clears the point.
        self.assertEqual(self.frame(watching), [])
        self.assertEqual(self.api(query), [])
        self.assertIn('current shared map', self.api_error(endpoint, {**first_point, 'assetId': lower})['error'])
        self.assertIn('point on the map', self.api_error(endpoint, {**first_point, 'point': {'x': 2, 'y': .2}})['error'])
        self.assertIn('Select a player', self.api_error(endpoint, {**first_point, 'playerId': 'unknown'})['error'])
        after = self.api(f'/api/saves/{save_id}')
        self.assertEqual(after['save'], before['save'])
        self.assertEqual(after['tableMap'], before['tableMap'])
        self.assertEqual(after['combat'], before['combat'])
        self.assertEqual(after['messages'], before['messages'])

    def test_restore_and_deletion_reach_live_viewers(self):
        save_id, _, upper, move = self.shared()
        backup = backups.create(server.DATA, label='before-move')
        self.api(f'/api/saves/{save_id}/table-map', move)
        watching = self.stream(save_id)
        moved = self.frame(watching)
        self.api(f'/api/backups/{backup["name"]}/restore', {})
        restored = self.frame(watching)
        self.assertGreater(restored['epoch'], moved['epoch'])
        self.assertLess(restored['revision'], moved['revision'])
        self.assertEqual(restored['tokens'], {})
        self.api(f'/api/saves/{save_id}/delete', {'confirmed': True, 'confirmation': 'DELETE', 'name': 'Our game'})
        self.assertIsNone(self.frame(watching))
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.stream(save_id)
        self.assertEqual(caught.exception.code, 404)
        caught.exception.close()

    def test_epochs_increase_even_if_the_clock_does_not(self):
        changes = table_map.Changes()
        first = changes.epoch
        with patch('table_map.time.time_ns', return_value=0):
            changes.reset()
        self.assertEqual(changes.epoch, first + 1)

    def test_stream_refuses_viewers_over_the_limit(self):
        save_id, *_ = self.shared()
        full, table_map.CHANGES.listeners = table_map.CHANGES.listeners, 48
        try:
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.stream(save_id)
        finally:
            table_map.CHANGES.listeners = full
        self.assertEqual(caught.exception.code, 503)
        caught.exception.close()


class TokenImageTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    cartridge_zip = test_flow.FlowTest.cartridge_zip
    mapped_save = TableMapTest.mapped_save
    reveal = TableMapTest.reveal
    PICTURE = b'RIFF\x00\x00\x00\x00WEBPcreature'

    def prepare(self):
        self.save_id, self.first, self.second, self.upper, self.lower = self.mapped_save()
        self.reveal(self.save_id, self.first, self.upper)
        self.images = f'/api/saves/{self.save_id}/token-images'

    def sent(self, data=PICTURE, mime='image/webp', player=None):
        return {'playerId': player or self.first, 'mime': mime, 'data': base64.b64encode(data).decode()}

    def upload(self, data=PICTURE, **fields):
        return self.api(self.images, self.sent(data, **fields))['id']

    def body(self, op, **fields):
        return {'playerId': self.first, 'assetId': self.upper, 'op': op, **fields}

    def act(self, op, **fields):
        return self.api(f'/api/saves/{self.save_id}/table-map', self.body(op, **fields))['tableMap']

    def refused(self, op, **fields):
        return self.api_error(f'/api/saves/{self.save_id}/table-map', self.body(op, **fields))['error']

    def test_uploads_are_kept_once_in_the_save_and_served_back(self):
        self.prepare()
        first = self.upload()
        self.assertEqual(self.upload(player=self.second), first)
        other = self.upload(self.PICTURE + b'2')
        self.assertEqual(self.api(self.images), {'images': [other, first]})
        with urllib.request.urlopen(f'{self.base}{self.images}/{first}') as response:
            self.assertEqual(response.headers['Content-Type'], 'image/webp')
            self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
            self.assertEqual(response.read(), self.PICTURE)
        with self.assertRaises(urllib.error.HTTPError) as missing:
            urllib.request.urlopen(f'{self.base}{self.images}/{"0" * 64}')
        self.assertEqual(missing.exception.code, 404)

    def test_only_a_player_can_upload_a_supported_picture(self):
        self.prepare()
        self.assertIn('player', self.api_error(self.images, self.sent(player='stranger'))['error'])
        self.assertIn('PNG', self.api_error(self.images, self.sent(mime='image/svg+xml'))['error'])
        self.assertIn('invalid', self.api_error(self.images, self.sent(b'<svg></svg>'))['error'])
        with patch.object(table_map, 'MAX_IMAGES', 1):
            kept = self.upload()
            self.assertIn('up to 1', self.api_error(self.images, self.sent(self.PICTURE + b'2'))['error'])
            self.assertEqual(self.upload(), kept)

    def test_a_marker_wears_an_uploaded_picture_and_its_copy_does_too(self):
        self.prepare()
        image = self.upload()
        self.assertIn('uploaded', self.refused('create', objectId='token-0001', x=0.5, y=0.5, props={'image': '0' * 64}))
        self.assertIn('uploaded', self.refused('create', objectId='token-0001', x=0.5, y=0.5,
                                               props={'image': 'https://example.com/a.png'}))
        self.act('create', objectId='token-0001', x=0.5, y=0.5, props={'label': 'Boss', 'size': 3, 'image': image})
        state = self.act('duplicate', sourceId='token-0001', objectId='token-0002')
        self.assertEqual([item['props']['image'] for item in state['objects'][self.upper]], [image, image])
        state = self.act('update', objectId='token-0001', props={'image': ''})
        self.assertEqual(state['objects'][self.upper][0]['props']['image'], '')

    def test_a_character_token_keeps_the_player_portrait(self):
        self.prepare()
        image = self.upload()
        self.act('move', x=0.5, y=0.5)
        self.act('deploy')
        self.assertIn('portrait', self.refused('update', objectId=f'character-{self.first}', props={'image': image}))


class AreaTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    cartridge_zip = test_flow.FlowTest.cartridge_zip
    mapped_save = TableMapTest.mapped_save
    reveal = TableMapTest.reveal

    def prepare(self):
        self.save_id, self.first, self.second, self.upper, self.lower = self.mapped_save()
        self.reveal(self.save_id, self.first, self.upper)

    def body(self, op, **fields):
        return {'playerId': self.first, 'assetId': self.upper, 'op': op, **fields}

    def act(self, op, **fields):
        return self.api(f'/api/saves/{self.save_id}/table-map', self.body(op, **fields))['tableMap']

    def refused(self, op, **fields):
        return self.api_error(f'/api/saves/{self.save_id}/table-map', self.body(op, **fields))['error']

    def area(self, object_id='shape-0001', **props):
        return self.act('shape', objectId=object_id, x=0.5, y=0.5,
                        props={'shape': 'cone', 'feet': 15, 'angle': 90, 'color': 'red', **props})

    def shapes(self, state):
        return [item for item in state['objects'].get(self.upper, []) if item['kind'] == 'shape']

    def test_area_fill_opacity_can_be_set_at_creation_and_changed(self):
        self.prepare()
        self.act('grid', grid={'size': 0.05, 'x': 0, 'y': 0, 'feet': 5})
        created = self.shapes(self.area(opacity=0))[0]
        self.assertEqual(created['props']['opacity'], 0)
        edited = self.shapes(self.act('update', objectId=created['id'], props={'opacity': 1}))[0]
        self.assertEqual(edited['props'], {**created['props'], 'opacity': 1})
        self.assertIn('fill opacity', self.refused('update', objectId=created['id'], props={'opacity': 1.1}))

    def test_a_grid_is_shared_per_map_and_sizes_the_tokens(self):
        self.prepare()
        self.assertEqual(self.act('select')['grids'], {})
        self.assertIn('grid on this map first', self.refused('shape', objectId='shape-0001', x=0.5, y=0.5, props={}))
        grid = {'size': 0.05, 'x': 0.01, 'y': 0.02, 'feet': 5}
        state = self.act('grid', grid=grid)
        self.assertEqual((state['grids'][self.upper], state['scales'][self.upper]), (grid, 0.05))
        # Squares wider than the token slider reaches leave tokens at its end.
        self.assertEqual(self.act('grid', grid={**grid, 'size': 0.3})['scales'][self.upper], table_map.MAX_SCALE)
        for bad in ({'size': 0.001}, {'size': 0.9}, {'feet': 0}, {'feet': True}, {'x': 2}, {'extra': 1}):
            self.refused('grid', grid={**grid, **bad})
        self.assertNotIn(self.upper, self.act('grid', grid=None)['grids'])

    def test_grid_lines_are_shared_per_map_and_survive_a_new_grid(self):
        self.prepare()
        self.assertIn('grid on this map first', self.refused('lines', lines={'show': True}))
        grid = {'size': 0.05, 'x': 0, 'y': 0, 'feet': 5}
        self.assertNotIn('lines', self.act('grid', grid=grid)['grids'][self.upper])
        shown = self.act('lines', lines={'show': True})['grids'][self.upper]
        self.assertEqual(shown, {**grid, 'lines': table_map.NEW_LINES | {'show': True}})
        styled = self.act('lines', lines={'color': 'white', 'opacity': 0.25, 'width': 2.5, 'style': 'dotted'})
        drawn = {'show': True, 'color': 'white', 'opacity': 0.25, 'width': 2.5, 'style': 'dotted'}
        self.assertEqual(styled['grids'][self.upper]['lines'], drawn)
        # Saying the same again is not news.
        self.assertEqual(self.act('lines', lines={'show': True})['revision'], styled['revision'])
        for bad in ({}, {'size': 1}, {'show': 1}, {'color': '#fff'}, {'opacity': 0}, {'opacity': 2},
                    {'width': 0}, {'width': 7}, {'width': True}, {'style': 'wavy'}):
            self.refused('lines', lines=bad)
        # Marking the squares again keeps the lines; removing the grid forgets them.
        self.assertEqual(self.act('grid', grid={**grid, 'size': 0.04})['grids'][self.upper]['lines'], drawn)
        self.refused('grid', grid={**grid, 'lines': drawn})
        self.act('grid', grid=None)
        self.assertNotIn('lines', self.act('grid', grid=grid)['grids'][self.upper])

    def test_areas_are_placed_moved_and_removed_like_other_objects(self):
        self.prepare()
        self.act('grid', grid={'size': 0.05, 'x': 0, 'y': 0, 'feet': 5})
        made = self.shapes(self.area())
        self.assertEqual(made[0]['props'], {'shape': 'cone', 'feet': 15, 'angle': 90, 'color': 'red', 'locked': False})
        # A retried request adds nothing.
        self.assertEqual(len(self.shapes(self.area())), 1)
        for bad in ({'shape': 'blob'}, {'feet': 0}, {'feet': 1001}, {'angle': 720}, {'color': '#fff'}, {'damage': 8}):
            self.refused('shape', objectId='shape-0002', x=0.5, y=0.5,
                         props={'shape': 'cone', 'feet': 15, 'angle': 90, 'color': 'red', **bad})
        self.assertEqual(self.shapes(self.act('move', objectId='shape-0001', x=0.2, y=0.3))[0]['x'], 0.2)
        # An area is not a token: it cannot be renamed, marked or copied.
        self.refused('update', objectId='shape-0001', props={'label': 'Fire'})
        self.refused('duplicate', sourceId='shape-0001', objectId='shape-0003')
        self.assertEqual(self.shapes(self.act('remove', objectIds=['shape-0001'])), [])
        self.assertEqual(len(self.shapes(self.act('restore', objectIds=['shape-0001']))), 1)

    def test_a_placed_area_can_be_resized_turned_and_recolored(self):
        self.prepare()
        self.act('grid', grid={'size': 0.05, 'x': 0, 'y': 0, 'feet': 5})
        self.area()
        edited = self.shapes(self.act('update', objectId='shape-0001', props={'feet': 30, 'angle': -45}))[0]
        self.assertEqual((edited['x'], edited['y']), (0.5, 0.5))
        self.assertEqual(edited['props'], {'shape': 'cone', 'feet': 30, 'angle': -45, 'color': 'red', 'locked': False})
        self.assertEqual(self.shapes(self.act('update', objectId='shape-0001', props={'color': 'blue'}))[0]['props']['color'], 'blue')
        for bad in ({}, {'shape': 'circle'}, {'feet': 0}, {'feet': True}, {'angle': 720}, {'color': '#fff'}, {'locked': True}):
            self.refused('update', objectId='shape-0001', props=bad)
        # Undo says what it expects, so it never reverses someone's later change.
        self.assertIn('changed since', self.refused('update', objectId='shape-0001', props={'feet': 15},
                                                    expect={'feet': 20}))
        undone = self.act('update', objectId='shape-0001', props={'feet': 15}, expect={'feet': 30})
        self.assertEqual(self.shapes(undone)[0]['props']['feet'], 15)
        self.act('remove', objectIds=['shape-0001'])
        self.assertIn('removed', self.refused('update', objectId='shape-0001', props={'feet': 20}))

    def test_an_attached_area_moves_with_its_token(self):
        self.prepare()
        self.act('grid', grid={'size': 0.05, 'x': 0, 'y': 0, 'feet': 5})
        self.act('create', objectId='marker-0001', x=0.4, y=0.4, props={'label': 'George'})
        self.area('shape-0001', shape='circle')
        self.area('shape-0002')
        for bad in ('marker-none', 'shape-0002', 'party', 7):
            self.assertIn('token on this map', self.refused('update', objectId='shape-0001', props={'attachedTo': bad}))
        attached = self.shapes(self.act('update', objectId='shape-0001', props={'attachedTo': 'marker-0001'}))[0]
        # Attaching keeps the area where it was drawn.
        self.assertEqual((attached['x'], attached['y'], attached['props']['attachedTo']), (0.5, 0.5, 'marker-0001'))
        moved = self.shapes(self.act('move', objectId='marker-0001', x=0.6, y=0.3))
        self.assertAlmostEqual(moved[0]['x'], 0.7)
        self.assertAlmostEqual(moved[0]['y'], 0.4)
        # Only the attached area follows.
        self.assertEqual((moved[1]['x'], moved[1]['y']), (0.5, 0.5))
        # Undoing the token's move brings the area back too.
        undone = self.shapes(self.act('move', objectId='marker-0001', x=0.4, y=0.4, expect={'x': 0.6, 'y': 0.3}))
        self.assertAlmostEqual(undone[0]['x'], 0.5)
        # An area pushed past the map's edge stops at the edge, as any object does.
        self.assertEqual(self.shapes(self.act('move', objectId='marker-0001', x=1.25, y=0.4))[0]['x'], table_map.HIGHEST)
        # Undoing that move puts the area back exactly, not short by what the edge cut off.
        back = self.shapes(self.act('move', objectId='marker-0001', x=0.4, y=0.4, expect={'x': 1.25, 'y': 0.4}))
        self.assertEqual((back[0]['x'], back[0]['y']), (0.5, 0.5))
        self.act('move', objectId='marker-0001', x=1.25, y=0.4)
        # Moving the area by itself keeps it attached, at its new distance.
        self.act('move', objectId='shape-0001', x=1.0, y=0.4)
        self.assertAlmostEqual(self.shapes(self.act('move', objectId='marker-0001', x=1.0, y=0.4))[0]['x'], 0.75)
        detached = self.shapes(self.act('update', objectId='shape-0001', props={'attachedTo': None}))[0]
        self.assertIsNone(detached['props']['attachedTo'])
        self.assertAlmostEqual(self.shapes(self.act('move', objectId='marker-0001', x=0.5, y=0.4))[0]['x'], 0.75)
        # Character tokens carry areas too.
        self.act('move', x=0.5, y=0.5)
        self.act('deploy', aspect=1)
        character = table_map.CHARACTER_ID + self.first
        self.act('update', objectId='shape-0002', props={'attachedTo': character})
        before = next(item for item in self.act('select')['objects'][self.upper] if item['id'] == character)
        carried = self.shapes(self.act('move', objectId=character, x=before['x'] + 0.1, y=before['y']))
        self.assertAlmostEqual(carried[1]['x'], 0.6)

    def test_areas_stay_out_of_the_table_story(self):
        self.prepare()
        before = self.api(f'/api/saves/{self.save_id}')
        self.act('grid', grid={'size': 0.05, 'x': 0, 'y': 0, 'feet': 5})
        self.area()
        self.act('lines', lines={'show': True})
        after = self.api(f'/api/saves/{self.save_id}')
        for key in ('messages', 'players', 'checkpoint', 'events'):
            self.assertEqual(after[key], before[key])


class MarkerTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    cartridge_zip = test_flow.FlowTest.cartridge_zip
    mapped_save = TableMapTest.mapped_save
    reveal = TableMapTest.reveal

    def prepare(self):
        self.save_id, self.first, self.second, self.upper, self.lower = self.mapped_save()
        self.reveal(self.save_id, self.first, self.upper)
        self.reveal(self.save_id, self.first, self.lower)
        self.path = f'/api/saves/{self.save_id}/table-map'

    def body(self, op, player=None, **fields):
        return {'playerId': player or self.first, 'assetId': self.upper, 'op': op, 'reply': 'map', **fields}

    def act(self, op, **fields):
        return self.api(self.path, self.body(op, **fields))

    def refused(self, op, **fields):
        return self.api_error(self.path, self.body(op, **fields))['error']

    def add(self, object_id='token-0001', x=0.5, **props):
        return self.act('create', objectId=object_id, x=x, y=0.5, props=props)

    def markers(self, asset=None):
        shared = self.api(f'/api/saves/{self.save_id}/map')
        return {o['id']: o for o in shared['objects'].get(asset or self.upper, []) if o['kind'] == 'marker'}

    def test_any_player_adds_edits_and_moves_markers(self):
        self.prepare()
        before = self.api(f'/api/saves/{self.save_id}')
        self.add(label='  Goblin   scout ', color='green', symbol=' G ', size=2)
        made = self.markers()['token-0001']
        self.assertEqual(made['props'], {'label': 'Goblin scout', 'color': 'green', 'symbol': 'G', 'size': 2, 'locked': False})
        # A retried create adds nothing and does not overwrite.
        self.add(label='Other')
        self.assertEqual(list(self.markers()), ['token-0001'])
        self.act('update', player=self.second, objectId='token-0001', props={'symbol': 'icon:skull'})
        edited = self.markers()['token-0001']
        self.assertEqual((edited['props']['symbol'], edited['props']['label'], edited['updatedBy']),
                         ('icon:skull', 'Goblin scout', self.second))
        # Waiting pieces can be parked off the map.
        self.act('move', objectId='token-0001', x=-0.25, y=1.25)
        self.assertEqual((self.markers()['token-0001']['x'], self.markers()['token-0001']['y']), (-0.25, 1.25))
        self.assertEqual(self.markers(self.lower), {})
        after = self.api(f'/api/saves/{self.save_id}')
        for key in ('messages', 'players'):
            self.assertEqual(after[key], before[key])
        self.assertEqual(after['save']['updated_at'], before['save']['updated_at'])
        server.initialize()
        self.assertEqual(self.markers()['token-0001']['props']['label'], 'Goblin scout')

    def test_invalid_token_details_are_refused(self):
        self.prepare()
        for props in ({'label': 'x' * 41}, {'label': 3}, {'color': 'plaid'}, {'symbol': 'abc'}, {'symbol': 'icon:nope'},
                      {'symbol': '\x00'}, {'size': 0}, {'size': 5}, {'size': 1.5}, {'size': True},
                      {'locked': 'yes'}, {'hp': 10}, 'text'):
            with self.subTest(props=props):
                self.refused('create', objectId='token-0001', x=0.5, y=0.5, props=props)
        for object_id in ('party', 'short', 'x' * 65, 'bad id here', None, 12345678):
            with self.subTest(object_id=object_id):
                self.assertIn('token id', self.refused('create', objectId=object_id, x=0.5, y=0.5))
        self.assertIn('beside', self.refused('create', objectId='token-0001', x=2, y=0.5))
        self.assertEqual(self.markers(), {})
        self.act('move', x=0.5, y=0.5)
        for op, fields in (('update', {'objectId': 'party', 'props': {'label': 'x'}}),
                           ('remove', {'objectIds': ['party']}), ('duplicate', {'objectId': 'token-0002', 'sourceId': 'party'}),
                           ('remove', {'objectIds': []}), ('remove', {'objectIds': ['missing-token']})):
            with self.subTest(op=op, fields=fields):
                self.assertIn('token', self.refused(op, **fields).lower())

    def test_duplicates_are_numbered_and_placed_beside_each_other(self):
        self.prepare()
        self.add(label='Goblin', color='green')
        self.act('duplicate', sourceId='token-0001', objectId='token-0002')
        self.act('duplicate', sourceId='token-0001', objectId='token-0003')
        self.act('duplicate', sourceId='token-0001', objectId='token-0003')
        made = self.markers()
        self.assertEqual([made[key]['props']['label'] for key in sorted(made)], ['Goblin 1', 'Goblin 2', 'Goblin 3'])
        self.assertEqual(len({round(m['x'], 6) for m in made.values()}), 3)
        self.assertEqual({m['props']['color'] for m in made.values()}, {'green'})
        self.add('token-0004', x=0.1, label='L' * 40)
        self.act('duplicate', sourceId='token-0004', objectId='token-0005')
        self.assertEqual([len(self.markers()[key]['props']['label']) for key in ('token-0004', 'token-0005')], [40, 40])
        self.add('token-0006', x=0.2)
        self.act('duplicate', sourceId='token-0006', objectId='token-0007')
        self.assertEqual(self.markers()['token-0007']['props']['label'], '')

    def test_locked_tokens_stay_put_and_undo_never_reverses_a_later_move(self):
        self.prepare()
        self.add()
        self.act('update', objectId='token-0001', props={'locked': True})
        self.assertIn('locked', self.refused('move', objectId='token-0001', x=0.1, y=0.1))
        self.act('duplicate', sourceId='token-0001', objectId='token-0002')
        self.assertFalse(self.markers()['token-0002']['props']['locked'])
        self.act('update', objectId='token-0001', props={'locked': False})
        self.act('move', objectId='token-0001', x=0.1, y=0.1)
        self.act('move', player=self.second, objectId='token-0001', x=0.2, y=0.2)
        undo = {'objectId': 'token-0001', 'x': 0.5, 'y': 0.5}
        self.assertIn('moved since', self.refused('move', expect={'x': 0.1, 'y': 0.1}, **undo))
        self.act('move', expect={'x': 0.2, 'y': 0.2}, **undo)
        self.assertEqual(self.markers()['token-0001']['x'], 0.5)

    def test_removed_tokens_can_be_restored_and_reject_changes(self):
        self.prepare()
        self.add()
        self.add('token-0002', x=0.7)
        self.act('move', x=0.3, y=0.3)
        both = ['token-0001', 'token-0002']
        removed = self.act('remove', objectIds=both)
        self.assertEqual(self.markers(), {})
        self.assertIn(self.upper, removed['tokens'])
        self.assertEqual(self.act('remove', objectIds=both)['revision'], removed['revision'])
        for op, fields in (('move', {'x': 0.1, 'y': 0.1}), ('update', {'props': {'label': 'x'}})):
            self.assertIn('removed', self.refused(op, objectId='token-0001', **fields))
        self.add()
        self.assertEqual(self.markers(), {}, 'a retried create does not bring a removed token back')
        self.act('restore', objectIds=both)
        self.assertEqual(sorted(self.markers()), both)

    def test_token_size_is_shared_per_map(self):
        self.prepare()
        self.assertEqual(self.act('scale', scale=0.08)['scales'], {self.upper: 0.08})
        for bad in (0, 0.5, '0.1', True, None):
            self.assertIn('slider', self.refused('scale', scale=bad))
        server.initialize()
        self.assertEqual(self.api(f'/api/saves/{self.save_id}/map')['scales'], {self.upper: 0.08})

    def test_a_map_holds_a_limited_number_of_tokens(self):
        self.prepare()
        with patch('table_map.MAX_OBJECTS', 2):
            self.add()
            self.add('token-0002')
            self.assertIn('Remove some', self.refused('create', objectId='token-0003', x=0.5, y=0.5))
            self.assertIn('Remove some', self.refused('duplicate', objectId='token-0003', sourceId='token-0001'))
            self.act('remove', objectIds=['token-0001'])
            self.add('token-0003')
            self.assertIn('Remove some', self.refused('restore', objectIds=['token-0001']))

    def test_markers_on_hidden_maps_are_not_sent_or_changed(self):
        self.prepare()
        self.add(label='Secret')
        with server.LOCK, server.db() as conn:
            conn.execute('DELETE FROM revealed_assets WHERE save_id=?', (self.save_id,))
        self.assertNotIn('Secret', json.dumps(self.api(f'/api/saves/{self.save_id}')))
        self.assertIn('revealed', self.refused('move', objectId='token-0001', x=0.1, y=0.1))


class DeployTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    cartridge_zip = test_flow.FlowTest.cartridge_zip
    mapped_save = TableMapTest.mapped_save
    reveal = TableMapTest.reveal
    prepare = MarkerTest.prepare
    body = MarkerTest.body
    act = MarkerTest.act
    refused = MarkerTest.refused

    def objects(self):
        shared = self.api(f'/api/saves/{self.save_id}/map')
        return {o['id']: o for o in shared['objects'].get(self.upper, [])}

    def ids(self):
        return [f'character-{self.first}', f'character-{self.second}']

    def deploy(self, x=0.5, y=0.5):
        self.prepare()
        self.act('move', objectId='party', x=x, y=y)
        return self.act('deploy', aspect=1.5)

    def test_deploy_and_gather_round_trip_without_duplicates(self):
        deployed = self.deploy()
        made = self.objects()
        self.assertEqual(sorted(made), sorted(self.ids()))
        self.assertNotIn(self.upper, deployed['tokens'])
        one, two = (made[key] for key in self.ids())
        self.assertEqual((one['kind'], one['props']), ('character', {'playerId': self.first, 'locked': False}))
        # Arranged around where the party was, without overlapping.
        self.assertAlmostEqual((one['x'] + two['x']) / 2, 0.5)
        self.assertAlmostEqual((one['y'] + two['y']) / 2, 0.5)
        self.assertGreaterEqual(abs(one['y'] - two['y']), table_map.DEFAULT_SCALE * 1.5)
        # A second player pressing the button changes nothing.
        self.assertEqual(self.act('deploy', player=self.second, aspect=1.5)['revision'], deployed['revision'])
        self.assertIn('Gather', self.refused('move', objectId='party', x=0.1, y=0.1))
        self.act('move', objectId=self.ids()[0], x=0.2, y=0.4)
        self.act('move', objectId=self.ids()[1], x=0.6, y=0.8)
        gathered = self.act('gather')
        self.assertEqual(list(self.objects()), ['party'])
        self.assertAlmostEqual(gathered['tokens'][self.upper]['x'], 0.4)
        self.assertAlmostEqual(gathered['tokens'][self.upper]['y'], 0.6)
        self.assertEqual(self.act('gather', player=self.second)['revision'], gathered['revision'])
        self.assertIn('removed', self.refused('move', objectId=self.ids()[0], x=0.1, y=0.1))
        self.act('deploy')
        self.assertEqual(sorted(self.objects()), sorted(self.ids()))
        server.initialize()
        self.assertEqual(sorted(self.objects()), sorted(self.ids()))

    def test_gather_detaches_areas_in_place_and_redeploy_does_not_attach_them_again(self):
        self.deploy()
        character = self.ids()[0]
        self.act('grid', grid={'size': 0.1, 'feet': 5, 'x': 0, 'y': 0})
        self.act('create', objectId='dragon-token', x=0.7, y=0.7)
        for area, token in (('party-area', character), ('removed-area', character), ('dragon-area', 'dragon-token')):
            self.act('shape', objectId=area, x=0.5, y=0.5,
                     props={'shape': 'circle', 'feet': 10, 'angle': 0, 'color': 'red'})
            self.act('update', objectId=area, props={'attachedTo': token})
        self.act('remove', objectIds=['removed-area'])
        self.act('move', objectId=character, x=0.6, y=0.6)
        before = self.objects()['party-area']
        self.act('gather')
        gathered = self.objects()
        self.assertEqual(gathered['party-area']['props'], {**before['props'], 'attachedTo': None, 'offset': None})
        self.assertEqual((gathered['party-area']['x'], gathered['party-area']['y']), (before['x'], before['y']))
        self.assertEqual(gathered['dragon-area']['props']['attachedTo'], 'dragon-token')
        self.assertNotIn('removed-area', gathered)

        # A save gathered before this fix could still have the old attachment in storage.
        with server.LOCK, server.db() as conn:
            conn.execute('UPDATE map_objects SET props=? WHERE save_id=? AND asset_id=? AND id=?',
                         (json.dumps(before['props']), self.save_id, self.upper, 'party-area'))
        self.act('deploy')
        self.act('move', objectId=character, x=0.3, y=0.3)
        self.act('restore', objectIds=['removed-area'])
        redeployed = self.objects()
        self.assertIsNone(redeployed['party-area']['props']['attachedTo'])
        self.assertIsNone(redeployed['removed-area']['props']['attachedTo'])
        self.assertEqual((redeployed['party-area']['x'], redeployed['party-area']['y']), (before['x'], before['y']))

    def test_character_tokens_can_be_locked_but_not_rewritten_or_removed(self):
        self.deploy()
        mine = self.ids()[0]
        self.act('update', objectId=mine, props={'locked': True})
        self.assertIn('locked', self.refused('move', objectId=mine, x=0.1, y=0.1))
        self.assertIn('player', self.refused('update', objectId=mine, props={'label': 'Someone else'}))
        self.assertIn('token', self.refused('remove', objectIds=[mine]))
        self.assertIn('token', self.refused('duplicate', sourceId=mine, objectId='token-0001'))
        # Clearing markers is separate from the party.
        self.act('create', objectId='token-0001', x=0.5, y=0.5)
        self.act('remove', objectIds=['token-0001'])
        self.assertEqual(sorted(self.objects()), sorted(self.ids()))
        self.act('gather')
        self.act('deploy')
        self.assertFalse(self.objects()[mine]['props']['locked'])

    def test_deploy_needs_a_placed_party_and_a_sensible_request(self):
        self.prepare()
        self.assertIn('Place the party', self.refused('deploy'))
        self.assertEqual(self.act('gather')['revision'], self.act('gather')['revision'])
        self.assertIn('token id', self.refused('create', objectId=self.ids()[0], x=0.5, y=0.5))
        self.act('move', objectId='party', x=0.5, y=0.5)
        for aspect in (0, 100, '1', True, None):
            self.assertIn('shape', self.refused('deploy', aspect=aspect))
        with patch('table_map.MAX_OBJECTS', 1):
            self.assertIn('Remove some', self.refused('deploy'))
        self.assertEqual(list(self.objects()), ['party'])

    def test_deploying_at_the_edge_keeps_characters_apart(self):
        self.deploy(x=1.25, y=-0.25)
        made = [self.objects()[key] for key in self.ids()]
        for piece in made:
            self.assertTrue(-0.25 <= piece['x'] <= 1.25 and -0.25 <= piece['y'] <= 1.25)
        self.assertGreaterEqual(abs(made[0]['y'] - made[1]['y']), table_map.DEFAULT_SCALE * 1.5)

    def assertOnSquares(self, piece, spaces=1, aspect=1.5):
        """With 0.1 squares from (0.02, 0.03), a token of this width covers whole squares."""
        for value, corner, side in ((piece['x'], 0.02, 0.1), (piece['y'], 0.03 * aspect, 0.1 * aspect)):
            squares = (value - corner) / side - (0.5 if spaces % 2 else 0)
            self.assertAlmostEqual(squares, round(squares))

    def test_a_snapping_browser_gets_new_pieces_on_squares(self):
        self.prepare()
        self.act('grid', grid={'size': 0.1, 'x': 0.02, 'y': 0.03, 'feet': 5})
        # A token slider left small must not stack two characters in one square.
        self.act('scale', scale=table_map.MIN_SCALE)
        self.act('move', objectId='party', x=0.5, y=0.5)
        self.act('deploy', aspect=1.5, snap=True)
        made = [self.objects()[key] for key in self.ids()]
        for piece in made:
            self.assertOnSquares(piece)
        self.assertNotAlmostEqual(made[0]['y'], made[1]['y'])
        self.act('move', objectId=self.ids()[0], x=0.2, y=0.4)
        self.assertOnSquares(self.act('gather', aspect=1.5, snap=True)['tokens'][self.upper])
        # A large token's copy lands on squares too, a whole token away.
        self.act('create', objectId='token-0001', x=0.31, y=0.47, props={'size': 2})
        self.act('duplicate', sourceId='token-0001', objectId='token-0002', aspect=1.5, snap=True)
        copy = self.objects()['token-0002']
        self.assertOnSquares(copy, spaces=2)
        self.assertAlmostEqual(copy['x'], 0.52)
        # Without snapping, a copy sits beside its source as before.
        self.act('duplicate', sourceId='token-0001', objectId='token-0003')
        self.assertEqual(self.objects()['token-0003']['y'], 0.47)
        self.assertIn('shape', self.refused('duplicate', sourceId='token-0001', objectId='token-0004',
                                            snap=True, aspect=0))

    def test_a_copy_of_a_token_on_a_grid_crossing_stays_on_a_crossing(self):
        self.prepare()
        self.act('grid', grid={'size': 0.1, 'x': 0.02, 'y': 0.03, 'feet': 5})
        # The browser dropped this goblin where grid lines cross (0.32, 0.045 × 1.5 tall squares).
        self.act('create', objectId='token-0001', x=0.32, y=0.03 * 1.5 + 0.1 * 1.5 * 3, props={'size': 1})
        self.act('duplicate', sourceId='token-0001', objectId='token-0002', aspect=1.5, snap=True)
        copy = self.objects()['token-0002']
        self.assertOnSquares(copy, spaces=2)
        # A token in a square still copies into a square.
        self.act('create', objectId='token-0003', x=0.37, y=0.75, props={'size': 1})
        self.act('duplicate', sourceId='token-0003', objectId='token-0004', aspect=1.5, snap=True)
        self.assertOnSquares(self.objects()['token-0004'])

    def test_settling_stays_where_tokens_may_be_parked(self):
        grid = {'size': 0.4, 'x': 0, 'y': 0}
        for value in (-0.25, 1.25):
            for spaces in (1, 2):
                x, y = table_map._settle(grid, value, value, spaces, 1)
                self.assertTrue(table_map.LOWEST <= x <= table_map.HIGHEST, (value, spaces, x))
                self.assertEqual(x, y)

    def test_coarse_squares_never_stack_characters_while_one_is_free(self):
        # Squares half the map wide leave four across and two down where tokens may park.
        grid = {'size': 0.5, 'x': 0, 'y': 0}

        def settled(count):
            taken = []
            for x, y in table_map._ring((0.5, 0.5), count, 0.5, 1.5):
                taken.append(table_map._open_square(grid, x, y, 1.5, taken))
            for x, y in taken:
                self.assertTrue(table_map.LOWEST <= x <= table_map.HIGHEST and table_map.LOWEST <= y <= table_map.HIGHEST)
            return {(round(x, 6), round(y, 6)) for x, y in taken}

        self.assertEqual(len(settled(6)), 6)
        # With more characters than the eight squares, every square is used before any is shared.
        self.assertEqual(len(settled(10)), 8)

    def test_a_larger_party_is_spread_around_the_marker(self):
        points = table_map._ring((0.5, 0.5), 6, 0.05, 1)
        gaps = [math.dist(a, b) for i, a in enumerate(points) for b in points[i + 1:]]
        self.assertGreaterEqual(min(gaps), 0.05)
        self.assertEqual(table_map._ring((0.3, 0.7), 1, 0.05, 1), [(0.3, 0.7)])



class MapDrawingTest(unittest.TestCase):
    """Boxes and outlines drawn on a map, and the fog only Pilot Mode draws."""
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    cartridge_zip = test_flow.FlowTest.cartridge_zip
    mapped_save = TableMapTest.mapped_save
    reveal = TableMapTest.reveal

    def drawn_map(self):
        save_id, first, second, upper, _ = self.mapped_save()
        self.reveal(save_id, first, upper)
        return save_id, first, second, upper, f'/api/saves/{save_id}/table-map'

    @staticmethod
    def drawings(state, asset_id):
        return {o['id']: o for o in state['objects'].get(asset_id, []) if o['kind'] == 'drawing'}

    def test_anyone_draws_a_colored_box_or_outline_without_a_grid(self):
        save_id, first, second, upper, path = self.drawn_map()
        # Dragged from the bottom right, a box is kept from its top-left corner.
        box = self.api(path, {'playerId': second, 'assetId': upper, 'op': 'draw', 'objectId': 'box-0001', 'reply': 'map',
                              'props': {'shape': 'rect', 'points': [[0.6, 0.5], [0.2, 0.1]], 'color': 'red'}})
        drawn = self.drawings(box, upper)['box-0001']
        self.assertEqual(drawn['props'], {'shape': 'rect', 'points': [[0.2, 0.1], [0.6, 0.5]], 'color': 'red', 'locked': False})
        self.assertEqual((round(drawn['x'], 9), round(drawn['y'], 9), drawn['updatedBy']), (0.4, 0.3, second))
        outline = self.api(path, {'playerId': first, 'assetId': upper, 'op': 'draw', 'objectId': 'cave-0001', 'reply': 'map',
                                  'props': {'shape': 'polygon', 'points': [[0.1, 0.1], [0.3, 0.1], [0.2, 0.4]], 'color': 'teal'}})
        self.assertEqual(set(self.drawings(outline, upper)), {'box-0001', 'cave-0001'})
        # A retried request adds nothing.
        again = self.api(path, {'playerId': first, 'assetId': upper, 'op': 'draw', 'objectId': 'cave-0001', 'reply': 'map',
                                'props': {'shape': 'polygon', 'points': [[0.1, 0.1], [0.3, 0.1], [0.2, 0.4]], 'color': 'teal'}})
        self.assertEqual(len(self.drawings(again, upper)), 2)

    def test_drawings_reject_bad_shapes_points_and_colors(self):
        save_id, first, _, upper, path = self.drawn_map()
        def error(props, object_id='bad-00001'):
            return self.api_error(path, {'playerId': first, 'assetId': upper, 'op': 'draw', 'objectId': object_id,
                                         'pilot': True, 'props': props})['error']
        self.assertIn('rectangle or a polygon', error({'shape': 'circle', 'points': [[0, 0], [1, 1]], 'color': 'red'}))
        self.assertIn('rectangle or a polygon', error({'shape': 'rect', 'points': [[0, 0], [1, 1]]}))
        self.assertIn('color', error({'shape': 'rect', 'points': [[0, 0], [1, 1]], 'color': 'mauve'}))
        self.assertIn('corner to corner', error({'shape': 'rect', 'points': [[0, 0]], 'color': 'red'}))
        self.assertIn('3 to 64', error({'shape': 'polygon', 'points': [[0, 0], [1, 1]], 'color': 'red'}))
        self.assertIn('3 to 64', error({'shape': 'polygon', 'points': [[0.1, 0.1]] * 65, 'color': 'red'}))
        self.assertIn('point on the map', error({'shape': 'polygon', 'points': [[0, 0], [1, 1], 'x'], 'color': 'red'}))
        self.assertIn('beside the map', error({'shape': 'rect', 'points': [[0, 0], [2, 1]], 'color': 'red'}))
        self.assertIn('too small', error({'shape': 'rect', 'points': [[0.5, 0.5], [0.5005, 0.9]], 'color': 'red'}))
        self.assertIn('too small', error({'shape': 'polygon', 'points': [[0, 0], [0.5, 0.5], [1, 1]], 'color': 'red'}))
        self.assertIn('token id', error({'shape': 'rect', 'points': [[0, 0], [1, 1]], 'color': 'red'}, 'party'))

    def test_only_pilot_mode_draws_moves_or_removes_fog(self):
        save_id, first, second, upper, path = self.drawn_map()
        fog = {'shape': 'rect', 'points': [[0.5, 0.5], [0.9, 0.9]], 'color': 'fog'}
        self.assertIn('Pilot Mode to draw fog', self.api_error(path, {
            'playerId': second, 'assetId': upper, 'op': 'draw', 'objectId': 'fog-00001', 'props': fog})['error'])
        drawn = self.api(path, {'playerId': first, 'assetId': upper, 'op': 'draw', 'objectId': 'fog-00001',
                                'pilot': True, 'reply': 'map', 'props': fog})
        # Every player receives the fog: their page draws it solid over the map.
        seen = self.api(f'/api/saves/{save_id}/map')
        self.assertEqual(self.drawings(seen, upper)['fog-00001']['props']['color'], 'fog')
        self.assertEqual(self.drawings(seen, upper), self.drawings(drawn, upper))
        for op in ({'op': 'move', 'objectId': 'fog-00001', 'x': 0.2, 'y': 0.2},
                   {'op': 'remove', 'objectIds': ['fog-00001']}):
            self.assertIn('Pilot Mode', self.api_error(path, {'playerId': second, 'assetId': upper, **op})['error'])
        removed = self.api(path, {'playerId': first, 'assetId': upper, 'op': 'remove', 'objectIds': ['fog-00001'],
                                  'pilot': True, 'reply': 'map'})
        self.assertEqual(self.drawings(removed, upper), {})
        # Undo brings the fog back, again only in Pilot Mode.
        self.assertIn('Pilot Mode to restore fog', self.api_error(path, {
            'playerId': second, 'assetId': upper, 'op': 'restore', 'objectIds': ['fog-00001']})['error'])
        restored = self.api(path, {'playerId': first, 'assetId': upper, 'op': 'restore', 'objectIds': ['fog-00001'],
                                   'pilot': True, 'reply': 'map'})
        self.assertIn('fog-00001', self.drawings(restored, upper))

    def test_drawing_opacity_edits_preserve_geometry_and_respect_fog_permissions(self):
        save_id, first, second, upper, path = self.drawn_map()
        common = {'playerId': second, 'assetId': upper, 'reply': 'map'}
        rect = {'shape': 'rect', 'points': [[0.2, 0.2], [0.6, 0.6]]}
        drawing = self.api(path, {**common, 'op': 'draw', 'objectId': 'box-0001',
                                  'props': {**rect, 'color': 'red', 'opacity': 0.4}})
        self.assertEqual(self.drawings(drawing, upper)['box-0001']['props']['opacity'], 0.4)
        updated = self.api(path, {**common, 'op': 'update', 'objectId': 'box-0001', 'props': {'opacity': 0}})
        self.assertEqual(self.drawings(updated, upper)['box-0001']['props'],
                         {**rect, 'color': 'red', 'opacity': 0, 'locked': False})

        pilot = {**common, 'playerId': first, 'pilot': True, 'objectId': 'fog-00001'}
        self.api(path, {**pilot, 'op': 'draw', 'props': {**rect, 'color': 'fog'}})
        change = {'op': 'update', 'objectId': 'fog-00001', 'props': {'opacity': 0.85}}
        self.assertIn('Pilot Mode to edit fog', self.api_error(path, {**common, **change})['error'])
        self.api(path, {**pilot, **change})
        self.assertIn('has changed', self.api_error(path, {**pilot, **change, 'expect': {'opacity': 0.75}})['error'])
        restored = self.api(path, {**pilot, **change, 'expect': {'opacity': 0.85}, 'props': {'opacity': 0.75}})
        self.assertEqual(self.drawings(restored, upper)['fog-00001']['props'],
                         {**rect, 'color': 'fog', 'opacity': 0.75, 'locked': False})

    def test_moving_a_drawing_carries_its_corners_and_stops_whole_at_the_edge(self):
        save_id, first, second, upper, path = self.drawn_map()
        self.api(path, {'playerId': first, 'assetId': upper, 'op': 'draw', 'objectId': 'box-0001',
                        'props': {'shape': 'polygon', 'points': [[0.2, 0.2], [0.4, 0.2], [0.4, 0.6]], 'color': 'gold'}})
        moved = self.api(path, {'playerId': second, 'assetId': upper, 'op': 'move', 'objectId': 'box-0001',
                                'x': 0.5, 'y': 0.5, 'reply': 'map'})
        drawn = self.drawings(moved, upper)['box-0001']
        self.assertEqual([[round(v, 9) for v in p] for p in drawn['props']['points']], [[0.4, 0.3], [0.6, 0.3], [0.6, 0.7]])
        self.assertEqual((round(drawn['x'], 9), round(drawn['y'], 9)), (0.5, 0.5))
        # Pushed past the parking edge, the whole outline stops there instead of being squeezed.
        pushed = self.api(path, {'playerId': second, 'assetId': upper, 'op': 'move', 'objectId': 'box-0001',
                                 'x': 1.25, 'y': 1.25, 'reply': 'map'})
        drawn = self.drawings(pushed, upper)['box-0001']
        self.assertEqual([[round(v, 9) for v in p] for p in drawn['props']['points']], [[1.05, 0.85], [1.25, 0.85], [1.25, 1.25]])
        self.assertEqual((round(drawn['x'], 9), round(drawn['y'], 9)), (1.15, 1.05))
        # Undo names where it expects the drawing, as it does for tokens.
        back = self.api(path, {'playerId': second, 'assetId': upper, 'op': 'move', 'objectId': 'box-0001', 'x': 0.5, 'y': 0.5,
                               'expect': {'x': drawn['x'], 'y': drawn['y']}, 'reply': 'map'})
        self.assertEqual([[round(v, 9) for v in p] for p in self.drawings(back, upper)['box-0001']['props']['points']],
                         [[0.4, 0.3], [0.6, 0.3], [0.6, 0.7]])

    def test_drawings_are_not_ai_context_and_leave_play_alone(self):
        save_id, first, second, upper, path = self.drawn_map()
        before = self.api(f'/api/saves/{save_id}')
        self.api(path, {'playerId': first, 'assetId': upper, 'op': 'draw', 'objectId': 'fog-00001', 'pilot': True,
                        'props': {'shape': 'rect', 'points': [[0, 0], [1, 1]], 'color': 'fog'}})
        after = self.api(f'/api/saves/{save_id}')
        for key in ('messages', 'players', 'checkpoint'):
            self.assertEqual(after[key], before[key])
        self.assertEqual(after['save']['beat'], before['save']['beat'])
        self.assertEqual(after['save']['updated_at'], before['save']['updated_at'])
        preview = json.dumps(self.api(f'/api/saves/{save_id}/context?playerId={first}&pilot=true'))
        self.assertNotIn('fog-00001', preview)


if __name__ == '__main__':
    unittest.main()
