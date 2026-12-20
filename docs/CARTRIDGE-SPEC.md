# TableForge Cartridge Specification

**Status:** Draft product/format specification  
**Target:** TableForge v2  
**Purpose:** Define the AdventureForge → TableForge adventure-package boundary.

---

## 1. Definition

A **TableForge cartridge** is the portable adventure package produced by AdventureForge and opened by TableForge to begin or resume play.

The intended mental model is a game cartridge:

- AdventureForge authors the adventure.
- The cartridge contains the authored adventure and supporting assets.
- TableForge mounts/opens the cartridge.
- TableForge does **not** treat the cartridge as the mutable campaign save.
- Playthrough progress is stored separately in a TableForge **save / memory card**.

The cartridge should normally be treated as **read-only** during play.

---

## 2. Design Goals

The cartridge format should be:

- portable
- human-inspectable where practical
- easy for AdventureForge to generate
- easy for TableForge to validate
- explicit enough to avoid filename guessing
- versioned
- extensible
- safe from accidental mutation during play
- usable independently from any specific AI provider

A cartridge should contain enough information for TableForge to initialize an AI-DM session without requiring the user to manually reconstruct the AdventureForge workflow.

---

## 3. Initial Package Format

The first implementation may use a standard ZIP archive.

Example:

```text
Dress-Rehearsal-at-Hollow-Well.tableforge.zip
```

A plain `.zip` is also acceptable during early development.

TableForge should not depend on the file extension alone. The internal manifest determines whether the package is a valid TableForge cartridge.

---

## 4. Cartridge Structure

Recommended structure:

```text
manifest.json

module.md
run-data.json
continuity.json

stage3-run-prompt-v2.1.1.md

cast.md
cast.json
scenes.json
music-cues.json
map-art-brief.md

assets/
    maps/
    portraits/
    scenes/
    handouts/
    audio/
    other/
```

The current AdventureForge Stage 2 output already produces the core authored files. TableForge should support those files directly.

The `assets/` directories are a forward-compatible convention. Empty asset directories are not required.

---

## 5. Required vs Optional Content

### Required

A cartridge should not be considered playable without:

```text
manifest.json
module.md
run-data.json
stage3-run-prompt-vX.Y.Z.md
```

`manifest.json` identifies the package and its resource bindings.

`module.md` is the human-readable authored module.

`run-data.json` is the structured runtime adventure data used by the AI-DM.

The cartridge must also contain the full versioned **Stage 3 run prompt** for new
adventures. AdventureForge includes its current prompt when exporting and binds
it with `resources.stage3Prompt`. The version shown in the structure above is an
example, not a TableForge version requirement. Its UTF-8 Markdown must include a
`promptVersion` banner. Do not package the unversioned link/pointer instead of the
actual prompt. Existing saves retain their snapshotted instructions and can resume
older cartridges without this resource.

#### Passive room-entry discovery

In a keyed Stage 3 adventure, TableForge can resolve an unqualified passive room-entry
notice from a room's run-data. Use a clue with a player-facing `says` value and a
`discovery` of `Passive Perception DC 15` (replace 15 with the authored DC). For an
existing trap, TableForge also recognizes a plain `detection` or `detect` such as
`DC 15 Wisdom (Perception) to notice a seam in the floor`. Keep that observation
separate from the trap mechanism and out of boxed text and opening artwork.

TableForge uses the matching character's authored `party[].passivePerception`
score. The AI-DM identifies contributors who actually enter and can observe the room.
TableForge compares the score and records any public notice with its basis for later
OOC questions. A missing or ambiguous score cannot qualify. Conditional prose and
active searches continue through ordinary adjudication.

#### LootForge item reveals

`run-data.json` may include frozen LootForge records in `treasureItems`. Keep the
names in `rooms[].treasure` and include `roomNumber` and zero-based `treasureIndex`
on each placed record. A record without these fields can match a named treasure
entry when the room is unambiguous. Repeat the record for each physical copy.
The numeric `id` identifies a catalog entry. The room and slot identify a
physical instance within a save. TableForge also reads legacy item records and
cartridges with treasure names only. An absent, null or empty `treasureItems` list
loads normally; the named room treasure is then plain adventure text.

TableForge reads `id`, `name`, `concreteBaseForm`, `rarity`, `category`,
`rewardType`, `rulesText`, `attunement`, optional `specialRevealConditions`, and
`description` (only to notice an unlabelled curse). It ignores every other field,
including LootForge's `value` and `value_raw`, so a catalog price never reaches
play. Only `permanent` and `consumable` records are magic rewards. A record with any
other `rewardType` (`unclassified`, `nonmagical`, a misspelling, or none) is ignored
and listed as a warning on New Adventure and in Pilot Mode's Review Context. A blank
`attunement.prerequisite` or whitespace-only `specialRevealConditions` counts as
absent. Extra spaces in `rarity` are ignored, so `Very  Rare` reads as Very Rare.

Prices follow the table's Waterdeep house rules rather than the 2024 book:
Common 80, Uncommon 400, Rare 2,000, Very Rare 8,000 and Legendary 30,000 gp for a
permanent item, half that for a consumable, and resale at half the item's value,
rounded down to a whole copper piece. Artifacts have no standard value.

##### Gated sections

Label anything identification must not reveal in `rulesText`: `Curse`, `Sentience`,
`Personality`, `Secret` or `Hidden property`, followed by a colon, period, or dash,
plain or in Markdown emphasis (`Curse:`, `Curse.`, `*Curse.*`, `**Cursed —**`).

- A label must start a line. A `Curse` label may also start a sentence inside a line
  ("... no sound. Curse. You cannot remove them."), as book entries write it.
- `Personality` is a label only on an item whose rules call it sentient; elsewhere it
  is flavor text.
- A label with text after it gates the rest of its paragraph; a blank line ends it.
- A label standing alone (`**Curse.**` on its own line, or `Curse:` before a list)
  gates everything after it, bullets included, up to the next label or the end of
  `rulesText`.
- A label with nothing at all after it makes the definition incomplete.
- An unlabelled sentence gates the rest of its paragraph only when it describes the
  item itself as cursed: "This ring is cursed", "a cursed fishing pole", "the curse
  remains", "attuning to it extends the curse to you". The bare word used for anything
  else is ordinary rules text: the Remove Curse and Bestow Curse spells (also written
  `Remove-Curse`), "curse-breaker", "Curses!", ending, breaking or dispelling curses,
  cursed creatures, ground or objects, "curse a creature", "the target is cursed",
  saves against curses, and "the curse of" something else ("the curse of undeath").
  An item that is only hinted to be cursed without one of these forms is not gated, so
  authors should label a curse with `Curse.`.
- Labels without one of the words above (`Hex:`, `Drawback.`, `Flaw:`) are not gated.
  Authors should write `Curse.` for a drawback, or keep it out of `rulesText`.
- A line-start `Secret:` is always gated, even when it reads like ordinary rules
  ("Secret: Speak the command word..."). TableForge cannot tell a genuine secret from
  ordinary text written after the label, so it fails safe. Authors should not use
  the label for ordinary rules.

When `rulesText` labels a section and `specialRevealConditions` is absent, TableForge
supplies a default condition. A `description` that describes the item itself as cursed
(by the same forms) while `rulesText` labels nothing, a
`specialRevealConditions` without any labelled section, or one longer than 3,000
characters makes the definition incomplete: TableForge publishes no properties for
that item and shows the gap in Review Context. TableForge never falls back to the raw
`rulesText`.

Identify and a completed Short Rest publish the authored `rulesText` with gated
sections removed, the attunement requirement, and the price. They publish the true
name unless the name shares a distinctive word with a gated section. They never
publish a gated section unless `specialRevealConditions` explicitly opens it to that
method:

- "Identify reveals the curse." opens it to Identify.
- A sentence with a conditional word never opens it on its own. The words are: only,
  if, when, whenever, while, after, before, once, unless, until, provided, but,
  except, upon, requires, requisite, attuned, attunement, which, that, who, "to a
  creature", as long as, and similar. A semicolon does not split a sentence that
  carries one of them, so "Revealing the curse requires attunement; Identify reveals
  the curse." stays conditional.
- The one condition TableForge checks is attunement. "Identify reveals the curse only
  after the wearer attunes.", "Identify reveals the curse to a creature attuned to it."
  and "Identify reveals the curse, which requires attunement to trigger." open it to
  Identify once that item's attunement was recorded in an earlier response. A
  condition text that mentions attunement anywhere opens a method only after
  attunement. The attunement can be anyone's: once one character is attuned, any
  character's Identify opens the section. Any other condition ("only when cast by a
  cleric of Tyr", "if the bearer is a dwarf", "until the item is attuned") keeps it
  hidden, and the refused record says why.
- A clause with a negation ("does not reveal", "Neither Identify nor a Short Rest
  reveals this.") keeps the gated section hidden but leaves ordinary identification
  alone.
- Only a clause saying identification itself fails, such as "Short Rest
  identification fails.", excludes that method from ordinary identification.

The authored gated text is published only when the AI-DM reports its trigger and the
recorded state supports it. TableForge tracks only this state per item instance:

- the stages already published (seen, handled, taken, dropped, parted, identified,
  attuned, consumed);
- which characters handled it, from the IC message cited by each accepted handled,
  taken, identified, attuned, consumed or dropped stage (an observation alone does not
  count);
- where it is: in its room, carried by the party, left behind in a named area, or
  gone from the party;
- who is attuned to it, from an `attuned` report backed by that character's own
  completed Short Rest and a cited IC message from that character that attunes, bonds
  with, or tunes themselves to the item, names it (or calls it "it"), and does not
  refuse ("no", "not", "don't") or ask ("Should I attune to it?"). "I look at the
  cloak" does not attune;
- which IC declaration backed each Short Rest claim, so one declaration cannot back
  a second rest in a later beat.

`dropped` records that the party left a carried item in an occupied area (the record
names `roomNumber` when the party spans more than one area); a later `taken` picks it
up again. `parted` records that the item left the party (given away, sold, lost);
TableForge refuses every later record for it. Dropping or parting with an item ends
its attunement; it can be attuned again after it is taken back. A revealed gated
section stays revealed. For a pickup in an intermediate room, include that
room's `roomNumber` on the pickup record. It must match the item's last known
room. Both `taken` and `handled` with `taken:true` require a current IC
`sourceMessageId`, `accessible:true`, and structured pickup intent. For example:

```json
{"itemId":"sweets","stage":"taken","sourceMessageId":42,"accessible":true,
 "roomNumber":2,"pickupIntent":{"scope":"wholeItem","quote":"pick up the bag of gummies"}}
```

The AI-DM interprets the player's intent and decides whether the party still has
the whole item at the end of the beat. It should ask for clarification when the
item or outcome is ambiguous. The quote must be a verbatim excerpt of the cited
contribution including the pickup verb and target. For a placement, include the
destination that establishes possession (for example, "put the bag in my pack").

TableForge checks the room, access, current actor, item identity and exact quote.
It checks the surrounding declaration for contradictions such as a declined or
conditional action or a later put-back. For example, in "If the others agree,
I take the dagger, but I definitely take the bag", only the bag pickup is
unconditional. An explicit release cancels earlier evidence. A later pickup
must cite that later action. These checks cover common wording in the cited
message and cannot resolve every pronoun or infer intent across messages.
Missing or invalid evidence leaves the item in place. A Pilot can correct its
location using the Journal.

Taking contents alone never transfers the container. In an occupied area,
handling without a transfer may include
`{"scope":"contentsOnly","quote":"take two gummies"}` as `pickupIntent`.
Ordinary local pickups and combat reports may omit intent. The intent is
request evidence, not a new save or cartridge field.

The party's saved location still follows the final Location marker. TableForge tracks one
party location and refuses other operations on items out of reach.

When the record is wrong about where a discovered item is, a player with Pilot Mode
on can correct it from the item's Journal detail: **Carried by the party** or **Left
in Area N**, where N is an area in the cartridge. Each correction cites a shared chat
message and records who made it. It is appended as its own `loot_correction` event
(published under the key `corrected`, `corrected-2`, …); earlier loot records are never
edited, so a mistaken correction is undone by another one and the history keeps both.
Later AI-DM records check the item's location against the latest correction, as they
would against `taken` or `dropped`. A correction only moves the item: it does not
handle, identify, attune, consume or part with it, does not end attunement, and
cannot bring back a consumed item. It is never narrated and never advances a beat; the
AI-DM sees it as a published loot fact, and Review Context lists every correction
with the message it cites.

Using up a consumable can identify it. When the AI-DM's `consumed` record says the
effect was plain in the fiction (`effectObserved: true`), TableForge publishes the
item's identity, rules text and price in an `identified` record just before the
`consumed` one, as Identify would. This happens only for a magic item not yet
identified that has no `specialRevealConditions`, gated section or secrets; anything
else, and any consumption whose effect is hidden, delayed or unclear, leaves the item
unnamed.

The Journal lists each item when it is first seen. A seen record that is only the
item's name ("Vial of red liquid (item 1).") is kept out of the narration message;
every other published record follows the prose.

Every gated trigger needs `triggerMet: true`, the item handled in an earlier
response, and a cited IC message in the current beat. TableForge ignores
`conditionMet` on a trigger. An Identify or Short Rest trigger also needs that identification
accepted in the same response and the method opened as above. An `attunement` or
`event` trigger also needs the following:

- the cited message comes from a character who handled the item in an earlier
  response;
- the item is in the party's area or carried;
- when the item requires attunement, or its condition mentions attunement, that
  character's attunement was recorded in an earlier response.

An event trigger is the AI-DM's judgment, accepted with an audit trail. TableForge
checks the recorded state above, but it cannot verify a fictional trigger such as "the
wearer tries to remove the cloak". Every accepted gated reveal and every accepted
attunement is written as its own entry in Pilot Mode's Review Context, with the
character, the cited message, and the published text. An event-triggered gated reveal
is shown as a warning, because the Pilot must check the fiction; attunements and
reveals an identification opened are listed under a collapsed note. The Pilot audits
them after the fact.

AI-DM prose is compared sentence by sentence with each unrevealed gated sentence.
Words are compared by stem, so "curse", "cursed" and "curses" match, as do "remove",
"removed" and "removing". Prose is rejected, and the beat can be retried, when one of
its sentences does any of the following:

- shares three distinctive words with a gated sentence (words that are not common
  narration words and do not appear in the item's public description or ordinary
  properties);
- shares 60 percent of that gated sentence's content words;
- has four content words or fewer, all of them distinctive words of one gated sentence
  ("The clasp locks.");
- quotes a gated sentence of four words or fewer.

Prose is also rejected when it foreshadows the hidden section:

- a paragraph that refers to the item anywhere uses a foreshadowing word. A reference is
  a word of its visible or true name, its journal number, or a distinctive physical
  word of its hidden section ("clasp"), so "The cloak. It will not come off." and "The
  clasp seizes shut." are caught;
- while the item is in hand (a character is attuned to it, or this response reports
  it), a clause led by a pronoun uses a foreshadowing word anywhere ("He cannot get it
  off.", "It is stuck to him.").

The foreshadowing words, kept in `treasure.FORESHADOW`, are:

- curse, cursed, curses, cursing, accursed;
- hex, hexed, jinx, jinxed, malediction, bewitched;
- stuck, clings, clinging, clung, seizes, seized, holds fast, held fast, bound to him
  (or her, them, you);
- a refusal (will not, won't, does not, cannot, can't, refuses to, unable to, fails
  to) followed by remove, unfasten, unclasp, let go or budge;
- a refusal followed by come, take, pull, slip or get … off ("cannot take her eyes
  off" is not one).

Apostrophes are optional and may be curly ("wont", "cant", "won’t"). A curse word
that describes something else ("The cursed crypt lies beyond the quay.") is allowed,
and so is a paragraph that does not refer to the item ("The door is stuck."). A
pronoun clause can still be about something else while the item is in hand ("He
opens the door, but it is stuck."); that narration is rejected and must be retried.
Synonyms outside the list ("the fastening tightens", "it will not leave him") cannot be
caught. Authors should not rely on the leak check alone, and real-model playtests
should watch for them. A sentence that shares three distinctive words with the hidden
section is rejected even when it only describes appearance ("The silver clasp is shaped
like a small anchor." against "an anchor-shaped mark").

Until an item's gated section is revealed, no observation of it reaches the Journal.
Each observation held back is logged in Review Context with its reason. After the
reveal, observations resume, and an observation that restates ordinary properties
identification has not published is still left out.

The AI-DM adjudicates IC actions and supplies reveal metadata with narration.
TableForge validates and saves accepted reveals with the narration in the same
transaction. Refused metadata and its reason are recorded with that narration. A
narration rejected for disclosing an unpublished item detail is recorded too, with
that beat's refused metadata, though nothing is published. Review Context lists every
refusal and audit entry for the current session, newest first, up to 100 of each;
players never see them. Refusals from the latest beat are warnings; older ones are
listed under a collapsed note. While an item's reveal conditions keep something
private, narration is not streamed to players as it is written; once its gated
section is published, streaming resumes. The shared
Loot journal and public OOC use only published facts. Private Ask serves a trusted
Pilot: it sends the full item records and does not check the reply for spoilers.

### Optional

The following resources enhance TableForge but should not prevent an adventure from starting if absent:

```text
continuity.json
cast.md
cast.json
scenes.json
music-cues.json
map-art-brief.md
maps
portraits
scene artwork
handouts
audio
other assets
```

Missing optional resources should be shown as warnings rather than errors.

---

## 6. Legacy / Pre-Manifest Support

Current AdventureForge Stage 2 output may not yet include `manifest.json`.

New TableForge adventures require a manifest. A ZIP without one remains visible in the New Adventure screen so its files and missing requirement can be reviewed, but Begin Adventure is blocked. Previously created saves can still locate and use their original pre-manifest cartridge.

During the transition, TableForge may use **legacy filename detection** to prefill resource selectors during inspection.

For a selected ZIP, TableForge looks for known filenames when the manifest does not bind a resource:

```text
module.md
run-data.json
continuity.json
cast.md
cast.json
scenes.json
music-cues.json
map-art-brief.md
```

It may also attempt conservative asset detection, for example:

```text
*map*.png
*map*.jpg
*dungeon*.png
```

Filename detection only prefills the visible bindings. The user can correct those bindings before starting, and a missing manifest still blocks a new save.

Stage 3 detection accepts a single `stage3-run-prompt.md` or
`stage3-run-prompt-vX.Y.Z.md`. Multiple candidates require a manifest binding or
manual selection; the console does not choose a version silently.

---

## 7. Manifest

Recommended filename:

```text
manifest.json
```

Initial conceptual shape:

```json
{
  "format": "tableforge-adventure",
  "formatVersion": 1,

  "id": "dress-rehearsal-at-hollow-well",
  "title": "Dress Rehearsal at Hollow Well",
  "adventureVersion": "1.0.0",

  "generator": {
    "name": "AdventureForge",
    "version": "unknown"
  },

  "resources": {
    "module": "module.md",
    "runData": "run-data.json",
    "stage3Prompt": "stage3-run-prompt-v2.1.1.md",
    "continuity": "continuity.json",
    "castMarkdown": "cast.md",
    "cast": "cast.json",
    "scenes": "scenes.json",
    "musicCues": "music-cues.json",
    "mapArtBrief": "map-art-brief.md"
  },

  "assets": {
    "maps": [],
    "portraits": [],
    "scenes": [],
    "handouts": [],
    "audio": [],
    "other": []
  }
}
```

This is a draft schema, not yet a locked implementation contract.

---

## 8. Manifest Fields

### `format`

Required.

Must be:

```text
tableforge-adventure
```

This prevents TableForge from mistaking an unrelated ZIP file for a cartridge.

### `formatVersion`

Required integer.

Example:

```json
"formatVersion": 1
```

This versions the cartridge specification itself.

TableForge should reject unsupported future format versions with a clear message rather than attempting unsafe interpretation.

### `id`

Required stable cartridge/adventure identifier.

This is used to associate saves with the correct cartridge.

It should remain stable across compatible revisions of the same adventure.

Example:

```text
dress-rehearsal-at-hollow-well
```

A future UUID is also acceptable.

### `title`

Required display title.

Example:

```text
Dress Rehearsal at Hollow Well
```

### `adventureVersion`

Recommended.

Tracks revisions to the adventure content independently from the cartridge format.

Example:

```text
1.0.0
```

The exact versioning policy can be finalized later.

### `generator`

Optional but recommended.

Records which tool produced the cartridge.

Example:

```json
{
  "name": "AdventureForge",
  "version": "1.2.0"
}
```

### `resources`

Maps semantic TableForge roles to files inside the cartridge.

This is the main reason for having a manifest.

TableForge should not need to guess whether `cast.json` is the cast list or whether `module.md` is the module if the manifest already specifies it.

### `assets`

Optional collections of media and supporting files.

Asset entries may initially be simple paths. They can later become structured objects if metadata is needed.

---

## 9. Resource Bindings

TableForge should think in terms of **resource roles**, not filenames.

Example:

```text
Module View  → module.md
Run Data     → run-data.json
Cast / NPCs  → cast.json
Scenes       → scenes.json
Continuity   → continuity.json
Music        → music-cues.json
Map Brief    → map-art-brief.md
```

This allows a future AdventureForge version to rename files without breaking TableForge, provided the manifest binding remains correct.

The New Adventure screen should display these bindings and allow manual correction before creating a save.

---

## 10. New Adventure Validation

When the user chooses **New Adventure** and inserts a cartridge, TableForge should:

1. open the package
2. locate and parse `manifest.json` when present
3. verify the cartridge format/version
4. resolve each resource path
5. verify required resources exist
6. enumerate optional resources
7. display detected bindings
8. flag missing required content in red
9. flag missing optional content in amber/yellow
10. allow the user to correct bindings before continuing

Example:

```text
ADVENTURE
✓ Title          Dress Rehearsal at Hollow Well
✓ Module         module.md
✓ Run Data       run-data.json

REFERENCE
✓ Cast           cast.json
✓ Scenes         scenes.json
✓ Continuity     continuity.json

MEDIA
✓ Map            assets/maps/hollow-well.png
! Music          Not found - Optional
```

---

## 11. Validation Severity

### Error

Use when the cartridge cannot reliably start.

Examples:

- manifest is malformed
- unsupported cartridge format
- required resource is missing
- required JSON is invalid
- resource path points outside the package

Errors should block **Start Adventure**.

### Warning

Use when an optional feature will be unavailable.

Examples:

- no cast file
- no map
- no music cues
- no scene images
- no continuity file

Warnings should not block play.

### Information

Use for non-problem status.

Examples:

- 14 NPCs detected
- 2 maps available
- 8 scene images available

---

## 12. Path Rules

All manifest paths should be package-relative.

Valid:

```text
module.md
assets/maps/hollow-well.png
```

Invalid:

```text
C:\Users\Dan\Desktop\module.md
../../secret.txt
https://example.com/module.md
```

TableForge should reject path traversal outside the cartridge.

Remote URLs should not be required for a valid cartridge.

---

## 13. Read-Only Behavior

Opening a cartridge must not silently modify it.

During play, TableForge should write changes only to the associated save.

Examples of data that belong in the save, not the cartridge:

- NPC discovered
- location visited
- map revealed
- combat result
- item obtained
- player-uploaded portrait
- generated scene image
- table transcript
- Pilot conversation
- AI summary
- current adventure state

If a future editing workflow is added, it should be explicit and separate from normal play.

---

## 14. Party Knowledge

The cartridge may contain secret information.

Therefore:

> Existence in the cartridge does not imply visibility to players.

Examples:

- `cast.json` may contain NPCs the party has not met.
- `module.md` may contain hidden motives.
- `run-data.json` may contain traps, DCs, secret rooms, and encounter information.
- a map may reveal areas the party has not discovered.

TableForge must not expose raw cartridge content indiscriminately through player-facing reference tools.

The save should track what has been discovered/revealed.

Player-facing NPC, Location, World Notes, Items, and Maps views should be built from player-safe knowledge.

Pilot Mode may expose additional authored information when appropriate.

---

## 15. Maps

Maps require explicit visibility handling.

A cartridge may contain:

- a Pilot/GM map
- a player-facing map
- a map that becomes available only after being acquired
- multiple maps for different locations

The initial manifest may list map paths simply.

A future structured map entry may look like:

```json
{
  "id": "beeck-vaults",
  "path": "assets/maps/beeck-vaults.png",
  "title": "Beeck Vaults",
  "visibility": "pilot"
}
```

Possible future visibility values:

```text
pilot
player
acquired
```

Do not lock this schema until the map workflow is implemented.

For the initial version, it is acceptable for TableForge to treat cartridge maps as Pilot-only unless explicitly marked/revealed to players through save state.

---

## 16. Cast / NPC Data

When `cast.json` exists, TableForge may use it as the authoritative authored cast source.

Possible TableForge uses include:

- NPC reference viewer
- portrait lookup
- names and descriptions
- AI-DM context
- player-safe discovered NPC list

Do not assume every NPC in `cast.json` is player-known.

`cast.md` may remain useful as a human-readable viewer even when `cast.json` provides the structured source.

---

## 17. Locations and World Notes

The current Stage 2 artifact set does not necessarily provide dedicated `locations.json` or `world-notes.json` files.

TableForge may derive location/world-reference information from available authored sources such as:

- `run-data.json`
- `module.md`
- `scenes.json`
- `continuity.json`

However, derived reference entries must respect player knowledge and spoiler safety.

If AdventureForge later produces dedicated location or world-note files, the manifest can add resource bindings without changing the cartridge model.

---

## 18. Scene Data

`scenes.json` may be used for:

- authored scene references
- scene artwork association
- AI context
- module browsing
- future scene-reference tooling

It should not force the TableForge play UI back into manual scene-number targeting.

The live TableForge conversation remains a continuous shared feed.

---

## 19. Music Cues

`music-cues.json` is optional.

Initial TableForge may only expose it through a viewer or reference tool.

Automatic playback is not required by the cartridge specification.

If audio assets are included in the future, manifest paths should remain package-relative.

---

## 20. AI-DM Initialization

The cartridge provides authored adventure context.

TableForge provides runtime/session context.

Conceptually:

```text
Stage 3 operating instructions
        +
Cartridge adventure material
        +
TableForge save/current state
        +
Current player messages
        =
AI-DM request
```

### Focused module context

TableForge does not send the whole `module.md` with every AI-DM request. It sends:

1. **Core** (always): every section not listed below, in authored order. This keeps adventure-wide facts, running notes and clocks, DM secrets, and the site flow table in a stable, cacheable prefix.
2. **Current area**: the module section for the party's tracked location.
3. **Horizon**: sections for areas in that room's `connectsTo`, plus stat blocks for creatures listed in the current and connected rooms' `encounter.monsters`.
4. **Approach** sections, only before the party reaches the site. The horizon is then the `entrance` room.
5. **Action references**, selected before generation from current-beat player contributions, or the current Pilot question for Ask AI-DM. Named areas (by number or title) bring in their sections, immediate neighbors, and encounter stat blocks. Named creatures bring in their stat blocks. Named objects/subjects bring in their source area and explicit area/creature references from matching paragraphs. A short follow-up using pronouns also searches the preceding AI reply.

Object/subject matching uses named bold or uppercase definitions in area prose and names from `rooms[].treasure`. Matching ignores case, hyphens, and punctuation; it is a name lookup, not semantic understanding of arbitrary paraphrases. Explicit references such as `Area 8` or `Areas 6, 3, and 2` are followed one step, without recursively loading the entire dungeon. Retrieval reasons appear in Review Context. Searching never changes the saved party location or marks information as discovered.

Only current contributions drive retrieval; older transcript and summary text do not keep old rooms loaded forever. Lookup occurs before the AI responds, so an explicitly named unexpected destination is available for that response. Unnamed destinations and novel paraphrases can still need Pilot correction. There is no model-driven search tool in this implementation.

Module character counts exclude instructions, transcript, summary, and other request context. The core and connected areas can grow with the adventure; neither constant request size nor cache hits are guaranteed. The existing 60,000-character module cap still applies to the assembled text, including full-module fallback, with truncation reported in Review Context.

Older play is carried by the transcript and saved continuity summaries, not by the module.

Sections are matched by convention until the manifest can declare them:

| `module.md` heading | Matched to |
|---|---|
| `### Area N: Name` under any level-two heading, or `## Area N: Name` | `run-data.json` `rooms[].roomNumber` N |
| `### Name (CR x)` under `## Stat blocks` | a monster named `Name` (a leading count such as `2 Name` is ignored) |
| `Player Briefing…`, `Approach…` | approach only |

If any `run-data.json` room has no matching `### Area N` heading, TableForge falls back to sending the full module and says so in Review Context.

The AI-DM ends each narration with `[Location: Area N]` or `[Location: Approach]`. TableForge strips the marker before players see the message, moves the tracked location when it names a known area, and logs every change as a session event. Pilots can correct the location from Pilot Controls.

The cartridge should not contain API keys, provider credentials, or user-specific runtime secrets.

AI-provider configuration belongs in TableForge Options/server configuration.

---

## 21. Save Association

Every TableForge save should record enough cartridge identity to verify that it is being opened with the correct adventure.

At minimum:

```text
cartridge format
cartridge ID
adventure version
```

Potential future additions:

```text
content hash
manifest hash
cartridge filename
generator/version
```

When loading a save:

- if the expected cartridge is available, mount it
- if it is missing, ask the user to locate it
- if the ID does not match, warn/block as appropriate
- if the adventure version differs, do not silently assume compatibility

Detailed compatibility/migration rules belong in `SAVE-SPEC.md`.

---

## 22. Cartridge Updates

A later AdventureForge revision may produce an updated cartridge for the same adventure.

Do not silently replace the cartridge associated with an existing save.

Potential future behavior:

```text
This save was created with:
Dress Rehearsal at Hollow Well 1.0.0

Selected cartridge:
Dress Rehearsal at Hollow Well 1.1.0

[Use Original] [Review Update] [Cancel]
```

Exact migration behavior is deferred.

---

## 23. Security and Robustness

TableForge cartridge loading should:

- treat package contents as untrusted input
- prevent path traversal
- limit unreasonable decompression sizes
- reject malformed JSON cleanly
- validate expected types before use
- never execute arbitrary code contained in a cartridge
- never load scripts from cartridge assets
- avoid trusting HTML embedded in Markdown without sanitization
- keep API credentials outside the cartridge

Images, text, JSON, audio, and similar content are data, not executable plugins.

A future plugin system would require a separate security design.

---

## 24. Cartridge Creation in AdventureForge

Long term, AdventureForge should provide a single export action such as:

```text
Export TableForge Cartridge
```

That process should:

1. gather the Stage 2 artifacts
2. generate `manifest.json`
3. gather referenced assets
4. validate required files
5. package everything
6. produce one cartridge file

The user should not normally need to hand-build the package.

During development, TableForge may continue accepting a folder or multi-file selection.

---

## 25. Suggested Initial `manifest.json`

For the current AdventureForge output:

```json
{
  "format": "tableforge-adventure",
  "formatVersion": 1,
  "id": "dress-rehearsal-at-hollow-well",
  "title": "Dress Rehearsal at Hollow Well",
  "adventureVersion": "1.0.0",
  "generator": {
    "name": "AdventureForge"
  },
  "resources": {
    "module": "module.md",
    "runData": "run-data.json",
    "continuity": "continuity.json",
    "castMarkdown": "cast.md",
    "cast": "cast.json",
    "scenes": "scenes.json",
    "musicCues": "music-cues.json",
    "mapArtBrief": "map-art-brief.md"
  },
  "assets": {
    "maps": [],
    "portraits": [],
    "scenes": [],
    "handouts": [],
    "audio": [],
    "other": []
  }
}
```

This example defines the initial direction only.

Do not treat every field shown here as permanently frozen until implementation validates the shape.

---

## 26. Initial Implementation Scope

For the first real cartridge implementation, keep the scope small.

### Must support

- select a folder or cartridge package
- read manifest if present
- legacy filename detection if absent
- detect `module.md`
- detect `run-data.json`
- detect optional Stage 2 files
- show validation results
- allow manual binding correction
- prevent start when required content is missing
- create a new save without modifying the cartridge

### Nice to support

- ZIP package
- manifest generation in AdventureForge
- basic image/map enumeration
- cast counts
- metadata preview

### Defer

- cartridge migration
- remote cartridges
- executable plugins
- automatic updates
- advanced asset metadata
- encryption
- marketplace/distribution features
- complex dependency systems

---

## 27. Open Questions

These are intentionally not yet locked:

1. Final cartridge extension (`.zip`, `.tableforge`, `.tfadventure`, etc.).
2. Whether `module.md` and `run-data.json` remain the only required authored resources.
3. Exact `manifest.json` schema.
4. Exact adventure-version compatibility rules.
5. Whether asset metadata belongs directly in the manifest or separate index files.
6. How AdventureForge identifies player-safe versus Pilot-only maps.
7. Whether locations/world notes eventually become dedicated Stage 2 artifacts.
8. Whether portraits are indexed by `cast.json` or the manifest.
9. Whether a cartridge should include the exact Stage 3 prompt or TableForge should own the Stage 3 runtime instructions.

Until those decisions are made, implementation should preserve flexibility rather than hard-code assumptions unnecessarily.

---

## 28. Core Invariants

These should remain true unless explicitly changed:

1. **AdventureForge creates the cartridge.**
2. **TableForge opens the cartridge.**
3. **The cartridge is separate from the save.**
4. **Normal play does not mutate the cartridge.**
5. **Required resources block startup when missing.**
6. **Optional resources do not block startup.**
7. **The manifest is the preferred source of resource bindings.**
8. **Legacy filename detection is a fallback.**
9. **Player-facing views must not expose unrevealed cartridge secrets.**
10. **AI-provider credentials never belong in the cartridge.**
11. **Cartridge contents are data, not executable code.**
