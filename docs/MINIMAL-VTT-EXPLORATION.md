# Minimal VTT exploration

**Status:** First slice implemented (shared map panel and one manually moved
party token). Steps 1 and 2 of the combat map plan below are built. Later steps
remain exploration only.  
**Date:** November 9, 2026 (first slice built November 13, 2026)

## Purpose

Explore a lightweight shared map within TableForge, using maps already packaged
in an AdventureForge cartridge. The first useful outcome is being able to see
where the party is and move a single party token. Eventually, the map could also
support dungeon exploration and combat positioning.

This document records an idea and a possible implementation sequence. It does
not authorize application changes, change the current combat workflow, or make
the later features requirements. Existing product guidance remains in effect
until a specific implementation scope is agreed.

## Direction from the discussion

- Prioritize getting a small, useful shared map experience working first.
- Start with one token representing the party's approximate location.
- Support moving that token manually; automatic movement is also desirable.
- Map reveal and fog of war are useful future enhancements, not prerequisites.
- Eventually consider individual pieces and battle positioning during combat.

The first slice uses manual movement only; see "First-slice decisions" below.
Automatic movement remains a candidate follow-up.

## Existing foundation

The current map viewer in `web/js/app.js` opens cartridge image assets and lets
a Pilot reveal an image to the party. That reveal exposes the whole image.
It does not currently provide a shared movable party marker.

The optional geometry contract described in `cartridge-geometry.md` supplies
room-local coordinates and connection endpoints. It does not by itself define
the transformation from those coordinates to pixels on a particular map image.
Do not assume every cartridge supplies geometry or calibrated map coordinates.

Cartridge assets remain read-only. Map selection, token placement, and other
playthrough-specific state belong to the save.

## Candidate first slice: shared map and party marker

The smallest useful workflow would be:

1. Select a cartridge map using the existing map access/reveal rules.
2. Open a view with zoom and pan, ideally usable alongside the conversation.
3. Place one clearly visible party token on the map.
4. Let trusted players drag the token to update the party's approximate position.
5. Share the committed position with other connected clients.
6. Restore the selected map and token position when the adventure is loaded.

Token movement would be a shared visual aid. It would not submit a character
action, advance narration, change Ready state, or independently change the
AI-DM's recorded adventure location. In combat, the same marker could remain
available without changing the existing human-run combat workflow.

Keep Pilot Mode for supervisory controls. Ordinary use of a map already revealed
to the party should not require a permanent map operator or new player roles.

### Candidate completion criteria

- Two clients viewing the same save see the same map and committed token position.
- Any trusted player can move the party token on an available shared map.
- Reloading or restarting preserves the committed position.
- Zooming and panning do not move the token relative to the image.
- Switching maps does not accidentally apply one map's coordinates to another.
- Conflicting moves resolve consistently without creating duplicate tokens.
- Unrevealed assets retain their existing access restrictions.
- Chat, Ready, generation, and combat behavior continue independently.

These are proposed checks for a future implementation, not tasks started by
this document.

## Automatic movement: a possible follow-up

Automatic movement could follow successful adventure-location updates already
recorded by TableForge. Each known room/location would need an anchor point on
the selected map. Entering that location would move the party token to its
anchor, representing approximate room-level position.

Possible sources for those anchors:

- A lightweight manual setup in TableForge, with anchors stored in the save.
- An optional future AdventureForge export linking location identifiers to map
  coordinates. This would be authored by AdventureForge and consumed by TableForge.

Older cartridges should remain usable through manual token placement. Missing
anchors should leave the token in place and make the lack of an automatic
update understandable; they should not cause guessed placement from narration.

Before implementing automatic movement, decide how it interacts with manual
placement. For example, a subsequent room change might move the token while
same-room narration preserves a player's more precise placement. Automatic
updates should follow committed location changes, so failed narration cannot
move the party on the shared map.

## Later possibilities

Consider these separately after the basic map proves useful:

- Shared pointer/pings.
- Individual character and creature tokens for combat positioning.
- Optional grid calibration, snapping, and distance measurement.
- Manual region reveal and persistent fog of war.
- Player-safe map variants supplied by AdventureForge.
- More detailed exploration or visibility behavior, if playtesting warrants it.

These ideas do not imply HP management, dice automation, automated monster
turns, movement enforcement, or a rules engine. D-025 sets the limit.

## Spoiler handling

The first slice could retain today's explicit whole-image reveal. It should be
clear that choosing to reveal a map makes all markings in that image visible,
including baked-in labels or secret doors. Deferring fog of war does not imply
automatically revealing every cartridge map.

Future fog of war needs its own design. A browser overlay alone cannot protect
an unrevealed original image that the player can still download. Also, revealing
a region does not remove secret markings already drawn inside that region.
Player-safe artwork and server-side delivery of revealed content may be needed,
depending on the spoiler guarantees chosen for that feature.

## Technical considerations for a future implementation

- Extend the existing plain JavaScript/Python application where practical.
- Reference a stable cartridge asset identifier rather than copying or editing
  the source image as part of normal play.
- Store marker coordinates independently of viewport size, such as normalized
  image coordinates. Pan and zoom can remain local to each viewer.
- Keep map state scoped to the save and the specific map asset.
- Use server-authoritative committed positions and an explicit conflict policy;
  smooth live dragging across clients is optional for the first slice.
- Define behavior when an asset is missing or replaced; do not silently attach
  old positions to a different image.
- Preserve compatibility with saves that have no map state.

Exact schema, API routes, synchronization method, and screen layout are deferred
until implementation is requested.

## First-slice decisions (agreed November 12, 2026)

1. **Movement:** manual only. The token moves when a trusted player drags it.
   Automatic room-level movement is a later slice, assessed after play.
2. **Presentation:** a resizable panel beside the chat feed, so narration stays
   readable while the map is open. Closing it restores the normal layout.
3. **Maps:** the save records one current shared table map, which any trusted
   player can switch. Each map remembers its own party position, so switching
   back restores that map's token.
4. **Simultaneous moves:** the last committed move wins. Other clients update on
   their next refresh, and the save records who moved the token.
5. **Anchor setup and manual override:** deferred with automatic movement.

## Suggested sequence

1. Agree the first slice using this document (done; see "First-slice decisions").
2. Build and verify shared map viewing, one manually movable party token, and
   save/resume behavior.
3. Try it during normal play and assess whether automatic location following
   or another small usability improvement is the most useful next step.
4. Explore individual combat pieces and fog of war as separate future slices.

## First slice as built

- **Opening it:** first built as a resizable panel beside the chat. Since
  December 4, 2026, **Tools → Map** opens the map view instead (see "Map view
  and turn order revised" below).
- **Choosing the map:** the panel lists only maps already revealed to the party.
  Any player can switch the shared map; Pilot Mode's GM Map dialog also offers
  "Show on table map" for revealed images. Revealing still requires Pilot Mode.
- **Token:** "Place party token" drops it in the middle of the current view.
  Drag it (or focus it and use the arrow keys, Shift for bigger steps) to move
  it. Background drag pans; wheel or pinch zooms; Fit shows the whole map.
- **Sync and storage:** `table_map.py` stores the selected map on the save and
  one normalized party position per map (in `map_objects` since change 1A). Moves name their map, so a
  move made as someone switches maps stays on its own map. The last committed
  move wins, records who made it, and reaches other browsers through the live
  map updates described under change 1B. Map selection is logged as a `table_map_selected` session event.
- **Independence:** map actions work during AI generation and combat, never
  change Ready, beats, or messages, and are not sent to the AI-DM.
- **Tests:** `tests/test_table_map.py` (server rules, restart, deletion) and
  `tests/test_table_map.cjs` (pan/zoom coordinate math).

## Combat map plan (agreed December 3, 2026)

Goal: stop leaving TableForge for OwlBear during combat. D-025 governs scope:
the map shows what humans decide and never decides anything.

| Step | Contents | State |
|---|---|---|
| 1 | Docs, general map objects, faster map updates | Done |
| 2 | Marker tokens, party deployment, combat layout | Done |
| 3 | Turn-order list in the sidebar, linked to tokens | Done |
| 4 | Grid calibration, ruler, snapping, area-of-effect templates | Done |
| 5 | Manual fog of war | Part 1 done (drawn fog); part 2 (server-built covered image) outline only |
| 6 | AdventureForge image room outlines and player-safe maps; automatic reveal and movement | Outline only |

Uploaded token images and pings are wanted but not yet assigned to a step.

Each numbered slice below is intended to be one reviewable change that leaves
the app working.

## Step 1: groundwork

### 1A. General map objects (built December 3, 2026)

No visible change; the party token behaves as it does now.

**Storage.** Add `map_objects`, keyed by `(save_id, asset_id, id)`:

- `kind`: `party` (step 2 adds `marker` and `character`)
- `x`, `y`: normalized image coordinates, as today
- `props`: JSON for kind-specific display fields
- `created_by`, `updated_by`, `updated_at`
- `removed_by`, `removed_at`: removal hides the row so it can be restored

Add `saves.map_revision`, incremented in the same transaction as every map
change.

**Migration.** At startup copy each `map_tokens` row into a `party` object with
id `party`, only where that object does not exist. Running it twice changes
nothing, and a restored older backup migrates the same way. Leave `map_tokens`
in place, unread.

**Server.** Keep `POST /api/saves/{id}/table-map`. `select` is unchanged. `move`
takes an optional `objectId` and defaults to `party`, so a tab that has not
refreshed keeps working. `current()` stays player-safe: it returns objects only
for revealed maps, plus the revision. The snapshot keeps the existing `tokens`
shape until the client no longer reads it.

**Also update.** Save deletion in `server.py`, the table list in
`deploy/kilo/manage_saves.py`, and `docs/SAVE-SPEC.md`.

**Done when:** an existing save shows its party tokens where they were;
restart, backup, restore, and delete cover the new table; `tests/test_table_map.py`
passes with added migration cases.

### 1B. Faster map updates (built December 3, 2026)

Before this change every map move bumped `saves.updated_at`, so every browser
reloaded and redrew the whole save on its next 2.5 second poll.

- `GET /api/saves/{id}/map` returns only the player-safe map state.
- `GET /api/saves/{id}/map-events` is a server-sent event stream: the current
  state on connect, then each change, with heartbeats. It sends `null` and ends
  when the save is deleted. It is always on, independent of
  `TABLEFORGE_STREAM_NARRATION`, and allows 48 viewers across the server.
- Moving an object bumps `map_revision` and not `saves.updated_at`. Selecting,
  revealing, or removing a map still bumps `updated_at`.
- A map action sent with `reply: "map"` returns map state. Without it the reply
  is a full snapshot, so a page loaded before this change keeps working, though
  it should be refreshed to see other players' moves promptly.
- Map state carries an `epoch`, higher after a server restart or backup restore.
  The browser accepts a higher epoch, ignores an older revision within one epoch,
  and drops late replies and snapshots from an earlier epoch. The live stream's
  epoch is always accepted, so a server clock set back cannot strand an open
  page. A drag in progress is never overridden.
- The browser connects only while the map is open and the tab is not hidden.
  Plain HTTP allows about six connections per host, shared by tabs.
- Until the stream delivers, or while it is down, the browser polls `/map` about
  once a second. A refused stream is retried after 15 seconds.

Checked locally in a browser: moves arrived in about 12 ms over the stream and
within half a second by polling, and the map recovered after a server restart.
Delay through the Cloudflare tunnel has not been measured.

## Step 2: tokens and combat layout

### 2A. Marker tokens (built December 3, 2026)

- **Add token:** label (up to 40 characters, shown under the token), color from
  a fixed palette, symbol (letter, number, or built-in icon), size (1, 2, 3, or
  4 spaces).
- Until grid calibration (step 4), each map has a shared **token size** control
  that sets the width of one space as a fraction of the image width, so tokens
  scale with the map on every screen.
- **Duplicate** numbers labels automatically (Goblin 1, Goblin 2).
- Edit, **Lock** (ignores drags until unlocked), **Remove**, and **Clear
  markers** with confirmation. Remove is restorable.
- **Undo move** reverses this browser's last move if nobody has moved that token
  since.
- Allow positions a quarter of the image beyond each edge, so waiting pieces can
  be parked off the map.
- Desktop drags immediately. Touch taps to select, then drags, so panning does
  not grab tokens. Arrow keys move the focused token, and clicking or tapping a
  token focuses it.
- Any trusted player may add, edit, move, or remove tokens. Pilot Mode is not
  required, and hidden tokens wait for fog of war.
- Server rules: validate every field, limit objects per map (200), patch only
  the supplied fields, reject changes to removed objects, and accept a
  client-chosen id so a retried create does not duplicate. Last write wins per
  object.

**Done when:** two browsers can build and move a monster group; tokens survive
restart and map switching; invalid input is rejected.

**As built**, where it adds to or differs from the list above:

- **+ Token** places a new token in the middle of the current view. Selecting a
  token shows Edit, Duplicate, Lock, and Remove in a bar over the top of the map,
  so the map does not shift under the pointer.
- With no symbol chosen, a token shows the first letter of its label and any
  trailing number ("Goblin 2" shows G2).
- The server numbers duplicates and places each copy in the nearest free spot
  beside its source. A copy starts unlocked.
- One **Undo** button reverses this browser's last move, removal, or clear. It
  and **Clear markers** are disabled, not hidden, when they do not apply. Clear
  leaves the party token.
- Token size is stored per map in `saves.map_token_scales` and sets marker
  tokens only; the party token is unchanged.
- Long labels on adjacent tokens can overlap.
- Checked locally in one browser, including simulated touch input. Not yet
  tried on a touch device or with two devices.

### 2B. Deploy and gather the party (built December 3, 2026)

- **Deploy party** replaces the party marker with one `character` token per
  active player, arranged around it, using the player's portrait or initials.
  Name and portrait are read from the player, so changes follow through.
- **Gather party** removes the character tokens and restores one party marker at
  their center.
- Repeating either action changes nothing.

**Done when:** deploy and gather round-trip without duplicates, including two
players pressing the button together.

**As built:**

- There is no inactive-player state, so every player in the save gets a token.
- **Deploy party** needs a placed party token. Characters are arranged in a ring
  around it, slid inward at the map's edges. Pieces can sit close together in a
  fitted view; the token size slider spreads a new deployment further.
- Character tokens are one space wide. They can be moved and locked. Editing,
  duplicating, and removing them is not offered, and **Clear markers** leaves them.
- **Gather party** asks first, then places the party token at the average of the
  character positions, including any parked off the map. While the party is
  deployed, the party token cannot be placed or moved.
- Deploying or gathering clears that browser's **Undo**.
- Checked locally in one browser with three players. Not yet tried with two
  devices pressing the button together; the server tests cover a repeated request.

### 2C. Combat layout (built December 3, 2026)

- When combat starts, a browser with **Follow combat** on (default, remembered
  per browser) gives the map the center column and moves chat to a narrow,
  collapsible column on the right, with an unread indicator when collapsed.
  The left sidebar stays.
- The composer, combat status, and outcome controls remain along the bottom, so
  OOC questions and reporting work as they do now. Their rules do not change.
- A header button switches between map and chat layout at any time. A manual
  choice holds until the next combat start or end.
- The layout returns once the aftermath has been received. It follows
  transitions, so ordinary refreshes never override a manual switch.
- The current shared map is used. With none selected, offer the map picker in
  the center; with none revealed, stay in chat layout and say why.
- Opening Cast, Module, Scene, or Travel tools shows them in the center column;
  closing them returns the map.
- Below 900px, the map fills the area and chat is a toggle over it.

**Done when:** a full fight, from handoff through aftermath, works on desktop
and a narrow screen with no need to leave TableForge for positioning; drafts,
reporting, and takeover behave as before; layout tests cover the transitions.

**As built:**

- The header has **Map view** / **Chat view**, and **Hide chat** / **Show chat**
  (with a count of new messages from others) while the map view is up.
- **Follow combat** is a checkbox in the in-game Options. With it off, nothing
  switches by itself.
- The chosen view is remembered per save in each browser, so a refresh keeps it.
  A browser that first opens a fight in progress gets the map view.
- **Tools → Map** and the panel's ✕ also leave the map view. Searching brings
  put-away chat back. (Revised December 4, 2026; see below.)
- Below 900px, chat starts put away. Below 620px the header drops the app name
  and shrinks search until it is used.
- Checked locally in one browser: a fight from handoff through aftermath, chat
  toggling and unread count, a tool opened and closed, refresh, a game with no
  revealed map, and phone width. Not yet tried on a real device or with two
  people; takeover was not exercised in this layout (its rules are unchanged).

### 3. Turn order (built December 3, 2026)

- While humans resolve a fight (including while the outcome is being written),
  the table keeps a turn order. Any player may change it; Pilot Mode is not
  needed. First built in the sidebar in place of the party list; since
  December 4, 2026 it floats over the map (see below).
- Each fight starts with an empty list. **Add party** adds every character;
  **+ Combatant** adds anyone else, optionally from a token on the current map.
  A selected marker also offers **Add to turns**.
- Players type every number (-100 to 1000, decimals allowed). Higher goes first,
  equal numbers keep the order they arrived in, and entries without a number sit
  at the bottom. A tied entry offers **↑** to move ahead of the one above; this
  replaces drag-to-break-ties and works the same by touch.
- **Start**, **Next**, and **Back** move the highlight and count rounds. Each
  request names the turn it leaves, so two presses cannot skip one. Removing
  whoever is up passes the turn on.
- The current turn's token is highlighted on the map. The combat status bar names
  the turn.
- Stored per save and encounter (`turn_orders`). It changes no Ready state, beat,
  or message and is never sent to the AI-DM. Nothing is rolled, tracked, or
  removed automatically.
- Checked locally in one browser at desktop and phone width, including a number
  being typed while another request changed the list, and a refresh mid-fight.
  Not yet tried on a real device or with two people.

### Map view and turn order revised (December 4, 2026)

After the first table use:

- **Tools → Map** always opens the map view, and **# table** returns to chat.
  The sidebar marks whichever is in the center. The map is no longer shown in a
  panel beside chat, so that panel's resize handle and remembered width are gone.
- The map view starts with chat put away every time. **Show chat** in the header
  still brings it beside the map, with its count of new messages.
- The turn order is a panel over the map's upper left that folds to one line
  (round, whose turn, Back, Next). Folding is remembered per browser; narrow
  screens start folded. The party rows stay in the sidebar during a fight.
- With the map out of the center (chat view or a tool), the combat status bar
  offers **Next turn** beside the turn summary.
- With no revealed map, a fight starting still leaves chat in the center and says
  why. Choosing **Tools → Map** opens the map view anyway, so the turn order
  can be used without a map.
- The header's **Map view** / **Chat view** button and the map's ✕ were removed
  as duplicates of the two sidebar items. On narrow screens the sidebar overlay
  closes after **# table** or **Tools → Map**; other items leave it open.

- A fight starting no longer switches the view: the map covered the call to
  initiative before it could be read. **Follow combat** became **Open map when
  combat starts**, off unless a browser turns it on. The return to chat after
  the aftermath now happens either way.

### Token names and the selection bar (December 4, 2026)

- A turn linked to a map token shares that token's name and color: editing
  either one changes both. A turn typed in without choosing a token stays
  separate, and a removed token still names its turn.
- The selected token's actions float at the bottom of the map. They first sat in
  a bar across the top, which covered the turn order.

### Conditions and death (December 4, 2026)

- The selected token offers **Conditions** (15 common ones, as short badges) and
  **Dead** / **Revive**. A dead token stays where it is, greyed with an X. The
  turn editor offers the same marks.
- Marks are labels the table sets. They have no durations or rule effects and are
  never sent to the AI-DM.
- A turn linked to a token shares its marks. A character's marks belong to the
  player, so they follow from map to map and from fight to fight until cleared.
  A turn typed in without a token keeps its own for that fight. A duplicated
  token starts unmarked.
- **Next**, **Back**, and **Start** pass over dead monsters and typed-in turns. A
  character is never passed over, since a downed character may still need a turn.
  Marking whoever is up as dead leaves the turn where it is.

### Turn timer (December 4, 2026)

- While someone is up, the turn order shows how long the turn has run, to every
  viewer, in the panel (folded or not) and in the combat status bar.
- The clock restarts whenever the turn passes: **Start**, **Next**, **Back**, or
  removing whoever is up. Other edits leave it running.
- Beside it, a **fight clock** counts from the fight's first **Start** until the
  fight closes, shown as `Turn 0:42 · Fight 12:34`. Passing turns never restarts
  it, and each fight starts fresh. There is no pause.
- The optional turn **Limit** (December 4) was retired on December 6 after play:
  the table didn't use it and asked for the fight's total time instead.

### 4. Grid, ruler and areas (built December 4, 2026)

- The sidebar's **# table** item is now **Chat**.
- **Set grid:** drag a box across a block of the map's printed squares, say how
  many squares wide it is and how many feet one covers (5 by default). The grid
  is shared per map, can be changed or removed, and sets the token size to one
  square.
- **Ruler:** drag between two squares to read the distance both on the grid
  (diagonals count as one square) and in a straight line. It is drawn only on
  the measuring player's screen.
- **Circle, Cone, Line, Square:** drag on the map to size a shared area in whole
  squares. A circle is sized by radius, a cone is as wide at its end as it is
  long, a line is one square wide, and a square stays aligned with the grid.
  With snapping on, starts land on corners, edge middles and square middles.
  The tool turns off after one shape.
- An area is moved by the dot at its start and removed from the selection bar,
  with **Delete**, or with **Clear shapes**; both can be undone. Selecting it
  adds a dot at its far end that resizes and turns it, and the bar sets its size
  in feet and its color. An area's dots sit above the tokens, so a circle drawn
  under a creature can still be grabbed (from table use, December 6, 2026).
- **Editing slices, from table use (December 4, 2026):** (1) **Delete** removes
  the selection, **Ctrl+Z** undoes, and **Clear shapes** moves to Pilot Mode
  (built); (2) resize, turn and recolor a placed area
  (built); (3) drawn grid lines,
  shared per map, with color, opacity, thickness and style (built); (4) a
  per-browser snap switch for tokens and areas (built).
- **Snap to grid:** on by default once a map has a grid, and remembered per
  browser. Tokens settle where they cover whole squares (an odd number of spaces
  centers on a square, an even number on a corner) when dragged, moved with the
  arrow keys, added, resized, duplicated, deployed or gathered. Area starts and
  the ruler's ends snap too. Off, they go where they are put; area sizes are
  still whole squares. Switching it moves nothing already on the map.
- **Grid lines:** off until someone turns them on in the **Grid lines** panel.
  Dashes and dots repeat the same way in every square, with fewer to a square
  when squares are small for their thickness. Removing a map's grid forgets its
  line settings.
- Areas and grids are map objects: they change no Ready state, beat or message,
  decide nothing about who is inside, and are never sent to the AI-DM.
- **Attached areas (built December 6, 2026, from table use):** a selected area's
  **Attached to** list names a token or character on the map. When that token
  moves (dragged, arrow keys or Undo) the area moves with it, keeping its place
  beside it. Moving the area alone keeps it attached at its new distance;
  **Detach** leaves it in place. Select an attached area by clicking its outline
  or its **Edit** button in the token's selection bar. Gathering the party
  detaches areas from its character tokens and leaves the areas where they are.
  Attaching decides nothing about who is inside.

## Step 5, part 1: drawn fog (built December 10, 2026)

- **Drawing:** the Area options add **Rectangle** (drag corner to corner) and
  **Polygon** (click each corner; click the first corner again or press Enter to
  finish; Backspace takes back a corner). Neither needs a grid. Without a grid,
  **Area** opens on Rectangle. Drawing stays on until Escape or Move, so several
  rooms can be covered in a row. Anyone may draw in the token colors, move a
  drawing by the dot at its middle, and remove it.
- **Fog** is a color at the top of the list, offered only in Pilot Mode. Players
  see fog solid black and cannot select it. Pilot Mode shows it see-through with a
  dashed edge, so the Pilot can still read the map. Only Pilot Mode draws, moves,
  removes or restores fog; the server checks the Pilot flag the page sends, as it
  does for other Pilot actions. **Clear fog** in **Set up map** removes every
  fog drawing at once. Undo brings removed fog back and is hidden outside Pilot
  Mode when it would change fog.
- **Storage:** drawings are map objects of kind `drawing` with `shape` (`rect`
  or `polygon`), `points` (normalized corners; a rectangle keeps its top-left and
  bottom-right) and `color`. Their position is the middle of their bounds; moving
  them carries every corner and stops the whole drawing at the parking edge. They
  count toward the 200-object limit and, like all map objects, are never AI
  context and never change Ready, beats or messages.
- **Load order:** a newly shown map image stays hidden until it is fitted and
  painted over, so fog is in place before the map appears.
- **Limits (honor system):** the map image is still sent whole. Opening it in a
  new tab, the Maps list's thumbnails, and a GM Map image shared to chat show
  everything. Tokens in fogged areas stay visible. Revealing a map shows it
  before anyone has drawn fog on it. Part 2 and later steps address these.

## Outline of later steps
- **Fog of war, part 2:** the server builds the covered image from the same fog
  drawings (Pillow, the first Python dependency), so players are never sent the
  hidden parts. Then a **Reveal whole / Reveal with fog** choice when a map is
  revealed, and AdventureForge room outlines for click-to-uncover rooms.
- **Uploaded tokens (built December 4, 2026, one at a time):** **Add token** and
  **Edit** offer **Upload image** and the game's earlier uploads. The browser
  crops a square to 512 pixels; art with a clear corner is shown as it is, and
  solid art is cut to a circle. Anyone may upload, and every player can see the
  earlier uploads in the token form, placed or not. Not built: adding several at
  once, deleting an upload, and pictures in the turn order.
- **Pings (unscheduled):** a short-lived "look here" marker, after step 1.
- **AdventureForge export:** room outlines and grid size in image pixels, plus a
  player version of each map without labels or secrets.
