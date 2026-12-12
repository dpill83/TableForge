"""Ending an adventure: the AI-DM notices, and a wrap-up tallies the rewards.

Winning and ending are separate. When narration shows the module's win condition
achieved, the AI-DM adds an [Adventure: goal met] line, even if the party keeps
exploring. TableForge saves that as an event (a Pilot can also set or clear it),
and from then on narration is told the adventure is in its wrap-up: authored areas
stay open, earned rewards get settled, and the module's open thread is left for the
next adventure instead of being extended with invented leads.

When the story has clearly concluded, or someone at the table says the adventure
seems over, the AI-DM narrates a closing scene and adds an [Adventure: complete]
line. TableForge strips it and offers a wrap-up under that reply; Pilot Controls
also offer one at any time. The wrap-up is one AI request: an in-character scene
where rewards change hands, then an out-of-character tally of XP, gold, loot and
loose threads. It is a suggestion the table can correct. It ends no session,
changes no Ready state or beat, and is not sent back to the AI-DM; only the
rewards its epilogue pays are recorded (see rewards.py).
"""
import json
import re

import facts
import rewards
import treasure

MARKER = re.compile(r'^[ \t]*\[\s*Adventure\s*:\s*complete\s*\][ \t]*\r?$', re.I | re.M)
GOAL_MARKER = re.compile(r'^[ \t]*\[\s*Adventure\s*:\s*goal\s+met\s*\][ \t]*\r?$', re.I | re.M)
SUGGESTED = 'adventure_end_suggested'
WRAPUP = 'adventure_wrapup'
GOAL_MET = 'adventure_goal_met'
GOAL_CLEARED = 'adventure_goal_cleared'
WRAPUP_LIMIT = 20_000
OUTCOME_LIMIT = 20_000

OPEN_THREAD_INSTRUCTIONS = (
    '\n\nOpen thread: the module\'s "Open thread" section and run-data openThread (summary, seedForNext) '
    'carry continuity into the NEXT adventure. They are not a goal of this one. Do not resolve them, and do '
    'not build new locations, clues, NPCs or encounters toward them. Characters may discuss what the party '
    'has already learned about them.'
)

GOAL_INSTRUCTIONS = (
    '\n\nMain goal: the module states how the party wins (its adventure shape, win condition or victory '
    'terms, including any peaceful or negotiated win it allows). When your narration shows that condition '
    'achieved, add a final line [Adventure: goal met], even if the party means to keep exploring. Use it '
    'once and never mention the marker in the narration itself. TableForge records it so later narration '
    'knows the adventure has been won.'
)

ENDING_INSTRUCTIONS = (
    '\n\nEnding: when the adventure\'s main story has clearly concluded (its central goal is resolved and '
    'the party is wrapping up), or when anyone at the table says the adventure seems over and the story '
    'allows it, narrate a short closing scene and add a final line [Adventure: complete]. TableForge then '
    'offers a wrap-up that tallies XP, gold and loot, so do not tally them in the narration. Use it once, '
    'and never mention the marker in the narration itself.'
)
# Kept for callers that name the ending instructions directly.
INSTRUCTIONS = ENDING_INSTRUCTIONS

REWARD_INSTRUCTIONS = (
    '\n\nRewards: pay each reward the module promises (a patron\'s fee, a bounty, salvage rights) when its own '
    'stated conditions are met, which need not be the main goal: an adventure can miss its main goal and '
    'still earn partial or full payment, and winning does not earn a reward whose own conditions were not '
    'met. The rewards list TableForge keeps is the record of what was offered, earned and paid: never pay a '
    'reward it shows as paid, and follow it over older narration. For a promised reward the list does not '
    'include, check the transcript, the summary, chapter recaps and established facts for an earlier payment. '
    'A missing record does not prove a reward was never paid: if it is genuinely uncertain whether a reward '
    'was already paid, ask the players in one short out-of-character line instead of paying it again or '
    'assuming it was paid.'
)

GOAL_OPEN_STATUS = (
    '\n\nAdventure status: the main goal has not been recorded as met.'
)

WRAPUP_PHASE_INSTRUCTIONS = (
    '\n\nAdventure status: the party has achieved this adventure\'s main goal, and the adventure is now in '
    'its wrap-up. Keep playing normally: the party may still explore authored areas it has not visited, '
    'collect treasure, rest, identify items and talk with NPCs. Settle earned rewards that are still unpaid '
    'when the party next meets whoever owes them, following the reward rules above. When the party presses '
    'the open thread beyond what the module and the transcript establish, let the in-world answer make clear '
    'that the trail goes no further for now (for example, someone needs time to study the evidence, or more '
    'information has to come first) instead of inventing a new lead or asking again what they investigate next.'
)

PHASE_ENDING_INSTRUCTIONS = (
    '\n\nEnding: once the party has settled its rewards and has nothing authored left to pursue, or when it '
    'keeps pressing the open thread past the authored material, or when anyone at the table says the '
    'adventure seems over, narrate a short closing scene and add a final line [Adventure: complete]. '
    'TableForge then offers a wrap-up that tallies XP, gold and loot, so do not tally them in the narration. '
    'Use it once, and never mention the marker in the narration itself.'
)

WRAPPED_UP_INSTRUCTIONS = (
    '\n\nAdventure status: this adventure has been wrapped up and its rewards settled. Continue any further '
    'roleplay the table wants without paying rewards again or adding new content to this adventure.'
)

PROMPT = (
    'You are the AI-DM for a TableForge tabletop adventure that has just ended. Write the wrap-up the whole '
    'table will read, in Markdown, with exactly these parts:\n\n'
    '1. A heading "## Epilogue", then a short in-character scene (one to three paragraphs) in which earned '
    'rewards that are still unpaid change hands in the story, treasure is divided, and the party is thanked '
    'or remembered. Stay consistent with what actually happened.\n'
    '2. A heading "## Rewards (OOC)", then:\n'
    '   - A Markdown table with one row per character: Character | XP | Notes.\n'
    '   - XP: use the module\'s stated XP, milestone or reward guidance where it gives any. Otherwise use '
    'standard 5e encounter XP for the creatures the party actually defeated, drove off or outwitted in the '
    'recorded fights and scenes, split evenly among the characters, plus any story award the module names. '
    'Show the arithmetic in one or two short lines under the table. If the module uses milestone levelling, '
    'say so and name the level instead of inventing XP.\n'
    '   - Gold and treasure: total coin the party gained, how it was split if the story says, and each item '
    'with who holds it. Count what the records and transcript show the party obtained during play, plus what '
    'the epilogue hands over, and say which is which.\n'
    '   - Promised rewards: one line per reward the module promises or the rewards list records, with its '
    'status: received during play, paid in the epilogue, not earned (name the unmet condition), declined, or '
    'payment unconfirmed.\n'
    '3. A heading "## Loose threads", then up to five bullets: NPCs, mysteries or hooks left open.\n'
    '4. A heading "## The adventure in brief", then two or three sentences recapping the adventure.\n\n'
    'Promised rewards: judge each one against its own authored conditions, not only the main goal. An '
    'adventure can miss its main goal and still earn partial or full payment (for example, a fee for '
    'scouting and reporting a route), and meeting the main goal does not earn a reward whose own conditions '
    'were not met. The main goal status and the rewards list below are recorded facts: a reward the list '
    'shows as paid was received during play (or in an earlier wrap-up epilogue, when it says so) and is not '
    'paid again; one it shows as not earned or declined stays out of the epilogue; one it shows as earned, or '
    'as offered with its condition met, changes hands in the epilogue. For a promised reward the list does '
    'not include: if play already paid it, do not pay it again. If it is earned and unpaid, it changes hands '
    'in the epilogue. If it is not earned, leave it out of the epilogue. A missing record does not prove a '
    'reward was never paid: if the records cannot tell '
    'whether it was already paid, do not show it being paid; mark it payment unconfirmed and ask the table to '
    'confirm. The epilogue and the tally must agree: every coin and item handed over in the epilogue appears '
    'in the tally, and the tally lists nothing as received that neither play nor the epilogue handed over.\n\n'
    'After the last part, for each listed reward the epilogue hands over, add a line [Reward: <id> paid] '
    'using its R number (for example [Reward: 3 paid]). TableForge removes these lines and records the '
    'payment. Add none for rewards not handed over.\n\n'
    'Never reveal rooms, secrets, items or encounters the party did not discover. Do not invent fights, '
    'treasure or payments that did not happen; when something is uncertain, say so briefly. The table may '
    'correct anything you tally. Do not narrate a new scene beyond the epilogue and do not ask what the '
    'players do next.'
)


def take_marker(text):
    """Strip the ending marker; return clean text and whether the AI-DM called the ending."""
    found = bool(MARKER.search(text))
    return MARKER.sub('', text).rstrip(), found


def take_goal_marker(text):
    """Strip the goal marker; return clean text and whether the AI-DM called the goal met."""
    found = bool(GOAL_MARKER.search(text))
    return GOAL_MARKER.sub('', text).rstrip(), found


def wrapped_up(state):
    return any(event['kind'] == WRAPUP for event in state.get('events', []))


def goal(state):
    """The latest goal-met record, unless a Pilot cleared it since."""
    met = None
    for event in state.get('events', []):
        if event['kind'] == GOAL_MET:
            met = {**json.loads(event['body'] or '{}'), 'playerId': event.get('player_id'),
                   'createdAt': event['created_at']}
        elif event['kind'] == GOAL_CLEARED:
            met = None
    return met


def goal_met(state):
    return goal(state) is not None


def status(state):
    """Authoritative adventure status, shared by narration and the Pilot's private Ask:
    the open-thread boundary, reward rules, and where the adventure stands. No markers."""
    record = rewards.record_text(state.get('rewards') or [])
    if wrapped_up(state):
        return OPEN_THREAD_INSTRUCTIONS + WRAPPED_UP_INSTRUCTIONS + record
    phase = WRAPUP_PHASE_INSTRUCTIONS if goal_met(state) else GOAL_OPEN_STATUS
    return OPEN_THREAD_INSTRUCTIONS + REWARD_INSTRUCTIONS + record + phase


def instructions(state, opening_stage):
    """The AI-DM's adventure-status rules for ordinary play: rewards, win, wrap up, end.
    The opening gets only the rewards rules, since patrons usually make their offers there."""
    if opening_stage:
        return REWARD_INSTRUCTIONS + rewards.record_text(state.get('rewards') or []) + rewards.INSTRUCTIONS
    if wrapped_up(state):
        return status(state) + rewards.INSTRUCTIONS
    if goal_met(state):
        return status(state) + rewards.INSTRUCTIONS + PHASE_ENDING_INSTRUCTIONS
    return status(state) + rewards.INSTRUCTIONS + GOAL_INSTRUCTIONS + ENDING_INSTRUCTIONS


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
    return {**base, 'purpose': 'wrapup', 'pilot': [], 'goalMet': goal_met(state),
            'rewards': state.get('rewards') or [],
            'lootJournal': treasure.public_context(state.get('events', [])),
            'party': [{'character': p['character'], 'player': p['name']} for p in state['players']],
            'records': records, 'allOutcomes': outcomes}


def chat_messages(context, summary_text, rename_text):
    system = PROMPT + f"\n\nAdventure: {context['title']}\n\nModule (reference for XP and rewards):\n{context['module']}"
    system += summary_text(context)
    system += rename_text(context)
    system += facts.narration_text(context.get('facts'))
    system += ('\n\nMain goal status (recorded by TableForge): '
               + ('met.' if context.get('goalMet') else 'not recorded as met.'))
    system += rewards.record_text(context.get('rewards') or [])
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
