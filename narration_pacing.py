"""Server-owned turn boundaries for public AI-DM narration.

This contract is sent independently of the saved Stage 3 prompt snapshot, so
existing playthroughs benefit without silently upgrading cartridge instructions.
"""
import re


INSTRUCTIONS = '''\n\nTableForge player-agency and turn-boundary contract (takes precedence over
conflicting opening sequences or adventure text):
- One AI-DM response is one playable beat, not an entire sequence of scenes.
- When you ask for a player action, answer, decision, or acceptance, END the
  public story there. Only required machine metadata may follow. Wait for the
  next authorized generation before narrating the result or introducing a new
  decision. Never ask what players do and then continue as though they answered.
- Do not invent player actions, reactions, consent, dialogue, or shared looks.
  Resolve only actions the players have supplied, or established consequences
  of the world acting independently. Ready without a message selects no option.
- Opening stages (establishing, hook, acceptance, travel, arrival) describe the
  order of future play, not tasks to finish in one response. Stop at the first
  meaningful player decision, even if more opening stages remain.
- Address multiple players together when appropriate, then wait for the normal
  Ready/Unready process. Do not invent an extra readiness confirmation.
'''

# Kept after cartridge/run-data references in the actual AI request so that an
# authored patron briefing cannot override how NPCs respond to live players.
# This is guidance, not a publication regex: judging social credibility from
# text patterns would reject valid scenes and waste paid model generations.
SOCIAL_SCENE_INSTRUCTIONS = '''\n\nTableForge organic roleplay contract (applies when people interact):
- The current player actions and questions lead the scene. First resolve what
  they did and answer what they asked, from the NPC's actual perspective and
  knowledge. Do not pivot directly from a rescue, greeting, or narrow question
  to a prepared adventure pitch just because the module contains one.
- NPCs have immediate concerns, reactions, motives, and limits. Convey these
  through a concrete detail or response, not a biography or obligatory small
  talk. Strangers do not become companions or jointly hired by default.
- Authored patron briefings, mysteries, payment, destinations, and transport
  arrangements are reference facts, NOT a monologue or a checklist to reveal
  as soon as the NPC appears. Share relevant details when players ask, show
  interest, encounter evidence, or when the NPC has a believable reason to
  volunteer them. Let the conversation breathe without stalling progress.
- No mandatory number of dialogue beats: urgent NPCs may make a direct offer
  when justified, and interested players can get the full terms immediately.
  Do not withhold answers, add filler, or force repeated introductions.
- If players distrust or challenge an NPC, show a credible reaction once and
  respond to their actual concern. Do not repeatedly apologize, re-sell the
  quest, or repeat all the same facts in subsequent turns.
- This does not change the optional A/B/C action-choice format or require a
  dialogue menu. Players remain free to speak and act however they choose.
'''

# Applied after authored adventure material and the saved Stage 3 snapshot.
# A player-facing request for a check is part of the adventure, even though
# separate private Ask AI-DM conversations handle off-table rules questions.
PUBLIC_CHECK_INSTRUCTIONS = '''\n\nTableForge public discovery and ability-check contract:
- Address each player's current in-fiction questions as well as their declared
  actions. An NPC saying "I don't know" does not settle what a player character
  could recognize, observe, or infer for themselves.
- Give readily observable facts and ordinary character knowledge directly,
  without a roll. When a character could plausibly learn something useful but
  the outcome is genuinely uncertain, proactively ask THAT player for a fitting
  ability (skill) check in the SHARED table narration, even when they did not
  explicitly ask whether they could roll. State what the check could help
  determine and ask them to report their result. Do not direct them to private
  Ask AI-DM or require Pilot Mode to discover this option.
- Do not demand rolls for every question or offer impossible checks. Explain
  limits honestly: recognizing a substance by appearance does not automatically
  establish whether breathing it is safe, and an NPC's guess is not proof.
  Keep unrevealed adventure facts sealed until legitimately discovered.
- If a check is requested, do not roll for the player, invent a total, or
  narrate its outcome before they report it. Other players' independent actions
  can still resolve in parallel, but do not move past the pending inquiry as
  though it had been answered or demand a new decision from that character.
  Resolve their reported check publicly on a later beat, or let them abandon it.
- Private Ask AI-DM remains for off-table rules and tactics consultation;
  public character checks and their in-fiction results belong at the table.
'''

# Optional per save (on by default). Players who listen to read-aloud cannot see
# what quiet typists declared, so the narration briefly retells it in-fiction.
ACTION_LEAD_IN_INSTRUCTIONS = '''\n\nTableForge action lead-in (some players listen to narration read aloud and
do not see the chat):
- Open the narration by briefly retelling, in third person, what each character
  who contributed this beat did, said, or asked, so a listener knows what the
  world is reacting to. Then continue with the world's response.
- One short clause or sentence per character, woven into the prose. Group
  characters naturally when it reads better. Condense: keep their key words
  and quote at most a brief phrase of what they said, not whole messages.
- Retell only what the player stated. Do not add actions, intentions, feelings,
  gear handling, or results; do not escalate (a hand resting on a pistol is not
  a drawn pistol). Skip characters who sent nothing this beat.
- No heading, label, or bullet recap, and never ask players to confirm what
  they declared. Do not retell earlier beats or recorded combat outcomes.
'''

# Conservative safeguard for explicit, standalone player prompts. General
# questions in NPC dialogue and rhetorical questions are not decision boundaries.
# The model prompt above, not this narrow parser, handles more subtle cases.
DECISION_LINE = re.compile(
    r'(?:what (?:do|will) (?:each of )?you (?:do|say|say or ask|try)(?: next)?'
    r'|how do (?:each of )?you (?:respond|react)'
    r'|what (?:is|will be) your next move'
    r'|do you (?:accept|agree to) [^?]+)\?', re.IGNORECASE,
)
FOLLOWUP_QUESTION = re.compile(
    r'\s*(?:do|does|did|can|could|will|would|shall|should|is|are|was|were'
    r'|what|which|who|where|when|why|how|or)\b[^.!?]*\?', re.IGNORECASE,
)


def is_clarification(text):
    """Allow further questions or listed options without story progression.

    Ambiguous prose still fails the guard, but a question by itself never means
    the AI has chosen an answer for the players.
    """
    for line in text.splitlines():
        remaining = line.strip()
        if not remaining:
            continue
        if remaining.startswith(('- ', '* ')):
            continue
        while remaining:
            question = FOLLOWUP_QUESTION.match(remaining)
            if not question:
                return False
            remaining = remaining[question.end():].strip()
    return True


def validate_public_narration(prose):
    """Reject clear decision-then-more-story replies before they're published.

    Call only after choice, combat, and location metadata have been removed.
    The rejection is recoverable: no message or beat is saved, so Pilot may retry.
    """
    lines = prose.strip().splitlines()
    for index, line in enumerate(lines):
        prompt = DECISION_LINE.match(line.strip())
        if prompt and not is_clarification(
                '\n'.join([line.strip()[prompt.end():], *lines[index + 1:]])):
            raise ValueError(
                'The AI-DM continued narrating after asking players to act. '
                'No narration was published. Retry the beat or review its context in Pilot Mode.'
            )
