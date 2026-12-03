"""Shared table map: reveal-gated map choice and the objects on each map."""
import json
import unittest

import ai
import backups
import server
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
                         {'assetId': None, 'revision': 0, 'objects': {}, 'tokens': {}})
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

        for bad in ({'x': 1.5, 'y': 0.2}, {'x': -0.1, 'y': 0.2}, {'x': True, 'y': 0.2}, {'x': '0.5', 'y': 0.2}, {'x': 0.5}):
            self.assertIn('inside the map', self.api_error(path, {'playerId': first, 'assetId': upper, 'op': 'move', **bad})['error'])
        self.assertIn('Unknown', self.api_error(path, {'playerId': first, 'assetId': upper, 'op': 'erase'})['error'])

        before = self.api(f'/api/saves/{save_id}')
        moved = self.api(path, {'playerId': first, 'assetId': upper, 'op': 'move', 'x': 0.25, 'y': 0.75})
        self.assertEqual({k: moved['tableMap']['tokens'][upper][k] for k in ('x', 'y', 'movedBy')},
                         {'x': 0.25, 'y': 0.75, 'movedBy': first})
        # Polling clients notice the change; play state is untouched.
        self.assertNotEqual(moved['save']['updated_at'], before['save']['updated_at'])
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


if __name__ == '__main__':
    unittest.main()
