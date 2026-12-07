"""Pilot travel itineraries: saved as shared AI-DM context, replaced, cleared, and Pilot-only."""
import unittest
from unittest.mock import patch

import ai
import combat
import server
import test_flow
import travel_offer


class TravelPlanTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    ready_save = test_flow.FlowTest.ready_save
    override = test_flow.FlowTest.override

    def context(self, save_id, purpose='advance'):
        with server.LOCK, server.db() as conn:
            return ai.build_context(server.snapshot(conn, save_id), server.DATA, purpose=purpose)

    def test_itinerary_is_pilot_only_replaceable_clearable_and_reaches_the_ai_dm(self):
        save_id = self.ready_save()
        path = f'/api/saves/{save_id}/travel-plan'
        player = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        log = 'Night 1 — A rope bridge.\n  Check (not yet rolled): DEX DC 13. If it passes: It holds.'
        self.assertIn('Pilot Mode', self.api_error(path, dict(playerId=player, text=log))['error'])
        self.assertIn('player', self.api_error(path, dict(playerId='stranger', pilot=True, text=log))['error'])
        self.assertIn('1 to 12,000', self.api_error(path, dict(playerId=player, pilot=True, text='  '))['error'])
        self.assertIn('no travel itinerary', self.api_error(path, dict(playerId=player, pilot=True, clear=True))['error'])
        self.assertIsNone(self.context(save_id)['travelPlan'])

        saved = self.api(path, dict(playerId=player, pilot=True, text=log))
        self.assertEqual(saved['events'][-1]['kind'], 'travel_plan')
        self.assertEqual(saved['events'][-1]['player_id'], player)
        for purpose in ('advance', 'ask'):
            plan = self.context(save_id, purpose)['travelPlan']
            self.assertTrue(plan.startswith(ai.TRAVEL_LABEL))
            self.assertIn('A rope bridge', plan)
        self.assertIn('Current travel itinerary', ai.ask_chat_messages(self.context(save_id, 'ask'))[0]['content'])

        self.api(path, dict(playerId=player, pilot=True, text='Night 1 — Fog.'))
        self.assertNotIn('rope bridge', self.context(save_id)['travelPlan'])
        self.assertIn('Fog', self.context(save_id)['travelPlan'])

        cleared = self.api(path, dict(playerId=player, pilot=True, clear=True))
        self.assertEqual(cleared['events'][-1]['kind'], 'travel_plan_clear')
        self.assertIsNone(self.context(save_id)['travelPlan'])
        server.initialize()  # The itinerary and its clearing are durable.
        self.assertEqual(self.api(f'/api/saves/{save_id}')['events'][-1]['kind'], 'travel_plan_clear')


    def advance(self, save_id, text):
        fake = test_flow.FakeProvider(text)
        with patch.object(server, 'schedule_summary'), patch.object(ai, 'current_provider', return_value=fake):
            state = self.api(f'/api/saves/{save_id}/advance', self.override(save_id))
        return state, fake

    def offers(self, state):
        return [e for e in state['events'] if e['kind'] == travel_offer.EVENT]

    def test_the_ai_dm_offers_the_travel_tool_once_per_journey_and_never_after_an_itinerary(self):
        save_id = self.ready_save()
        player = self.api(f'/api/saves/{save_id}')['players'][0]['id']
        state, fake = self.advance(save_id, 'You shoulder your packs and take the north road.\n'
                                            "[Travel: Gillian's  Hill]")
        # The narration was told about the tool, and the marker never reaches the table.
        self.assertIn('[Travel: Destination]', ai.chat_messages(fake.context)[0]['content'])
        self.assertEqual(state['messages'][-1]['body'], 'You shoulder your packs and take the north road.')
        offer = travel_offer.pending(state)
        self.assertEqual(offer, {'messageId': state['messages'][-1]['id'], 'destination': "Gillian's Hill"})
        # Carrying on without an itinerary: the AI-DM narrates the road and is not asked to offer again.
        state, fake = self.advance(save_id, 'Three quiet days pass on the road.')
        content = ai.chat_messages(fake.context)[0]['content']
        self.assertIn('continued without an itinerary', content)
        self.assertNotIn('[Travel: Destination]', content)
        self.assertIsNone(travel_offer.pending(state))
        # The next beat is ordinary again.
        self.assertIn('[Travel: Destination]', ai.chat_messages(self.advance(save_id, 'You arrive.')[1].context)[0]['content'])

        # Once a Pilot sends an itinerary, the offer goes away and the AI-DM hears nothing about the tool.
        state, _ = self.advance(save_id, 'You set out for the coast.\n[Travel: Saltmarsh]')
        self.assertIsNotNone(travel_offer.pending(state))
        state = self.api(f'/api/saves/{save_id}/travel-plan', dict(playerId=player, pilot=True, text='Night 1 — Fog.'))
        self.assertIsNone(travel_offer.pending(state))
        self.assertEqual(self.context(save_id)['travelInstructions'], '')
        state, _ = self.advance(save_id, 'Fog rolls in.\n[Travel: Saltmarsh]')
        self.assertEqual(state['messages'][-1]['body'], 'Fog rolls in.')
        self.assertEqual(len(self.offers(state)), 2)

    def test_a_travel_offer_is_dropped_when_the_reply_starts_a_fight(self):
        save_id = self.ready_save()
        state, _ = self.advance(save_id, 'Bandits leap from the ditch as you set out!\n[Travel: Saltmarsh]\n'
                                + combat.MARKER)
        self.assertNotIn('[Travel', state['messages'][-1]['body'])
        self.assertEqual(self.offers(state), [])

    def test_only_a_whole_marker_line_is_an_offer(self):
        text, where = travel_offer.take_marker('The sign reads "[Travel: Nowhere]".\n[ travel :  Red  Ford ]\n')
        self.assertEqual((text, where), ('The sign reads "[Travel: Nowhere]".', 'Red Ford'))
        self.assertEqual(travel_offer.take_marker('No journey today.'), ('No journey today.', None))


if __name__ == '__main__':
    unittest.main()
