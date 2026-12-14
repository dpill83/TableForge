# TableForge UI/UX Specification

**Status:** Draft product design specification  
**Target:** TableForge v2  
**Purpose:** Define the screen structure, navigation, interaction model, and visual behavior for the new TableForge application.

---

## 1. Design Goal

TableForge should feel familiar immediately.

The primary UI reference is:

> **ChatGPT conversation behavior + Discord layout familiarity**

The application should not feel like a dense administrative dashboard or a traditional VTT.

The interface should prioritize:

- one shared conversation
- simple player participation
- lightweight Ready controls
- optional Pilot controls
- quick access to known NPCs, locations, maps, and adventure reference material
- one collapsible, resizable sidebar and bottom controls
- game-like top-level navigation

The product should feel like opening a game and then sitting down at a shared digital table.

---

## 2. Core UX Principles

### Familiarity

Use interaction patterns users already understand:

- a Discord-like left sidebar
- ChatGPT-like scrolling conversation
- persistent bottom composer
- game-style title screen
- simple Back navigation between setup screens

### Progressive complexity

Normal players should see a simple interface.

Pilot Mode should expose additional controls without replacing the entire layout.

Do not force every user to understand AI context management, combat handoff controls, or operational messages unless they want or need them.

### One main conversation

The shared table conversation is the primary experience.

Do not divide normal play into many channels, scene cards, or manually targeted threads.

### Minimal required interaction

A normal player should be able to play using only:

- the shared feed
- message composer
- Send
- Ready / Unready

### Collapsible regions

The main Play Screen should support collapsing:

- the left sidebar (there is no right sidebar)
- bottom composer/status area

When the sidebar is collapsed, the experience should approach a simple ChatGPT-like conversation view.

---

# 3. Top-Level Application Navigation

TableForge starts on a minimal title screen.

```text
TableForge

New Adventure
Load Adventure
Options
Exit
```

Do not display:

- `v2`
- a tagline
- extra explanatory text
- recent games
- news
- promotional panels

The title screen should remain intentionally sparse.

Each menu option opens a separate full screen.

---

# 4. Title Screen

## Required elements

```text
TableForge

New Adventure
Load Adventure
Options
Exit
```

### Visual direction

- centered layout
- dark fantasy-inspired background or neutral dark background
- large TableForge title
- vertically stacked menu options
- subtle hover/focus state
- no unnecessary ornamentation

The background should be decorative only.

Buttons and text should be real UI elements, not baked into an image.

### Navigation behavior

- **New Adventure** → New Adventure screen
- **Load Adventure** → Load Adventure screen
- **Options** → Options screen
- **Exit** → close application in packaged builds or show a shutdown/closed state in browser development

---

# 5. New Adventure Screen

The New Adventure screen handles cartridge selection and validation.

## Initial state

```text
← Back

New Adventure

Insert Cartridge

Drop AdventureForge cartridge here
or
[ Browse Files ] [ Browse Folder ]
```

During development, folder/file selection is acceptable.

Long term, a single cartridge package should be preferred.

## After cartridge selection

TableForge should inspect the cartridge and auto-populate resource bindings.

Example:

```text
Adventure cartridge detected

ADVENTURE
✓ Module         module.md
✓ Run Data       run-data.json

REFERENCE
✓ Cast / NPCs    cast.json
✓ Scenes         scenes.json
✓ Continuity     continuity.json

MEDIA
✓ Map            random-dungeon.png
! Music          Missing - Optional
```

### Validation colors

- green/normal success state: detected
- red: missing required resource
- amber/yellow: missing optional resource

### Required behavior

Users must be able to correct any inferred binding.

Example:

```text
Map
[ random-dungeon.png ▼ ]
```

The Start/Continue action remains disabled when required resources are missing.

Optional resources never block startup.

---

# 6. Adventure Setup Screen

After cartridge validation, show Adventure Setup.

This screen creates the new playthrough/save.

## Required fields

### Adventure title

Auto-populated from cartridge metadata when available.

### Save name

Defaults to the adventure title.

Editable.

### Players

Display a list of player-to-character assignments.

Example:

```text
Player        Character

Dan           George
Dani          Ethereal
Ted           Viktor

[ Add Player ]
```

Each row should support:

- player name
- character name
- remove row

Do not require a Pilot assignment.

### Pilot explanation

Display a short informational section:

> No Pilot is assigned. Any player may enable Pilot Mode during play.

### Cartridge resource summary

Collapsed by default or placed below the player section.

Provides confidence that TableForge loaded the expected resources.

### Primary action

```text
[ Begin Adventure ]
```

Starting the adventure creates a save/memory-card record.

The cartridge itself remains unchanged.

---

# 7. Load Adventure Screen

The Load Adventure screen represents the memory-card browser.

Example:

```text
← Back

Load Adventure

Dress Rehearsal at Hollow Well
Session 2
Beeck Vaults
Last played Sep 20
[ Continue ]

Waterdeep: Dragon Heist
Session 18
Last played Aug 29
[ Continue ]
```

Each save card/list row may show:

- adventure title
- session number
- last-played date
- current location or short resume label when available
- cartridge status
- Continue

## Missing cartridge

If the save cannot find its cartridge:

```text
Dress Rehearsal at Hollow Well

Cartridge not found.

[ Locate Cartridge ]
```

Do not silently substitute another cartridge.

---

# 8. Options Screen

Options contains application-wide settings only.

Possible categories:

- AI provider
- AI model
- API configuration
- appearance
- storage location
- LAN/network settings
- default player profile
- default portrait
- accessibility/preferences

Game-specific settings should remain inside the adventure/session.

---

# 9. Main Play Screen

The Play Screen is the primary TableForge experience.

Its mental model is:

> **Discord shell + ChatGPT conversation**

Recommended layout:

```text
┌─────────────────────────────────────────────────────────────┐
│ [≡] TOP BAR                                                 │
├──────────────┬──────────────────────────────────────────────┤
│ SIDEBAR      │ MAIN                                         │
│ Chat         │ SHARED CHAT                                  │
│ party rows   │ (centered at a comfortable reading width)    │
│ Reference    │                                              │
│ Tools        │                                              │
│ Pilot*       ├──────────────────────────────────────────────┤
│              │ BOTTOM COMPOSER / READY BAR                  │
└──────────────┴──────────────────────────────────────────────┘
* only while this client's Pilot Mode is on
```

The sidebar runs the full height below the top bar, beside both the chat and the composer, so the composer stays centered under the conversation. When the shared table map is open it sits to the right of the chat column.

A creature token may wear a picture chosen in **Add token** or **Edit**: **Upload image** shows a square crop with zoom, earlier uploads in the game sit beside **None**, and the picture replaces the color and symbol on the map, keeping any clear parts. Selection, turn, lock and death marks are drawn around and over it.

**Delete** (or Backspace) removes the selected marker or area and **Ctrl+Z** (Cmd+Z) undoes this screen’s last map change, as **Undo** does; neither acts while typing or while the map is off screen. Character and party tokens cannot be removed this way. **Clear shapes** appears only in Pilot Mode; removing one area at a time is open to anyone.

A selected area has a second dot at its rim, tip or far corner: dragging it, or moving it with the arrow keys, resizes the area in whole squares and turns it, leaving its start where it is. The bar over the bottom of the map also sets the size in feet and the color. These edits are shared and can be undone.

**Snap to grid** is a switch each browser sets for itself, on until turned off and usable once the map has a grid. On, tokens settle to cover whole squares when dragged, added, resized, duplicated, deployed or gathered, arrow keys move them a square, and area starts and ruler ends land on grid points. Off, everything goes where it is put, though areas are still sized in whole squares. Switching it moves nothing already placed.

**Grid lines**, beside **Set grid**, opens a panel over the map’s upper right: show or hide lines over the grid, and choose their color, style (solid, dashed or dotted), opacity and thickness. The choice is shared with the table and kept for each map, and a grid marked again keeps it. Lines start hidden, since many maps print their own, and sit under areas and tokens. A slider shows its effect while dragged and is shared when released; thickness stays the same on screen at any zoom. The button asks for the grid first if the map has none.

**Map view** swaps the two: the map takes the center with chat put away, and the composer spans the area. **Show chat** brings chat back as a narrow column on the right (with a new-message count). **Tools → Map** opens the map view and **Chat** returns to chat; there are no other view switches, and the map has no other place on screen. Above the map are **Set grid**, a **Ruler** only its user sees, and shared **Circle**, **Cone**, **Line** and **Square** areas drawn by dragging, with instructions floating over the bottom of the map. In narrow windows the floating sidebar closes after either choice. A fight starting leaves the view alone, so the call to initiative can be read; a browser with **Open map when combat starts** on (off by default) enters the map view instead. Either way the screen returns to chat once the aftermath arrives, and a view chosen by hand holds until then. Open tools take the center and return the map when closed. Below 900px the map fills the area and chat toggles over it. With no revealed map, a fight leaves the chat view and says why; opening the map view by hand still works, with the turn order over an empty map.

The sidebar is resized by dragging its right divider and hidden or restored with the persistent toggle at the upper left of the top bar. Dragging past the minimum width collapses it. Width and collapsed state are remembered per browser, separately from saves. In windows too narrow for the minimum sidebar plus a usable chat column, the sidebar becomes an overlay that starts closed.

---

# 10. Top Bar

The top bar provides current-session identity and high-level controls.

Possible contents:

```text
☰
Dress Rehearsal at Hollow Well
Session 2
Normal Play / Combat Mode
Pilot Mode [Off/On]
Party Sidebar
```

## Recommended information

- adventure title
- save/session identifier
- current mode
- Pilot Mode toggle
- sidebar toggle (upper left, available whether the sidebar is shown or hidden)

Avoid filling the top bar with minor controls.

---

# 11. Left Sidebar

The left sidebar is the only sidebar. Below **Chat** it shows compact party rows, then Reference and Tools, then Pilot Controls when the local client's Pilot Mode is on. Keep its navigation small.

Do not copy Discord's channel model just because the layout resembles Discord.

Initial structure:

```text
Chat

REFERENCE
NPCs
Locations
World Notes

TOOLS
Cast Viewer
Module Viewer
Map

+ Add
```

## `Chat`

Represents the primary shared conversation.

There is only one required channel at launch.

Additional channels may be supported later if a real use case appears.

## Reference

Reference views are player-safe information the party is allowed to know.

### NPCs

Fast lookup for questions such as:

> What was the name of the person who sent us here?

### Locations

Known or visited locations.

### World Notes

Discovered lore, factions, terms, and other useful facts.

## Tools

May expose existing or adapted AdventureForge viewers.

Initial candidates:

- Cast Viewer
- Module Viewer
- Map

### `+ Add`

Reserved for future tools/channels.

Do not populate speculative features by default.

---

# 12. Main Shared Feed

The main area is a continuous conversation.

Example:

```text
AI-DM
The concealed slab gives one final metallic groan...

George
I raise my shield and step through.

Viktor
I follow George.

Ethereal
I check the floor and ceiling for another trap.
```

## Message presentation

Each message should clearly show:

- sender
- portrait/avatar when available
- timestamp
- message content
- attachments/images when present

AI-DM messages should be visually distinguishable without being excessively stylized.

Player messages should remain easy to scan.

## Reactions

Every message has an Add reaction button in its action row. It opens a small pill of six emoji. Chosen reactions show as chips with counts between the message and its actions; the viewer's own are highlighted, hovering names who reacted, and clicking a chip adds or removes the viewer's own.

Reactions update their chips only. They must not redraw the feed, close an open picker, or move anyone's reading position. See D-056.

## No scene targeting

Do not expose:

- scene IDs
- manual reply target selectors
- scene navigation required for normal play

Internally, TableForge may track beats/scenes/messages.

The user should experience a single current conversation.

---

# 13. Bottom Composer

The bottom area should feel familiar to Discord/ChatGPT users.

Example:

```text
[ + ]  Message the table...

                     [ Send ]

George: Not Ready     [ Ready ]
```

## Required controls

- text composer
- attachment action
- Send
- Ready / Unready

Use one rounded container, ordered: + menu, fixed-width IC/OOC selector,
divider, expanding text field, Send arrow, Ready. The + menu contains attachments
and emoji. Pasting images into the text field attaches them the same way (up to 4
images per message). Pending images appear as square thumbnail tiles inside the
rounded container, on their own row above the text line; each has a × to remove it
and opens a preview when clicked. With no images the container stays a single row. Keep Ready inside the container and all controls reachable on narrow
screens. Longer drafts grow upward. The selector opens upward with checked
In Character / Out of Character choices. Default to IC; preserve independent
text and attachment drafts. OOC uses “Ask the AI-DM in table chat…”. A leading
`OOC:` visibly selects OOC; a prefix alone cannot send. Successful OOC submission
returns to IC and restores its draft; failed submissions retain the question for retry.

## Optional status text

Examples:

```text
Waiting for table
2 of 3 Ready
All Ready - AI-DM generating
Combat Mode - auto-advance paused
```

The bottom area should remain compact.

It should not become an AI context-management dashboard.

---

# 14. Ready / Unready UX

Ready is visible and easy to understand.

A player presses Ready when:

> “I am done contributing to this beat.”

Ready does not imply:

- they submitted exactly one message
- they took a turn
- they cannot edit further

## Behavior

A Ready player may:

- send another message
- edit pending content
- Unready

When all active players are Ready during normal play:

```text
All Ready
→ snapshot context
→ AI-DM begins generation
```

When generation begins:

- current context is frozen for that request
- Ready states reset for the upcoming beat
- later messages should not silently alter an in-flight generation

---

# 15. Party Rows

There is no right sidebar. Shared table status lives in compact party rows directly below **Chat** in the left sidebar, without a separate Party heading.

The sidebar is **not** itself Pilot Mode.

Initial structure:

```text
Chat
[portrait] George     Ready
[portrait] Ethereal   Ready
[portrait] Viktor     Not Ready
```

Collapsing the sidebar intentionally hides party readiness. Do not add a duplicate Ready count or another persistent party display.

Possible player details:

- portrait
- player name
- character name
- online/offline
- Ready state

---

# 16. Character Portraits

Portraits may come from two places:

1. cartridge defaults
2. player-specific override

If the cartridge provides a character portrait, use it as the default.

A player should eventually be able to change their own portrait without modifying the cartridge.

Profile editing should initially use a lightweight:

- modal
- drawer
- small settings panel

Do not create a dedicated major screen unless needed later.

The portrait editor also holds a character-name field. Each player may rename only their own character (for example, when a mystery character's identity is revealed). A rename posts a shared feed line such as "Mysterious Stranger is now known as Aldric." Sent messages keep the name they were spoken under; the Party list and later messages use the new name.

---

# 17. Pilot Mode

Pilot Mode is toggled per player.

Example:

```text
Pilot Mode [ OFF / ON ]
```

Enabling it should reveal additional controls without replacing the entire screen.

## Pilot controls

Pilot Controls appear at the bottom of the left sidebar, after Reference and Tools:

```text
PILOT CONTROLS

Ask AI-DM
Review Context
Force Advance
Combat Mode / Resume AI-DM
```

Pilot controls should be visually separated from normal party/reference controls.

---

# 18. Ask AI-DM

Every player may ask a public OOC question from the main composer, including
during combat. The question and answer appear together in shared history,
labeled OOC and attached to the original beat. Questions bypass AUTO, preserve
Ready and pending IC contributions, and never narrate actions or change combat.
The AI explains rules and possible attempts using published table information;
“Could I open the door?” cannot open it or reveal hidden facts. Completed public
rulings may inform later narration, always as explanations rather than declarations.
Retries reuse a durable request ID, including after timeouts or restart.

The separate Pilot action is **Ask AI-DM privately**.

The interaction opens or switches to an operational AI-DM console.

Examples:

- What would Shenka do here?
- Does Viktor blocking the exit change her move?
- What rule applies here?
- Mervin is unconscious, not dead. Correct your state.

This conversation should:

- not automatically appear in the public table feed
- not change Ready state
- not automatically advance the scene
- be saved in the playthrough

Only the player who asked may view that private conversation and its saved replies.
Public answers and shared narration never consume private Pilot exchanges.
Corrections, context adjustment, and regeneration remain Pilot controls.

---

# 19. Review Context

Context review should be available to Pilot users but hidden during normal play.

Possible presentation:

```text
Next AI-DM Context

[x] George messages
[x] Ethereal messages
[x] Viktor messages
[ ] Pilot AI-DM conversation
[x] System summary
[x] Relevant state
```

Default behavior should require no manual changes.

Context review exists for exceptions.

Do not force the Pilot to inspect this before every advance.

---

# 20. Force Advance

Force Advance overrides remaining Ready requirements.

Example:

```text
George      Ready
Ethereal    Ready
Viktor      Not Ready

[ Force Advance ]
```

Because this affects the entire table, it should require confirmation.

Possible confirmation:

```text
Advance without waiting for all players?

[ Cancel ] [ Force Advance ]
```

Do not use confirmation for normal all-Ready auto-advance.

---

# 21. Combat Mode

An explicit AI-DM handoff signal or manual Pilot entry activates Combat Mode. Humans run combat; TableForge does not track HP or dice or enforce tactical mechanics. The map view in section 9 puts the shared map in the center during a fight. While the fight is open, a shared turn-order panel floats over the map's upper left and folds to one line: players type the numbers, press Start, Next, or Back, and settle ties with ↑. A turn clock sits beside the round, with an optional shared limit that colors it amber and then red. Party rows stay in the sidebar. The status bar names the current turn and offers Next when the map is not in the center (D-025, `MINIMAL-VTT-EXPLORATION.md`).

IC composing, IC Send/attachments, and normal Force Advance are disabled. Preserve
unsent IC drafts. Players can switch to OOC to ask public questions and attach
images. Asking never reports an outcome or resumes combat. Private Ask AI-DM
remains a separate, saved, player-private conversation in Pilot Mode.

Normal Ready is hidden during combat; there are no Finished votes or counts. Suggested replies are disabled too.

---

# 22. Report Combat Outcome

Any player may click **Report combat outcome**; the first accepted claim assigns one reporter. No Finished votes, count, or Pilot waiting override is used. Everyone else sees “[Name] is recording the combat outcome” and may **Take over outcome**.

Only the reporter can edit or submit. The form asks “How did the fight end, and what’s still unresolved?” Its encounter-specific draft autosaves to the server and displays Unsaved changes, Saving, Saved, or a save error. The assignment and saved text survive refresh and restart. Each new encounter starts blank.

**Close**, Escape, and clicking outside hide the form while reporting remains active. The reporter can **Reopen outcome**. **Return to combat** releases reporting for everyone, preserves the draft, and restores Report combat outcome. Takeover transfers the saved draft, even if the reporter disconnects. Encounter identity, an editor token, and a draft revision reject stale saves, old tabs, and submissions for another encounter.

**Send outcome & Continue** requires nonblank text and submits the latest text in the box. There is no Skip action. The AI-DM treats the report as the result and leaves unresolved player decisions open. The report is durably attributed before generation. Everyone sees generation status; chat stays locked until the aftermath is saved and received by that client. Duplicate submissions/retries publish only one aftermath.

Failures, startup recovery of interrupted narration, and a 180-second generation deadline preserve the accepted outcome and expose **Retry aftermath** to any player. A timed-out worker cannot publish a late response. Normal readiness resets after successful publication; preserved composer drafts require review.

Afterward, Pilot Mode offers **Correct combat outcome**. It appends a labeled correction to shared history and future AI context, sends it through the separate operational conversation, and preserves the original report and aftermath. It does not advance the beat or replay aftermath. If acknowledgment fails, the correction remains saved.

---

# 23. Reference Views and Party Knowledge

The cartridge may contain spoilers.

Reference views must not expose everything simply because it exists in cartridge data.

Core rule:

> **The cartridge knows the whole adventure. The save knows what the party has learned.**

Player-facing reference tools should use discovered/known information.

---

# 24. NPC Viewer

The NPC viewer should prioritize fast recall.

Example:

```text
NPCs

Sybil Peti
Known
Cheese-factor from Gillian's Hill.
Hired the party to investigate the impostors.

Lorie Eachelle
Known
Sexton of Hollow Well.
```

Useful features:

- search
- portrait
- name
- player-safe description
- location association
- last relevant interaction

Do not expose:

- secret motives
- future appearances
- hidden allegiance
- encounter statistics
- unrevealed module information

---

# 25. Locations Viewer

Example:

```text
Locations

Gillian's Hill
Visited
Market village south of Waterdeep.

Hollow Well
Visited
Small settlement with several abandoned homes.

Beeck Vaults
Current
Vault complex beneath the graveyard.
```

Useful information:

- known/visited status
- player-safe notes
- related NPCs
- maps when acquired

---

# 26. World Notes

World Notes stores discovered information that does not fit cleanly into NPCs or locations.

Examples:

- factions
- rumors
- named objects
- lore
- contracts
- discovered terminology
- unresolved mysteries

The system may derive entries from cartridge data and transcript/save state.

---

# 27. Map UX

Map visibility must respect discovery.

A map existing in the cartridge does not mean all players can see it.

Possible access:

### Pilot map

Pilot-only authored map.

May contain:

- room numbers
- secret doors
- hidden areas
- encounter labels

### Player map

Visible only after acquisition/reveal.

May be:

- a clean map
- handout
- player version
- discovered area map

The Map tool should appear disabled, hidden, or limited when no player-facing map has been acquired.

---

# 28. Module Viewer

The module viewer presents `module.md`.

This is primarily a Pilot/reference tool.

It should not automatically expose the full module to ordinary players.

Possible behavior:

- visible only in Pilot Mode
- or player mode receives only known excerpts

The exact behavior may be refined later.

---

# 29. Cast Viewer

The Cast Viewer may use:

- `cast.json`
- `cast.md`

It should distinguish:

- full authored cast
- player-known cast

Pilot Mode may access the authored cast.

Normal player views should default to known NPCs.

---

# 30. Images and Attachments

The shared feed should support images and attachments.

Examples:

- generated scene art
- maps
- screenshots
- player-created references
- handouts

Important media should be preserved in the save.

Images should remain associated with the message/session context where they were shared.

---

# 31. Collapse Behavior

The user should be able to collapse:

### Sidebar

Hides party, reference, tools, and Pilot controls and produces a simple ChatGPT-like layout. The upper-left toggle restores the last expanded width. Dragging the divider below the minimum width resists briefly, then collapses.

### Bottom composer

Useful when reading history or reviewing a long AI-DM response.

Sidebar width and collapsed state are remembered per browser, separately from saves. Resizing or collapsing keeps the paragraph being read in place.

---

# 32. Responsive Behavior

The primary target is desktop/laptop use.

However, the UI should degrade gracefully on smaller screens.

Possible mobile/tablet behavior:

- the sidebar becomes an overlay that starts closed, once the window cannot fit the minimum sidebar plus a usable chat column
- main chat stays primary
- bottom composer stays accessible
- Party/Pilot controls move behind a button
- no horizontal page scrolling

LAN-connected players should be able to use a browser without installing a separate desktop client.

---

# 33. Visual Style

The application should feel game-like without becoming ornate or hard to read.

Recommended direction:

- dark background
- subtle fantasy influence
- restrained warm accent
- modern readable typography
- clear interaction states
- low visual noise

Avoid:

- over-decorated fantasy borders
- excessive parchment textures
- glowing effects everywhere
- tiny stylized fonts
- dashboard-like card overload

The title screen may be more cinematic.

The Play Screen should prioritize readability for multi-hour sessions.

---

# 34. Accessibility

Minimum expectations:

- keyboard-focus states
- readable contrast
- buttons with text labels or accessible names
- no essential hover-only controls
- sufficiently large click targets
- clear status changes
- Ready state not communicated by color alone
- sidebar controls usable without precise mouse interaction

---

# 35. Prototype Strategy

Prototype files belong in:

```text
prototypes/
```

Current prototype:

```text
prototypes/TableForge-prototype-03-adventure-setup.html
```

The prototype may keep HTML, CSS, and JavaScript in one file while the product flow is being designed.

Do not treat the prototype as production architecture.

Once the overall UX is approved, stop expanding the monolithic prototype and convert it into a maintainable frontend.

---

# 36. Production Frontend Direction

Suggested structure:

```text
web/
├── index.html
├── styles/
│   └── app.css
├── js/
│   ├── app.js
│   ├── api.js
│   ├── state.js
│   ├── cartridge.js
│   └── screens/
│       ├── title.js
│       ├── new-adventure.js
│       ├── adventure-setup.js
│       ├── load-adventure.js
│       ├── options.js
│       └── play.js
└── assets/
```

Do not introduce a frontend framework unless the real implementation clearly benefits from one.

---

# 37. Initial Screen Map

```text
TITLE
│
├── New Adventure
│      │
│      ├── Insert Cartridge
│      ├── Validate Resources
│      └── Adventure Setup
│             │
│             └── Begin Adventure
│                    │
│                    └── PLAY
│
├── Load Adventure
│      │
│      └── Select Save
│             │
│             └── PLAY
│
├── Options
│
└── Exit
```

Inside Play:

```text
PLAY
│
├── Shared Table Feed
├── Ready System
├── Reference
│      ├── NPCs
│      ├── Locations
│      ├── World Notes
│      └── Map
├── Tools
│      ├── Cast Viewer
│      └── Module Viewer
└── Pilot Mode
       ├── Ask AI-DM
       ├── Review Context
       ├── Force Advance
       └── Combat / Resume AI-DM
```

---

# 38. Open UX Questions

These are intentionally unresolved:

1. Exact visual style of the Play Screen.
2. Resolved: Reference, Tools, party rows, and Pilot Controls all live in the single left sidebar.
3. Exact Player Profile / portrait editing interaction.
4. Whether the private Pilot console appears as a drawer, side panel, or separate chat view (Pilot Controls themselves live in the left sidebar).
5. Whether AI-DM drafts require explicit Pilot publish every time or publish automatically during normal play.
6. Exact attachment/image picker behavior.
7. Exact map viewer behavior.
8. Whether users may create custom channels later.
9. Whether the bottom composer can be fully collapsed during active play.
10. Exact mobile layout.

Do not resolve these by assumption during implementation if they materially change the agreed workflow.

---

# 39. UI Invariants

Unless explicitly changed later:

1. The title screen remains minimal.
2. New Adventure, Load Adventure, Options, and Exit are separate screens.
3. Normal play uses one primary shared conversation.
4. Players do not manually target scene IDs.
5. Ready is simple and always available during normal play.
6. Pilot Mode adds controls rather than replacing the whole interface.
7. The sidebar is not synonymous with Pilot Mode; Pilot Controls appear in it only while Pilot Mode is on.
8. There is one left sidebar and no right sidebar; its navigation stays small.
9. Multiple channels are not required at launch.
10. Cartridge secrets must not leak into player-facing reference views.
11. Combat does not turn TableForge into a full VTT; the map shows only what humans decide.
12. All major Play Screen regions should be collapsible.
13. The Play Screen prioritizes readability over decoration.
