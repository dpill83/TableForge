"""Structured cartridge loot through narrated play and public OOC."""
import base64
import json
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import ai
import narration_stream
import server
import test_flow
import test_public_questions
import treasure


TEST_CARTRIDGE = Path(__file__).resolve().parent.parent / 'test-cartridges' / 'lootforge-two-player-test.zip'
MODULE = '# Weeping Contract fixture\n## Areas\n### Area 2: Hall\nWet pillars.\n### Area 4: Vault\nDust.'


def item(item_id, index, name, description, identified_name, properties, **extra):
    return {'id': item_id, 'roomNumber': 2, 'treasureIndex': index, 'visibleName': name,
            'visibleDescription': description, 'source': 'Published item fixture', 'magical': True,
            'rarity': 'rare', 'consumable': False, 'identifiedName': identified_name,
            'properties': properties, 'requiresAttunement': False, **extra}


DAGGER = item('dagger', 0, 'Brass and steel dagger', 'The handle is narrow.', 'Pick and Pocket',
              'A +1 dagger that helps pick locks and briefly hides an object in a demiplane.')
SPEAR = item('spear', 1, 'Blackthorn spear', 'The spear is made of spiny black bone.',
             'Blackthorn Spear of the Moonless Hunter', 'A +1 spear that can channel the hunter spirit.')
SPEAR['requiresAttunement'] = True
WRAPS = item('wraps', 2, 'Hand wraps', 'The bands fit around your knuckles.', 'Wraps of Unarmed Power +2',
             'Gain +2 to unarmed attack and damage rolls. Choose force or normal damage.')
ARMOR = item('armor', 3, 'Suit of plate', 'Dark steel plates overlap.', 'Armor of Vulnerability',
             'Grants resistance to slashing damage while worn.', secrets=[{
                 'id': 'curse', 'trigger': 'Identify or attunement only', 'revealOn': ['identify', 'attunement'],
                 'description': 'CURSE: vulnerability to other damage.',
             }])
ORDINARY = {'id': 'spear-ordinary', 'roomNumber': 4, 'treasureIndex': 0, 'visibleName': 'Blackthorn spear',
            'visibleDescription': 'A spear with a dark wooden shaft.', 'source': 'Equipment',
            'magical': False, 'valueGp': 1}


def marker(entries, prose='The party checks the gear.\n\nWhat do you do next?', area=2):
    return (prose + '\n\n```tableforge-item-reveals\n' + json.dumps({'reveals': entries})
            + f'\n```\n[Location: Area {area}]')


def reveal(item_id, stage, **extra):
    return {'itemId': item_id, 'stage': stage, **extra}


def whole(quote):
    return {'scope': 'wholeItem', 'quote': quote}


def action(item_id, stage, message, **extra):
    return reveal(item_id, stage, sourceMessageId=message, accessible=True, **extra)


def attempt(minutes, start=0, **extra):
    return {'startMinute': start, 'elapsedMinutes': minutes, 'interrupted': False,
            'contactThroughout': True, 'duringLongRest': False, **extra}


def catalog_item(item_id, name, base, rules, **extra):
    return {'id': item_id, 'name': name, 'concreteBaseForm': base, 'rulesText': rules,
            'rarity': 'Rare', 'category': 'Wondrous Item', 'rewardType': 'permanent',
            'attunement': {'required': False}, 'value': 99999, 'value_raw': '99,999. gp', **extra}


class TreasureFlowTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    cartridge_zip = test_flow.FlowTest.cartridge_zip
    focused_save = test_flow.FlowTest.focused_save
    question = test_public_questions.PublicQuestionsTest.question
    wait = test_public_questions.PublicQuestionsTest.wait

    def test_fresh_two_player_lootforge_cartridge(self):
        sword = catalog_item(23, '+2 Longsword', '+2 longsword', 'Add +2 to attack and damage rolls.', category='Weapon')
        potion = catalog_item(154, 'Potion of Healing', 'Vial of red liquid', 'The drinker regains 2d4 + 2 Hit Points.',
                              rarity='Common', category='Potion', rewardType='consumable')
        curse = 'While attuned, you cannot willingly remove the armor.'
        armor = catalog_item(55, 'Armor of Anchoring', 'Suit of plate', f'Armor Class 18.\nCurse: {curse}',
                             category='Armor', attunement={'required': True, 'prerequisite': 'Spellcaster'},
                             specialRevealConditions='Short Rest identification fails. Identify detects the armor properties. '
                                                     'Only attuning to it reveals the curse.')
        wand = catalog_item(999, 'Wand of Sparks', 'Polished wand', 'It sheds bright light when activated.')
        items = [sword, potion, potion, armor, wand]
        data = {'rooms': [{'roomNumber': 2, 'beat': 'entrance', 'treasure': [item['name'] for item in items]}],
                'treasureItems': items}
        cartridge = self.cartridge_zip({'manifest.json': json.dumps({'format': 'tableforge-adventure',
                                        'formatVersion': 1, 'title': 'Recovered cache', 'resources': {}}),
                                        'module.md': MODULE, 'run-data.json': json.dumps(data)})
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'players': [
            {'name': 'A', 'character': 'Alice'}, {'name': 'B', 'character': 'Bor'}]})
        save_id = save['save']['id']
        path = f'/api/saves/{save_id}'
        alice, bor = [p['id'] for p in save['players']]
        blade, first_vial, second_vial, plate, rod = [f'loot-2-{i}' for i in range(len(items))]

        def send(player, text):
            return self.api(path + '/messages', {'playerId': player, 'text': text})['messages'][-1]['id']

        def ready():
            for player in (alice, bor):
                state = self.api(path + '/ready', {'playerId': player, 'ready': True})
            return state['save']['beat']

        def advance(records, prose, beat=None):
            provider = test_flow.FakeProvider(marker(records, prose))
            with patch('ai.current_provider', return_value=provider):
                return self.api(path + '/advance', {'beat': ready() if beat is None else beat}), provider

        with patch('ai.current_provider', return_value=test_flow.FakeProvider(marker(
                [reveal(item_id, 'seen') for item_id in (blade, first_vial, second_vial, plate, rod)],
                'The shelf is lined with gear.'))):
            sight = self.api(path + '/start', {'playerId': alice})
        # Name-only seen lines go to the Journal, not the transcript.
        self.assertEqual(sight['messages'][-1]['body'], 'The shelf is lined with gear.')
        self.assertEqual([(row['number'], row['status']) for row in sight['lootJournal']],
                         [(1, 'Seen'), (2, 'Seen'), (3, 'Seen'), (4, 'Seen'), (5, 'Seen')])
        self.assertEqual(sight['lootJournal'][1]['details'][0]['text'], 'Vial of red liquid (item 2).')
        touching = send(alice, 'I pick up the sword, the two vials, the plate and the wand and put them in our shared bag.')
        held, _ = advance([action(item_id, 'handled', touching) for item_id in (blade, first_vial, second_vial, plate, rod)],
                          'You stow the finds in the shared bag.')
        self.assertIn('> **longsword (item 1).** It feels magical', held['messages'][-1]['body'])
        self.assertNotIn('attack and damage', held['messages'][-1]['body'])
        with server.db() as conn:
            opening, _, _ = server.adventure_records.batch(conn, save_id)
            server.adventure_records.finish(conn, save_id, opening, 'done')
            _, refs, extract_context = server.adventure_records.batch(conn, save_id)
        # Quoting the item note, markup included, still counts as the tracked line.
        quote = '**Vial of red liquid (item 2).** It feels magical.'
        source = next(item['id'] for item in extract_context['evidence'] if quote in item['text'])
        duplicate = {'source': source, 'quote': quote, 'category': 'loot', 'fields': {'title': 'Vial of red liquid'}}
        self.assertEqual(server.adventure_records.parse_observations(
            json.dumps({'observations': [duplicate]}), refs, extract_context), [])

        attempted = send(alice, 'I take the sword out of the shared bag and hold it through a Short Rest.')
        stop, _ = advance([action(blade, 'identified', attempted, method='shortRest',
                                  attempt=attempt(30, interrupted=True))], 'A falling beam interrupts the rest.')
        self.assertEqual(stop['lootJournal'], held['lootJournal'])

        forbidden_rest = send(bor, 'I focus on the plate through a Short Rest.')
        stop, _ = advance([action(plate, 'identified', forbidden_rest, method='shortRest', attempt=attempt(60),
                                  conditionMet=False, learned='Armor Class 18.', complete=True)],
                          'After an hour the plate still gives up no secrets.')
        self.assertEqual(stop['lootJournal'], held['lootJournal'])

        alice_rest = send(alice, 'I hold the sword through a new Short Rest.')
        bor_rest = send(bor, 'I take out the wand and focus on it during the same Short Rest.')
        results = [action(blade, 'identified', alice_rest, method='shortRest', attempt=attempt(60)),
                   action(rod, 'identified', bor_rest, method='shortRest', attempt=attempt(60))]
        beat = ready()
        # This failure happens after both the message and reveal event have been inserted.
        with patch('ai.current_provider', return_value=test_flow.FakeProvider(marker(results, 'An hour passes.'))), \
             patch('server.adventure_records.enqueue', side_effect=ValueError('Publish failed')):
            self.assertIn('Publish failed', self.api_error(path + '/advance', {'beat': beat})['error'])
        failed = self.api(path)
        self.assertEqual(failed['save']['beat'], beat)
        self.assertEqual(failed['lootJournal'], held['lootJournal'])
        self.assertEqual([m for m in failed['messages'] if m['kind'] == 'ai'],
                         [m for m in stop['messages'] if m['kind'] == 'ai'])
        rested, provider = advance(results + results, 'An uninterrupted hour passes.', beat)
        self.assertEqual({m['messageId'] for m in provider.context['lootContributions']}, {alice_rest, bor_rest})
        self.assertEqual(rested['messages'][-1]['body'].count('Add +2 to attack and damage'), 1)
        self.assertIn('Wand of Sparks', rested['messages'][-1]['body'])
        self.assertIn('already advanced', self.api_error(path + '/advance', {'beat': beat, 'override': True,
                                                                          'playerId': alice})['error'])

        alice_cast = send(alice, 'I spend a spell slot and hold vial 2 to cast Identify using my pearl.')
        bor_cast = send(bor, 'I cast prepared Identify as a ritual with my pearl, holding the plate throughout.')
        identified, _ = advance([
            action(first_vial, 'identified', alice_cast, method='identify', attempt=attempt(1, casting='spell', eligible=True)),
            action(plate, 'identified', bor_cast, method='identify', attempt=attempt(11, casting='ritual', eligible=True),
                   conditionMet=True, learned='Armor Class 18.', complete=True),
        ], 'Alice finishes after one minute. Bor completes the ritual after eleven minutes.')
        self.assertEqual([row['status'] for row in identified['lootJournal']],
                         ['Identified', 'Identified', 'Handled', 'Identified', 'Identified'])
        self.assertEqual(identified['lootJournal'][1]['identifiedName'], 'Potion of Healing')
        self.assertNotIn('identifiedName', identified['lootJournal'][2])
        self.assertIn('Requires attunement (Spellcaster)', identified['messages'][-1]['body'])
        detail = next(r['identification'] for r, _ in treasure.history(identified['events'])
                      if r['itemId'] == first_vial and r['key'] == 'identified')
        self.assertEqual((detail['tableValueGp'], detail['resaleValueGp']), (40, 20))
        self.assertNotIn('99999', str(identified['lootJournal']))
        self.assertNotIn('99,999', str(identified['lootJournal']))
        self.assertNotIn('99999', str(identified['events']))

        ooc = test_flow.FakeProvider('Use the properties the party has learned so far.')
        board = identified['save']['beat']
        with patch('ai.current_provider', return_value=ooc):
            self.question(save_id, bor, 'Does the armor have anything hidden? What is in the other vial?')
            self.wait(save_id)
        system = ai.chat_messages(ooc.context)[0]['content']
        self.assertNotIn(curse, system)
        self.assertNotIn('Only attuning', system)
        self.assertEqual(self.api(path)['save']['beat'], board)
        self.assertEqual(ooc.context['knownLoot'][2]['status'], 'Handled')
        self.assertNotIn('Potion of Healing', str(ooc.context['knownLoot'][2]))

        drink = send(bor, 'I drink vial 3 from the shared bag.')
        drank, _ = advance([action(second_vial, 'consumed', drink, observation='Your wounds begin closing. Recover 2d4 + 2 Hit Points.')],
                           'Bor drinks the second dose.')
        self.assertEqual(drank['lootJournal'][2]['status'], 'Consumed')
        self.assertIn('Your wounds begin closing', drank['messages'][-1]['body'])
        self.assertNotIn('Potion of Healing', drank['messages'][-1]['body'])
        send(alice, 'Can I take the other vial out of the bag and identify it?')
        queried = ai.build_context(self.api(path), self.path)
        self.assertNotIn(second_vial, {item['id'] for item in queried['treasureItems']})
        self.assertIn('consumed', queried['learnedLoot'][second_vial])
        server.initialize()
        self.assertEqual(drank['lootJournal'], self.api(path)['lootJournal'])

    def test_party_inventory_withholds_adventure_loot(self):
        sid, player = self.focused_save(MODULE, {'rooms': [
            {'roomNumber': 2, 'beat': 'entrance', 'treasure': [DAGGER['identifiedName']]}],
            'treasureItems': [DAGGER]})
        raw = {'metadata': {'source': 'D&D Beyond Party Inventory', 'exportedAt': '2026-12-15T23:15:22Z'},
               'items': [{'name': DAGGER['identifiedName']}, {'name': 'Mystery', 'description': DAGGER['properties']},
                         {'name': 'Rope'}]}
        result = self.api(f'/api/saves/{sid}/party-inventory',
                          dict(playerId=player, op='save', export=raw, share=True))
        self.assertEqual([x['name'] for x in result['inventory']['items']], ['Rope'])

    def test_narration_reveals_only_covered_stages_and_ooc_remembers(self):
        save_id, player = self.focused_save(MODULE, {'rooms': [
            {'roomNumber': 2, 'beat': 'entrance', 'treasure': [i['identifiedName'] for i in (DAGGER, SPEAR, WRAPS, ARMOR)]},
            {'roomNumber': 4, 'treasure': ['Blackthorn spear']},
        ], 'treasureItems': [DAGGER, SPEAR, WRAPS, ARMOR, ORDINARY]})
        path = f'/api/saves/{save_id}'
        self.api(path + '/location', {'playerId': player, 'location': 2})
        self.assertIn('Enable Pilot Mode', self.api_error(path + '/context')['error'])
        preview = self.api(path + f'/context?pilot=true&playerId={player}')
        self.assertIn('demiplane', preview['messages'][0]['content'])
        self.assertNotIn('dark wooden shaft', preview['messages'][0]['content'])

        def advance(records, contribution, prose=None):
            sent = self.api(path + '/messages', {'playerId': player, 'text': contribution})
            records = [{**record, 'sourceMessageId': sent['messages'][-1]['id'], 'accessible': True}
                       for record in records]
            reply = marker(records, prose) if prose else marker(records)
            with patch('ai.current_provider', return_value=test_flow.FakeProvider(reply)):
                return self.api(path + '/advance', {'playerId': player, 'override': True})

        records = [reveal(name, 'seen') for name in ('dagger', 'spear', 'wraps', 'armor', 'spear-ordinary')]
        records += [reveal('dagger', 'handled'), reveal('dagger', 'identified', method='examine')]
        first = advance(records, 'I inspect the dagger and look over the loot.')
        prose = first['messages'][-1]['body']
        self.assertIn('Brass and steel dagger', prose)
        self.assertIn('It feels magical', prose)
        self.assertIn('Short Rest', prose)
        self.assertLess(prose.index('It feels magical'), prose.index('What do you do next?'))
        for concealed in ('demiplane', '2,000 gp', 'tableforge-item-reveals', 'dark wooden shaft', 'CURSE'):
            self.assertNotIn(concealed, prose)

        ooc = test_flow.FakeProvider('It is a brass and steel dagger that feels magical.')
        with patch('ai.current_provider', return_value=ooc):
            self.question(save_id, player, 'What does this dagger do?')
            self.wait(save_id)
        request = ai.chat_messages(ooc.context)[0]['content']
        self.assertIn('It feels magical', request)
        self.assertNotIn('demiplane', request)
        self.assertNotIn('2,000 gp', request)
        self.assertEqual(self.api(path)['save']['beat'], first['save']['beat'])

        identification = reveal('dagger', 'identified', method='shortRest', attempt=attempt(60))
        with patch('ai.current_provider', return_value=test_flow.FakeProvider('Narration\n```tableforge-item-reveals\n{')):
            self.assertIn('unfinished loot', self.api_error(path + '/advance', {'playerId': player, 'override': True})['error'])
        after = advance([identification, identification], 'I take a Short Rest holding the dagger to identify it.',
                        'You finish the Short Rest.')
        self.assertEqual(after['messages'][-1]['body'].count('demiplane'), 1)
        self.assertIn('2,000 gp. Sale value 1,000 gp', after['messages'][-1]['body'])
        self.assertNotIn('CURSE', after['messages'][-1]['body'])
        self.assertEqual(len([e for e in self.api(path)['events'] if e['kind'] == treasure.EVENT]), 2)
        with server.db() as conn:
            conn.execute('INSERT INTO summaries (save_id,through_message_id,body,created_at) VALUES (?,?,?,?)',
                         (save_id, after['messages'][-1]['id'], 'Generic recap without item details.', server.utc()))
        server.initialize()
        reloaded = self.api(path)
        self.assertIn('demiplane', str(treasure.public_context(reloaded['events'])))
        context = ai.build_context(reloaded, self.path)
        self.assertIn('demiplane', str(context['learnedLoot']))

    def test_combat_aftermath_publishes_only_one_discovery(self):
        save_id, player = self.focused_save(MODULE, {'rooms': [
            {'roomNumber': 2, 'beat': 'entrance', 'treasure': ['Pick and Pocket']},
        ], 'treasureItems': [DAGGER]})
        path = f'/api/saves/{save_id}'
        self.api(path + '/location', {'playerId': player, 'location': 2})
        fighting = self.api(path + '/mode', {'mode': 'combat', 'playerId': player})
        claim = self.api(path + '/combat-report', {'action': 'claim', 'playerId': player,
            'handoffId': fighting['combat']['id'], 'revision': 0, 'editorToken': 'loot-aftermath'})
        payload = {'text': 'We defeated the thralls.', 'playerId': player,
                   'handoffId': fighting['combat']['id'], 'revision': claim['combat']['revision'],
                   'editorToken': 'loot-aftermath', 'requestId': str(uuid.uuid4())}
        aftermath = test_flow.FakeProvider(marker([reveal('dagger', 'seen')], 'The room falls quiet.'))
        with patch('ai.current_provider', return_value=aftermath):
            first = self.api(path + '/combat-outcome', payload)
            again = self.api(path + '/combat-outcome', payload)
        self.assertEqual(first['save']['mode'], 'normal')
        self.assertIn('Brass and steel dagger', first['messages'][-1]['body'])
        self.assertEqual(first['messages'], again['messages'])
        self.assertEqual(len([e for e in again['events'] if e['kind'] == treasure.EVENT]), 1)

    def test_pilot_diagnostics_trace_one_narration(self):
        save_id, player = self.focused_save(MODULE, {'rooms': [{'roomNumber': 4, 'treasure': ['Blackthorn spear']}],
                                                     'treasureItems': [ORDINARY]})
        path = f'/api/saves/{save_id}'
        self.api(path + '/location', {'playerId': player, 'location': 4})
        sent = self.api(path + '/messages', {'playerId': player, 'text': 'I pick up the spear.'})['messages'][-1]['id']
        broken = 'Narration\n```tableforge-item-reveals\n{'
        with patch('ai.current_provider', return_value=test_flow.FakeProvider(broken)):
            self.api_error(path + '/advance', {'playerId': player, 'override': True})
        reply = marker([reveal('spear-ordinary', 'seen'), action('spear-ordinary', 'handled', sent, taken=True),
                        action('spear-ordinary', 'identified', sent, method='examine')], area=4)
        with patch('ai.current_provider', return_value=test_flow.FakeProvider(reply)):
            played = self.api(path + '/advance', {'playerId': player, 'override': True})
        message = played['messages'][-1]
        # One pickup, one transcript line.
        self.assertEqual(message['body'].count('Blackthorn spear'), 1, message['body'])
        query = f'{path}/messages/{message["id"]}/diagnostics?playerId={player}'
        self.assertIn('Enable Pilot Mode', self.api_error(query)['error'])
        trace = self.api(query + '&pilot=true')
        self.assertEqual(trace['request']['responseText'], reply)
        self.assertEqual([r['key'] for r in trace['itemRecords']], ['seen', 'handled', 'taken'])
        self.assertEqual(len(trace['addedLines']), 1)
        # The trace keeps the plain line; the message shows it as a quoted item note.
        self.assertIn(trace['addedLines'][0].replace('Blackthorn spear. ', '> **Blackthorn spear.** ', 1),
                      message['body'])
        self.assertEqual([r['reason'] for r in trace['refusedRecords']], ['ordinary gear needs no identification'])
        self.assertEqual(len(trace['failedAttempts']), 1)
        self.assertEqual(trace['failedAttempts'][0]['responseText'], broken)
        self.assertIn('not found', self.api_error(f'{path}/messages/{sent}/diagnostics?playerId={player}&pilot=true')['error'])

    def test_mundane_consumable_and_streaming_boundaries(self):
        self.assertEqual(treasure.price_text({**DAGGER, 'consumable': True}), 'Table value 1,000 gp. Sale value 500 gp.')
        history = [{'kind': treasure.EVENT, 'body': json.dumps({'reveals': [
            {'itemId': 'spear-ordinary', 'key': 'seen', 'text': ORDINARY['visibleDescription']},
        ]})}]
        results = treasure.resolve([action('spear-ordinary', 'handled', 1)], {'spear-ordinary': ORDINARY},
                                   history, {4}, {1: 'player'})
        self.assertIn('ordinary gear', results[0]['text'])
        self.assertIn('Sale value 0.5 gp', results[0]['text'])
        # Resale rounds down to a whole copper piece.
        self.assertEqual(treasure.price_text({**ORDINARY, 'valueGp': 0.25}),
                         'Table value 0.25 gp. Sale value 0.12 gp.')
        self.assertEqual(narration_stream.preview_text('Narration\n```tableforge-item'), 'Narration')
        self.assertEqual(narration_stream.preview_text('Narration\n```tableforge-item-reveals\n{'), 'Narration')

    def test_only_one_item_per_short_rest_and_curse_has_its_own_trigger(self):
        records = [reveal('armor', 'seen'), action('armor', 'handled', 1), reveal('dagger', 'seen'),
                   action('dagger', 'handled', 1), action('armor', 'identified', 1, method='shortRest', attempt=attempt(60)),
                   action('armor', 'secret', 1, secretId='curse', method='shortRest', triggerMet=True),
                   action('dagger', 'identified', 1, method='shortRest', attempt=attempt(60, start=30))]
        items = {'armor': ARMOR, 'dagger': DAGGER}
        results = treasure.resolve(records, items, [], {2}, {1: 'player'})
        self.assertEqual([r['itemId'] for r in results if r['key'] == 'identified'], ['armor'])
        self.assertFalse(any('CURSE' in r['text'] for r in results))
        history = [{'kind': treasure.EVENT, 'body': json.dumps({'reveals': results})}]
        results = treasure.resolve([action('armor', 'identified', 2, method='identify',
                                           attempt=attempt(1, casting='spell', eligible=True)),
                                    action('armor', 'secret', 2, secretId='curse', method='identify', triggerMet=True)],
                                   items, history, {2}, {2: 'player'})
        self.assertEqual([r['key'] for r in results], ['secret-curse'])

    def test_round_trip_pickup_publishes_before_short_rest_in_return_area(self):
        module = """# A round trip
## Areas
### Area 1: Bread Tables *(entrance)*
A bag of fish-shaped gummies sits on the table.
### Area 7: Pillared Hall
There is space to rest here.
"""
        gummies = item('gummies', 0, 'Bag of fish-shaped gummies', 'A small cloth bag.', 'Swimming Sweets',
                       'Eating one gives you a swimming speed for 1 hour.', roomNumber=1)
        run_data = {'rooms': [
            {'roomNumber': 1, 'beat': 'entrance', 'connectsTo': [7], 'treasure': ['Swimming Sweets']},
            {'roomNumber': 7, 'connectsTo': [1]},
        ], 'treasureItems': [gummies]}
        cartridge = self.cartridge_zip({
            'manifest.json': json.dumps({'format': 'tableforge-adventure', 'formatVersion': 1,
                                         'title': 'A round trip', 'resources': {}}),
            'module.md': module, 'run-data.json': json.dumps(run_data),
        })
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'players': [
            {'name': 'Dani', 'character': 'Sharghruuk'}, {'name': 'Dan', 'character': 'Caravaggio'},
        ]})
        path = f"/api/saves/{save['save']['id']}"
        shar, cara = [player['id'] for player in save['players']]

        def send(player, text):
            return self.api(path + '/messages', {'playerId': player, 'text': text})['messages'][-1]['id']

        def advance(records, prose):
            for player in (shar, cara):
                state = self.api(path + '/ready', {'playerId': player, 'ready': True})
            with patch('ai.current_provider', return_value=test_flow.FakeProvider(marker(records, prose, 7))):
                return self.api(path + '/advance', {'beat': state['save']['beat']})

        with patch('ai.current_provider', return_value=test_flow.FakeProvider(marker(
                [reveal('gummies', 'seen')], 'The bag of fish-shaped gummies sits on the table.', 1))):
            self.api(path + '/start', {'playerId': shar})
        examine = send(shar, 'I examine the bag and take two of the gummies, then head to the pillared hall.')
        moved = advance([action('gummies', 'handled', examine, pickupIntent={
            'scope': 'contentsOnly', 'quote': 'take two of the gummies'})],
                        'Sharghruuk takes two gummies and leaves the bag on the table. Both enter the hall.')
        self.assertEqual(moved['save']['location'], 7)
        self.assertEqual(moved['lootJournal'][0]['status'], 'Handled')
        self.assertNotIn('gummies', treasure.recorded(moved['events'])[3])

        message = send(shar, 'I go back to Area 1 to get the bag of gummies, then return to the hall.')
        returned = advance([action('gummies', 'taken', message, roomNumber=1,
                                   pickupIntent=whole('get the bag of gummies'))],
                           'Sharghruuk retrieves the bag and returns to Caravaggio in the pillared hall.')
        self.assertEqual(returned['save']['location'], 7)
        self.assertIn('Carried by the party', returned['messages'][-1]['body'])
        takes = [r for r, _ in treasure.history(returned['events']) if r['key'] == 'taken']
        self.assertEqual([(r['itemId'], r['by']) for r in takes], [('gummies', shar)])

        rest = send(cara, 'I take the bag from Sharghruuk and study the gummies during a Short Rest.')
        identified = advance([action('gummies', 'identified', rest, method='shortRest', attempt=attempt(60))],
                             'An hour passes as Caravaggio studies the sweets.')
        self.assertEqual(identified['save']['location'], 7)
        self.assertEqual(identified['lootJournal'][0]['status'], 'Identified')
        self.assertEqual(identified['lootJournal'][0]['identifiedName'], 'Swimming Sweets')
        self.assertIn('swimming speed for 1 hour', identified['messages'][-1]['body'])
        self.assertIn((cara, rest), treasure.recorded(identified['events'])[1])
        self.assertEqual(identified['lootJournal'], self.api(path)['lootJournal'])

    def test_intermediate_room_number_only_authorizes_a_pickup_at_the_items_location(self):
        items = {'dagger': DAGGER}
        seen = treasure.resolve([reveal('dagger', 'seen')], items, [], {2}, {})
        history = [{'kind': treasure.EVENT, 'body': json.dumps({'reveals': seen})}]
        intent = whole('grab the brass dagger')
        said = {5: 'I go back to Area 2, grab the brass dagger, and come back.'}
        for record, texts in (
            (action('dagger', 'handled', 5, pickupIntent=intent, taken=True), said),
            (action('dagger', 'handled', 5, pickupIntent=intent, taken=True, roomNumber=3), said),
            (action('dagger', 'handled', 6, pickupIntent=intent, taken=True, roomNumber=2), said),
            (action('dagger', 'handled', 5, pickupIntent=intent, roomNumber=2), said),
            (action('dagger', 'handled', 5, pickupIntent=intent, taken=True, roomNumber=2), {5: 'I head back to the hall.'}),
        ):
            with self.subTest(record=record, texts=texts):
                refused = []
                self.assertEqual(treasure.resolve([record], items, history, {7}, {5: 'shar'},
                                                  rejected=refused, texts=texts), [])
                self.assertEqual(len(refused), 1)

        pickup = action('dagger', 'handled', 5, pickupIntent=intent, taken=True, roomNumber=2)
        result = treasure.resolve([pickup], items, history, {7}, {5: 'shar'}, texts=said)
        self.assertEqual([entry['key'] for entry in result], ['handled', 'taken'])

    def test_intermediate_room_pickup_cannot_take_container_when_only_contents_are_declared(self):
        items = {'gummies': {**GUMMIES, 'catalogId': 'gummies'}}
        seen = treasure.resolve([reveal('gummies', 'seen')], items, [], {2}, {})
        self.assertEqual(seen[0]['number'], 1)
        history = [{'kind': treasure.EVENT, 'body': json.dumps({'reveals': seen})}]
        handled = treasure.resolve([action('gummies', 'handled', 4)], items, history, {2}, {4: 'shar'})
        handled_history = history + [{'kind': treasure.EVENT, 'body': json.dumps({'reveals': handled})}]
        for record, prior in ((action('gummies', 'handled', 5, taken=True, roomNumber=2), history),
                              (action('gummies', 'taken', 5, roomNumber=2), handled_history)):
            partial = dict(record, pickupIntent={'scope': 'contentsOnly', 'quote': 'take two gummies'})
            self.assertEqual(treasure.resolve([partial], items, prior, {2}, {5: 'shar'},
                                              texts={5: 'I take two gummies.'}), [])
            for intent in (None, [], {}, {'scope': 'wholeItem'}, whole(42), whole(''),
                           whole('grab the bag'), whole('the bag'), {'scope': 'contentsOnly', 'quote': 'take the bag'},
                           {'scope': 'other', 'quote': 'take the bag'}):
                with self.subTest(intent=intent, record=record):
                    invalid = dict(record, pickupIntent=intent) if intent is not None else record
                    self.assertEqual(treasure.resolve([invalid], items, prior, {7}, {5: 'shar'},
                                                      texts={5: 'I take the bag.'}), [])
            for declaration in ("don't take the bag", 'take the bag straps', 'take the bagel',
                                "I won't take the bag", 'Can I take the bag?',
                                'If I take the bag, will they notice?', 'take the bag (item 2)',
                                'I do not ever take the bag.', "I don't actually take the bag.",
                                'I do not intend to take the bag.', "I'm not going to take the bag.",
                                'I promise not to take the bag.',
                                'I might take the bag.', 'I could take the bag.', 'Maybe I take the bag.',
                                'If the others agree, I take the bag.',
                                'I take the bag, if the others agree.', 'I take the bag if the others agree.',
                                'I take the bag and put it back.', 'I take the bag and put it back on the table.',
                                'I take the bag and put back the bag, then head back.',
                                'I take the bag then set the bag down.', 'I take the bag and leave it behind.',
                                'I take the bag (item 1), then take the bag and put it back.',
                                'I take the bag, put the dagger in the chest and put the bag back.',
                                'I take the bag and put the dagger and the bag back.',
                                'I take the bag, put it back on the table and put the dagger in my pack.',
                                'I take the bag and set it back down on the table.',
                                'I take the bag, set the dagger down, then leave the bag behind.',
                                'I take the bag and put back the dagger and the bag.',
                                'I take the bag and put back the dagger, the spear, and the bag.',
                                'I take the bag and put the dagger, the spear, and the bag back.',
                                'I take the bag and put it in my backpack then leave it behind.',
                                'I take the bag and put it in my backpack and leave it behind.',
                                'I take the bag and put back the bag in my backpack, then leave it behind.',
                                'I take the bag and set down the bag in our pack, then leave it behind.',
                                'I take the bag and place it back in my backpack, then leave it behind.',
                                'I take the bag and set it back into our pack, then leave it behind.',
                                'I take the bag and I carefully put it back.',
                                'I take the bag and carefully place it back on the table.',
                                'I take the bag and I set it back down in our pack, then I leave it behind.',
                                'Instead of taking the bag, I leave it behind.',
                                'I take the bag, do not put it back, but leave it behind.',
                                'I take the bag and put it back inside our shared bag, then leave it behind.',
                                'I take the bag and put it back in my pouch, then leave it behind.',
                                'I take the bag and put it back in the pouch on the table.',
                                'I take the bag and put it back on my shoulder, then leave it behind.',
                                'I take the bag and set it down on my table.',
                                'I take the bag and put it on the table, then return to the hall.',
                                'I take the bag and place it in the chest.',
                                'I take the bag and leave it in Area 2.',
                                'I take the bag and drop it.', 'I take the bag and drop it on the floor.',
                                'I take the bag and drop the dagger and the bag.',
                                'I take the bag and drop the spear, the dagger, and the bag.',
                                'I take the bag and carry it with me, then put it down on the table.',
                                'I take the bag and bring it back, then leave it behind.',
                                'I take the bag and carry it along with me, then set it down.',
                                'I take the bag and bring it back again, then drop it.',
                                'I take the bag. I will put it back.',
                                'I take the bag, might put it back, then leave it behind.',
                                'I take the bag, put it back, then get the bag again.'):
                self.assertEqual(treasure.resolve([dict(record, pickupIntent=whole('take the bag'))],
                                                  items, prior, {7}, {5: 'shar'}, texts={5: declaration}), [])
            for declaration, quote in (
                ('I do not ever get the bag.', 'get the bag'),
                ('I do not take the bag or get the bag back.', 'get the bag back'),
                ('I might take the dagger or get the bag.', 'get the bag'),
                ('I take two gummies and the bag, if the others agree.', 'take two gummies and the bag'),
                ('I take the bag and the dagger, if the others agree.', 'take the bag and the dagger'),
                ('I take the dagger and the bag, then put it back on the table.', 'take the dagger and the bag'),
                ('I take the bag and the dagger, then put them back.', 'take the bag and the dagger'),
                ('I take the dagger and the bag, then put both back.', 'take the dagger and the bag'),
                ('I take the bag, the dagger, and the spear, then leave all of them behind.',
                 'take the bag, the dagger, and the spear'),
            ):
                self.assertEqual(treasure.resolve([dict(record, pickupIntent=whole(quote))],
                                                  items, prior, {7}, {5: 'shar'}, texts={5: declaration}), [])
            result = treasure.resolve([dict(record, pickupIntent=whole('get the bag again'))],
                                      items, prior, {7}, {5: 'shar'},
                                      texts={5: 'I take the bag, put it back, then get the bag again.'})
            self.assertEqual(result[-1]['key'], 'taken')
            for declaration in ('I do not take the bag or grab the dagger, but get the bag.',
                                'I do not take the dagger, but smile and get the bag.',
                                'I do not take the dagger, then look around and get the bag.',
                                'I might take the dagger, however I smile and get the bag.'):
                result = treasure.resolve([dict(record, pickupIntent=whole('get the bag'))],
                                          items, prior, {7}, {5: 'shar'}, texts={5: declaration})
                self.assertEqual(result[-1]['key'], 'taken')
            for declaration in ('take a dozen gummies', 'take the gummies', 'take two of the gummies', 'take 2 gummies', 'grab some of the gummies',
                                'take two of the gummies in the bag', 'take two gummies, then pocket item 2',
                                'take two gummies and leave the bag', 'take two gummies and the bag stays behind',
                                'grab two gummies before leaving the bag', 'return after taking two gummies',
                                "take two gummies and don't take the bag", 'take two gummies and do not pocket the bag',
                                'take two gummies and don’t take the bag', 'take two gummies without taking the bag',
                                'take two gummies but leave the bag', 'take only two gummies', 'take just two gummies',
                                'take a gummy', 'take the dagger and two gummies', 'take two from the bag',
                                'take a handful out of item 1', 'take two gummies and put the bag back',
                                'take two gummies and put the bag in the chest',
                                'take two gummies and leave the dagger and the bag',
                                'take the paper bag (item 2)'):
                with self.subTest(record=record, declaration=declaration):
                    refused = []
                    result = treasure.resolve([dict(record, pickupIntent=whole(declaration))],
                                              items, prior, {7}, {5: 'shar'},
                                              rejected=refused, texts={5: f'I go back to Area 2 to {declaration}.'})
                    self.assertEqual(result, [])
                    self.assertEqual(len(refused), 1)
            for declaration in ('pick up the bag of gummies', 'take two gummies and then pocket the bag',
                                'take two gummies, then pick the bag up and return',
                                'take two gummies, then scoop the bag up', 'take two gummies, then pocket item 1',
                                'take two gummies and the bag, then return', 'take two gummies and item 1',
                                'take two gummies and the dagger and the paper bag',
                                'take two gummies, the dagger, and the bag',
                                'take two gummies before picking up the bag',
                                'take two gummies before picking the bag up',
                                'take two gummies before pocketing item 1',
                                'take two gummies before carrying the bag back',
                                'take two gummies then retrieved the paper bag', 'take a bag of gummies',
                                'take two from the bag and then pocket the bag', 'take just two gummies and the bag',
                                'take the whole bag', 'take the entire paper bag with me',
                                'pick up the bag (item 1)', 'put the bag into my backpack',
                                'get the bag and return', 'get item 1 and return', 'return after getting the bag',
                                'take the bag and do not put it back', 'take the bag and put it back into my backpack',
                                'take the bag and put it back into the shared bag',
                                'take the bag and place it back in my backpack, then return to the hall',
                                'take the bag and I carefully place it back in my backpack',
                                'take the bag and set it down into our pack',
                                'take the bag and set it back down in our pack, then return to the hall',
                                'take the bag and place it back in our shared backpack',
                                'take the bag and put it back inside my backpack, then return to the hall',
                                'take the bag and put it back in my pouch',
                                'take the bag and place it back in our saddlebags',
                                'take the bag and put it back on my shoulder',
                                'take the bag and put it on my shoulder',
                                'take the bag and place it in my pouch',
                                'take the bag and drop it into our pack',
                                'take the bag and drop the dagger and the spear',
                                'take the bag and drop the dagger and the bag into our pack',
                                'take the bag and carry it with me, then put the dagger down on the table',
                                'take the bag and carry the dagger with me, then put it down on the table',
                                'take the bag and place it back under my arm',
                                'put the bag over my shoulder', 'put the bag back in my hand',
                                'place the bag in my leather satchel', 'put the bag in our haversack',
                                'put the bag inside my backpack', 'place the bag within our pack',
                                'take the bag and put back the dagger and the bag in my backpack',
                                'take the bag and place back the bag in my backpack',
                                'place the bag in my backpack', 'set the bag in our pack',
                                'set the bag back down into our pack',
                                'take the bag then get the dagger and put it back',
                                'take the bag and the dagger, then put it back on the table',
                                'take the bag, the spear, and the dagger then put it back',
                                'take the bag, then get the dagger and the spear and put them back',
                                'take the bag and the dagger, then put them back in our pack',
                                'take the bag and set the dagger down, then leave it behind',
                                'take the bag and place the dagger on the table, then put it back',
                                'take the bag, place the dagger back into my backpack, then leave it behind',
                                'take the bag, put it back, then get the bag again'):
                with self.subTest(record=record, declaration=declaration):
                    result = treasure.resolve([dict(record, pickupIntent=whole(declaration))],
                                              items, prior, {7}, {5: 'shar'},
                                              texts={5: f'I go back to Area 2 to {declaration}.'})
                    self.assertEqual(result[-1]['key'], 'taken')
            for declaration in ('I not only take the bag but also grab the dagger.',
                                'I do not just take the bag but also grab the dagger.',
                                'I take the bag. I promise not to put it back.',
                                'I take the bag. I promise not ever to put it back.',
                                'I take the bag. Instead of putting it back, I bring it with me.',
                                'I take the bag. Rather than placing it back, I carry it with me.',
                                'I take the bag. I put it back on the table if the others object.',
                                'I take the bag. I put back the bag on the table, unless the others agree.',
                                'I take the bag and do not put it back or leave it behind.',
                                'I take the bag and neither put it back nor leave it behind.',
                                'I take the bag and do not put it back on the table or leave it behind.',
                                'I take the bag. I might put it back later.',
                                'I take the bag. I may put it back later.',
                                'I take the bag. I could put it back.',
                                'I take the bag. Maybe I set it down.',
                                'I take the bag. I consider putting it back.',
                                'I take the bag. I might put it back or leave it behind.',
                                'I take the bag. I might put it back and leave it behind.'):
                result = treasure.resolve([dict(record, pickupIntent=whole('take the bag'))],
                                          items, prior, {7}, {5: 'shar'}, texts={5: declaration})
                self.assertEqual(result[-1]['key'], 'taken')

    def test_same_character_can_identify_items_during_successive_rests_in_one_beat(self):
        save_id, player = self.focused_save(MODULE, {'rooms': [
            {'roomNumber': 2, 'treasure': ['Pick and Pocket', 'Blackthorn Spear']},
        ], 'treasureItems': [DAGGER, SPEAR]})
        path = f'/api/saves/{save_id}'
        self.api(path + '/location', {'playerId': player, 'location': 2})
        sent = self.api(path + '/messages', {'playerId': player, 'text':
            'I take the dagger and spear. I study the dagger for one Short Rest and the spear for the next.'})
        message = sent['messages'][-1]['id']
        ready = self.api(path + '/ready', {'playerId': player, 'ready': True})
        beat = ready['save']['beat']
        records = [reveal('dagger', 'seen'), action('dagger', 'handled', message),
                   reveal('spear', 'seen'), action('spear', 'handled', message),
                   action('dagger', 'identified', message, method='shortRest', attempt=attempt(60, start=60)),
                   action('spear', 'identified', message, method='shortRest', attempt=attempt(60, start=120))]
        prose = 'After the two rests, you recognize Pick and Pocket and the Blackthorn Spear of the Moonless Hunter.'
        with patch('ai.current_provider', return_value=test_flow.FakeProvider(marker(records, prose))):
            played = self.api(path + '/advance', {'beat': beat})
        self.assertEqual(played['save']['beat'], beat + 1)
        self.assertEqual([entry['status'] for entry in played['lootJournal']], ['Identified', 'Identified'])
        self.assertIn('Pick and Pocket', played['messages'][-1]['body'])
        self.assertIn('Blackthorn Spear of the Moonless Hunter', played['messages'][-1]['body'])

    def test_attempts_need_current_ic_access_contact_and_the_correct_time(self):
        setup = [reveal('armor', 'seen'), action('armor', 'handled', 1),
                 reveal('dagger', 'seen'), action('dagger', 'handled', 1)]
        items = {'armor': ARMOR, 'dagger': DAGGER}
        found = treasure.resolve(setup, items, [], {2}, {1: 'player'})
        history = [{'kind': treasure.EVENT, 'body': json.dumps({'reveals': found})}]
        short = action('armor', 'identified', 2, method='shortRest', attempt=attempt(60))
        spell = action('armor', 'identified', 2, method='identify', attempt=attempt(1, casting='spell', eligible=True))
        for record, reason in (
            ({**short, 'sourceMessageId': 1}, 'no current IC contribution'),
            ({**short, 'accessible': False}, 'does not confirm access'),
            ({**short, 'attempt': attempt(60, duringLongRest=True)}, 'duringLongRest:false'),
            ({**short, 'attempt': attempt(59)}, 'at least 60 minutes'),
            ({**short, 'attempt': attempt(60, contactThroughout=False)}, 'contact throughout'),
            ({**spell, 'attempt': attempt(10, casting='ritual', eligible=True)}, 'exactly 11 minutes'),
            ({**spell, 'attempt': attempt(2, casting='spell', eligible=True)}, 'exactly 1 minute'),
            ({**spell, 'attempt': attempt(11, casting='ritual', eligible=False)}, 'not confirmed eligible'),
        ):
            with self.subTest(record=record):
                refused = []
                self.assertEqual(treasure.resolve([record], items, history, {2}, {2: 'player'}, rejected=refused), [])
                self.assertIn(reason, refused[0]['reason'])
        duplicate_cast = {**spell, 'itemId': 'dagger'}
        extra_cast = {**duplicate_cast, 'attempt': attempt(1, start=1, casting='spell', eligible=True)}
        actual = treasure.resolve([spell, duplicate_cast, extra_cast], items, history, {2}, {2: 'player'})
        self.assertEqual([r['itemId'] for r in actual], ['armor', 'dagger'])

    def test_missing_lootforge_definitions_are_pilot_source_gaps(self):
        scroll = catalog_item(4, 'Scroll of Mapping', 'Parchment scroll', None)
        save_id, player = self.focused_save(MODULE, {'rooms': [
            {'roomNumber': 2, 'treasure': ['Scroll of Mapping', 'Golden bracelet']},
        ], 'treasureItems': [scroll]})
        path = f'/api/saves/{save_id}'
        self.api(path + '/location', {'playerId': player, 'location': 2})
        preview = self.api(path + f'/context?pilot=true&playerId={player}')
        self.assertEqual(preview['report']['missingTreasureDetails'], ['Area 2: Scroll of Mapping, Golden bracelet'])
        private = test_flow.FakeProvider('These are source gaps for the table.')
        with patch('ai.current_provider', return_value=private):
            self.api(path + '/ask', {'pilot': True, 'playerId': player, 'text': 'What loot is missing a definition?'})
        self.assertIn('Cartridge source gaps for the Pilot', ai.chat_messages(private.context)[0]['content'])

    def test_narration_cannot_publish_an_authored_secret_before_its_trigger(self):
        save_id, player = self.focused_save(MODULE, {'rooms': [
            {'roomNumber': 2, 'treasure': ['Armor of Vulnerability', 'Pick and Pocket', 'Blackthorn Spear', 'Hand wraps']},
        ], 'treasureItems': [{**ARMOR, 'treasureIndex': 0}, {**DAGGER, 'treasureIndex': 1},
                               {**SPEAR, 'treasureIndex': 2}, {**WRAPS, 'treasureIndex': 3}]})
        path = f'/api/saves/{save_id}'
        self.api(path + '/location', {'playerId': player, 'location': 2})
        leak = marker([reveal('armor', 'seen'), reveal('loot-9-9', 'seen')],
                      'The suit holds a curse: vulnerability to other damage.')
        with patch('ai.current_provider', return_value=test_flow.FakeProvider(leak)):
            self.assertIn('unpublished item detail', self.api_error(path + '/start', {'playerId': player})['error'])
        self.assertEqual(self.api(path)['lootJournal'], [])
        # The rejected beat still leaves an entry for the Pilot.
        rejected = self.api(path + f'/context?pilot=true&playerId={player}')['report']['rejectedReveals']['rejected']
        # It also keeps that beat's refused records, and both need the Pilot's attention now.
        self.assertEqual([(entry['itemId'], entry['stage']) for entry in rejected],
                         [('armor', 'narration'), ('loot-9-9', 'seen')])
        self.assertTrue(all(entry['attention'] for entry in rejected))
        self.assertIn('not published', rejected[0]['reason'])

    def upload_zip(self, path):
        return self.api('/api/cartridges', {'kind': 'zip', 'data': base64.b64encode(path.read_bytes()).decode()})

    def test_two_players_keep_the_cloak_curse_hidden_until_its_trigger(self):
        cartridge = self.upload_zip(TEST_CARTRIDGE)
        self.assertEqual((cartridge['missing'], cartridge['invalid'], cartridge['warnings']), ([], {}, {}))
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'players': [
            {'name': 'P1', 'character': 'Mira Vale'}, {'name': 'P2', 'character': 'Bram Stone'}]})
        save_id = save['save']['id']
        path = f'/api/saves/{save_id}'
        mira, bram = [p['id'] for p in save['players']]
        vial, other_vial, cloak = 'loot-1-0', 'loot-1-1', 'loot-1-2'

        def send(player, text):
            return self.api(path + '/messages', {'playerId': player, 'text': text})['messages'][-1]['id']

        def advance(records, prose):
            for player in (mira, bram):
                state = self.api(path + '/ready', {'playerId': player, 'ready': True})
            with patch('ai.current_provider', return_value=test_flow.FakeProvider(marker(records, prose, 1))):
                return self.api(path + '/advance', {'beat': state['save']['beat']})

        def refused():
            report = self.api(path + f'/context?pilot=true&playerId={mira}')['report']
            return [entry['reason'] for entry in report.get('rejectedReveals', {}).get('rejected', [])]

        with patch('ai.current_provider', return_value=test_flow.FakeProvider(marker(
                [reveal(item_id, 'seen') for item_id in (vial, other_vial, cloak)], 'The bench holds three finds.', 1))):
            self.api(path + '/start', {'playerId': mira})
        taking = send(mira, 'I put both vials and the cloak in our shared bag.')
        advance([action(item_id, 'handled', taking, taken=True) for item_id in (vial, other_vial, cloak)],
                'The finds go into the bag.')

        rest_msg = send(bram, 'I hold the cloak through a Short Rest.')
        cast = send(mira, 'I cast Identify on the left vial, using my pearl and a spell slot.')
        rested = advance([
            action(cloak, 'identified', rest_msg, method='shortRest', attempt=attempt(60), conditionMet=True,
                   learned='Once attuned, the clasp locks and the wearer cannot take it off until Remove Curse.'),
            action(cloak, 'exception', rest_msg, method='shortRest', triggerMet=True),
            action(vial, 'identified', cast, method='identify', attempt=attempt(1, casting='spell', eligible=True)),
        ], 'An hour passes quietly.')
        body = rested['messages'][-1]['body']
        self.assertIn('Shoulder cloak (item 3) is Cloak of Protection', body)
        self.assertIn('Vial of red liquid (item 1) is Potion of Healing', body)
        for hidden in ('clasp', 'curse', 'anchor', 'Remove'):
            self.assertNotIn(hidden, str(rested['lootJournal']))
        self.assertEqual([row['status'] for row in rested['lootJournal']], ['Identified', 'Handled', 'Identified'])
        self.assertEqual(len(refused()), 1)
        self.assertNotIn(treasure.REJECTION_EVENT, {event['kind'] for event in rested['events']})

        ritual = send(mira, 'I cast Identify as a ritual on the cloak, holding it for the whole casting.')
        advance([action(cloak, 'exception', ritual, method='identify', triggerMet=True)],
                'Eleven minutes later the ritual ends.')
        self.assertIn('does not let identify', refused()[0])

        attune = send(bram, 'I take a separate Short Rest to attune to the cloak.')
        attuned = advance([action(cloak, 'attuned', attune, method='shortRest', attempt=attempt(60)),
                           action(cloak, 'exception', attune, method='event', triggerMet=True)],
                          'Bram settles the cloak over his shoulders.')
        self.assertIn('> **Shoulder cloak (item 3).** Attuned.', attuned['messages'][-1]['body'])
        self.assertIn('earlier response', refused()[0])
        # Only the latest beat's refusals need attention; older ones are routine.
        rejected = self.api(path + f'/context?pilot=true&playerId={mira}')['report']['rejectedReveals']['rejected']
        self.assertEqual([entry['attention'] for entry in rejected], [True, False, False])
        ooc = test_flow.FakeProvider('Only the published properties are known.')
        with patch('ai.current_provider', return_value=ooc):
            self.question(save_id, mira, 'Is the cloak cursed?')
            self.wait(save_id)
        self.assertNotIn('clasp', ai.chat_messages(ooc.context)[0]['content'])

        remove = send(bram, 'I try to take the cloak off.')
        cursed = advance([action(cloak, 'exception', remove, method='event', triggerMet=True)],
                         'The clasp will not open.')
        self.assertIn('its clasp locks and leaves a dark anchor-shaped mark', cursed['messages'][-1]['body'])
        self.assertIn('until the curse is broken', str(cursed['lootJournal']))
        # Review Context lists every refusal this session, not only the latest beat's.
        report = self.api(path + f'/context?pilot=true&playerId={mira}')['report']
        self.assertEqual(report['rejectedReveals']['total'], 3)
        self.assertFalse(any(entry['attention'] for entry in report['rejectedReveals']['rejected']))
        # The event-triggered curse needs the Pilot to check the fiction; the attunement is routine.
        self.assertEqual([audit['attention'] for audit in report['revealAudits']], [True, False])
        self.assertEqual(len({entry['beat'] for entry in report['rejectedReveals']['rejected']}), 3)
        # Each attunement and gated reveal leaves a Pilot audit with the cited message, kept out of play.
        audits = report['revealAudits']
        self.assertEqual([(a['kind'], a['method'], a['character']) for a in audits],
                         [('gated', 'event', 'Bram Stone'), ('attuned', 'shortRest', 'Bram Stone')])
        self.assertEqual(audits[0]['citedText'], 'I try to take the cloak off.')
        self.assertEqual(audits[1]['citedText'], 'I take a separate Short Rest to attune to the cloak.')
        self.assertIn('its clasp locks', audits[0]['text'])
        self.assertNotIn(treasure.AUDIT_EVENT, {event['kind'] for event in cursed['events']})
        self.assertNotIn('citedText', json.dumps(cursed))

    def test_reward_warnings_and_empty_reward_lists(self):
        rooms = [{'roomNumber': 2, 'beat': 'entrance', 'treasure': ['Boots of Elvenkind', 'Golden bracelet']}]
        boots = catalog_item(846, 'Boots of Elvenkind', 'Pair of soft boots', 'Your steps make no sound.',
                             rewardType='nonmagical', roomNumber=2, treasureIndex=0)
        cartridge = self.cartridge_zip({'manifest.json': json.dumps({'format': 'tableforge-adventure',
                                        'formatVersion': 1, 'title': 'Mundane cache', 'resources': {}}),
                                        'module.md': MODULE, 'run-data.json': json.dumps(
                                            {'rooms': rooms, 'treasureItems': [boots]})})
        self.assertIn('is not a magic reward', cartridge['warnings']['run-data.json'])
        save = self.api('/api/saves', {'cartridgeId': cartridge['id'], 'players': [{'name': 'A', 'character': 'Alice'}]})
        path, player = f"/api/saves/{save['save']['id']}", save['players'][0]['id']
        self.api(path + '/location', {'playerId': player, 'location': 2})
        report = self.api(path + f'/context?pilot=true&playerId={player}')['report']
        self.assertIn('is not a magic reward', report['treasureWarnings'][0])
        self.assertEqual(report['missingTreasureDetails'], ['Area 2: Golden bracelet'])
        provider = test_flow.FakeProvider(marker([reveal('loot-2-0', 'seen')], 'Soft boots sit by the door.'))
        with patch('ai.current_provider', return_value=provider):
            started = self.api(path + '/start', {'playerId': player})
        self.assertEqual(started['lootJournal'], [])
        self.assertNotIn('treasureItems', provider.context)

        save_id, player = self.focused_save(MODULE, {'rooms': rooms, 'treasureItems': []})
        path = f'/api/saves/{save_id}'
        self.api(path + '/location', {'playerId': player, 'location': 2})
        report = self.api(path + f'/context?pilot=true&playerId={player}')['report']
        self.assertEqual(report['missingTreasureDetails'], ['Area 2: Boots of Elvenkind, Golden bracelet'])
        with patch('ai.current_provider', return_value=test_flow.FakeProvider('The room is quiet.')):
            self.assertEqual(self.api(path + '/start', {'playerId': player})['save']['beat'], 2)

    def test_unstreamed_narration_is_rechecked_against_the_beat(self):
        save_id, player = self.focused_save(MODULE, {'rooms': [{'roomNumber': 2, 'beat': 'entrance', 'treasure': []}]})
        path = f'/api/saves/{save_id}'
        with patch('ai.current_provider', return_value=test_flow.FakeProvider('The hall is wet.')):
            started = self.api(path + '/start', {'playerId': player})

        class MovesOn:
            def generate(self, context):
                with server.db() as conn:
                    conn.execute('UPDATE saves SET beat=beat+1 WHERE id=?', (save_id,))
                return 'A late narration.'

        self.api(path + '/messages', {'playerId': player, 'text': 'I wait.'})
        with patch('ai.current_provider', return_value=MovesOn()):
            error = self.api_error(path + '/advance', {'playerId': player, 'override': True})['error']
        self.assertIn('no longer for the current beat', error)
        self.assertNotIn('A late narration.', str(self.api(path)['messages']))
        self.assertEqual(len([m for m in self.api(path)['messages'] if m['kind'] == 'ai']),
                         len([m for m in started['messages'] if m['kind'] == 'ai']))


if __name__ == '__main__':
    unittest.main()


GUMMIES = item('gummies', 4, 'Paper bag of gummies', 'Sticky sweets in a crumpled paper bag.', 'Gummies of Mending',
               'Eat one to regain 2d4 hit points.', consumable=True, rarity='uncommon')


class LootCorrectionTest(unittest.TestCase):
    """A Pilot fixes where a discovered numbered item is, citing chat, without rewriting earlier records."""
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    cartridge_zip = test_flow.FlowTest.cartridge_zip
    focused_save = test_flow.FlowTest.focused_save

    def advance(self, path, player, records, contribution, area):
        sent = self.api(path + '/messages', {'playerId': player, 'text': contribution})
        records = [{**record, 'sourceMessageId': sent['messages'][-1]['id'], 'accessible': True}
                   for record in records]
        reply = marker(records, 'The party gets on with it.\n\nWhat do you do next?', area)
        with patch('ai.current_provider', return_value=test_flow.FakeProvider(reply)):
            return self.api(path + '/advance', {'playerId': player, 'override': True})

    def row(self, state, item_id):
        return next(row for row in state['lootJournal'] if row['id'] == item_id)

    def correct(self, path, player, state, item_id, place, **extra):
        payload = {'playerId': player, 'pilot': True, 'itemId': item_id, 'place': place,
                   'sourceMessageId': state['messages'][-1]['id'], 'revision': self.row(state, item_id)['revision'],
                   **extra}
        return self.api(path + '/loot-correction', payload)

    def refusals(self, path, player):
        report = self.api(path + f'/context?pilot=true&playerId={player}')['report']
        return report, [entry['reason'] for entry in report['rejectedReveals']['rejected']]

    def test_pilot_corrects_where_an_item_is_and_later_records_follow_it(self):
        save_id, player = self.focused_save(MODULE, {'rooms': [
            {'roomNumber': 2, 'beat': 'entrance',
             'treasure': [i['identifiedName'] for i in (DAGGER, SPEAR, WRAPS, ARMOR, GUMMIES)]},
            {'roomNumber': 4, 'treasure': []},
        ], 'treasureItems': [DAGGER, SPEAR, WRAPS, ARMOR, GUMMIES]})
        path = f'/api/saves/{save_id}'
        self.api(path + '/location', {'playerId': player, 'location': 2})
        state = self.advance(path, player, [reveal('dagger', 'seen'), reveal('gummies', 'seen'),
                                            reveal('dagger', 'handled', taken=True), reveal('gummies', 'handled')],
                             'I pocket the dagger and poke the bag of gummies.', 2)
        loot_events = [e for e in state['events'] if e['kind'] == treasure.EVENT]
        self.assertEqual(self.row(state, 'gummies')['status'], 'Handled')

        # Only Pilot Mode may correct, only a discovered item, and only against the record the Pilot saw.
        base = {'playerId': player, 'itemId': 'gummies', 'place': 'carried',
                'sourceMessageId': state['messages'][-1]['id'], 'revision': self.row(state, 'gummies')['revision']}
        self.assertIn('Enable Pilot Mode', self.api_error(path + '/loot-correction', base)['error'])
        self.assertIn('discovered', self.api_error(path + '/loot-correction',
                                                   {**base, 'pilot': True, 'itemId': 'spear'})['error'])
        stale = self.api_error(path + '/loot-correction', {**base, 'pilot': True, 'revision': 0})
        self.assertEqual(stale['code'], 'loot_correction_conflict')
        self.assertIn('area', self.api_error(path + '/loot-correction', {**base, 'pilot': True, 'place': 9})['error'])
        self.assertIn('message', self.api_error(path + '/loot-correction',
                                                {**base, 'pilot': True, 'sourceMessageId': 99999})['error'])
        self.assertIn('already', self.api_error(path + '/loot-correction',
                                                {**base, 'pilot': True, 'itemId': 'dagger',
                                                 'revision': self.row(state, 'dagger')['revision']})['error'])

        # The round trip TableForge missed: the bag went with the party. Carried lets it be used in Area 4.
        beat = state['save']['beat']
        state = self.correct(path, player, state, 'gummies', 'carried')
        row = self.row(state, 'gummies')
        self.assertEqual(row['status'], 'Handled')
        correction = row['details'][-1]
        self.assertIn('Location corrected by a Pilot: carried by the party', correction['text'])
        self.assertEqual(correction['correction']['playerId'], player)
        self.assertEqual(correction['messageId'], state['messages'][-1]['id'])
        self.assertEqual(state['save']['beat'], beat)
        self.assertEqual([e for e in state['events'] if e['kind'] == treasure.EVENT], loot_events)
        self.api(path + '/location', {'playerId': player, 'location': 4})
        state = self.advance(path, player, [reveal('gummies', 'consumed')], 'I eat a gummy.', 4)
        self.assertEqual(self.row(state, 'gummies')['status'], 'Consumed')
        self.assertIn('used up', self.api_error(path + '/loot-correction', {
            **base, 'pilot': True, 'revision': self.row(state, 'gummies')['revision']})['error'])

        # Left in Area 2: using the dagger in Area 4 is refused.
        state = self.correct(path, player, state, 'dagger', 2)
        self.assertEqual(self.row(state, 'dagger')['status'], 'Left behind')
        self.advance(path, player, [reveal('dagger', 'observed', observation='It glints.')], 'I check the dagger.', 4)
        _, reasons = self.refusals(path, player)
        self.assertIn('the item was left in another area and the party has not taken it', reasons)

        # That was the wrong item: a second correction puts it back, and the history keeps both.
        state = self.correct(path, player, state, 'dagger', 'carried')
        self.assertEqual(self.row(state, 'dagger')['status'], 'Handled')
        state = self.advance(path, player, [reveal('dagger', 'observed', observation='It glints.')],
                             'I check the dagger again.', 4)
        self.assertIn('It glints.', self.row(state, 'dagger')['details'][-1]['text'])
        corrections = [json.loads(e['body']) for e in state['events'] if e['kind'] == treasure.CORRECTION_EVENT]
        self.assertEqual([(c['itemId'], c['place'], c['key']) for c in corrections],
                         [('gummies', 'carried', 'corrected'), ('dagger', 2, 'corrected'),
                          ('dagger', 'carried', 'corrected-2')])
        report, _ = self.refusals(path, player)
        self.assertEqual([c['place'] for c in report['lootCorrections']], ['carried', 2, 'carried'])
        self.assertTrue(all(c['playerId'] == player and c['citedText'] for c in report['lootCorrections']))
        # The AI-DM learns where the item is from the published fact, not from narration.
        context = ai.build_context(self.api(path), self.path)
        self.assertIn('carried by the party', str(context['learnedLoot']['dagger']))
        self.assertFalse(any('Location corrected' in (m['body'] or '') for m in state['messages']))


class CorrectionJournalTest(unittest.TestCase):
    def test_undoing_a_correction_restores_the_status_held_before_it(self):
        def loot(*reveals):
            return {'kind': treasure.EVENT, 'body': json.dumps({'messageId': 1, 'reveals': [
                {'itemId': 'cloak', 'key': key, 'text': f'Cloak. {key}.', **extra} for key, extra in reveals]})}

        def corrected(key, place):
            return {'kind': treasure.CORRECTION_EVENT, 'body': json.dumps({
                'itemId': 'cloak', 'key': key, 'text': f'Cloak. {place}.', 'place': place, 'sourceMessageId': 1})}

        held = [loot(('seen', {}), ('handled', {}), ('identified', {'identification': {'name': 'Cloak of Elvenkind'}}),
                     ('attuned', {'attunedBy': 'p1'}))]
        status = lambda events: treasure.journal(events)[0]['status']
        self.assertEqual(status(held), 'Attuned')
        mistaken = held + [corrected('corrected', 2)]
        self.assertEqual(status(mistaken), 'Left behind')
        undone = mistaken + [corrected('corrected-2', 'carried')]
        self.assertEqual(status(undone), 'Attuned')
        self.assertEqual(treasure.recorded(undone)[0], {'cloak': 'p1'})
        # A drop the AI-DM recorded really ends attunement, so a correction brings back only the identity.
        dropped = held + [loot(('dropped', {'room': 2})), corrected('corrected', 'carried')]
        self.assertEqual(status(dropped), 'Identified')
        self.assertEqual(treasure.recorded(dropped)[0], {})
