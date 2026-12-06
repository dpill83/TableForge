"""Item reveal rules the runtime enforces: reward types, gated curses, location, rests and logging."""
import json
import unittest
from pathlib import Path

import treasure

ROOT = Path(__file__).resolve().parent.parent
CARTRIDGE = ROOT / 'test-cartridges' / 'lootforge-two-player-test'
FIRST_VIAL, SECOND_VIAL, CLOAK = 'loot-1-0', 'loot-1-1', 'loot-1-2'
CURSE_SENTENCE = ('The wearer cannot willingly remove the cloak or end attunement until the curse is broken, '
                  'for example with Remove Curse.')


def cartridge_items():
    return treasure.read_items(json.loads((CARTRIDGE / 'run-data.json').read_text(encoding='utf-8')))


def boots(**extra):
    return {'id': 846, 'name': 'Boots of Elvenkind', 'concreteBaseForm': 'Pair of soft boots', 'rarity': 'Uncommon',
            'category': 'Wondrous Item', 'rewardType': 'permanent', 'rulesText': 'Your steps make no sound.',
            'attunement': {'required': False}, 'value': 500, **extra}


def read_one(record, names=('Boots of Elvenkind',)):
    data = {'rooms': [{'roomNumber': 1, 'treasure': list(names)}], 'treasureItems': [record]}
    items, warnings, ignored = treasure.read_report(data)
    return items, warnings, ignored, data


def event(reveals, message_id=1):
    return {'kind': treasure.EVENT, 'body': json.dumps({'messageId': message_id, 'reveals': reveals})}


def act(item_id, stage, message, **extra):
    return {'itemId': item_id, 'stage': stage, 'sourceMessageId': message, 'accessible': True, **extra}


def rest(minutes=60, **extra):
    return {'startMinute': 0, 'elapsedMinutes': minutes, 'interrupted': False, 'contactThroughout': True,
            'duringLongRest': False, **extra}


class Table:
    """Run reveal metadata through resolve beat by beat, like published narration."""

    def __init__(self, items, location=1):
        self.items, self.events, self.locations, self.message = items, [], {location}, 0
        self.audits = []

    def beat(self, records, contributions, texts=None):
        refused = []
        self.message += 1
        reveals = treasure.resolve(records, self.items, self.events, self.locations, contributions, rejected=refused,
                                   audits=self.audits, texts=texts)
        if reveals:
            self.events.append(event(reveals, self.message))
        return reveals, refused


def found(items, *item_ids):
    """Seen in one response and handled in the next, so later triggers count as 'earlier'."""
    table = Table(items)
    table.beat([{'itemId': item_id, 'stage': 'seen'} for item_id in item_ids], {})
    table.beat([act(item_id, 'handled', 1) for item_id in item_ids], {1: 'mira'})
    return table


class RewardTypeTest(unittest.TestCase):
    def test_only_permanent_and_consumable_records_are_magic_rewards(self):
        for reward in ('unclassified', 'nonmagical', 'Consumable', 'mundane', None):
            with self.subTest(reward=reward):
                record = boots(rewardType=reward) if reward else {k: v for k, v in boots().items() if k != 'rewardType'}
                record = {**record, 'id': 846}
                items, warnings, ignored, data = read_one(record)
                self.assertEqual(items, {})
                self.assertEqual(ignored, {(1, 0)})
                self.assertIn('is not a magic reward', warnings[0])
                self.assertEqual(treasure.missing_definitions(data['rooms'], items, ignored), [])

    def test_an_ignored_record_without_a_binding_does_not_crash(self):
        items, warnings, ignored, _ = read_one(boots(rewardType='nonmagical', name='Unplaced boots'))
        self.assertEqual((items, ignored), ({}, set()))
        self.assertIn('Unplaced boots', warnings[0])

    def test_empty_or_absent_reward_lists_load(self):
        rooms = [{'roomNumber': 1, 'treasure': ['Potion of Healing', 'Golden bracelet']}]
        for data in ({'rooms': rooms}, {'rooms': rooms, 'treasureItems': []}):
            with self.subTest(data=data):
                self.assertEqual(treasure.read_report(data), ({}, [], set()))
        self.assertEqual(treasure.missing_definitions(rooms, {}), ['Area 1: Potion of Healing, Golden bracelet'])

    def test_blank_prerequisite_and_reveal_condition_count_as_absent(self):
        items, *_ = read_one(boots(attunement={'required': True, 'prerequisite': ''}, specialRevealConditions='  \n'))
        item = items['loot-1-0']
        self.assertFalse(item['definitionMissing'])
        self.assertIsNone(item['attunementPrerequisite'])
        self.assertIsNone(item['specialRevealConditions'])


class CurseFormatTest(unittest.TestCase):
    def test_book_and_markup_curse_formats_are_gated(self):
        for rules in ('Your steps make no sound.\nCurse: You cannot remove them.',
                      'Your steps make no sound. Curse. You cannot remove them.',
                      'Your steps make no sound. *Curse.* You cannot remove them.',
                      'Your steps make no sound. **Cursed —** You cannot remove them.',
                      'Your steps make no sound. Cursed: You cannot remove them.',
                      'Your steps make no sound.\n_Curse_ - You cannot remove them.',
                      'Your steps make no sound. This item is cursed; you cannot remove them.'):
            with self.subTest(rules=rules):
                item = read_one(boots(rulesText=rules))[0]['loot-1-0']
                self.assertFalse(item['definitionMissing'])
                self.assertEqual(item['ordinaryProperties'], 'Your steps make no sound.')
                self.assertIn('cannot remove them', ' '.join(item['gated']))
                self.assertIsNotNone(item['specialRevealConditions'])
                table = found({'loot-1-0': item}, 'loot-1-0')
                reveals, _ = table.beat([act('loot-1-0', 'identified', 3, method='shortRest', attempt=rest())],
                                        {3: 'mira'})
                self.assertIn('Your steps make no sound.', reveals[0]['text'])
                self.assertNotIn('remove', reveals[0]['text'].lower())

    def test_remove_curse_spell_is_not_a_curse(self):
        item = read_one(boots(rulesText='Your steps make no sound. You can cast Remove Curse from them once.'))[0]
        self.assertEqual(item['loot-1-0']['gated'], [])
        self.assertIsNone(item['loot-1-0']['specialRevealConditions'])

    def test_unlabelled_curse_fails_safe_as_a_source_gap(self):
        items, _, ignored, data = read_one(boots(description='A cursed pair of boots.'))
        item = items['loot-1-0']
        self.assertTrue(item['definitionMissing'])
        gaps = treasure.missing_definitions(data['rooms'], items, ignored)
        self.assertIn('description mentions a curse', gaps[0])
        table = found(items, 'loot-1-0')
        reveals, refused = table.beat([act('loot-1-0', 'identified', 3, method='identify',
                                           attempt=rest(1, casting='spell', eligible=True))], {3: 'mira'})
        self.assertEqual(reveals, [])
        self.assertIn('definition is missing', refused[0]['reason'])

    def test_a_reveal_condition_without_a_labelled_section_is_incomplete(self):
        item = read_one(boots(specialRevealConditions='Identify does not reveal the curse.'))[0]['loot-1-0']
        self.assertTrue(item['definitionMissing'])
        self.assertIn('labels no gated section', item['missingReason'])


class CloakCurseTest(unittest.TestCase):
    def setUp(self):
        self.items = cartridge_items()
        self.table = found(self.items, FIRST_VIAL, SECOND_VIAL, CLOAK)

    def test_identification_publishes_authored_ordinary_text_only(self):
        reveals, _ = self.table.beat([act(
            CLOAK, 'identified', 3, method='shortRest', attempt=rest(), conditionMet=True, complete=True,
            learned='+2 AC. Once attuned, the clasp locks and the wearer cannot take it off until Remove Curse.')],
            {3: 'bram'})
        text = reveals[0]['text']
        self.assertIn('Shoulder cloak (item 3) is Cloak of Protection.', text)
        self.assertIn('add 1 to your Armor Class and to each saving throw', text)
        for hidden in ('+2', 'clasp', 'curse', 'Remove', 'anchor'):
            self.assertNotIn(hidden, text)
        self.assertEqual(reveals[0]['identification']['name'], 'Cloak of Protection')

    def test_identify_cannot_publish_the_curse(self):
        self.table.beat([act(CLOAK, 'identified', 3, method='shortRest', attempt=rest())], {3: 'bram'})
        reveals, refused = self.table.beat([
            act(CLOAK, 'exception', 4, method='identify', triggerMet=True),
            act(CLOAK, 'exception', 4, method='shortRest', triggerMet=True),
        ], {4: 'mira'})
        self.assertEqual(reveals, [])
        self.assertTrue(all('does not let' in entry['reason'] for entry in refused))

    def test_an_event_needs_earlier_attunement_by_that_character(self):
        # Bram has not touched the cloak yet, so he cannot trigger it.
        reveals, refused = self.table.beat([act(CLOAK, 'exception', 3, method='event', triggerMet=True)], {3: 'bram'})
        self.assertEqual(reveals, [])
        self.assertIn('handled this item in an earlier response', refused[0]['reason'])
        attuned, _ = self.table.beat([
            act(CLOAK, 'attuned', 4, method='shortRest', attempt=rest()),
            act(CLOAK, 'exception', 4, method='event', triggerMet=True),
        ], {4: 'bram'}, {4: 'I attune to the cloak during a Short Rest.'})
        self.assertEqual([r['key'] for r in attuned], ['attuned'])
        self.assertEqual(attuned[0]['attunedBy'], 'bram')
        # Mira handled the cloak but is not the one attuned to it.
        reveals, refused = self.table.beat([act(CLOAK, 'exception', 5, method='event', triggerMet=True)], {5: 'mira'})
        self.assertEqual(reveals, [])
        self.assertIn('attunement recorded in an earlier response', refused[0]['reason'])
        reveals, _ = self.table.beat([act(CLOAK, 'exception', 6, method='event', triggerMet=True)], {6: 'bram'})
        self.assertEqual(reveals[0]['key'], 'gated')
        self.assertIn('its clasp locks', reveals[0]['text'])
        self.assertIn(CURSE_SENTENCE, reveals[0]['text'])
        self.assertFalse(treasure.premature_disclosure(CURSE_SENTENCE, list(self.items.values()), self.table.events))

    def test_attunement_needs_its_own_short_rest(self):
        reveals, refused = self.table.beat([
            act(CLOAK, 'identified', 3, method='shortRest', attempt=rest()),
            act(CLOAK, 'attuned', 3, method='shortRest', attempt=rest()),
        ], {3: 'bram'}, {3: 'I hold the cloak through a Short Rest and attune to it.'})
        self.assertEqual([r['key'] for r in reveals], ['identified'])
        self.assertIn('already used this Short Rest', refused[0]['reason'])

    def test_prose_leak_check_catches_sentences_and_paraphrases(self):
        items = list(self.items.values())
        for prose in (CURSE_SENTENCE, 'The clasp of the cloak locks and leaves an anchor-shaped mark.',
                      'When the wearer tries to take it off, the clasp locks and marks the wrist.'):
            with self.subTest(prose=prose):
                self.assertTrue(treasure.premature_disclosure(prose, items, self.table.events))
        # Two distinctive words are not enough in prose: ordinary narration can fasten a clasp.
        for prose in ('Bram fastens the cloak; the clasp locks into place.',
                      'Rain drums on the shutters. Bram lifts the shoulder cloak and its clasp glints.',
                      'You remove the dark cloak and lock the door.', 'The cursed crypt lies beyond the quay.'):
            with self.subTest(prose=prose):
                self.assertFalse(treasure.premature_disclosure(prose, items, self.table.events))

    def test_observations_cannot_describe_the_curse(self):
        reveals, refused = self.table.beat([
            act(CLOAK, 'observed', 3, observation='A dark anchor mark appears; the cloak will not come off.'),
            act(CLOAK, 'observed', 3, observation='This cloak is cursed.'),
            act(CLOAK, 'observed', 3, observation='The cloth feels warm in the rain.'),
        ], {3: 'bram'})
        # Before the curse is revealed no observation of the cloak reaches the Journal; each is logged.
        self.assertEqual(reveals, [])
        self.assertEqual(len(refused), 3)
        self.assertTrue(all('held back' in entry['reason'] for entry in refused))

    def test_a_condition_that_excludes_short_rests_holds_even_with_condition_met(self):
        armor = {'id': 55, 'name': 'Armor of Anchoring', 'concreteBaseForm': 'Suit of plate', 'rarity': 'Rare',
                 'category': 'Armor', 'rewardType': 'permanent', 'attunement': {'required': True},
                 'rulesText': 'Armor Class 18.\nCurse: While attuned, you cannot willingly remove the armor.',
                 'specialRevealConditions': 'Short Rest identification fails. Identify detects the armor '
                                            'properties. Only attuning to it reveals the curse.'}
        items = read_one(armor, ('Armor of Anchoring',))[0]
        table = found(items, 'loot-1-0')
        reveals, refused = table.beat([act('loot-1-0', 'identified', 3, method='shortRest', attempt=rest(),
                                           conditionMet=True, learned='Armor Class 18.', complete=True)],
                                      {3: 'bram'})
        self.assertEqual(reveals, [])
        self.assertIn('excludes shortRest', refused[0]['reason'])
        reveals, _ = table.beat([act('loot-1-0', 'identified', 4, method='identify',
                                     attempt=rest(1, casting='spell', eligible=True))], {4: 'mira'})
        self.assertIn('Armor of Anchoring', reveals[0]['text'])
        self.assertNotIn('remove', reveals[0]['text'])

    def test_a_true_name_that_names_the_curse_stays_private(self):
        armor = {'id': 7, 'name': 'Armor of Vulnerability', 'concreteBaseForm': 'Suit of plate', 'rarity': 'Rare',
                 'category': 'Armor', 'rewardType': 'permanent', 'attunement': {'required': True},
                 'rulesText': 'You have resistance to slashing damage.\nCurse. You have vulnerability to '
                              'bludgeoning and piercing damage.'}
        items = read_one(armor, ('Armor of Vulnerability',))[0]
        self.assertTrue(items['loot-1-0']['nameHidden'])
        table = found(items, 'loot-1-0')
        reveals, _ = table.beat([act('loot-1-0', 'identified', 3, method='shortRest', attempt=rest())], {3: 'bram'})
        self.assertNotIn('Vulnerability', reveals[0]['text'])
        self.assertIn('resistance to slashing damage', reveals[0]['text'])
        self.assertTrue(treasure.premature_disclosure('This is the Armor of Vulnerability.', list(items.values()),
                                                      table.events))

    def test_an_authored_condition_can_open_a_section_to_identify(self):
        items = read_one(boots(rulesText='Your steps make no sound.\nCurse: You cannot remove them.',
                               specialRevealConditions='Identify reveals the curse.'))[0]
        table = found(items, 'loot-1-0')
        reveals, _ = table.beat([
            act('loot-1-0', 'identified', 3, method='identify', attempt=rest(1, casting='spell', eligible=True)),
            act('loot-1-0', 'exception', 3, method='identify', triggerMet=True),
        ], {3: 'mira'})
        self.assertEqual([r['key'] for r in reveals], ['identified', 'gated'])


class LocationAndRestTest(unittest.TestCase):
    def setUp(self):
        self.items = cartridge_items()

    def test_an_item_left_behind_cannot_be_used_elsewhere_until_taken(self):
        table = found(self.items, FIRST_VIAL, SECOND_VIAL)
        table.locations = {5}
        identify = act(FIRST_VIAL, 'identified', 3, method='identify', attempt=rest(1, casting='spell', eligible=True))
        reveals, refused = table.beat([identify], {3: 'mira'})
        self.assertEqual(reveals, [])
        self.assertIn('left in another area', refused[0]['reason'])
        table.locations = {1}
        taken, _ = table.beat([act(SECOND_VIAL, 'taken', 4)], {4: 'mira'})
        self.assertEqual(taken[0]['text'], 'Vial of red liquid (item 2). Carried by the party.')
        table.locations = {5}
        reveals, _ = table.beat([{**identify, 'itemId': SECOND_VIAL, 'sourceMessageId': 5}], {5: 'mira'})
        self.assertEqual([r['key'] for r in reveals], ['identified'])

    def test_handled_with_taken_records_both(self):
        table = Table(self.items)
        table.beat([{'itemId': CLOAK, 'stage': 'seen'}], {})
        reveals, _ = table.beat([act(CLOAK, 'handled', 1, taken=True)], {1: 'bram'})
        self.assertEqual([r['key'] for r in reveals], ['handled', 'taken'])

    def test_a_pickup_after_earlier_handling_records_possession(self):
        table = found(self.items, FIRST_VIAL)
        reveals, _ = table.beat([act(FIRST_VIAL, 'handled', 3, taken=True)], {3: 'mira'})
        self.assertEqual([r['key'] for r in reveals], ['taken'])
        table.locations = {5}
        reveals, _ = table.beat([act(FIRST_VIAL, 'identified', 4, method='identify',
                                     attempt=rest(1, casting='spell', eligible=True))], {4: 'mira'})
        self.assertEqual([r['key'] for r in reveals], ['identified'])

    def test_one_declaration_backs_only_one_short_rest(self):
        table = found(self.items, FIRST_VIAL, SECOND_VIAL)
        first, _ = table.beat([act(FIRST_VIAL, 'identified', 7, method='shortRest', attempt=rest())], {7: 'bram'})
        self.assertEqual(first[0]['rest'], {'playerId': 'bram', 'messageId': 7})
        reveals, refused = table.beat([act(SECOND_VIAL, 'identified', 7, method='shortRest', attempt=rest())],
                                      {7: 'bram'})
        self.assertEqual(reveals, [])
        self.assertIn('already backed a recorded Short Rest', refused[0]['reason'])
        reveals, _ = table.beat([act(SECOND_VIAL, 'identified', 8, method='shortRest', attempt=rest())], {8: 'bram'})
        self.assertEqual([r['key'] for r in reveals], ['identified'])


class RejectionLogTest(unittest.TestCase):
    def test_every_refused_record_has_a_reason(self):
        items = cartridge_items()
        table = Table(items)
        table.beat([{'itemId': FIRST_VIAL, 'stage': 'seen'}], {})
        records = [
            act(FIRST_VIAL, 'identified', 2, method='identify', attempt=rest(1, casting='spell', eligible=True)),
            act(FIRST_VIAL, 'consumed', 2),
            act('loot-9-9', 'handled', 2),
            'garbage',
            {'itemId': FIRST_VIAL, 'stage': 'dance', 'sourceMessageId': 2, 'accessible': True},
        ]
        reveals, refused = table.beat(records, {2: 'mira'})
        self.assertEqual(reveals, [])
        self.assertEqual([entry['reason'] for entry in refused], [
            'the item has not been handled', 'the item has not been handled',
            'no item with this ID is in the current focus', 'the record is not an object with an itemId',
            'unknown stage'])
        self.assertEqual(refused[0]['number'], 1)


class PropertyDisclosureTest(unittest.TestCase):
    def test_prose_cannot_quote_one_unpublished_property_sentence(self):
        items = read_one(boots(rulesText='Your steps make no sound. You have advantage on Dexterity checks '
                                         'to move silently. Wear them.'))[0]
        table = found(items, 'loot-1-0')
        for prose in ('Your steps make no sound.', 'You have advantage on Dexterity checks to move silently.'):
            with self.subTest(prose=prose):
                self.assertTrue(treasure.premature_disclosure(prose, list(items.values()), table.events))
        self.assertFalse(treasure.premature_disclosure('You wear them.', list(items.values()), table.events))
        # An observation cannot publish an unidentified property either, so the quote stays private.
        reveals, refused = table.beat([act('loot-1-0', 'observed', 3, observation='Your steps make no sound.')],
                                      {3: 'mira'})
        self.assertEqual(reveals, [])
        self.assertIn('restates properties', refused[0]['reason'])
        self.assertTrue(treasure.premature_disclosure('Your steps make no sound.', list(items.values()),
                                                      table.events))
        table.beat([act('loot-1-0', 'identified', 4, method='shortRest', attempt=rest())], {4: 'mira'})
        self.assertFalse(treasure.premature_disclosure('You have advantage on Dexterity checks to move silently.',
                                                       list(items.values()), table.events))


class PriceTableTest(unittest.TestCase):
    def test_waterdeep_house_rule_prices_are_locked(self):
        expected = {'common': (80, 40), 'uncommon': (400, 200), 'rare': (2000, 1000),
                    'very rare': (8000, 4000), 'legendary': (30000, 15000)}
        self.assertEqual(treasure.VALUES, {rarity: prices[0] for rarity, prices in expected.items()})
        for rarity, (permanent, consumable) in expected.items():
            for is_consumable, value in ((False, permanent), (True, consumable)):
                item = {'magical': True, 'rarity': rarity, 'consumable': is_consumable}
                with self.subTest(rarity=rarity, consumable=is_consumable):
                    self.assertEqual(treasure.table_value(item), value)
                    self.assertEqual(treasure.resale_value(treasure.table_value(item)), value / 2)
        self.assertEqual(treasure.price_text({'magical': True, 'rarity': 'common', 'consumable': True}),
                         'Table value 40 gp. Sale value 20 gp.')

    def test_artifacts_have_no_standard_value(self):
        item = read_one(boots(rarity='Artifact'))[0]['loot-1-0']
        self.assertFalse(item['definitionMissing'])
        self.assertEqual(treasure.price_text(item), 'No standard value is listed.')

    def test_scroll_with_zero_catalog_value_is_priced_by_rarity(self):
        scroll = boots(name='Scroll of Mapping (Uncommon)', concreteBaseForm='Parchment scroll covered in arcane script',
                       value=0, value_raw='0 gp', rulesText='Read it to map the surrounding area for one hour.')
        item = read_one(scroll, ('Scroll of Mapping (Uncommon)',))[0]['loot-1-0']
        self.assertEqual(treasure.price_text(item), 'Table value 400 gp. Sale value 200 gp.')


if __name__ == '__main__':
    unittest.main()
