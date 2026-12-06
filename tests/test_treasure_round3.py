"""Guards for the third review of item reveals: one test class per finding fixed in round 3."""
import json
import unittest

import treasure
from test_treasure_rules import CLOAK, Table, act, boots, cartridge_items, found, read_one, rest

CURSED_BOOTS = 'Your steps make no sound.\nCurse: You cannot remove them.'
SPELL = {'casting': 'spell', 'eligible': True}


def identify(item_id, message):
    return act(item_id, 'identified', message, method='identify', attempt=rest(1, **SPELL))


def one(rules, conditions=None, **extra):
    record = boots(rulesText=rules, **extra)
    if conditions is not None:
        record['specialRevealConditions'] = conditions
    return read_one(record)[0]


def attuned_cloak():
    items = cartridge_items()
    table = found(items, CLOAK)
    reveals, _ = table.beat([act(CLOAK, 'attuned', 3, method='shortRest', attempt=rest())], {3: 'bram'},
                            {3: 'I attune to the cloak.'})
    assert [r['key'] for r in reveals] == ['attuned']
    return items, table


def trigger(table):
    reveals, refused = table.beat([act(CLOAK, 'exception', 90, method='event', triggerMet=True)], {90: 'bram'})
    assert [r['key'] for r in reveals] == ['gated'], refused


class ConditionSentenceTest(unittest.TestCase):
    """Finding 1: requires, attuned, relative clauses and semicolons keep a condition conditional."""

    OPENED_ONLY_AFTER_ATTUNEMENT = (
        'Revealing the curse requires attunement; Identify reveals the curse.',
        'Identify reveals the curse to a creature attuned to it.',
        'Identify reveals the curse, which requires attunement to trigger.',
    )
    # The third review's sentences that already behaved, and must keep doing so.
    UNCHANGED = {
        'Identify reveals the ordinary properties but not the curse.': ((), (), ()),
        'Neither Identify nor a Short Rest reveals the curse; only Remove Curse or attunement does.': ((), (), ()),
        'The curse is revealed only when the wearer is reduced to 0 Hit Points.': ((), (), ()),
        'Identify reveals the curse until the item is attuned.': ((), (), ('identify',)),
        'Identify and a Short Rest both reveal the curse.': (('identify', 'shortRest'), (), ()),
        'A Short Rest reveals the sentience unless the item chooses to hide it.': ((), (), ('shortRest',)),
        'The curse cannot be detected except by Identify cast at 3rd level or higher.': ((), (), ()),
        'Identify reveals the curse. A Short Rest does not.': (('identify',), (), ()),
        'Identify does not detect the curse, but a Short Rest reveals the curse.': ((), (), ()),
        'Short Rest identification does not reveal the curse.': ((), (), ()),
        'Identify reveals the curse and the secret.': (('identify',), (), ()),
        'Identify reveals the properties. The curse remains hidden even to Identify.': ((), (), ()),
        'Identify reveals the curse to anyone who has attuned to the item before.': ((), (), ('identify',)),
        'Identify, Legend Lore, or a Short Rest reveal the curse.': (('identify', 'shortRest'), (), ()),
        'Identify will not reveal the curse; a short rest reveals the curse.': (('shortRest',), (), ()),
    }

    def test_attunement_conditions_open_only_after_attunement(self):
        for conditions in self.OPENED_ONLY_AFTER_ATTUNEMENT:
            with self.subTest(conditions=conditions):
                self.assertEqual(treasure.condition_methods(conditions), (set(), {'identify'}, set(), set()))

    def test_identify_waits_for_attunement_recorded_earlier(self):
        for conditions in self.OPENED_ONLY_AFTER_ATTUNEMENT:
            with self.subTest(conditions=conditions):
                items = one(CURSED_BOOTS, conditions, attunement={'required': True})
                table = found(items, 'loot-1-0')
                reveals, refused = table.beat([identify('loot-1-0', 3),
                                               act('loot-1-0', 'exception', 3, method='identify', triggerMet=True)],
                                              {3: 'mira'})
                self.assertEqual([r['key'] for r in reveals], ['identified'])
                self.assertIn('only after attunement', refused[0]['reason'])
                table.beat([act('loot-1-0', 'attuned', 4, method='shortRest', attempt=rest())], {4: 'bram'},
                           {4: 'I attune to the boots.'})
                reveals, refused = table.beat([identify('loot-1-0', 5),
                                               act('loot-1-0', 'exception', 5, method='identify', triggerMet=True)],
                                              {5: 'mira'})
                self.assertEqual([r['key'] for r in reveals], ['gated'], refused)

    def test_attunement_mentioned_anywhere_waits_for_attunement(self):
        self.assertEqual(treasure.condition_methods('Identify reveals the curse. Attunement makes it worse.'),
                         (set(), {'identify'}, set(), set()))

    def test_other_conditions_stay_unverifiable(self):
        for conditions in ('Identify reveals the curse to a creature of good alignment.',
                           'Identify reveals the curse, which takes an hour.',
                           'Revealing the curse requires a diamond; Identify reveals the curse.'):
            with self.subTest(conditions=conditions):
                self.assertEqual(treasure.condition_methods(conditions), (set(), set(), {'identify'}, set()))

    def test_a_curse_spell_is_not_a_gated_reveal(self):
        self.assertEqual(treasure.condition_methods('Identify reveals that the staff can cast Bestow Curse.'),
                         (set(), set(), set(), set()))

    def test_sentences_that_already_behaved_are_unchanged(self):
        for conditions, (allows, after, unverifiable) in self.UNCHANGED.items():
            with self.subTest(conditions=conditions):
                found_allows, found_after, found_unverifiable, _ = treasure.condition_methods(conditions)
                self.assertEqual((found_allows, found_after, found_unverifiable),
                                 (set(allows), set(after), set(unverifiable)))


class ForeshadowScopeTest(unittest.TestCase):
    """Findings 2 and 7: foreshadowing anywhere in a paragraph about the item, or led by a pronoun while
    the item is in hand; ordinary narration still passes."""

    REPROS = ('The cloak. It will not come off.', 'He cannot get it off.', 'Bram tugs at the clasp. It does not budge.',
              'Bram struggles; the cloak wont come off.', 'The cloak clings to him.',
              'The cloak feels bound to him now.', 'The clasp seizes shut.', 'It is stuck to him.',
              'The cloak won’t come off.', 'The cloak won‘t come off.', 'Bram tries to take it off, but the cloak holds fast.',
              'The cloak glints.\nIt cant be removed.')
    ORDINARY = ('The cursed crypt lies beyond the quay.', 'The lantern will not come off its hook.',
                'Bram cannot remove the stuck lid.', 'Mira mutters a hex at the rain.',
                'Mira cannot take her eyes off the cloak.', 'Bram leaves the cloak on while he eats.',
                'Bram swings the cloak over his shoulders and fastens the clasp at his throat.',
                'The cloak hangs from his shoulders, its clasp glinting.',
                'The cloak glints.\n\nThe door is stuck.', 'Bram carries the cloak past the cursed crypt.')

    def setUp(self):
        self.items, self.table = attuned_cloak()

    def disclosed(self, prose, pending=()):
        return treasure.premature_disclosure(prose, list(self.items.values()), self.table.events, pending)

    def test_repros_rejected_before_the_trigger_and_allowed_after(self):
        for prose in self.REPROS:
            with self.subTest(prose=prose):
                self.assertEqual(self.disclosed(prose), CLOAK)
        trigger(self.table)
        for prose in self.REPROS:
            with self.subTest(prose=prose, after=True):
                self.assertIsNone(self.disclosed(prose))

    def test_ordinary_narration_passes(self):
        for prose in self.ORDINARY:
            with self.subTest(prose=prose):
                self.assertIsNone(self.disclosed(prose))

    def test_a_paragraph_about_the_item_counts_even_out_of_hand(self):
        items = cartridge_items()
        table = found(items, CLOAK)
        prose = 'Bram lifts the cloak from the chest. The fabric will not come off his hands.'
        self.assertEqual(treasure.premature_disclosure(prose, list(items.values()), table.events), CLOAK)
        separate = prose.replace('. The', '.\n\nThe')
        self.assertIsNone(treasure.premature_disclosure(separate, list(items.values()), table.events))

    def test_a_pronoun_counts_only_while_the_item_is_in_hand(self):
        items = cartridge_items()
        table = found(items, CLOAK)
        self.assertIsNone(treasure.premature_disclosure('He cannot get it off.', list(items.values()), table.events))
        pending = [{'itemId': CLOAK, 'key': 'observed-1', 'text': 'Shoulder cloak. It is damp.'}]
        self.assertEqual(treasure.premature_disclosure('He cannot get it off.', list(items.values()), table.events,
                                                       pending), CLOAK)


class ObservationHoldTest(unittest.TestCase):
    """Finding 3: no observation of an item with an unrevealed gated section reaches the Journal."""

    def test_observations_are_held_back_and_logged_until_the_reveal(self):
        items, table = attuned_cloak()
        hints = ('It clings to him.', 'The fabric holds fast.', 'A dark mark appears.', 'The clasp is silver.')
        reveals, refused = table.beat([act(CLOAK, 'observed', 4, observation=text) for text in hints], {4: 'bram'})
        self.assertEqual(reveals, [])
        self.assertEqual(len(refused), 4)
        self.assertTrue(all('held back' in entry['reason'] and entry['stage'] == 'observed' for entry in refused))
        for text in hints:
            self.assertNotIn(text, json.dumps(table.events))
        trigger(table)
        reveals, refused = table.beat([act(CLOAK, 'observed', 5, observation='A dark mark appears.')], {5: 'bram'})
        self.assertEqual([r['text'] for r in reveals], ['Shoulder cloak (item 1). A dark mark appears.'])
        self.assertEqual(refused, [])


class AttunementMessageTest(unittest.TestCase):
    """Finding 4: the cited message must attune, name the item or call it 'it', and not refuse or ask."""

    def attune(self, text):
        table = found(cartridge_items(), CLOAK)
        return table.beat([act(CLOAK, 'attuned', 3, method='shortRest', attempt=rest())], {3: 'mira'}, {3: text})

    def test_loose_messages_are_refused(self):
        for text in ('I look at the cloak.', 'I hand the cloak to Mira.', 'I bond with my horse.',
                     'Attune? No way, I just sleep.', 'I shoulder my pack and keep watch.',
                     'Should I attune to the cloak?', "I don't attune to the cloak.", 'I refuse to attune to the cloak.'):
            with self.subTest(text=text):
                reveals, refused = self.attune(text)
                self.assertEqual(reveals, [])
                self.assertIn('does not declare attuning', refused[0]['reason'])

    def test_an_attuning_message_is_accepted(self):
        for text in ('I attune to the cloak during a separate Short Rest.', 'I spend the rest bonding with it.',
                     'Holding the shoulder cloak, I tune myself to it.'):
            with self.subTest(text=text):
                reveals, _ = self.attune(text)
                self.assertEqual(reveals[0]['attunedBy'], 'mira')


class CurseStructureTest(unittest.TestCase):
    """Finding 6: a curse is found by label or by the item described as itself cursed, not by the word."""

    def test_ordinary_rules_that_mention_curses_publish(self):
        for rules in ('While holding it, you can cast Bestow Curse.', 'You can cast bestow curse (save DC 15).',
                      'This curse-breaker blade deals extra damage to undead.',
                      '"Curses!" the smith shouted when he forged it. It glows.',
                      'Spellcasters use it to dispel curses and hexes.', 'It removes curses from objects.',
                      'The cursed ground around it is purified.',
                      'A creature cursed by a hag can touch it to end the curse.',
                      'You can expend 1 charge to curse a creature that you can see.',
                      'The target is cursed for 1 minute.'):
            with self.subTest(rules=rules):
                item = one(rules)['loot-1-0']
                self.assertEqual((item['gated'], item['definitionMissing']), ([], False))

    def test_a_description_naming_cursed_objects_is_complete(self):
        items, *_ = read_one(boots(description='It glows near cursed objects.'))
        self.assertFalse(items['loot-1-0']['definitionMissing'])

    def test_an_item_described_as_cursed_stays_gated(self):
        for rules, hidden in (
                ('Your steps make no sound. This item is cursed; you cannot remove them.',
                 'This item is cursed; you cannot remove them.'),
                ('Your steps make no sound. This magical pair is cursed and pinches.', 'This magical pair is cursed and pinches.'),
                ('Your steps make no sound. When removed, the curse remains for a day.', 'When removed, the curse remains for a day.'),
                ('Your steps make no sound. Attuning to them extends the curse to you.',
                 'Attuning to them extends the curse to you.'),
                ('A cursed pair of boots that pinch.', 'A cursed pair of boots that pinch.'),
                ('Your steps make no sound.\nCurse. You cannot remove them.', 'You cannot remove them.'),
                ('Your steps make no sound.\nCursed — You cannot remove them.', 'You cannot remove them.')):
            with self.subTest(rules=rules):
                self.assertEqual(one(rules)['loot-1-0']['gated'], [hidden])
        items, *_ = read_one(boots(description='A cursed pair of boots.'))
        self.assertTrue(items['loot-1-0']['definitionMissing'])


class AttunementReleaseTest(unittest.TestCase):
    """Finding 8: leaving an item behind or parting with it ends attunement; a revealed curse stays revealed."""

    def setUp(self):
        self.items, self.table = attuned_cloak()
        self.table.beat([act(CLOAK, 'taken', 4)], {4: 'bram'})

    def test_dropping_ends_attunement_and_it_can_be_renewed(self):
        trigger(self.table)
        self.table.beat([act(CLOAK, 'dropped', 5)], {5: 'bram'})
        self.assertNotIn(CLOAK, treasure.recorded(self.table.events)[0])
        self.assertIn('gated', treasure.published(self.table.events)[CLOAK])
        self.table.beat([act(CLOAK, 'taken', 6)], {6: 'bram'})
        self.assertIn('gated', treasure.published(self.table.events)[CLOAK])
        reveals, refused = self.table.beat([act(CLOAK, 'attuned', 7, method='shortRest', attempt=rest())], {7: 'bram'},
                                           {7: 'I attune to the cloak again.'})
        self.assertEqual([r['key'] for r in reveals], ['attuned-2'], refused)
        self.assertEqual(treasure.recorded(self.table.events)[0][CLOAK], 'bram')
        self.assertEqual(treasure.journal(self.table.events)[-1]['status'], 'Attuned')

    def test_an_event_after_dropping_needs_attunement_again(self):
        self.table.beat([act(CLOAK, 'dropped', 5)], {5: 'bram'})
        self.table.beat([act(CLOAK, 'taken', 6)], {6: 'bram'})
        reveals, refused = self.table.beat([act(CLOAK, 'exception', 7, method='event', triggerMet=True)], {7: 'bram'})
        self.assertEqual(reveals, [])
        self.assertIn("this character's attunement", refused[0]['reason'])

    def test_parting_ends_attunement(self):
        self.table.beat([act(CLOAK, 'parted', 5)], {5: 'bram'})
        self.assertNotIn(CLOAK, treasure.recorded(self.table.events)[0])


class HandlerTest(unittest.TestCase):
    """Finding 9: only a handling stage makes a character a handler; an observation does not."""

    def test_observation_alone_does_not_count_as_handling(self):
        def reveal(key, by):
            return {'kind': treasure.EVENT, 'body': json.dumps({'messageId': 1, 'reveals': [
                {'itemId': 'x', 'key': key, 'text': 't', 'by': by}]})}
        events = [reveal('handled', 'mira'), reveal('observed-1', 'bram'), reveal('taken', 'cleo'),
                  reveal('identified', 'dov'), reveal('parted', 'eli')]
        self.assertEqual(treasure.recorded(events)[2], {'x': {'mira', 'cleo', 'dov'}})


class PreviewTest(unittest.TestCase):
    """Finding 11: a published gated section no longer keeps narration out of the live preview."""

    def test_preview_returns_after_the_reveal(self):
        items, table = attuned_cloak()
        cloak = [items[CLOAK]]
        table.beat([identify(CLOAK, 4)], {4: 'mira'})
        self.assertTrue(treasure.has_private_details(cloak, treasure.published(table.events)))
        trigger(table)
        self.assertFalse(treasure.has_private_details(cloak, treasure.published(table.events)))
        legacy = {'id': 'x', 'magical': True, 'specialRevealConditions': 'Only the sea reveals it.'}
        self.assertTrue(treasure.has_private_details([legacy], {'x': {'identified': 'known'}}))


if __name__ == '__main__':
    unittest.main()
