"""Guards for the second review of item reveals: each test pins one rule the fix round added or protected."""
import json
import time
import unittest

import treasure
from test_treasure_rules import (CLOAK, FIRST_VIAL, SECOND_VIAL, Table, act, boots, cartridge_items, found,
                                 read_one, rest)

CURSED_BOOTS = 'Your steps make no sound.\nCurse: You cannot remove them.'
SPELL = {'casting': 'spell', 'eligible': True}


def identify(item_id, message, start=0, **extra):
    return act(item_id, 'identified', message, method='identify', attempt=rest(1, startMinute=start, **SPELL), **extra)


def one(rules, conditions=None, **extra):
    record = boots(rulesText=rules, **extra)
    if conditions is not None:
        record['specialRevealConditions'] = conditions
    return read_one(record)[0]


class LabelOnItsOwnLineTest(unittest.TestCase):
    """B1: a label with nothing after it gates what follows it; raw properties are never published."""

    def identified_text(self, items):
        table = found(items, 'loot-1-0')
        reveals, refused = table.beat([identify('loot-1-0', 3)], {3: 'mira'})
        return reveals, refused

    def test_heading_label_gates_the_following_lines(self):
        items = one('While wearing the cloak, add 1 to AC and saves.\n**Curse.**\n'
                    'The clasp locks and the wearer cannot remove the cloak.')
        item = items['loot-1-0']
        self.assertFalse(item['definitionMissing'])
        self.assertEqual(item['ordinaryProperties'], 'While wearing the cloak, add 1 to AC and saves.')
        self.assertEqual(item['gated'], ['The clasp locks and the wearer cannot remove the cloak.'])
        reveals, _ = self.identified_text(items)
        self.assertIn('add 1 to AC and saves', reveals[0]['text'])
        for hidden in ('Curse', 'clasp', 'remove'):
            self.assertNotIn(hidden, reveals[0]['text'])

    def test_label_before_bullets_gates_every_bullet(self):
        items = one('Your steps make no sound.\nCurse:\n- You cannot remove them.\n- Your feet ache at dawn.\n\n'
                    '- They squeak in rain.')
        item = items['loot-1-0']
        self.assertIn('Your feet ache at dawn.', item['gated'][0])
        self.assertIn('They squeak in rain.', item['gated'][0])
        reveals, _ = self.identified_text(items)
        for hidden in ('remove', 'ache', 'squeak'):
            self.assertNotIn(hidden, reveals[0]['text'])

    def test_heading_label_stops_at_the_next_label(self):
        item = one('Your steps make no sound.\n**Curse.**\nYou cannot remove them.\n'
                   'Secret: The heels hide a key.')['loot-1-0']
        self.assertEqual(item['gated'], ['You cannot remove them.', 'The heels hide a key.'])

    def test_second_line_of_a_curse_paragraph_stays_gated(self):
        items = one('Your steps make no sound.\nCurse: You cannot remove them.\nYour feet bleed at dawn.\n\n'
                    'They fit any size.')
        item = items['loot-1-0']
        self.assertEqual(item['gated'], ['You cannot remove them. Your feet bleed at dawn.'])
        self.assertIn('They fit any size.', item['ordinaryProperties'])
        reveals, _ = self.identified_text(items)
        self.assertNotIn('bleed', reveals[0]['text'])

    def test_label_with_nothing_after_it_marks_the_definition_missing(self):
        items, _, ignored, data = read_one(boots(rulesText='Your steps make no sound.\nCurse:'))
        self.assertTrue(items['loot-1-0']['definitionMissing'])
        self.assertIn('gated label with no text', items['loot-1-0']['missingReason'])
        self.assertIn('gated label with no text', treasure.missing_definitions(data['rooms'], items, ignored)[0])
        reveals, refused = self.identified_text(items)
        self.assertEqual(reveals, [])
        self.assertIn('definition is missing', refused[0]['reason'])

    def test_identification_never_falls_back_to_raw_properties(self):
        items = one('**Curse.**\nYou cannot remove them.')
        self.assertEqual(items['loot-1-0']['ordinaryProperties'], '')
        reveals, _ = self.identified_text(items)
        self.assertNotIn('remove', reveals[0]['text'])
        self.assertNotIn('Curse', reveals[0]['text'])


class ConditionalClauseTest(unittest.TestCase):
    """B2 and M27: a conditional clause never opens a gated section on its own."""

    def gated(self, items, method, message=3, actor='mira'):
        table = found(items, 'loot-1-0')
        record = identify('loot-1-0', message) if method == 'identify' else act(
            'loot-1-0', 'identified', message, method='shortRest', attempt=rest())
        reveals, refused = table.beat([record, act('loot-1-0', 'exception', message, method=method, triggerMet=True)],
                                      {message: actor})
        return [reveal['key'] for reveal in reveals], [entry['reason'] for entry in refused]

    def test_conditional_clauses_do_not_open_the_section(self):
        cases = {
            'Identify reveals the curse only after the wearer attunes.': ('identify', 'only after attunement'),
            'Identify reveals the curse, but only after a Short Rest while attuned.': ('identify', 'cannot verify'),
            'Casting identify while attuned reveals the curse.': ('identify', 'only after attunement'),
            'Identify reveals the curse only when cast by a cleric of Tyr.': ('identify', 'cannot verify'),
        }
        for conditions, (method, reason) in cases.items():
            with self.subTest(conditions=conditions):
                keys, refused = self.gated(one(CURSED_BOOTS, conditions, attunement={'required': True}), method)
                self.assertEqual(keys, ['identified'])
                self.assertIn(reason, refused[0])

    def test_a_secret_opened_only_for_dwarves_stays_hidden(self):
        items = one('Your steps make no sound.\nSecret: The heels hide a key.',
                    "A short rest reveals the item's secret if the bearer is a dwarf.")
        self.assertEqual(items['loot-1-0']['gatedRevealUnverifiable'], ['shortRest'])
        keys, refused = self.gated(items, 'shortRest')
        self.assertEqual(keys, ['identified'])
        self.assertIn('cannot verify', refused[0])

    def test_clauses_that_already_stay_hidden(self):
        for conditions, opened in (
                ('Identify does not reveal the curse unless the wearer is attuned.', set()),
                ('Identify does not reveal the curse.', set()),
                ('Neither Identify nor a Short Rest reveals the curse.', set()),
                ('The curse stays hidden until the wearer attunes.', set()),
                ('Identify will not reveal the curse; a short rest reveals the curse.', {'shortRest'})):
            with self.subTest(conditions=conditions):
                allows, after, unverifiable, excludes = treasure.condition_methods(conditions)
                self.assertEqual(allows | after | unverifiable, opened)
                self.assertEqual(excludes, set())
        keys, refused = self.gated(one(CURSED_BOOTS, 'Identify does not reveal the curse.'), 'identify')
        self.assertEqual(keys, ['identified'])
        self.assertIn('does not let identify', refused[0])

    def test_neither_method_reveals_this_blocks_only_the_gated_part(self):
        items = one(CURSED_BOOTS, 'Neither Identify nor a Short Rest reveals this.')
        self.assertEqual(items['loot-1-0']['excludedMethods'], [])
        for method in ('identify', 'shortRest'):
            with self.subTest(method=method):
                keys, refused = self.gated(items, method)
                self.assertEqual(keys, ['identified'])
                self.assertIn('does not let', refused[0])

    def test_identification_failing_still_excludes_the_method(self):
        allows, after, unverifiable, excludes = treasure.condition_methods('Short Rest identification fails.')
        self.assertEqual(excludes, {'shortRest'})

    def test_after_attunement_opens_once_attunement_is_recorded(self):
        items = one(CURSED_BOOTS, 'Identify reveals the curse only after the wearer attunes.',
                    attunement={'required': True})
        self.assertEqual(items['loot-1-0']['gatedRevealAfterAttunement'], ['identify'])
        table = found(items, 'loot-1-0')
        attuned, _ = table.beat([act('loot-1-0', 'attuned', 3, method='shortRest', attempt=rest())], {3: 'bram'},
                                {3: 'I attune to the boots.'})
        self.assertEqual([r['key'] for r in attuned], ['attuned'])
        reveals, refused = table.beat([identify('loot-1-0', 4),
                                       act('loot-1-0', 'exception', 4, method='identify', triggerMet=True)],
                                      {4: 'mira'})
        self.assertEqual([r['key'] for r in reveals], ['identified', 'gated'], refused)


class StemTest(unittest.TestCase):
    """B3 part 1: inflections of one word compare equal."""

    def test_inflections_share_a_stem(self):
        for family in (('curse', 'cursed', 'curses', 'cursing'), ('remove', 'removed', 'removes', 'removing'),
                       ('lock', 'locks', 'locked', 'locking'), ('property', 'properties'),
                       ('clasp', 'clasps', 'clasped'), ('anchor', 'anchors', 'anchored'),
                       ('attune', 'attuned', 'attunes', 'attuning'), ('wear', 'wears', 'wearing'),
                       ('stop', 'stops', 'stopped', 'stopping'), ('hex', 'hexes', 'hexed')):
            with self.subTest(family=family):
                self.assertEqual({treasure.stem(word) for word in family}, {treasure.stem(family[0])})

    def test_distinct_words_keep_distinct_stems(self):
        for left, right in (('cure', 'curse'), ('glass', 'glas'), ('cloak', 'clock'), ('hex', 'hen')):
            with self.subTest(pair=(left, right)):
                self.assertNotEqual(treasure.stem(left), treasure.stem(right))


class ForeshadowingTest(unittest.TestCase):
    """B3 parts 2 and 3: words that foreshadow the curse, and short verbatim sentences, before the trigger."""

    PROSE = ('The cloak is cursed.', 'Bram realises the cloak is cursed and will not come off.', 'The clasp locks.',
             'You cannot remove it willingly.', 'It leaves a dark anchor-shaped mark.',
             'The shoulder cloak seems hexed.', 'Item 3 refuses to come off.')

    def setUp(self):
        self.items = cartridge_items()
        self.table = found(self.items, FIRST_VIAL, SECOND_VIAL, CLOAK)
        attuned, _ = self.table.beat([act(CLOAK, 'attuned', 3, method='shortRest', attempt=rest())], {3: 'bram'},
                                     {3: 'I attune to the cloak.'})
        self.assertEqual([r['key'] for r in attuned], ['attuned'])

    def disclosed(self, prose):
        return treasure.premature_disclosure(prose, list(self.items.values()), self.table.events)

    def trigger(self):
        reveals, refused = self.table.beat([act(CLOAK, 'exception', 4, method='event', triggerMet=True)], {4: 'bram'})
        self.assertEqual([r['key'] for r in reveals], ['gated'], refused)

    def test_prose_is_rejected_before_the_trigger_and_allowed_after(self):
        for prose in self.PROSE:
            with self.subTest(prose=prose):
                self.assertEqual(self.disclosed(prose), CLOAK)
        self.trigger()
        for prose in self.PROSE:
            with self.subTest(prose=prose, after=True):
                self.assertIsNone(self.disclosed(prose))

    def test_foreshadowing_about_something_else_is_allowed(self):
        for prose in ('The cursed crypt lies beyond the quay.', 'The lantern will not come off its hook.',
                      'Bram cannot remove the stuck lid.', 'Mira mutters a hex at the rain.'):
            with self.subTest(prose=prose):
                self.assertIsNone(self.disclosed(prose))

    def test_observations_cannot_foreshadow(self):
        reveals, refused = self.table.beat([
            act(CLOAK, 'observed', 5, observation='It will not come off.'),
            act(CLOAK, 'observed', 5, observation='The cloak seems hexed and refuses to come off.'),
            act(CLOAK, 'observed', 5, observation='The clasp locks.'),
            act(CLOAK, 'observed', 5, observation='The wool smells of rain.'),
        ], {5: 'bram'})
        self.assertEqual([r['text'] for r in reveals], ['Shoulder cloak (item 3). The wool smells of rain.'])
        self.assertEqual(len(refused), 3)
        self.assertTrue(all('hidden property' in entry['reason'] for entry in refused))

    def test_a_short_hidden_sentence_quoted_verbatim_leaks(self):
        items = one('Your steps make no sound.\nCurse: It bites. You cannot remove them.')
        table = found(items, 'loot-1-0')
        self.assertEqual(treasure.premature_disclosure('Then it bites.', list(items.values()), table.events),
                         'loot-1-0')
        self.assertIsNone(treasure.premature_disclosure('The dog bites the postman hard.', list(items.values()),
                                                        table.events))


class EventTriggerTest(unittest.TestCase):
    """B4, M2, M7a and M7b: an event reveal needs earlier, recorded, cited handling and is audited."""

    def setUp(self):
        # A cursed cloak that does not require attunement and has no authored condition.
        self.items = read_one(boots(rulesText='Add 1 to AC.\nCurse: The clasp locks and you cannot remove the cloak.',
                                    name='Cloak of Snaring', concreteBaseForm='Wool cloak'), ('Cloak of Snaring',))[0]
        self.table = Table(self.items)
        self.table.beat([{'itemId': 'loot-1-0', 'stage': 'seen'}], {})

    def event(self, message, contributions, **extra):
        return self.table.beat([act('loot-1-0', 'exception', message, method='event', triggerMet=True, **extra)],
                               contributions)

    def test_an_event_needs_handling_in_an_earlier_response(self):
        reveals, refused = self.table.beat([act('loot-1-0', 'handled', 2),
                                            act('loot-1-0', 'exception', 2, method='event', triggerMet=True)],
                                           {2: 'mira'})
        self.assertEqual([r['key'] for r in reveals], ['handled'])
        self.assertIn('earlier response', refused[0]['reason'])
        self.assertEqual(self.table.audits, [])

    def test_an_identify_trigger_needs_handling_in_an_earlier_response(self):
        items = one(CURSED_BOOTS, 'Identify reveals the curse.')
        table = Table(items)
        table.beat([{'itemId': 'loot-1-0', 'stage': 'seen'}], {})
        reveals, refused = table.beat([act('loot-1-0', 'handled', 2), identify('loot-1-0', 2),
                                       act('loot-1-0', 'exception', 2, method='identify', triggerMet=True)],
                                      {2: 'mira'})
        self.assertEqual([r['key'] for r in reveals], ['handled', 'identified'])
        self.assertIn('not handled in an earlier response', refused[0]['reason'])

    def test_an_event_needs_a_cited_message_from_an_earlier_handler(self):
        self.table.beat([act('loot-1-0', 'handled', 2)], {2: 'mira'})
        reveals, refused = self.event(3, {})
        self.assertEqual(reveals, [])
        self.assertIn('current IC contribution', refused[0]['reason'])
        reveals, refused = self.event(4, {4: 'bram'})
        self.assertEqual(reveals, [])
        self.assertIn('handled this item in an earlier response', refused[0]['reason'])
        # Bram touching it in the same response is not earlier handling.
        reveals, refused = self.table.beat([act('loot-1-0', 'observed', 5, observation='The wool is damp.'),
                                            act('loot-1-0', 'exception', 5, method='event', triggerMet=True)],
                                           {5: 'bram'})
        self.assertEqual([r['key'] for r in reveals], ['observed-1'])
        self.assertIn('handled this item in an earlier response', refused[0]['reason'])
        self.assertEqual(self.table.audits, [])

    def test_an_event_needs_trigger_met_and_ignores_condition_met(self):
        self.table.beat([act('loot-1-0', 'handled', 2)], {2: 'mira'})
        for extra in ({'triggerMet': False}, {'triggerMet': None, 'conditionMet': True}):
            with self.subTest(extra=extra):
                reveals, refused = self.table.beat([act('loot-1-0', 'exception', 3, method='event', **extra)],
                                                   {3: 'mira'})
                self.assertEqual(reveals, [])
                self.assertIn('triggerMet:true', refused[0]['reason'])

    def test_condition_met_does_not_open_a_closed_method(self):
        items = cartridge_items()
        table = found(items, CLOAK)
        reveals, refused = table.beat([
            act(CLOAK, 'identified', 3, method='shortRest', attempt=rest(), conditionMet=True),
            act(CLOAK, 'exception', 3, method='shortRest', triggerMet=True, conditionMet=True),
        ], {3: 'bram'})
        self.assertEqual([r['key'] for r in reveals], ['identified'])
        self.assertIn('does not let shortRest', refused[0]['reason'])

    def test_an_item_left_elsewhere_cannot_trigger(self):
        self.table.beat([act('loot-1-0', 'handled', 2)], {2: 'mira'})
        self.table.locations = {5}
        reveals, refused = self.event(3, {3: 'mira'})
        self.assertEqual(reveals, [])
        self.assertIn('left in another area', refused[0]['reason'])

    def test_an_event_on_an_attunement_item_needs_that_attunement(self):
        # The authored condition never mentions attunement, but the item requires it.
        items = one(CURSED_BOOTS, 'Identify does not reveal the curse.', attunement={'required': True})
        self.assertFalse(items['loot-1-0']['triggerNeedsAttunement'])
        table = found(items, 'loot-1-0')
        reveals, refused = table.beat([act('loot-1-0', 'exception', 3, method='event', triggerMet=True)], {3: 'mira'})
        self.assertEqual(reveals, [])
        self.assertIn("this character's attunement", refused[0]['reason'])

    def test_a_valid_event_publishes_and_writes_an_audit(self):
        self.table.beat([act('loot-1-0', 'handled', 2)], {2: 'mira'})
        reveals, refused = self.event(3, {3: 'mira'})
        self.assertEqual(refused, [])
        self.assertEqual(reveals[0]['key'], 'gated')
        self.assertIn('you cannot remove the cloak', reveals[0]['text'])
        self.assertEqual(self.table.audits, [{'kind': 'gated', 'itemId': 'loot-1-0', 'number': 1,
                                              'method': 'event', 'sourceMessageId': 3, 'playerId': 'mira',
                                              'text': reveals[0]['text']}])


class AttunementCitationTest(unittest.TestCase):
    """S2: attunement is credited only to a message that declares it."""

    def setUp(self):
        self.items = cartridge_items()
        self.table = found(self.items, CLOAK)

    def attune(self, message, author, text):
        return self.table.beat([act(CLOAK, 'attuned', message, method='shortRest', attempt=rest())],
                               {message: author}, {message: text})

    def test_an_unrelated_message_cannot_attune(self):
        reveals, refused = self.attune(3, 'mira', 'I look around.')
        self.assertEqual(reveals, [])
        self.assertIn('does not declare attuning', refused[0]['reason'])
        self.assertEqual(self.table.audits, [])

    def test_attuning_message_is_audited(self):
        reveals, _ = self.attune(4, 'bram', 'I spend the rest bonding with it.')
        self.assertEqual(reveals[0]['attunedBy'], 'bram')
        self.assertEqual(self.table.audits[0]['kind'], 'attuned')
        self.assertEqual((self.table.audits[0]['playerId'], self.table.audits[0]['sourceMessageId']), ('bram', 4))

    def test_a_message_about_the_item_can_attune(self):
        reveals, _ = self.attune(5, 'mira', 'I sit with the shoulder cloak across my knees for an hour.')
        self.assertEqual(reveals[0]['attunedBy'], 'mira')


class ObservationPropertyTest(unittest.TestCase):
    """S1: observations cannot publish ordinary properties before identification."""

    def test_vial_rules_text_cannot_be_observed(self):
        items = cartridge_items()
        table = found(items, FIRST_VIAL)
        rules = ('Drink it as a Bonus Action or use that action to give it to a creature within 5 feet. '
                 'The drinker regains 2d4 + 2 Hit Points and the dose is spent.')
        reveals, refused = table.beat([act(FIRST_VIAL, 'observed', 3, observation=rules),
                                       act(FIRST_VIAL, 'observed', 3, observation='Whoever drinks it regains Hit Points.')],
                                      {3: 'mira'})
        self.assertEqual(reveals, [])
        self.assertEqual(len(refused), 2)
        self.assertNotIn('2d4', json.dumps(table.events))
        self.assertTrue(treasure.premature_disclosure('The drinker regains 2d4 + 2 Hit Points and the dose is spent.', list(items.values()),
                                                      table.events))
        identified, _ = table.beat([identify(FIRST_VIAL, 4)], {4: 'mira'})
        self.assertEqual([r['key'] for r in identified], ['identified'])
        reveals, _ = table.beat([act(FIRST_VIAL, 'observed', 5, observation='Whoever drinks it regains Hit Points.')],
                                {5: 'mira'})
        self.assertEqual([r['key'] for r in reveals], ['observed-1'])


class DroppedAndPartedTest(unittest.TestCase):
    """S3: an item can be left behind or leave the party, which ends 'taken'."""

    def setUp(self):
        self.items = cartridge_items()
        self.table = found(self.items, FIRST_VIAL)
        self.table.beat([act(FIRST_VIAL, 'taken', 3)], {3: 'mira'})

    def status(self):
        return [row['status'] for row in treasure.journal(self.table.events)]

    def test_a_dropped_item_stays_where_it_was_left(self):
        self.table.locations = {5}
        dropped, _ = self.table.beat([act(FIRST_VIAL, 'dropped', 4)], {4: 'mira'})
        self.assertEqual(dropped[0]['key'], 'dropped')
        self.assertEqual(dropped[0]['room'], 5)
        self.assertEqual(self.status(), ['Left behind'])
        self.table.locations = {1}
        reveals, refused = self.table.beat([identify(FIRST_VIAL, 5)], {5: 'mira'})
        self.assertEqual(reveals, [])
        self.assertIn('left in another area', refused[0]['reason'])
        self.table.locations = {5}
        retaken, _ = self.table.beat([act(FIRST_VIAL, 'taken', 6)], {6: 'mira'})
        self.assertEqual(retaken[0]['key'], 'taken-2')
        self.assertEqual(self.status(), ['Handled'])
        self.table.locations = {1}
        reveals, _ = self.table.beat([identify(FIRST_VIAL, 7)], {7: 'mira'})
        self.assertEqual([r['key'] for r in reveals], ['identified'])

    def test_dropping_needs_a_carried_item_and_one_area(self):
        self.table.locations = {2, 3}
        reveals, refused = self.table.beat([act(FIRST_VIAL, 'dropped', 4)], {4: 'mira'})
        self.assertEqual(reveals, [])
        self.assertIn('roomNumber', refused[0]['reason'])
        reveals, _ = self.table.beat([act(FIRST_VIAL, 'dropped', 5, roomNumber=3)], {5: 'mira'})
        self.assertEqual(reveals[0]['room'], 3)
        reveals, refused = self.table.beat([act(FIRST_VIAL, 'dropped', 6, roomNumber=3)], {6: 'mira'})
        self.assertIn('only an item the party carries', refused[0]['reason'])

    def test_a_parted_item_accepts_no_more_records(self):
        parted, _ = self.table.beat([act(FIRST_VIAL, 'parted', 4)], {4: 'mira'})
        self.assertEqual(parted[0]['text'], 'Vial of red liquid (item 1). No longer with the party.')
        self.assertEqual(self.status(), ['Gone'])
        reveals, refused = self.table.beat([identify(FIRST_VIAL, 5)], {5: 'mira'})
        self.assertEqual(reveals, [])
        self.assertIn('left the party', refused[0]['reason'])


class LocationAndAttemptTest(unittest.TestCase):
    """M6a and M8c."""

    def test_a_first_sighting_needs_an_occupied_area(self):
        table = Table(cartridge_items(), location=5)
        reveals, refused = table.beat([{'itemId': FIRST_VIAL, 'stage': 'seen'}], {})
        self.assertEqual(reveals, [])
        self.assertIn('not in an area the party occupies', refused[0]['reason'])

    def test_one_character_cannot_run_overlapping_attempts(self):
        table = found(cartridge_items(), FIRST_VIAL, SECOND_VIAL)
        reveals, refused = table.beat([identify(FIRST_VIAL, 3), identify(SECOND_VIAL, 3)], {3: 'mira'})
        self.assertEqual([r['itemId'] for r in reveals], [FIRST_VIAL])
        self.assertIn('overlaps another attempt', refused[0]['reason'])

    def test_separate_or_sequential_attempts_both_count(self):
        table = found(cartridge_items(), FIRST_VIAL, SECOND_VIAL)
        reveals, refused = table.beat([identify(FIRST_VIAL, 3), identify(SECOND_VIAL, 4, start=1)],
                                      {3: 'mira', 4: 'bram'})
        self.assertEqual(len(reveals), 2, refused)
        table = found(cartridge_items(), FIRST_VIAL, SECOND_VIAL)
        reveals, refused = table.beat([identify(FIRST_VIAL, 3), identify(SECOND_VIAL, 3, start=1)], {3: 'mira'})
        self.assertEqual(len(reveals), 2, refused)


class SameResponseNameTest(unittest.TestCase):
    """M10b and M10c: prose may name an item only when its identification in this response was accepted."""

    def setUp(self):
        self.items = cartridge_items()
        self.table = found(self.items, FIRST_VIAL, SECOND_VIAL, CLOAK)

    def test_accepted_identification_allows_the_name(self):
        reveals, refused = treasure.resolve([identify(CLOAK, 3)], self.items, self.table.events, {1}, {3: 'mira'}), []
        self.assertEqual([r['key'] for r in reveals], ['identified'])
        self.assertIsNone(treasure.premature_disclosure('It is a Cloak of Protection.', list(self.items.values()),
                                                        self.table.events, reveals))

    def test_refused_identification_keeps_the_name_private(self):
        refused = []
        reveals = treasure.resolve([act(CLOAK, 'identified', 3, method='identify', attempt=rest(1, casting='spell'))],
                                   self.items, self.table.events, {1}, {3: 'mira'}, rejected=refused)
        self.assertEqual(reveals, [])
        self.assertEqual(len(refused), 1)
        self.assertEqual(treasure.premature_disclosure('It is a Cloak of Protection.', list(self.items.values()),
                                                       self.table.events, reveals), CLOAK)


class CurseFalsePositiveTest(unittest.TestCase):
    """S5: ordinary rules that mention curses publish; genuine labels stay gated."""

    def test_ordinary_curse_mentions_are_not_gated(self):
        for rules in ('As an action, you can end one curse affecting a creature you touch.',
                      'The blade deals an extra 1d6 damage to cursed creatures.',
                      'You can cast Remove-Curse from the staff once per day.',
                      'You have advantage on saving throws against curses.',
                      'You can break the curse of lycanthropy on a willing creature.',
                      'You can see in darkness. Secret: doors within 30 feet glow faintly to you.'):
            with self.subTest(rules=rules):
                item = one(rules)['loot-1-0']
                self.assertEqual(item['gated'], [])
                self.assertFalse(item['definitionMissing'])
                self.assertEqual(item['ordinaryProperties'], rules)

    def test_personality_is_flavor_on_an_item_that_is_not_sentient(self):
        item = one('You can see in darkness.\nPersonality. The ring hums softly.')['loot-1-0']
        self.assertEqual(item['gated'], [])
        self.assertIn('hums softly', item['ordinaryProperties'])
        item = one('This sentient ring speaks Common.\nPersonality. The ring hums softly.')['loot-1-0']
        self.assertEqual(item['gated'], ['The ring hums softly.'])

    def test_a_description_naming_a_curse_of_something_else_is_complete(self):
        items, *_ = read_one(boots(description='Forged to fight the curse of undeath.'))
        self.assertFalse(items['loot-1-0']['definitionMissing'])
        items, *_ = read_one(boots(description='The curse of this boot binds its wearer.'))
        self.assertTrue(items['loot-1-0']['definitionMissing'])

    def test_genuine_labels_stay_gated(self):
        for rules, hidden in ((CURSED_BOOTS, 'You cannot remove them.'),
                              ('Your steps make no sound.\n**Curse.**\nYou cannot remove them.', 'You cannot remove them.'),
                              ('Your steps make no sound. Curse. You cannot remove them.', 'You cannot remove them.'),
                              ('Your steps make no sound.\nSecret: Speak the command word to open the heel.',
                               'Speak the command word to open the heel.'),
                              ('Your steps make no sound. These boots are cursed and pinch.',
                               'These boots are cursed and pinch.')):
            with self.subTest(rules=rules):
                self.assertEqual(one(rules)['loot-1-0']['gated'], [hidden])


class LoadingTest(unittest.TestCase):
    """Priority 4: linear condition parsing, null lists and spacing in rarities."""

    def test_long_conditions_parse_quickly_and_are_refused(self):
        started = time.perf_counter()
        self.assertFalse(one(CURSED_BOOTS, ' ' * 100_000)['loot-1-0']['definitionMissing'])
        self.assertLess(time.perf_counter() - started, 1)
        for conditions in ('x but ' + ' ' * 100_000 + 'y', '. ' * 50_000):
            with self.subTest(size=len(conditions)):
                started = time.perf_counter()
                item = one(CURSED_BOOTS, conditions)['loot-1-0']
                self.assertLess(time.perf_counter() - started, 1)
                self.assertTrue(item['definitionMissing'])
                self.assertIn('longer than 3000', item['missingReason'])
        started = time.perf_counter()
        treasure.condition_methods('Identify ' + 'but ' * 20_000 + ' ' * 50_000)
        self.assertLess(time.perf_counter() - started, 1)

    def test_conditions_are_read_only_up_to_the_limit(self):
        padded = 'x' * treasure.MAX_CONDITIONS + '. Identify reveals the curse.'
        self.assertEqual(treasure.condition_methods(padded), (set(), set(), set(), set()))
        self.assertEqual(treasure.condition_methods('Identify reveals the curse.')[0], {'identify'})

    def test_null_treasure_items_means_names_only(self):
        rooms = [{'roomNumber': 1, 'treasure': ['Potion of Healing']}]
        self.assertEqual(treasure.read_report({'rooms': rooms, 'treasureItems': None}), ({}, [], set()))

    def test_rarity_spacing_is_normalized(self):
        item = read_one(boots(rarity=' Very  Rare '))[0]['loot-1-0']
        self.assertFalse(item['definitionMissing'])
        self.assertEqual(item['rarity'], 'very rare')
        self.assertEqual(treasure.price_text(item), 'Table value 8,000 gp. Sale value 4,000 gp.')


if __name__ == '__main__':
    unittest.main()
