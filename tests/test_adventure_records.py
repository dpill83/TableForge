"""Adventure records through saved play, background requests, and shared edits."""
import json
import time
import unittest
import uuid
from unittest.mock import patch

import adventure_records
import ai
import server
import test_flow


class RecordProvider:
    def __init__(self):
        self.narration = 'A masked courier offers you 50 gold.'
        self.extract = lambda context: []
        self.requests = []

    def generate(self, context):
        if context.get('adventureRecords'):
            self.requests.append(context)
            changes = self.extract(context)
            text = changes if isinstance(changes, str) else json.dumps({'observations': changes})
            return ai.GeneratedText(text, model='test-model', usage={'prompt_tokens': 20, 'completion_tokens': 5})
        if isinstance(self.narration, Exception):
            raise self.narration
        return self.narration


def observation(evidence, category, fields, entry_id=None, record_key=None):
    return {'source': evidence['id'], 'quote': evidence['text'], 'category': category,
            'entryId': entry_id, 'recordKey': record_key, 'fields': fields}


class RecordFlowTest(unittest.TestCase):
    run_adventure_record_worker = True
    setUp = test_flow.FlowTest.setUp
    api = test_flow.FlowTest.api
    api_error = test_flow.FlowTest.api_error
    ready_save = test_flow.FlowTest.ready_save

    def tearDown(self):
        try:
            self.wait_for_worker()
        finally:
            test_flow.FlowTest.tearDown(self)

    def wait_for_worker(self):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with server.LOCK:
                if not server.ADVENTURE_RECORD_WORKERS:
                    return
            time.sleep(.01)
        self.fail('Adventure record worker did not finish')

    def records(self, path):
        self.wait_for_worker()
        return self.api(path)['adventureRecords']

    def test_play_updates_offers_and_npc_aliases_and_protects_player_edits(self):
        save_id = self.ready_save('# Secret cartridge motives')
        path = f'/api/saves/{save_id}'
        player_id = self.api(path)['players'][1]['id']
        provider = RecordProvider()
        provider.extract = lambda ctx: [
            observation(ctx['evidence'][0], 'loot', {'title': 'Courier reward', 'status': 'offered', 'quantity': '50 gp'}),
            observation(ctx['evidence'][0], 'npc', {'title': 'Masked courier'}),
        ]
        with patch('ai.current_provider', return_value=provider):
            self.api(path+'/advance', {})
            entries = {entry['category']: entry for entry in self.records(path)['entries']}
            offer, npc = entries['loot'], entries['npc']
            self.assertEqual(offer['fields']['status'], 'offered')
            self.assertNotIn('holder', offer['fields'])
            options = {'playerId': player_id, 'action': 'edit', 'entryId': offer['id'], 'revision': offer['revision']}
            self.api(path+'/adventure-records', {**options, 'fields': {'quantity': '50 gold pieces'}})
            conflict = self.api_error(path+'/adventure-records', {**options, 'fields': {'quantity': '75 gp'}})
            self.assertEqual(conflict['code'], 'adventure_record_conflict')
            provider.narration = 'The masked courier introduces herself as Mara and hands George 50 gold.'
            provider.extract = lambda ctx: [
                observation(ctx['evidence'][0], 'npc', {'title': 'Mara', 'aliases': 'Masked courier'}, npc['id']),
                observation(ctx['evidence'][0], 'loot', {'status': 'received', 'holder': 'George', 'quantity': '50 gp'}, offer['id']),
            ]
            self.api(path+'/advance', {'override': True, 'playerId': player_id})
            entries = {entry['category']: entry for entry in self.records(path)['entries']}
            self.assertEqual(entries['npc']['id'], npc['id'])
            self.assertEqual(entries['npc']['fields'], {'title': 'Mara', 'aliases': 'Masked courier'})
            self.assertEqual(len(entries['npc']['sources']), 2)
            self.assertEqual(entries['loot']['fields']['quantity'], '50 gold pieces')
            self.assertEqual(entries['loot']['fields']['holder'], 'George')
            self.assertEqual(entries['loot']['fields']['status'], 'received')
            self.assertEqual(entries['loot']['editedBy'], player_id)
            self.assertNotIn('Secret cartridge motives', json.dumps(provider.requests))
            self.assertNotIn('Courier reward', json.dumps(self.api(path+'/context')))
            requests = self.api(path+f'/request-log?playerId={player_id}&pilot=true')
            self.assertIn('adventure-records', json.dumps(requests))
            self.api(path+'/adventure-records', {'playerId':player_id, 'action':'remove', 'entryId':npc['id'],
                                               'revision':entries['npc']['revision']})
            provider.narration = 'Mara tells you that she rides to the abbey.'
            provider.extract = lambda ctx: [observation(ctx['evidence'][0], 'npc', {'location': 'Abbey'}, npc['id'])]
            self.api(path+'/advance', {'override': True, 'playerId': player_id})
            self.assertEqual([entry['id'] for entry in self.records(path)['entries']], [offer['id']])

    def test_places_the_party_visits_become_location_records_and_revisits_update_them(self):
        save_id = self.ready_save()
        path = f'/api/saves/{save_id}'
        player_id = self.api(path)['players'][1]['id']
        provider = RecordProvider()
        provider.narration = 'You step into a mill whose wheel turns without water.'
        provider.extract = lambda ctx: [
            observation(ctx['evidence'][0], 'location', {'title': 'Silent mill', 'details': 'Its wheel turns without water.'})]
        with patch('ai.current_provider', return_value=provider):
            self.api(path+'/advance', {})
            [place] = self.records(path)['entries']
            self.assertEqual(place['category'], 'location')
            self.assertEqual(place['fields'], {'title': 'Silent mill', 'details': 'Its wheel turns without water.'})
            provider.narration = 'Back at the mill, the miller names it Hollow Wheel.'
            provider.extract = lambda ctx: [
                observation(ctx['evidence'][0], 'location', {'title': 'Hollow Wheel', 'aliases': 'Silent mill'}, place['id']),
                # A location ID cannot be reused for another kind of record.
                observation(ctx['evidence'][0], 'npc', {'title': 'Miller'}, place['id'])]
            self.api(path+'/advance', {'override': True, 'playerId': player_id})
            [place] = self.records(path)['entries']
            self.assertEqual(place['fields']['title'], 'Hollow Wheel')
            self.assertEqual(place['fields']['aliases'], 'Silent mill')
            self.assertEqual(len(place['sources']), 2)
            corrected = self.api(path+'/adventure-records', {'playerId': player_id, 'action': 'edit', 'entryId': place['id'],
                                                            'revision': place['revision'], 'fields': {'details': 'Haunted.'}})
            self.assertEqual(corrected['adventureRecords']['entries'][0]['fields']['details'], 'Haunted.')

    def test_location_fields_are_validated(self):
        self.assertEqual(adventure_records.clean_fields('location', {'title': ' Abbey '}), {'title': 'Abbey'})
        for fields in ({'title': 'x' * 121}, {'holder': 'George'}, {'title': ''}):
            with self.assertRaises(ValueError):
                adventure_records.clean_fields('location', fields)
        self.assertIn('location', adventure_records.INSTRUCTIONS)

    def test_backfill_is_opt_in_uses_public_sources_and_keeps_newer_evidence(self):
        save_id = self.ready_save()
        path = f'/api/saves/{save_id}'
        state = self.api(path)
        player_id, session_id = state['players'][0]['id'], state['sessions'][0]['id']
        provider = RecordProvider()
        provider.narration = 'The party receives the brass key from the steward.'
        provider.extract = lambda ctx: [observation(ctx['evidence'][0], 'loot', {'title':'Brass key', 'status':'received'})]
        with server.LOCK, server.db() as conn:
            for kind, body in [('ai','The steward offers you the brass key from the chapel.'),
                               ('ooc','Could I have found the OOC ruby?'), ('player','I try to take the player emerald.')]:
                conn.execute('''INSERT INTO messages (save_id,session_id,kind,name,body,created_at) VALUES (?,?,?,?,?,?)''',
                             (save_id,session_id,kind,'Table',body,server.utc()))
            conn.execute('''INSERT INTO pilot_messages (save_id,kind,name,body,created_at,thread_player_id) VALUES (?,?,?,?,?,?)''',
                         (save_id,'ai','AI-DM','Private sapphire',server.utc(),player_id))
        with patch('ai.current_provider', return_value=provider):
            self.api(path+'/advance', {})
            entry = self.records(path)['entries'][0]
            self.assertEqual(self.api_error(path+'/adventure-records', {'action':'scan','playerId':player_id})['error'],
                             'Enable Pilot Mode to scan earlier play')
            provider.extract = lambda ctx: [observation(ctx['evidence'][0], 'loot',
                {'status':'offered','location':'Chapel'},entry['id'])]
            payload = {'action':'scan','playerId':player_id,'pilot':True}
            self.api(path+'/adventure-records', payload)
            records = self.records(path)
            self.assertEqual(records['historyTotal'], 1)
            self.assertEqual(records['historyDone'], 1)
            self.assertEqual(records['entries'][0]['fields'], {'title':'Brass key','status':'received','location':'Chapel'})
            self.assertEqual(len(records['entries'][0]['sources']), 2)
            self.assertNotIn('OOC ruby', json.dumps(provider.requests))
            self.assertNotIn('Private sapphire', json.dumps(provider.requests))
            self.assertEqual(len(provider.requests), 2)
            self.api(path+'/adventure-records', payload)
            self.wait_for_worker()
            self.assertEqual(len(provider.requests), 2)

    def test_report_is_stored_when_aftermath_fails_and_correction_uses_same_encounter(self):
        save_id = self.ready_save()
        path = f'/api/saves/{save_id}'
        player = self.api(path)['players'][0]['id']
        state = self.api(path+'/mode', {'mode':'combat','playerId':player})
        handoff_id = state['combat']['id']
        report = self.api(path+'/combat-report', {'action':'claim','editorToken':'reporter','playerId':player,
            'handoffId':handoff_id,'revision':state['combat']['revision']})
        body = {'requestId':str(uuid.uuid4()),'revision':report['combat']['revision'],'editorToken':'reporter',
                'handoffId':handoff_id,'playerId':player,'text':'The ogre fled and left the lantern behind.'}
        provider = RecordProvider()
        provider.narration = ValueError('afterward provider failed')
        provider.extract = lambda ctx: [observation(ctx['evidence'][0], 'encounter', {'title':'Ogre','outcome':'Fled'})]
        with patch('ai.current_provider', return_value=provider):
            self.assertIn('afterward provider failed', self.api_error(path+'/combat-outcome', body)['error'])
            records = self.records(path)
            encounter = records['entries'][0]
            self.assertEqual(encounter['id'], adventure_records.combat_entry_id(handoff_id))
            self.assertEqual(encounter['fields']['outcome'], 'Fled')
            self.assertEqual(encounter['sources'][0]['kind'], 'combat_outcome')
            provider.narration = 'The lantern rests at your feet.'
            provider.extract = lambda ctx: []
            self.api(path+'/combat-retry', body)
            self.wait_for_worker()
            provider.extract = lambda ctx: [observation(ctx['evidence'][0], 'encounter', {'outcome':'Escorted out'})]
            self.api(path+'/combat-correction', {'pilot':True,'playerId':player,'handoffId':handoff_id,
                                               'text':'We escorted the ogre out.'})
            records = self.records(path)
            self.assertEqual(len(records['entries']), 1)
            self.assertEqual(records['entries'][0]['fields']['outcome'], 'Escorted out')
            self.assertEqual(records['entries'][0]['id'], encounter['id'])
            self.assertEqual(sum(source['kind']=='combat_outcome' for source in records['entries'][0]['sources']), 1)

    def test_bad_sources_fail_and_retry_keeps_a_durable_job(self):
        save_id = self.ready_save()
        path = f'/api/saves/{save_id}'
        player = self.api(path)['players'][0]['id']
        provider = RecordProvider()
        provider.extract = lambda ctx: [{**observation(ctx['evidence'][0], 'loot', {'title':'Gold'}),
                                         'quote':'source text never said this'}]
        with patch('ai.current_provider', return_value=provider):
            self.api(path+'/advance', {})
            failed = self.records(path)
            self.assertEqual(failed['failed'], 1)
            self.assertEqual(failed['entries'], [])
            provider.extract = lambda ctx: [observation(ctx['evidence'][0], 'loot', {'title':'Gold','status':'offered'})]
            with server.LOCK, server.db() as conn:
                adventure_records.retry(conn, save_id)
            server.initialize()
            server.resume_adventure_records()
            records = self.records(path)
            self.assertEqual(records['failed'], 0)
            self.assertEqual(records['entries'][0]['fields']['status'], 'offered')
            self.assertEqual(len(records['entries'][0]['sources']), 1)
            deleted = self.api(path+'/delete', {'confirmed':True,'confirmation':'DELETE','name':'Our game'})
            self.assertEqual(deleted['deleted'], save_id)
            with server.db() as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM adventure_record_jobs WHERE save_id=?', (save_id,)).fetchone()[0], 0)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM adventure_records WHERE save_id=?', (save_id,)).fetchone()[0], 0)
