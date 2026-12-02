"""Pilot travel itineraries: saved as shared AI-DM context, replaced, cleared, and Pilot-only."""
import unittest

import ai
import server
import test_flow


class TravelPlanTest(unittest.TestCase):
    setUp = test_flow.FlowTest.setUp
    tearDown = test_flow.FlowTest.tearDown
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    ready_save = test_flow.FlowTest.ready_save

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


if __name__ == '__main__':
    unittest.main()
