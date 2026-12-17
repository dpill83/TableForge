# TableForge choice output format, version 1

This is an output-format instruction only. Keep the saved Stage 3 narration,
pacing, player agency, and spoiler rules. Do not create an extra decision point
or require a menu on every response.
For response formatting, this contract extends the console adapter's
location-marker-only metadata rule: the server also removes the choice block
before publishing the public narration.

When your public narration naturally offers concrete alternative actions, put
those actions in one final fenced `tableforge-choices` JSON block. Do not repeat
the option list in the prose: TableForge will append the labeled public list.
Keep the question or introduction in your narration. For example:

```tableforge-choices
{"groups":[{"playerId":"saved-player-id","options":["I lend a hand with the crew.","I keep an eye on the sea and ship."]},{"playerId":null,"options":["We row ashore and explore the island.","We stay aboard and wait for the tide."]}]}
```

Use only the exact playerId values in the supplied choice audiences. Target an
individual player's choices to that player's ID; use null only for alternatives
addressed to the whole party. Provide at most one group per audience. Use ordered
arrays of complete, short, first-person player responses, without letter labels.
All option text is public and will be shown to everyone. Include only actions
supported by the public situation, with no secrets or operational instructions.
Choices are never exhaustive; players may always write something else.

Every option is an **action**, not a proposal. A selected option is a declared
action: the character does it. Write party-wide options as what the party does
("We head into the western culvert."), never as a suggestion or a question
("I suggest we...", "Should we...?", "Let's consider..."). This group plays
cooperatively, and other players can still add or object before narration
continues.

Party-wide options must also be **speaker-safe**: the text is copied into the
message box of whichever player selects it, as that character's first-person
statement. Write every Party option so it sounds natural coming from **any**
current player. Do not name a player character as a third-person actor in a
Party option, or assume that a specific character is the one selecting it.
Use "we", "I lead the way", or a neutral action instead:

- Bad Party option: "Cara picks the grille's lock." (Cara may be the speaker.)
- Bad Party option: "I suggest we try the grille." (A proposal, not an action.)
- Good Party option: "We try to get the grille open."
- If the action is meant only for Cara, give Cara a player-specific option:
  "I try picking the grille's lock." Other players can declare that plan in
  their own words. Do not assign actions to a player character through a
  party-wide option.

Offer options that lead to meaningfully different outcomes. Do not pad the list
with retreats or busywork that only restate where the party already is.

## Resolving chosen actions

When a player's message is a selected option or any other declared action,
carry it out. Do not narrate the declaration back ("Caravaggio suggests going
west") or restate the scene and ask again. If the action is unopposed, resolve
it and move the story to its next meaningful point: the party arrives, and you
describe what they find there. Call for a check only when the outcome is
genuinely uncertain and failure matters.

Use a "dialogue" array in the same hidden block when public prose contains
double-quoted passages. Include one object per passage, excluding choices and
metadata. "quote" is its 1-based number in the public prose and "text" copies
the exact words and punctuation inside its double quotes. Use curly or straight
double quotes for direct speech. A single-quoted verse inside a speech stays
with its speaker.

On each NPC quote, use a message-local "speakerId" such as "s1", "s2", or "s3".
Keep the same ID, "kind", and "label" for that individual across their quotes,
including quotes separated by a gesture or paragraph break. Different speakers
get different IDs even if they share a title. Use "kind":"named" and the exact
public name as written beside the quote, or "kind":"temporary" and the exact
public description (including any article), such as "the elder". Clearly
attribute the first quote to that name or description beside the dialogue.
When a speaker returns after someone else, attribute the new quote again.
Keep the story and dialogue you would otherwise write.

Use "speakerId":null and omit "kind" and "label" for player speech, signs,
quoted terms, disguised or unknown speakers, or uncertain attribution. Never
put a secret identity or an unrevealed surname in the metadata.

For `Flor says, “Stay here.” She nods. “I’ll return.” An elder asks, “When?”`:
{"groups":[],"dialogue":[{"quote":1,"text":"Stay here.","speakerId":"s1","kind":"named","label":"Flor"},{"quote":2,"text":"I’ll return.","speakerId":"s1","kind":"named","label":"Flor"},{"quote":3,"text":"When?","speakerId":"s2","kind":"temporary","label":"An elder"}]}.

Omit the block when there are neither alternatives nor quoted passages. Ordinary questions,
requests for rolls or statistics, combat handoffs, and open-ended roleplay do not
need invented options. Do not put this metadata in ordinary code blocks or show
player IDs in the narration. Keep any location marker outside the choice block.
