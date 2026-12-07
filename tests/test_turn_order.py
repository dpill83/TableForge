"""Shared turn order: players type the numbers and press Next; nothing is decided for them."""
import json
import unittest
import uuid
from datetime import datetime, timedelta, timezone

import ai
import server
import table_map
import test_flow
import test_table_map
import turn_order


class TurnOrderTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    cartridge_zip = test_flow.FlowTest.cartridge_zip
    mapped_save = test_table_map.TableMapTest.mapped_save
    reveal = test_table_map.TableMapTest.reveal

    def fight(self):
        self.save_id, self.first, self.second, self.upper, self.lower = self.mapped_save()
        self.api(f'/api/saves/{self.save_id}/start', {'playerId': self.first})
        self.encounter = self.begin()

    def begin(self):
        return self.api(f'/api/saves/{self.save_id}/mode', {'mode': 'combat', 'playerId': self.first})['combat']['id']

    def url(self):
        return f'/api/saves/{self.save_id}/turn-order'

    def body(self, op, player=None, **extra):
        return {'playerId': player or self.first, 'handoffId': self.encounter, 'op': op, **extra}

    def act(self, op, **extra):
        return self.api(self.url(), self.body(op, **extra))['turnOrder']

    def refused(self, op, **extra):
        return self.api_error(self.url(), self.body(op, **extra))['error']

    def add(self, entry_id, name, number=None, **extra):
        return self.act('add', entryId=entry_id, name=name, number=number, **extra)

    def order(self):
        return self.api(f'/api/saves/{self.save_id}')['turnOrder']

    def names(self, order=None):
        return [entry['name'] for entry in (order or self.order())['entries']]

    def forward(self, op='next'):
        order = self.order()
        return self.act(op, **{'from': order['current'], 'round': order['round']})

    def test_a_fight_starts_blank_and_orders_by_the_typed_numbers(self):
        self.fight()
        self.assertEqual(self.order(), {'encounterId': self.encounter, 'entries': [], 'current': None, 'round': 0})
        self.add('entry-goblin', '  Goblin   boss ', 12, color='red')
        self.add('entry-unrolled', 'Wolf')
        self.add('entry-high', 'Shade', 18.5)
        order = self.add('entry-tie', 'Bandit', 12)
        self.assertEqual(self.names(order), ['Shade', 'Goblin boss', 'Bandit', 'Wolf'])
        # A retried add neither duplicates nor overwrites.
        self.assertEqual(self.names(self.add('entry-tie', 'Someone else', 30)), self.names(order))
        self.assertEqual(self.names(self.act('update', entryId='entry-unrolled', number=20)),
                         ['Wolf', 'Shade', 'Goblin boss', 'Bandit'])
        self.assertEqual(self.names(self.act('update', entryId='entry-unrolled', number=None))[-1], 'Wolf')
        # A rename leaves the place alone.
        self.assertEqual(self.names(self.act('update', entryId='entry-goblin', name='Chief')),
                         ['Shade', 'Chief', 'Bandit', 'Wolf'])

        # Ties are settled by the table; a stale second press undoes nothing.
        raised = self.act('raise', entryId='entry-tie', aboveId='entry-goblin')
        self.assertEqual(self.names(raised), ['Shade', 'Bandit', 'Chief', 'Wolf'])
        self.assertEqual(self.names(self.act('raise', entryId='entry-tie', aboveId='entry-goblin')), self.names(raised))
        # Only a tie can be passed.
        self.assertEqual(self.names(self.act('raise', entryId='entry-tie', aboveId='entry-high')), self.names(raised))

    def test_bad_entries_are_refused(self):
        self.fight()
        self.assertIn('Add someone', self.refused('next', **{'from': None, 'round': 0}))
        for number in (True, '12', 1001, -101):
            self.assertIn('Turn numbers', self.refused('add', entryId='entry-bad1', name='Goblin', number=number))
        self.assertIn('name', self.refused('add', entryId='entry-bad1', name='   '))
        self.assertIn('limited', self.refused('add', entryId='entry-bad1', name='x' * 41))
        self.assertIn('color', self.refused('add', entryId='entry-bad1', name='Goblin', color='#fff'))
        self.refused('add', entryId='character-someone', name='Impostor')
        self.assertIn('no longer listed', self.refused('update', entryId='entry-gone', number=1))
        self.assertIn('Unknown', self.refused('roll'))
        self.assertIn('player', self.api_error(self.url(), self.body('party', player='stranger'))['error'])
        for index in range(turn_order.MAX_ENTRIES - 1):
            self.add(f'entry-many{index}', f'Rat {index}')
        # The whole party fits or none of it is added.
        self.assertIn('up to', self.refused('party'))
        self.assertEqual(len(self.order()['entries']), turn_order.MAX_ENTRIES - 1)

    def test_next_and_back_walk_rounds_without_skipping(self):
        self.fight()
        for entry_id, name, number in (('entry-aaaa', 'A', 3), ('entry-bbbb', 'B', 2), ('entry-cccc', 'C', 1)):
            self.add(entry_id, name, number)
        start = {'from': None, 'round': 0}
        self.assertIsNone(self.act('back', **start)['current'])
        order = self.act('next', **start)
        self.assertEqual((order['current'], order['round']), ('entry-aaaa', 1))
        # Two players pressing Next for the same turn advance it once.
        self.assertEqual(self.act('next', player=self.second, **start)['current'], 'entry-aaaa')
        self.assertEqual(self.forward('back')['current'], 'entry-aaaa')
        self.assertEqual(self.forward()['current'], 'entry-bbbb')
        self.forward()
        order = self.forward()
        self.assertEqual((order['current'], order['round']), ('entry-aaaa', 2))
        order = self.forward('back')
        self.assertEqual((order['current'], order['round']), ('entry-cccc', 1))

        # Removing whoever is up passes the turn on, into the next round from the bottom.
        order = self.act('remove', entryId='entry-cccc')
        self.assertEqual((order['current'], order['round']), ('entry-aaaa', 2))
        order = self.act('remove', entryId='entry-aaaa')
        self.assertEqual((order['current'], order['round']), ('entry-bbbb', 2))
        self.assertEqual(self.act('remove', entryId='entry-aaaa')['current'], 'entry-bbbb')
        order = self.act('remove', entryId='entry-bbbb')
        self.assertEqual((order['entries'], order['current'], order['round']), ([], None, 0))

    def test_party_and_map_tokens_join_without_being_listed_twice(self):
        self.fight()
        order = self.act('party')
        self.assertEqual(self.names(order), ['George', 'Ethereal'])
        self.assertEqual(order['entries'][0]['id'], f'character-{self.first}')
        self.assertEqual(len(self.act('party')['entries']), 2)
        self.assertIn('from the player', self.refused('update', entryId=f'character-{self.first}', name='Other'))
        self.assertEqual(self.act('update', entryId=f'character-{self.second}', number=9)['entries'][0]['name'], 'Ethereal')

        link = {'assetId': self.upper, 'tokenId': 'token-0001'}
        self.assertIn('revealed', self.refused('add', entryId='entry-link', name='Goblin', link=link))
        self.reveal(self.save_id, self.first, self.upper)
        table = f'/api/saves/{self.save_id}/table-map'
        self.api(table, {'playerId': self.first, 'assetId': self.upper, 'op': 'create', 'objectId': 'token-0001',
                         'x': 0.5, 'y': 0.5, 'props': {'label': 'Goblin', 'color': 'green'}})
        order = self.add('entry-link', 'Goblin', 15, color='green', link=link)
        self.assertEqual((order['entries'][0]['assetId'], order['entries'][0]['tokenId']), (self.upper, 'token-0001'))
        self.assertEqual(len(self.add('entry-twice', 'Goblin', 15, link=link)['entries']), 3)
        self.assertIn('revealed', self.refused('add', entryId='entry-none', name='Ghost',
                                               link={'assetId': self.upper, 'tokenId': 'token-gone'}))

        # A character token stands for its player, who is already listed.
        for op in ({'op': 'move', 'x': 0.5, 'y': 0.5}, {'op': 'deploy', 'aspect': 1.5}):
            self.api(table, {'playerId': self.first, 'assetId': self.upper, **op})
        token = {'assetId': self.upper, 'tokenId': f'character-{self.first}'}
        self.assertEqual(len(self.add('entry-char', 'x', link=token)['entries']), 3)
        self.act('remove', entryId=f'character-{self.first}')
        order = self.add('entry-char', 'x', 7, link=token)
        added = next(e for e in order['entries'] if e['playerId'] == self.first)
        self.assertEqual((added['id'], added['name'], added['color'], added['tokenId']),
                         (f'character-{self.first}', 'George', 'blue', None))

    def test_a_linked_turn_and_its_token_share_one_name_and_color(self):
        self.fight()
        self.reveal(self.save_id, self.first, self.upper)
        table = f'/api/saves/{self.save_id}/table-map'
        token = {'playerId': self.first, 'assetId': self.upper, 'objectId': 'token-0001'}
        self.api(table, {**token, 'op': 'create', 'x': 0.5, 'y': 0.5, 'props': {'label': 'Thrall', 'color': 'red'}})
        self.add('entry-link', 'Thrall', 12, color='red', link={'assetId': self.upper, 'tokenId': 'token-0001'})
        self.add('entry-free', 'Thrall', 3, color='red')

        def shared():
            marker = next(o for o in self.api(f'/api/saves/{self.save_id}/map')['objects'][self.upper]
                          if o['id'] == 'token-0001')
            listed = [(e['name'], e['color']) for e in self.order()['entries']]
            return (marker['props']['label'], marker['props']['color']), listed

        # Renamed on the map: the linked turn follows, and pages are told to reload it.
        before = self.api(f'/api/saves/{self.save_id}')['save']['updated_at']
        self.api(table, {**token, 'op': 'update', 'props': {'label': 'Thrall boss', 'color': 'purple'}})
        marker, listed = shared()
        self.assertEqual(listed, [('Thrall boss', 'purple'), ('Thrall', 'red')])
        self.assertNotEqual(self.api(f'/api/saves/{self.save_id}')['save']['updated_at'], before)

        # Renamed in the turn order, including back to the first name: the token follows.
        self.act('update', entryId='entry-link', name='Thrall', color='purple')
        marker, listed = shared()
        self.assertEqual((marker, listed[0]), (('Thrall', 'purple'),) * 2)
        # A number alone, or an unlinked turn, leaves the token as it is.
        self.act('update', entryId='entry-link', number=1)
        self.act('update', entryId='entry-free', name='Someone else')
        self.assertEqual(shared()[0], ('Thrall', 'purple'))
        # Copying a token numbers the original; its turn follows and pages are told.
        before = self.api(f'/api/saves/{self.save_id}')['save']['updated_at']
        self.api(table, {'playerId': self.first, 'assetId': self.upper, 'op': 'duplicate',
                         'sourceId': 'token-0001', 'objectId': 'token-0002'})
        self.assertEqual(sorted(self.names()), ['Someone else', 'Thrall 1'])
        self.assertNotEqual(self.api(f'/api/saves/{self.save_id}')['save']['updated_at'], before)
        # A removed token still names its turn.
        self.api(table, {'playerId': self.first, 'assetId': self.upper, 'op': 'remove', 'objectIds': ['token-0001']})
        self.assertIn('Thrall 1', self.names())

    def aged(self, seconds):
        """Backdate the running turn, rather than wait for it to grow old."""
        started = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()
        with server.db() as conn:
            data = json.loads(conn.execute('SELECT data FROM turn_orders WHERE encounter_id=?',
                                           (self.encounter,)).fetchone()['data'])
            data['turnStarted'] = started
            conn.execute('UPDATE turn_orders SET data=? WHERE encounter_id=?', (json.dumps(data), self.encounter))

    def test_the_clock_restarts_only_when_the_turn_passes(self):
        self.fight()
        self.add('entry-aaaa', 'A', 3)
        self.add('entry-bbbb', 'B', 2)
        self.assertNotIn('elapsed', self.order())
        self.assertLess(self.forward()['elapsed'], 5)
        self.aged(100)
        # Editing the list, or a stale second press, leaves the clock running.
        self.assertGreaterEqual(self.add('entry-cccc', 'C', 1)['elapsed'], 100)
        self.assertGreaterEqual(self.act('next', **{'from': None, 'round': 0})['elapsed'], 100)
        self.assertLess(self.forward()['elapsed'], 5)
        self.aged(100)
        self.assertLess(self.forward('back')['elapsed'], 5)
        self.aged(100)
        # Removing whoever is up passes the turn.
        self.assertLess(self.act('remove', entryId='entry-aaaa')['elapsed'], 5)
        self.act('remove', entryId='entry-bbbb')
        self.assertNotIn('elapsed', self.act('remove', entryId='entry-cccc'))

    def fight_aged(self, seconds):
        started = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()
        with server.db() as conn:
            data = json.loads(conn.execute('SELECT data FROM turn_orders WHERE encounter_id=?',
                                           (self.encounter,)).fetchone()['data'])
            data['fightStarted'] = started
            conn.execute('UPDATE turn_orders SET data=? WHERE encounter_id=?', (json.dumps(data), self.encounter))

    def test_the_fight_clock_runs_from_the_first_turn_and_each_fight_starts_fresh(self):
        self.fight()
        self.add('entry-aaaa', 'A', 3)
        self.add('entry-bbbb', 'B', 2)
        self.assertNotIn('fightElapsed', self.order())
        self.assertLess(self.forward()['fightElapsed'], 5)
        self.fight_aged(600)
        # Passing turns restarts the turn clock, never the fight clock.
        moved = self.forward()
        self.assertLess(moved['elapsed'], 5)
        self.assertGreaterEqual(moved['fightElapsed'], 600)
        self.assertLess(self.forward('back')['elapsed'], 5)
        self.assertGreaterEqual(self.order()['fightElapsed'], 600)
        # Emptying the list stops the turn clock; the fight goes on.
        self.act('remove', entryId='entry-aaaa')
        cleared = self.act('remove', entryId='entry-bbbb')
        self.assertNotIn('elapsed', cleared)
        self.assertGreaterEqual(cleared['fightElapsed'], 600)
        # A fight saved before the turn limit was retired no longer shows one.
        with server.db() as conn:
            data = json.loads(conn.execute('SELECT data FROM turn_orders WHERE encounter_id=?',
                                           (self.encounter,)).fetchone()['data'])
            data['limit'] = 90
            conn.execute('UPDATE turn_orders SET data=? WHERE encounter_id=?', (json.dumps(data), self.encounter))
        self.assertNotIn('limit', self.order())
        self.assertIn('Unknown', self.refused('limit', seconds=60))
        report = self.api(f'/api/saves/{self.save_id}/combat-report', {
            'playerId': self.first, 'handoffId': self.encounter, 'action': 'claim',
            'revision': 0, 'editorToken': 'turn-editor'})
        self.api(f'/api/saves/{self.save_id}/combat-outcome', {
            'playerId': self.first, 'handoffId': self.encounter, 'requestId': str(uuid.uuid4()),
            'revision': report['combat']['revision'], 'editorToken': 'turn-editor', 'text': 'They fled.'})
        self.encounter = self.begin()
        self.assertEqual(self.order()['entries'], [])
        self.assertNotIn('fightElapsed', self.order())

    def test_conditions_and_death_follow_the_creature(self):
        self.fight()
        self.reveal(self.save_id, self.first, self.upper)
        self.reveal(self.save_id, self.first, self.lower)
        table = f'/api/saves/{self.save_id}/table-map'

        def on_map(op, asset=None, **extra):
            return self.api(table, {'playerId': self.first, 'assetId': asset or self.upper, 'op': op, **extra})

        def props(object_id, asset=None):
            return next(o for o in self.api(f'/api/saves/{self.save_id}/map')['objects'][asset or self.upper]
                        if o['id'] == object_id)['props']

        def listed(name):
            entry = next(e for e in self.order()['entries'] if e['name'] == name)
            return entry['conditions'], entry['dead']

        on_map('create', objectId='token-0001', x=0.5, y=0.5, props={'label': 'Thrall'})
        self.add('entry-link', 'Thrall', 12, link={'assetId': self.upper, 'tokenId': 'token-0001'})
        self.add('entry-free', 'Shade', 3)
        self.act('party')

        # Marked on the map, shown in the turn order, in the list's own order.
        before = self.api(f'/api/saves/{self.save_id}')['save']['updated_at']
        on_map('update', objectId='token-0001', props={'conditions': ['prone', 'poisoned', 'prone'], 'dead': True})
        self.assertEqual(listed('Thrall'), (['poisoned', 'prone'], True))
        self.assertNotEqual(self.api(f'/api/saves/{self.save_id}')['save']['updated_at'], before)
        # A copy of the token starts unmarked.
        on_map('duplicate', sourceId='token-0001', objectId='token-0002')
        self.assertNotIn('conditions', props('token-0002'))
        self.assertNotIn('dead', props('token-0002'))

        # Marked from the turn order, shown on the map; a typed-in turn keeps its own.
        self.act('status', entryId='entry-link', conditions=['stunned'], dead=False)
        self.assertEqual((props('token-0001')['conditions'], props('token-0001')['dead']), (['stunned'], False))
        self.act('status', entryId='entry-free', conditions=['invisible'])
        self.assertEqual(listed('Shade'), (['invisible'], False))
        for bad in ({'conditions': ['sleepy']}, {'conditions': 'prone'}, {'dead': 'yes'}):
            self.refused('status', entryId='entry-free', **bad)

        # A character is marked before being deployed, and the marks follow from map to map.
        george = f'character-{self.first}'
        self.act('status', entryId=george, conditions=['charmed'])
        for asset in (self.upper, self.lower):
            on_map('move', asset, x=0.5, y=0.5)
            on_map('deploy', asset, aspect=1.5)
            self.assertEqual(props(george, asset)['conditions'], ['charmed'])
        on_map('update', self.lower, objectId=george, props={'conditions': ['unconscious']})
        self.assertEqual(props(george)['conditions'], ['unconscious'])
        self.assertEqual(listed('George'), (['unconscious'], False))
        self.assertIn('from the player', self.api_error(table, {
            'playerId': self.first, 'assetId': self.upper, 'op': 'update', 'objectId': george,
            'props': {'label': 'Other', 'dead': True}})['error'])

        server.initialize()
        self.assertEqual(listed('George'), (['unconscious'], False))
        with server.LOCK, server.db() as conn:
            state = server.snapshot(conn, self.save_id)
            self.assertNotIn('unconscious', json.dumps(ai.build_context(state, server.DATA, purpose='advance')))
        self.api(f'/api/saves/{self.save_id}/delete', {'confirmed': True, 'confirmation': 'DELETE', 'name': 'Our game'})
        with server.LOCK, server.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM character_status').fetchone()[0], 0)

    def test_next_passes_the_dead_but_never_a_character(self):
        self.fight()
        self.add('entry-aaaa', 'A', 30)
        self.add('entry-bbbb', 'B', 20)
        self.act('party')
        self.act('update', entryId=f'character-{self.first}', number=10)
        self.act('remove', entryId=f'character-{self.second}')
        for entry_id in ('entry-aaaa', f'character-{self.first}'):
            self.act('status', entryId=entry_id, dead=True)
        # The first turn goes to the first living creature.
        order = self.forward()
        self.assertEqual((order['current'], order['round']), ('entry-bbbb', 1))
        self.assertEqual(self.forward()['current'], f'character-{self.first}')
        order = self.forward()
        self.assertEqual((order['current'], order['round']), ('entry-bbbb', 2))
        order = self.forward('back')
        self.assertEqual((order['current'], order['round']), (f'character-{self.first}', 1))
        self.forward('back')
        # Nothing living comes before it in the first round.
        self.assertEqual(self.forward('back')['current'], 'entry-bbbb')
        # Dying on your own turn does not move it; removing someone passes over the dead.
        self.assertEqual(self.act('status', entryId='entry-bbbb', dead=True)['current'], 'entry-bbbb')
        self.act('status', entryId='entry-aaaa', dead=False)
        self.add('entry-cccc', 'C', 15)
        self.act('status', entryId='entry-cccc', dead=True)
        order = self.act('remove', entryId='entry-bbbb')
        self.assertEqual((order['current'], order['round']), (f'character-{self.first}', 1))

    def test_the_list_changes_nothing_else_and_ends_with_the_fight(self):
        self.fight()
        before = self.api(f'/api/saves/{self.save_id}')
        self.add('entry-secret', 'Quietfang', 4)
        self.forward()
        after = self.api(f'/api/saves/{self.save_id}')
        for key in ('messages', 'players', 'checkpoint', 'combat', 'tableMap'):
            self.assertEqual(after[key], before[key])
        self.assertEqual(after['save']['beat'], before['save']['beat'])
        self.assertEqual(len(after['events']), len(before['events']))
        # Pages reload when the order changes.
        self.assertNotEqual(after['save']['updated_at'], before['save']['updated_at'])
        with server.LOCK, server.db() as conn:
            state = server.snapshot(conn, self.save_id)
            for purpose in ('advance', 'ask'):
                self.assertNotIn('Quietfang', json.dumps(ai.build_context(state, server.DATA, purpose=purpose)))

        server.initialize()
        # The clocks keep counting across a restart; the rest is unchanged.
        restarted, kept = self.order(), after['turnOrder']
        self.assertGreaterEqual(restarted.pop('elapsed'), kept.pop('elapsed'))
        self.assertGreaterEqual(restarted.pop('fightElapsed'), kept.pop('fightElapsed'))
        self.assertEqual(restarted, kept)
        # It stays while the outcome is being written up.
        report = self.api(f'/api/saves/{self.save_id}/combat-report', {
            'playerId': self.first, 'handoffId': self.encounter, 'action': 'claim',
            'revision': 0, 'editorToken': 'turn-editor'})
        self.add('entry-late', 'Latecomer', 1)
        done = self.api(f'/api/saves/{self.save_id}/combat-outcome', {
            'playerId': self.first, 'handoffId': self.encounter, 'requestId': str(uuid.uuid4()),
            'revision': report['combat']['revision'], 'editorToken': 'turn-editor', 'text': 'They fled.'})
        self.assertIsNone(done['turnOrder'])
        self.assertIn('closed', self.refused('add', entryId='entry-after', name='Too late'))

        # The next fight begins blank, and an old page cannot write to it.
        old, self.encounter = self.encounter, self.begin()
        self.assertEqual(self.order()['entries'], [])
        error = self.api_error(self.url(), {**self.body('party'), 'handoffId': old})['error']
        self.assertIn('no longer current', error)

    def test_deleting_a_game_removes_its_turn_order(self):
        self.fight()
        self.add('entry-gone', 'Goblin')
        self.api(f'/api/saves/{self.save_id}/delete', {'confirmed': True, 'confirmation': 'DELETE', 'name': 'Our game'})
        with server.LOCK, server.db() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM turn_orders').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
