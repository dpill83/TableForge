"""Playtest follow-ups: drinking a potion can name it, and name-only lines stay out of the transcript."""
import json
import unittest

import treasure
from test_treasure_rules import act, cartridge_items, found, read_one

VIAL, OTHER_VIAL = 'loot-1-0', 'loot-1-1'
# Restates the rules text: kept only because drinking identifies the potion.
DRINK = 'Warmth spreads as Bram regains Hit Points and the dose is spent.'


def poison(**extra):
    return {'id': 1, 'name': 'Potion of Poison', 'concreteBaseForm': 'Vial of green liquid', 'rarity': 'Uncommon',
            'category': 'Potion', 'rewardType': 'consumable', 'rulesText': 'You take 4d6 Poison damage.',
            'attunement': {'required': False}, **extra}


class ConsumeIdentifiesTest(unittest.TestCase):
    def drink(self, items, item_id, **extra):
        table = found(items, *items)
        reveals, refused = table.beat([act(item_id, 'consumed', 3, **extra)], {3: 'bram'})
        return table, reveals, refused

    def test_an_observed_effect_names_the_potion(self):
        items = cartridge_items()
        table, reveals, refused = self.drink(items, VIAL, effectObserved=True, observation=DRINK)
        self.assertEqual([(r['itemId'], r['key']) for r in reveals], [(VIAL, 'identified'), (VIAL, 'consumed')], refused)
        self.assertIn('Vial of red liquid (item 1) is Potion of Healing.', reveals[0]['text'])
        self.assertEqual(reveals[0]['identification']['method'], 'consumed')
        self.assertIn('Bram regains Hit Points', reveals[1]['text'])
        self.assertEqual(refused, [])
        rows = {row['id']: row for row in treasure.journal(table.events)}
        self.assertEqual(rows[VIAL]['status'], 'Consumed')
        self.assertNotIn('Potion of Healing', ' '.join(d['text'] for d in rows[OTHER_VIAL]['details']))
        # Prose in the same response may now use the name.
        self.assertIsNone(treasure.premature_disclosure('Bram drinks the potion of healing.', list(items.values()),
                                                        table.events[:-1], reveals))

    def test_a_hidden_or_unclear_effect_stays_unnamed(self):
        for extra in ({}, {'observation': 'Bram feels nothing yet.'}, {'effectObserved': False, 'observation': DRINK}):
            with self.subTest(**extra):
                _, reveals, _ = self.drink(cartridge_items(), VIAL, **extra)
                self.assertEqual([r['key'] for r in reveals], ['consumed'])
                self.assertNotIn('Potion of Healing', reveals[0]['text'])

    def test_reveal_conditions_keep_the_name_hidden(self):
        # A delayed effect: the authored hidden section stays hidden, and so does the name.
        record = poison(rulesText='You feel refreshed.\nCurse: Hours later you take 4d6 Poison damage.',
                        specialRevealConditions='Identify reveals the curse.')
        items = read_one(record, names=('Potion of Poison',))[0]
        _, reveals, _ = self.drink(items, 'loot-1-0', effectObserved=True, observation='Bram retches.')
        self.assertEqual([r['key'] for r in reveals], ['consumed'])
        self.assertNotIn('Potion of Poison', reveals[0]['text'])

    def test_an_identified_potion_is_not_named_twice(self):
        items = cartridge_items()
        table = found(items, *items)
        table.beat([act(VIAL, 'identified', 3, method='taste')], {3: 'bram'})
        reveals, _ = table.beat([act(VIAL, 'consumed', 4, effectObserved=True)], {4: 'bram'})
        self.assertEqual([r['key'] for r in reveals], ['consumed'])


class TranscriptDetailsTest(unittest.TestCase):
    def test_name_only_seen_lines_stay_out_of_the_transcript(self):
        items = cartridge_items()
        table = found(items, *items)
        seen = json.loads(table.events[0]['body'])['reveals']
        self.assertEqual([r['text'] for r in seen][0], 'Vial of red liquid (item 1).')
        self.assertEqual(treasure.transcript_details(seen), [])
        handled = json.loads(table.events[1]['body'])['reveals']
        self.assertEqual(treasure.transcript_details(handled), [r['text'] for r in handled])
        self.assertEqual(len(treasure.journal(table.events)[0]['details']), 2)

    def test_one_pickup_reads_as_one_line(self):
        # Playtest: a key seen, handled and taken in one response printed three "Choir key." lines.
        key = {'id': 'choir-key', 'roomNumber': 7, 'treasureIndex': 0, 'visibleName': 'Choir key',
               'visibleDescription': 'A small steel key.', 'source': 'Quest item', 'magical': False,
               'unpriced': True}
        records = [{'itemId': 'choir-key', 'stage': 'seen'},
                   act('choir-key', 'handled', 1, taken=True)]
        reveals = treasure.resolve(records, {'choir-key': key}, [], {7}, {1: 'george'})
        self.assertEqual([r['key'] for r in reveals], ['seen', 'handled', 'taken'])
        self.assertEqual(treasure.transcript_details(reveals),
                         ['Choir key. A small steel key. It feels like ordinary gear. Carried by the party.'])

    def test_different_items_keep_their_own_lines(self):
        reveals = [{'itemId': 'a', 'key': 'seen', 'text': 'Rope. Coiled hemp.', 'name': 'Rope'},
                   {'itemId': 'b', 'key': 'seen', 'text': 'Lamp. Brass.', 'name': 'Lamp'},
                   {'itemId': 'a', 'key': 'taken', 'text': 'Rope. Carried by the party.', 'name': 'Rope'},
                   # Saves from before reveals carried a name are left as they were.
                   {'itemId': 'b', 'key': 'taken', 'text': 'Lamp. Carried by the party.'}]
        self.assertEqual(treasure.transcript_details(reveals),
                         ['Rope. Coiled hemp. Carried by the party.', 'Lamp. Brass.', 'Lamp. Carried by the party.'])


if __name__ == '__main__':
    unittest.main()
