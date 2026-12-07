"""Ending an adventure: the AI-DM notices, and a wrap-up tallies the rewards.

When the story has clearly concluded, or someone at the table says the adventure
seems over, the AI-DM narrates a closing scene and adds an [Adventure: complete]
line. TableForge strips it and offers a wrap-up under that reply; Pilot Controls
also offer one at any time. The wrap-up is one AI request: an in-character scene
where rewards change hands, then an out-of-character tally of XP, gold, loot and
loose threads. It is a suggestion the table can correct. It ends no session,
changes no Ready state or beat, and is not sent back to the AI-DM.
"""
import json
import re

import treasure

MARKER = re.compile(r'^[ \t]*\[\s*Adventure\s*:\s*complete\s*\][ \t]*\r?$', re.I | re.M)
SUGGESTED = 'adventure_end_suggested'
WRAPUP = 'adventure_wrapup'
WRAPUP_LIMIT = 20_000
OUTCOME_LIMIT = 20_000

INSTRUCTIONS = (
    '\n\nEnding: when the adventure\'s main story has clearly concluded (its central goal is resolved and '
    'the party is wrapping up), or when anyone at the table says the adventure seems over and the story '
    'allows it, narrate a short closing scene and add a final line [Adventure: complete]. TableForge then '
    'offers a wrap-up that tallies XP, gold and loot, so do not tally them in the narration. Use it once, '
    'and never mention the marker in the narration itself.'
)

PROMPT = (
    'You are the AI-DM for a TableForge tabletop adventure that has just ended. Write the wrap-up the whole '
    'table will read, in Markdown, with exactly these parts:\n\n'
    '1. A heading "## Epilogue", then a short in-character scene (one to three paragraphs) in which the '
    'rewards change hands in the story: the patron pays, treasure is divided, the party is thanked or '
    'remembered. Stay consistent with what actually happened.\n'
    '2. A heading "## Rewards (OOC)", then:\n'
    '   - A Markdown table with one row per character: Character | XP | Notes.\n'
    '   - XP: use the module\'s stated XP, milestone or reward guidance where it gives any. Otherwise use '
    'standard 5e encounter XP for the creatures the party actually defeated, drove off or outwitted in the '
    'recorded fights and scenes, split evenly among the characters, plus any story award the module names. '
    'Show the arithmetic in one or two short lines under the table. If the module uses milestone levelling, '
    'say so and name the level instead of inventing XP.\n'
    '   - Gold and treasure: total coin the party gained, how it was split if the story says, and each item '
    'with who holds it. Use only what the party actually obtained according to the records and transcript.\n'
    '3. A heading "## Loose threads", then up to five bullets: NPCs, mysteries or hooks left open.\n'
    '4. A heading "## The adventure in brief", then two or three sentences recapping the adventure.\n\n'
    'Never reveal rooms, secrets, items or encounters the party did not discover. Do not invent fights, '
    'treasure or payments that did not happen; when something is uncertain, say so briefly. The table may '
    'correct anything you tally. Do not narrate a new scene beyond the epilogue and do not ask what the '
    'players do next.'
)


def take_marker(text):
    """Strip the ending marker; return clean text and whether the AI-DM called the ending."""
    found = bool(MARKER.search(text))
    return MARKER.sub('', text).rstrip(), found


def wrapped_up(state):
    return any(event['kind'] == WRAPUP for event in state.get('events', []))


def instructions(state, opening_stage):
    """The AI-DM is told how to call the ending during ordinary play, until a wrap-up exists."""
    return '' if opening_stage or wrapped_up(state) else INSTRUCTIONS


def context(base, state):
    """Wrap-up context from the operational (Ask) context, plus records and every fight outcome."""
    outcomes, used = [], 0
    for event in reversed([e for e in state.get('events', []) if e['kind'] in ('combat_outcome', 'combat_correction')]):
        body = event['body'][:4000]
        if used + len(body) > OUTCOME_LIMIT:
            break
        outcomes.insert(0, ('Correction: ' if event['kind'] == 'combat_correction' else '') + body)
        used += len(body)
    records = [{'category': entry['category'], **entry['fields']}
               for entry in (state.get('adventureRecords') or {}).get('entries', [])]
    # Cartridge-tracked treasure lives in the published loot journal, not the records:
    # player-safe facts only (what was found, identified, used up or given away).
    return {**base, 'purpose': 'wrapup', 'pilot': [],
            'lootJournal': treasure.public_context(state.get('events', [])),
            'party': [{'character': p['character'], 'player': p['name']} for p in state['players']],
            'records': records, 'allOutcomes': outcomes}


def chat_messages(context, summary_text, rename_text):
    system = PROMPT + f"\n\nAdventure: {context['title']}\n\nModule (reference for XP and rewards):\n{context['module']}"
    system += summary_text(context)
    system += rename_text(context)
    system += '\n\nParty:\n' + json.dumps(context['party'], ensure_ascii=False)
    if context['records']:
        system += ('\n\nAdventure records kept during play (loot with holder and status, NPCs, places, '
                   'encounters):\n' + json.dumps(context['records'], ensure_ascii=False))
    if context.get('lootJournal'):
        system += ('\n\nLoot journal of cartridge treasure the party found (status Consumed or Gone means it is '
                   'no longer held):\n' + json.dumps(context['lootJournal'], ensure_ascii=False))
    if context['allOutcomes']:
        system += '\n\nRecorded combat outcomes, oldest first:\n' + '\n'.join('- ' + item for item in context['allOutcomes'])
    table = context.get('messages') or []
    if table:
        system += '\n\nRecent table transcript:\n' + '\n'.join(f"{item['name']}: {item['body']}" for item in table)
    return [{'role': 'system', 'content': system},
            {'role': 'user', 'content': 'The adventure is over. Write the wrap-up.'}]


def pending(state):
    """The latest ending suggestion, unless a wrap-up has been written since."""
    offer = None
    for event in state.get('events', []):
        if event['kind'] == SUGGESTED:
            offer = json.loads(event['body'])
        elif event['kind'] == WRAPUP:
            offer = None
    return offer
