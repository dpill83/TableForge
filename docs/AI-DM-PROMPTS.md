# AI-DM prompt integration

Stage 3 belongs to the **adventure cartridge**. AdventureForge's cartridge exporter
loads its current versioned Stage 3 prompt, copies the bytes unchanged into the ZIP,
and declares the file in the manifest. TableForge does not bundle a default Stage 3
source or require an AdventureForge checkout at runtime.

## Cartridge contract

```json
{
  "format": "tableforge-adventure",
  "formatVersion": 1,
  "title": "My adventure",
  "resources": {
    "module": "module.md",
    "runData": "run-data.json",
    "stage3Prompt": "stage3-run-prompt-v2.1.1.md"
  }
}
```

The example version is not hardcoded in TableForge. Newer adventures can carry
newer prompts without a TableForge release. The prompt must be full UTF-8 Markdown
with its `promptVersion` banner. TableForge records the version from the content.
The unversioned AdventureForge pointer file is not a runnable prompt.

An explicit `resources.stage3Prompt` binding is authoritative; nested paths work
like other resources. Without one, TableForge detects a single
`stage3-run-prompt.md` or `stage3-run-prompt-vX.Y.Z.md`. Multiple candidates require
an explicit binding or manual selection; TableForge does not guess which is latest.
The resource appears as `stage3-run-prompt.md` in the setup bindings. A missing or
invalid prompt blocks **new** saves, with the error shown during cartridge review.

AdventureForge uses `stage3PromptFilename()` and `STAGE3_PROMPT_VERSION` to select
its current source. Export fetches that file with cache revalidation, verifies its
version, includes it unchanged, and refuses export if it cannot be loaded. A stale
Stage 3 file dropped alongside Stage 2 files is not substituted for the current
source. Existing exported ZIPs do not update themselves: re-export to package a
newer source. Updating AdventureForge's normal version pointer is sufficient for
future exports; there is no separate TableForge Stage 3 version constant to update.

## TableForge integration

The console owns only the small versioned
[`tableforge-integration-v3.md`](../prompts/tableforge-integration-v3.md) adapter.
It precedes the complete cartridge prompt and explicitly overrides conflicting
runtime assumptions while preserving Stage 3's narration and pacing philosophy:

- Captain/Director means trusted players using Pilot Mode.
- Narration goes directly to the shared feed without relay opt-in, PLAYER_VIEW
  tags, Cartographer cues, secret footers, or continuity-file output. The existing
  server-stripped location marker remains supported.
- Opening uses saved character assignments and available run-data. It skips the
  version/party-sheet confirmation ritual, while preserving the establishing
  round, hook acceptance, travel/arrival, clock rules, and meaningful choices.
- Humans roll dice and run combat. Pilot controls and recorded combat outcomes
  govern resumption; the prompt adds no combat automation.
- Ready controls when generation happens. History comes from the save; the AI
  cannot assume private provider memory or access to absent optional resources.
- Item custody: narration states plainly when a character takes an item ("Mira
  takes the key") so the transcript and summary keep it. A later question about
  an item goes to the summary and recent transcript; a player's clarification
  that fits the record is accepted, but one whose timing would change an already
  resolved outcome gets a question first. The rolling summary keeps who carries
  each item that may matter, or the party when no carrier was named, and where
  left-behind items were last seen.
- Travel offer: while no Pilot travel itinerary is active, the AI-DM is told
  that when the party commits to a journey of a day or more, it should narrate
  the departure, stop there, and add a final `[Travel: Destination]` line. The
  server strips it (it never shows in the live preview) and the chat shows a note
  under that reply pointing at **Tools → Travel**. The tool stays optional: on
  the next beat the AI-DM is told the table continued without an itinerary and
  narrates the journey itself. A reply that starts a fight drops the offer, and
  sending an itinerary removes the note and the instruction.
- Ending: during ordinary play (not the opening), until a wrap-up exists, the
  AI-DM is told that when the main story has clearly concluded, or anyone at the
  table says the adventure seems over, it narrates a short closing scene and adds
  a final `[Adventure: complete]` line. The server strips it (never shown in the
  live preview) and the chat offers **Wrap up the adventure** under that reply;
  Pilot Controls offer **Wrap up adventure** at any time. The wrap-up is one
  request (`purpose: wrapup`) built from the operational context plus adventure
  records, the published loot journal, every combat outcome and the party list,
  without the private item
  reference. It returns an in-character epilogue, an OOC table of XP per
  character (module rewards first, otherwise 5e encounter XP with the arithmetic),
  gold and items with holders, loose threads and a short recap. It is posted as
  an **Adventure complete** table event: no session end, Ready, beat or message
  change, and it is never sent back to the AI-DM.
- Main goal and wrap-up phase: winning is recorded separately from ending.
  During ordinary play the AI-DM is told that the module's open thread
  (`openThread`, "Open thread for next time") belongs to the next adventure.
  Until the goal is met, it is also told to add a final `[Adventure: goal met]`
  line when narration shows the module's win condition achieved (peaceful wins
  included), even if the party keeps exploring. The server strips it and saves an
  `adventure_goal_met` event (ignored during the opening, when a fight starts, or
  if the goal is already met). Pilot Controls offer **Mark main goal met** /
  **undo**, attributed as `adventure_goal_met` / `adventure_goal_cleared`. Once
  met, narration gets wrap-up phase rules instead: authored areas stay open, earned
  rewards are settled when the party meets whoever owes them, pressing the open
  thread past the authored material gets an in-world "the trail goes no further
  for now" rather than invented leads, and `[Adventure: complete]` is offered for
  that point. The boss-beat area (run-data `beat: "boss"`) stays in module focus
  so its completion terms (payment, debrief) never drop out. After a wrap-up the
  AI-DM is told rewards are settled and not to add new content.
- Rewards: ordinary narration is told to pay each promised reward when its own
  authored conditions are met, which need not be the main goal (Silver in the
  Drain pays for scouting and a usable route even without the rescue). Before
  paying it checks the transcript, summary, chapter recaps and facts; a missing
  record is not proof of non-payment, so genuine uncertainty becomes one OOC
  question to the players.
- Rewards record (`rewards.py`): the save keeps each promised reward (who pays,
  what, its condition) and its status: offered, earned (not yet paid), paid,
  declined or not earned. Narration, including the opening, sees the list with
  `R` ids and is told to add whole-line markers:
  `[Reward: offer | who | what | condition]`, `[Reward: <id> earned]`,
  `[Reward: <id> paid]`, `[Reward: <id> declined]` and
  `[Reward: <id> not earned | why]`. TableForge strips them (and holds them back
  while streaming) and applies them forward only, so a second payment is
  ignored. The list is authoritative for the rewards it holds; the history check
  above remains the fallback for promised rewards not in the list (older saves).
  Every player reads the record in the Journal; Pilots add, edit, re-status or
  remove entries, and every change is kept in `reward_changes`.
- The goal status, open-thread boundary, reward rules and rewards record
  (without any markers) are shared with the Pilot's private **Ask AI-DM**.
- The wrap-up is told the recorded main goal status, the rewards record and the
  open facts. It follows the record, judges unrecorded promised rewards against
  their own conditions, pays earned unpaid rewards in the epilogue, never
  re-pays one paid in play, marks unclear ones "payment unconfirmed" for the
  table to confirm, and lists every promised reward's status so the epilogue and
  tally agree. It ends with `[Reward: <id> paid]` for each listed reward the
  epilogue hands over; TableForge strips those lines and records only payments.

Save creation makes no provider call. The first authorized advance sends an
explicit opening request, including existing player contributions. Later advances
continue the current situation instead of restarting the opening.

The opening request explicitly states that the session is already running in
TableForge, skips the relay setup and party-sheet confirmation, and asks for only
the first playable beat. Establishing, hook, acceptance, travel, and arrival are
an ordered sequence **across player-response rounds**, not steps to narrate in one
generation. This request applies when a save is eligible for its first narration;
it does not restart an opening already underway.

The server also appends a player-agency/turn-boundary contract to every public
narration request, independently of the saved Stage 3 snapshot. It requires the
AI-DM to end its current response at a player-facing decision instead of
inventing a response and immediately narrating the outcome. Existing saves get
this runtime safeguard without silently upgrading their cartridge instructions.
After protocol metadata is removed, a narrow publication guard rejects narration
that contains an explicit standalone player-action question followed by more
story. The beat and player Ready state remain intact for a retry; ordinary NPC
dialogue and rhetorical questions are not scanned as turn boundaries. The
guard is a safety net for clear violations, not a complete semantic validator.

Public narration also receives an **organic roleplay contract** after the
cartridge/module and stage-specific material. The AI-DM should answer the actual
player action or question first, portray an NPC's immediate perspective and
motives, and treat authored patron briefings as reference facts rather than a
speech to deliver on first contact. Clues, offers, and payment details can
emerge when credible or requested; there is no mandatory small-talk period or
fixed number of beats. Opening stages are permissions, not a checklist to finish
quickly. Individual strangers are not presumed to be a party merely because
they share a scene. After pushback, the NPC should respond rather than repeatedly
apologize or repeat the same pitch. The optional A/B/C choice format is unchanged.
These are model instructions, not fragile keyword-based publication rejections:
social timing still requires playtesting and judgment.

Narration receives selected module context, saved transcript/summary/checkpoint,
recent combat outcomes, and player/character assignments. Stage 3 saves also get
global run-data fields (party, hook, clock, source version), plus rooms/stat blocks
matching the existing module focus. Unstructured cartridges use full run-data with
the existing full-module fallback. Optional cast, scenes, and continuity files are
not newly wired into requests by this integration.

Ask AI-DM retains its separate operational prompt and existing module/table/Pilot
context. Summaries retain their history-only prompt. Neither receives Stage 3's
opening or public-narration instructions.

## Saves and existing adventures

At Begin Adventure, TableForge snapshots the selected cartridge prompt plus the
adapter into `narration_prompts`: exact effective instructions, source version,
integration version, source SHA-256, and effective SHA-256. Each save selects its
snapshot through `saves.narration_prompt_id` and preserves the cartridge resource
binding. Snapshots are deduplicated; old snapshots remain after explicit switches.
Whole-database backups include them. The cartridge stays read-only.

Existing saves keep their exact saved instructions, including saves created with
the former bundled Stage 3 source. Pre-integration saves retain `legacy-1`, the
original minimal narration prompt. Old cartridges without Stage 3 can still be
located and resumed with those snapshots; there is no silent prompt substitution.
Missing or corrupt **saved** instructions block narration with a recovery error.

**Pilot Mode → Review Context** identifies the saved version and displays the exact
next narration payload. If the mounted cartridge supplies different instructions,
it offers the full candidate for review and **Use cartridge instructions for this
save…**. The candidate may be newer or older; the table chooses explicitly.
Missing cartridge prompts produce an explanatory message while saved instructions
remain usable. This action cannot attach a different adventure to an existing save.

Switching requires an open session, a valid initiating player, Pilot confirmation,
and matching current/target hashes. Generation blocks a concurrent switch. The
save records the initiator and old/new identities in a `prompt_upgrade` event.
History, Ready, and beat state are preserved. Other saves keep their instructions.

To change console adaptations, add a new adapter version, update its version and
UTF-8/LF-normalized digest in `runtime_prompts.py`, and test compatibility with the
cartridge sources. A new adapter does not silently alter existing saves.

## Action-choice output format

Narration requests also include `prompts/tableforge-choices-v1.md`, a separate
output-format contract, plus saved player IDs and character names. This adjunct
does not replace or edit the saved Stage 3 snapshot. It applies to future narration
in both current and legacy saves and is visible in the exact Pilot context preview.
Ask AI-DM and summary requests do not include it.

When concrete alternatives arise naturally, the AI-DM returns one fenced
`tableforge-choices` JSON block containing `groups`, each with an explicit
`playerId` (a supplied saved player ID, or null for party-wide) and ordered
`options` strings. Options are complete first-person actions, not Markdown.
Party-wide options are what the party does ("We head west."), not proposals,
and a selected option is a declared action: the AI-DM resolves it and moves to
the next meaningful point instead of narrating the declaration back.
The server strips the footer, validates groups, assigns letter labels, and appends
the public option lists to the stored narration. Each client turns the appropriate
groups into composer shortcuts. All option lists are public; targeting controls
which buttons appear, not visibility or permissions.

Unknown audiences, invalid groups, and malformed footers create no buttons for
the rejected data. Narration remains usable without choices. Ordinary prose is
never scanned to guess actions. No extra provider request or automatic retry is
made to extract or repair options, and historical messages are not reprocessed.

## Verification

Run `python -m unittest discover -s tests -v` in TableForge. AdventureForge's focused
export tests run with `node --test app/pages/test/tests.cartridge-stage3.node.mjs`.
The old v2.1.1 source under TableForge's `tests/fixtures/` is test input only; runtime
code never loads it. No provider call is needed to inspect or select instructions.


## Combat runtime contract

Public OOC questions use a separate `ooc` provider request. Its context contains
published narration, completed public rulings, shared notes, combat reports and
the open facts ledger (the same player-safe list every player reads in the
Journal), plus any image attached to that question. It excludes cartridge content,
private Pilot exchanges, summaries and pending IC declarations. When a question
rests on a mistaken memory of what the party established, the answer corrects it.
Narration is likewise told it is the table's memory: when a player says or acts on
something that contradicts what the party established, it adds one short
"(Reminder: ...)" before resolving the action, without correcting in-character lies
to NPCs or revealing anything undiscovered. When an observable
condition such as local lighting is unspecified, the AI-DM can rule on it directly
using the public scene and state its effect on a pending check. Explicit rulings
carry into later narration with their scope. Narration also receives public OOC exchanges
from the current and previous beat and the active combat, including unanswered or failed
questions. It uses relevant reports of established events and clarifications, while
keeping hypothetical discussion conditional. The accepted combat outcome takes precedence
when conflicting claims arise. OOC posts cannot declare actions, reveal hidden facts,
or invoke narration or combat transitions.
Private Pilot questions continue through the separate `ask` request.

Public narration requests append server-owned combat instructions without altering the pinned Stage 3 snapshot. The AI-DM calls initiative, stops, and emits `[[TABLEFORGE_COMBAT:START]]` as the exact final line after other metadata. The server strips that signal and atomically enters Combat Mode with the published narration. Prose matching, quoted/code examples, Ask AI-DM, and summary responses cannot activate combat. Combat handoffs omit action choices.

A single reporter submits a required nonblank outcome through the existing generation pipeline. The AI-DM treats it as the combat result, narrates aftermath, and leaves unresolved player decisions open. Context review includes the accepted outcome and the same instructions. Pilot corrections are labeled, saved separately from the original report, included in future context, and acknowledged through the operational conversation without replaying aftermath. Historical skipped outcomes retain their missing-results safeguards for old saves.
