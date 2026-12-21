# TableForge

TableForge is a shared runtime for playing AI-assisted tabletop RPG adventures created by AdventureForge.

## Run the first application build

The title screen and play header show the application version and automatic server/UI build IDs. Hover over the indicator for full IDs. It checks every 30 seconds and when the window regains focus: **Restart server** means Python code or runtime prompts changed since startup; **Refresh page** means the loaded UI differs from the installed files. IDs exclude secrets and save data and are consistent across Windows/Linux line endings. This compares against files on the host, not the latest GitHub release. The public `/api/version` endpoint reports the same information. The version is counted from Git history when the server starts, starting at `2.26.0`. Each change merged into `main` raises the last number; a change with a `Release: feature` line in a commit message raises the middle number and resets the last. Branches count each of their own commits, so compare numbers only between copies of `main`. Restart the server after pulling to see the new number. A copy without Git or its full history shows only `v2`. The major number and starting point are set in `build_info.py`; build IDs change automatically with code changes.

Requires Python 3.10 or newer. From this repository:

```bash
python3 server.py
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) in a browser. On Windows, `py server.py` also works. Use **New Adventure → Load ZIP** to select one cartridge containing `manifest.json`, `module.md`, and `run-data.json`. ZIP uploads support up to 90 MB compressed and 512 MB unpacked, with at most 500 entries. Uploads send the original ZIP bytes and allow five minutes to complete. Review the files and bindings, add players, begin, choose your identity, and send a message. Sending preserves your current Ready state by default. Click **Ready / Unready** to toggle readiness without sending, regardless of AUTO. Hold the button for 0.8 seconds to toggle AUTO on or off without changing current readiness: AUTO makes subsequent sends also mark you Ready. AUTO is remembered in this browser for that player and save, pauses during combat, and never readies you merely because a new AI-DM beat starts. Players can still Ready without sending or Unready before generation. When everyone is Ready, the table advances in normal play. Without `TABLEFORGE_OPENAI_API_KEY`, the server uses a local mock AI-DM. Set `TABLEFORGE_OPENAI_API_KEY` on the host to use OpenAI; `TABLEFORGE_AIDM_MODEL` defaults to `gpt-4o-mini`. The key stays on the server. **Load Adventure** restores the saved transcript and Ready state after restart. Data is stored in `data/` and excluded from Git.

New Adventure requires `manifest.json` with a title and reads its resource paths. It detects known filenames for undeclared roles, lists every file in the ZIP, and lets each resource selector correct a missing or mistaken path. Missing required resources and invalid selections block Begin Adventure. The selected bindings are saved with that playthrough, leaving the cartridge and other saves unchanged. Previously created saves can still locate their original pre-manifest cartridges.

### AI-DM runtime instructions

New adventures use the **Stage 3 prompt supplied by their cartridge**, with a
small TableForge integration layer for Pilot Mode and the shared conversation.
AdventureForge's exporter includes its current prompt and binds it through
`resources.stage3Prompt` in `manifest.json`. New saves require this resource.
The first authorized AI-DM advance starts the opening sequence; later advances
continue it. Each save retains its exact instructions across restarts and updates.
Older saves keep their previous instructions until a player explicitly upgrades
them through **Pilot Mode → Review Context → Use cartridge instructions for this save…**.
See [AI-DM prompt integration](docs/AI-DM-PROMPTS.md) for source provenance,
context behavior, save migration, and the upgrade procedure.

New saves with a Stage 2 authored hook setup track an opening stage in the save:
establishing, hook, decision, travel, arrival, and then exploration. Before
exploration, the AI-DM receives only the stage's authored setup (not future
area descriptions or companion files such as prewritten `continuity.json`).
The AI-DM includes an `[Opening: next-stage]` machine line, removed before
publication; the server rejects jumps, including travel without fresh player
contributions and site entry before the arrival stage. Players may also decline
the job and return to freeform exploration without being sent to the site. The initial establishing
round must ask players to place their characters. Existing saves and cartridges
without structured opening setup retain the previous context behavior, and no
past narration is rewritten. Pilot Mode → Review Context shows the active stage
and withheld sections. A rejected reply leaves the beat intact for a retry.
During social scenes, TableForge also asks the AI-DM to respond to the players'
actual questions and actions before delivering adventure exposition. Authored
patron briefings are reference material, not mandatory speeches; a hook can
develop naturally without requiring a minimum number of dialogue rounds. The
existing optional A/B/C action choices remain available.

### Keep your API key between restarts

Create a `.env` file alongside `server.py` (copy `.env.example` if needed), then enter your key locally:

```dotenv
TABLEFORGE_OPENAI_API_KEY=your-api-key-here
```

TableForge loads this file at startup, including when launched from another working directory. Restart the server after editing it. The same key is used for narration and scene images. Optional settings are `TABLEFORGE_AIDM_MODEL`, `TABLEFORGE_ROUTER_URL`, `TABLEFORGE_IMAGE_MODEL`, and `TABLEFORGE_DATA`; examples are in `.env.example`.

Variables already set in the launching terminal take precedence over `.env`, including empty values. To use the file instead of a previously entered PowerShell key, remove the terminal override with `Remove-Item Env:TABLEFORGE_OPENAI_API_KEY -ErrorAction SilentlyContinue`, or launch from a new terminal.

`TABLEFORGE_MODEL` is still accepted as a legacy fallback. If both model settings are nonempty, `TABLEFORGE_AIDM_MODEL` wins. Browse the [OpenAI model catalog](https://developers.openai.com/api/docs/models) for narration models and the [image model guide](https://developers.openai.com/api/docs/guides/image-prompting) for image models. Copy the API model ID into the appropriate setting and restart TableForge. Narration currently uses Chat Completions, so choose a text-output model that supports that endpoint; images use the Image API.

The `.env` file is plain text, excluded from Git, and outside the browser-served `web/` directory. Keep it private. The loader supports `KEY=value`, optional quotes, and comments; values are literal, so Windows paths work without escaping backslashes. Do not paste PowerShell assignment commands into `.env`.

### Optional table play routing

Set `TABLEFORGE_ROUTING_POLICY=table-play` and restart TableForge to select the model and reasoning effort by request type:

- Normal narration and private Pilot Ask use GPT-6.2 Sol at `medium`.
- The first narration, guided opening stages, and combat aftermath (including retries) use GPT-6.2 Sol at `high`.
- Public OOC questions use GPT-6.2 Sol at `low`.
- Campaign summaries use GPT-6 Luna at `medium`.

For requests that inherit the server policy, Table play takes priority over environment model and effort defaults and the LAN router. The Pilot AI Request Log shows the selected route and the effort sent to OpenAI. Clear `TABLEFORGE_ROUTING_POLICY` to use the configured default model or the LAN router for inherited requests.

### Customize AI routing

Run `python configure_ai_routing.py` on the TableForge host. The terminal editor uses the same `.env` and data directory as the server. For Kilo, use the [deployed routing editor](deploy/kilo/README.md#edit-ai-routing).

In the full-screen editor, use the arrow keys and Enter to select a row, type to filter the model list, and press Escape to go back. The numbered menu is available with `--plain` and on terminals without curses support.

- **Laya tiers** let you set a model and effort for Cheap, Standard, and Heavy as used by TableForge. Laya still supplies the tier. Choose **Follow Laya and server defaults** to keep automatic effort, or **OpenAI model default** to omit the effort parameter.
- **Request types** cover normal narration, adventure opening, combat aftermath, public OOC, private Pilot Ask, and campaign summaries. Each can inherit the server policy, explicitly use Laya, or use a fixed model and effort. An explicit request effort takes priority over the tier's effort.
- Search the model IDs available to the server's OpenAI key. Saving newly selected model/effort combinations runs short, token-billed Chat Completions checks. The editor saves host-wide settings in the data directory. The next AI request reads them automatically. Expand the **AI Request Log** entry to see the actual model, effort, and routing decision.

### Optional LAN model routing

Set `TABLEFORGE_ROUTER_URL=http://10.0.0.22:8001/route` in `.env` and restart to route OpenAI text requests. An unset or blank value preserves the configured model and existing behavior. The router receives `POST {"prompt":"..."}` containing a task description capped at 2,400 characters: purpose (`advance`, `ask`, or `summary`), bounded recent player/Pilot requests, and brief relevant reply/combat context. It receives no cartridge, full transcript, API key, or generation prompt. These snippets can contain private Pilot information, so use a trusted router.

Reasoning effort is optional. `TABLEFORGE_REASONING_EFFORT` sets a default, and
`TABLEFORGE_ROUTER_EFFORT_CHEAP`, `_STANDARD`, and `_HEAVY` provide per-tier overrides
for older routers. Allowed values are `low`, `medium`, `high`, and `xhigh`.
A valid router `reasoning_effort` takes precedence over tier configuration, then the
default. TableForge router failures use only the configured default effort. Blank
settings and older router replies preserve the provider-default request behavior.
Effort is sent only for known GPT-6 Luna, GPT-6 Sol, GPT-6.1 Sol, GPT-6.2 Sol, and GPT-6 Astra
models (including their snapshots); other models keep their existing payload and
show an explanatory note. Invalid router effort is ignored with a sanitized note.
The AI Request Log shows requested effort in compact rows and separately records
router-selected effort, configured default, source, effort reason/scores/fallback,
and the exact effort sent. It does not claim OpenAI reported an effort it did not return.
Older records show effort as unrecorded. No SQLite migration is needed.
The optional [Laya router update](deploy/laya/README.md) provides independent
Light/Normal/Hard effort classification within each of the three existing model tiers.

The returned `model` selects the Chat Completions model for that request. A failed request, 4-second socket timeout, malformed/oversized response, or missing/invalid model falls back to `TABLEFORGE_AIDM_MODEL` (then legacy `TABLEFORGE_MODEL`, then the existing default). No retries are made. Mock narration and image generation are unaffected. Routing metadata is attached to `GeneratedText.routing`: `enabled`, `tier`, router-selected `model`, `reason`, numeric `scores`, and separate fallback layers:

- `routerContacted`: whether an HTTP response was reached. A malformed response or HTTP error can mean contact succeeded but the decision was unusable.
- `routerInternalFallbackUsed` / `routerInternalFallbackReason`: the router used its safe/default decision. Router-supplied boolean `router_internal_fallback_used` (or camelCase) takes precedence; `fallback_used`, `fallbackUsed`, and `fallback` are also accepted from the router response. Matching reason fields are accepted, with the router reason as the default explanation. The exact reason-only reply `Laya unavailable, using safe fallback` is recognized for new requests. Other replies without an explicit flag leave this state unknown.
- `tableforgeRouterFallbackUsed` / `tableforgeRouterFallbackReason`: TableForge could not use the router decision and used its configured model. Legacy `fallback` / `fallbackReason` aliases retain this TableForge-only meaning in stored records.

Disabled and failed routing have no router-selected model. Router-internal fallback still uses the model returned by the router. The `ai` logger emits concise decisions at INFO and TableForge fallbacks at WARNING without logging prompts, router reason text, or exception bodies. Enable INFO logging in the host's Python logging configuration to see successful decisions.

Request capture uses the selected model, and metering uses OpenAI's reported model, falling back to the selected model if absent. The router must return accessible text models supporting Chat Completions; an invalid/unavailable OpenAI model is a generation error, not a router transport failure. GPT-6 Astra supports this endpoint. OpenAI [recommends Responses for new projects](https://developers.openai.com/api/docs/guides/migrate-to-responses), but this existing text-only provider does not require an API migration for routing. Responses can be evaluated separately if tool use or a Responses-only model is added.

In Pilot Mode, **AI Request Log** shows compact request entries with colored cheap/standard/heavy badges, separate Laya/router or TableForge fallback indicators, generation status, tokens, and estimated cost. Expand an entry to see purpose, router enabled/contacted state, tier, router-selected model, reason, scores, both fallback states/reasons, configured default model, model requested from OpenAI, model reported by OpenAI, and service tier. Either fallback is distinct from a failed OpenAI request. Unknown pricing shows **Cost unavailable** while retaining usage. Advance, Ask, and summary requests are included across the save's sessions. Each request also keeps the provider's raw reply in the save.

In Pilot Mode, each AI-DM message has an **Inspect** button (magnifier). It shows that narration's raw reply, the lines TableForge added (item and room-observation notices), the item records it accepted or refused and why, and any failed attempts at the same beat. **Copy report** puts all of it on the clipboard as plain text for a bug report. The raw reply can contain hidden cartridge details. Messages from before this was added have no raw reply.

Audit metadata is stored in SQLite `ai_requests`, linked to `ai_usage.request_id`, and survives reloads, restarts, and backups. Startup adds the table and nullable usage link automatically; older usage rows remain visible with unknown routing and separate provider models, without guessing from today's configuration. Interrupted requests are marked on restart. Full provider payloads remain temporary Pilot-only captures for advance/Ask, cleared at session end or restart; summary payloads are not captured. No prompts, transcripts, cartridge content, API keys, or arbitrary exception bodies are added to the durable audit records.

Both fallback layers use the existing routing JSON column; no additional database migration is required. Older routing records map their original generic fallback field only to the TableForge layer. Router contact and internal fallback remain unknown, even when an old reason mentions Laya fallback; historical records are not rewritten or reclassified from text.

For local network testing, launch with `python3 server.py --host 0.0.0.0` and use the host computer's LAN address. This initial server has no login or access control, so only expose it on a trusted network.

The current build provides real cartridge validation, SQLite saves, messages, Ready, Load Adventure, AI-DM advance (mock or OpenAI), and basic Pilot/Combat controls. In Pilot Mode, **Ask AI-DM** opens a saved operational conversation that does not appear in the public chat or change Ready. **End Session** records a checkpoint and closes the current session. Continue on an ended save starts the next session when a player joins; an open save resumes the same session after a restart. **Combat Mode** activates on an explicit AI-DM handoff signal or manual Pilot entry. The composer and suggested replies pause while humans resolve combat. Any player may **Report combat outcome** to become the single reporter; everyone else sees who is reporting and may **Take over outcome**. The shared draft autosaves with visible status and survives refresh. Close hides it; Return to combat releases reporting and preserves the draft. **Send outcome & Continue** requires a nonblank outcome; there are no Finished votes, Skip, or Pilot waiting overrides. Failed or stalled aftermath offers **Retry aftermath** to anyone, including after restart, and cannot publish twice. Chat unlocks after successful aftermath publication. Pilot **Correct combat outcome** preserves the original report and sends a labeled correction without replaying aftermath. If a cartridge is missing, Load Adventure offers **Locate ZIP** or **Locate Folder** and checks its contents against the original before restoring access. Other file attachments, spoiler-safe references and map rendering are still pending. The visual shell follows the approved Play Screen prototype; the older standalone prototypes remain in `prototypes/`.

In Pilot Mode, **Module Viewer** opens AdventureForge's Module Reader inside TableForge and loads `run-data.json` and `module.md` from the current save's cartridge bindings. Reader progress is stored in the browser for that save.

Each player can click their portrait in the Party list to open the editor, then click its square preview to choose an image. Drag to position it and zoom before saving a square crop. PNG, JPEG, and WebP source images up to 20 MB are supported; the saved crop is a 320 × 320 image. The same preview can be clicked again to replace the image, and the editor can remove a saved portrait. Portraits are stored with the playthrough in `data/tableforge.sqlite3` (or the configured `TABLEFORGE_DATA` directory), and appear in the join screen, Party list, and table chat.

The same editor lets each player rename their own character mid-adventure, such as when a mystery character's identity is revealed. A rename updates the Party list and future messages and adds a shared chat line ("Mysterious Stranger is now known as Aldric."). Earlier messages keep the name they were sent under. The AI-DM receives the rename lines with its context, so it treats both names as the same character.

Players can attach up to 4 PNG, JPEG, or WebP images per message (20 MB each, 40 MB in total) from the composer **+** control, which accepts several files at once, or by pasting images into the composer (Ctrl+V / Cmd+V). Each pending image has its own remove button. Pasting text works as usual. Pictures are stored with the playthrough and shown in the table feed, as a small gallery when a message has more than one. OOC questions send their images to the AI-DM. A caption is optional. Image-only shares stay on the table; the AI-DM sees caption text only.

The in-game Options dialog has **Sound**, **Table** and **Session** tabs. **Session** shows reported OpenAI tokens and an estimated USD cost; switch between **This session** and **Playthrough**. In Pilot Mode it also holds **AI Request Log** and **End Session**. Title-screen Options shows totals across saved adventures. Tracking begins with requests made after this update; earlier API activity cannot be reconstructed from the save. Estimates use standard text prices dated 2026-09-25 in `metering.py`. Models without a known rate still show tokens, with cost marked unavailable. The OpenAI billing dashboard remains the source of truth for charges.

### Illustrate Scene (experimental)

After an AI-DM narration, any player can open **Tools → Illustrate Scene**. Settings sit on the left and the preview on the right: review the latest narration, pick a camera and who is in the frame, optionally add visual direction or tap a direction chip, and choose **Generate image**. **Auto share when ready** (on by default, remembered per browser) posts the picture to chat as soon as it finishes; turn it off to review a private draft first, then share or discard it. The server uses the existing `TABLEFORGE_OPENAI_API_KEY` with the OpenAI Image API. `TABLEFORGE_IMAGE_MODEL` defaults to `gpt-image-2.5-flare`, independently of the narration model. The dialog's **Model** list shows the image models your API key can use (the configured model is the default), and **Quality** picks Low, Medium or High; each browser remembers both. Each explicit request generates one 1536 × 1024 JPEG at the chosen quality; higher quality costs more. Estimated costs are tracked for `gpt-image-2.5-flare`; other models' drafts are counted as unpriced. Your API project must have image-model access and billing enabled; organization verification may be required. See the [OpenAI image guide](https://developers.openai.com/api/docs/guides/image-generation).

**Party view** (the default) shows the scene through the party's eyes with player characters off-camera. **Over shoulder** and **Wide shot** include the party members you select, using their uploaded portraits as appearance references; characters without portraits cannot be selected. Cropped portraits may leave clothing and equipment unspecified; add those details in visual direction.

**NPCs from recent narration** offers cartridge artwork of cast members named in the selected and preceding narration, one tile per person. Scene generation uses up to 12 preceding in-character messages, including when using an authored room view. With Pilot Mode on, **Add NPCs or artwork** lists the rest of the packaged PNG/JPEG/WebP images (up to 5 MB each, including artwork absent from the manifest) with an editable name and a choice of NPC in scene or artwork reference. Select NPC in scene to include a character even if absent from the narration or cast list. Without Pilot Mode that artwork stays hidden, since it may show NPCs and places the party has not met. Chosen artwork may appear in the shared result. Nothing is automatically revealed. At most 8 references totaling 20 MB are accepted. Reference requests use the OpenAI image edit endpoint and add image input usage; no paid requests happen until **Generate image**. References guide appearance but cannot guarantee exact likeness.

Generation uses the selected public narration, visual direction, player-character names, and explicitly selected reference images/names, without other cartridge content, summaries, or Pilot conversations. The saved prompt records the camera, the chosen character names and image order. The request keeps its original narration and reference bytes even if play or portraits change during generation. It runs independently of narration, Ready, and Combat Mode. Only one image request can run per save at a time; other players see that one is generating. Drafts are private to the player who generated them. **Regenerate** keeps earlier drafts in a strip under the preview so you can compare them. Close the dialog to keep playing; reopen it to review saved drafts. Choose **Share with table** to append the selected draft to chat, or **Discard** to remove it. A shared illustration opens its original source narration in a dialog and is excluded from AI-DM context and campaign summaries.

Image bytes and request metadata are stored with the save in `tableforge.sqlite3`, following the existing portrait storage approach. Shared images and unreviewed drafts survive reloads and server restarts. Discard removes the image bytes while retaining request metadata and usage. Pilot Mode remains a UI safety measure for the trusted table, not an authentication boundary. Any trusted player in Pilot Mode can review a draft.

Image requests and estimated costs appear separately from text usage in Options. The Flare estimate uses reported text input and image output tokens at the [model's rates](https://developers.openai.com/api/docs/models/gpt-image-2.5-flare), dated 2026-09-25. Unknown models, missing usage, and failed or interrupted requests show cost unavailable. Discarding an image does not refund its generation. Requests can take up to a few minutes; failures and interrupted requests are never automatically retried. Check provider usage before explicitly retrying an uncertain request.

### Drafts, retries, and Ready Override

An unsent message is kept in this browser (per save and player) and comes back when you rejoin the table. If the AI-DM advanced while it was away, it returns held for review, the same as a draft that goes stale while you type. Each send carries a request ID, so retrying after a lost reply never posts the contribution twice. A **Ready Override** records which player used it, the beat, and who was not Ready; the table sees this on the AI-DM reply it produced.

### AI-DM action choices

When the AI-DM offers concrete alternatives, its message lists lettered actions
and shows compact **A / B / C** buttons beside the overlapping-pages Copy icon.
Your client shows buttons for your character and any party-wide choices; the
whole table can read every option in the narration. Clicking a letter appends
the full action to your composer, preserving existing text and attachments.
Edit it if desired, then **Send**. Choosing a button does not change Ready.
Old choices become inactive when the table advances. A stale draft must be
reviewed before adding a current choice.

Choices are optional suggestions. Free-text replies remain available. Existing
saves receive the output-format instruction on future narration requests without
replacing their saved Stage 3 instructions or changing historical messages.

### Deleting playthroughs

**Load Adventure → Delete…** removes a selected playthrough after two
confirmations: first confirm the named playthrough, then type `DELETE` exactly
to enable **Delete permanently**. This is available to the trusted table without
Pilot Mode or accounts. Confirmations prevent accidents; they are not access
control. Deletion includes that save's transcript, players, notes, images, and
usage records, and retains the cartridge and other saves. AI-DM and illustration
requests must finish first. Other open browsers return to Load Adventure when
their next table refresh detects the deleted save.

TableForge creates a verified full-database backup before deleting. Backups remain
available in Options and retain the deleted data; restoring one restores the
whole database to that point, including other playthroughs. The SSH maintenance
tool remains available for host-side administration.

### Party knowledge

**Notes** in the left sidebar are shared notes for the table. Every joined player can add, edit, and delete titled notes without Pilot Mode. Titles and text auto-save after a short pause, with Saving…, Saved, or Couldn’t save feedback and the last editor and time. Pending drafts survive closing the editor and page reloads in the same browser tab; temporary connection failures retry automatically. Conflicting edits keep the local draft and show the saved version, allowing the draft to be saved as a separate note. Deletion requires confirmation and keeps the removed entry in save history. Existing World Notes remain in their original playthroughs.

**NPCs** and **Locations** work the same way: every joined player can add, edit, and delete entries without Pilot Mode, with the same auto-save, draft retention, and conflict handling. NPCs, Locations, and Notes read nothing from the cartridge and are excluded from AI-DM requests and summaries. Editing Notes does not change Ready state or advance narration.

### Backups

**Options → Backups → Back up now** copies the whole save database (transcripts, portraits, illustrations, party notes) into `data/backups/` using SQLite's online backup and verifies the copy before listing it. Cartridges are not copied; they stay in `data/cartridges/`, and a restored save whose cartridge is missing asks you to locate it. **Restore…** checks the backup's integrity, shows what it contains, backs up the current data first, then replaces it and confirms the result matches. To restore a downloaded backup, copy it into `data/backups/` first. Restore is refused while the AI-DM or a scene illustration is generating.

Ask AI-DM is a private conversation for the selected player profile. It shows player names (for example, Dan) and local timestamps; hover over a timestamp for the full date and time. Each question and reply is saved to that player's thread. The AI sees the shared adventure/table context and only that player's Ask history. Asking does not advance the table or change Ready.

Ordinary save responses exclude Ask history. Pilot Mode loads the selected player's thread, and AI Request Log shows only their Ask requests and temporary payloads. Existing shared Ask history remains in the database and backups but is excluded from new private threads; old AI replies are not assigned to players by inference. Privacy follows the selected player profile in TableForge's trusted-group model; choosing another profile selects its thread, and the host's whole-save backups retain all threads.

Set `TABLEFORGE_STREAM_NARRATION=1` before starting the server to see live AI-DM narration during adventure openings, regular advances, and combat aftermath. TableForge saves each message after validation. The mock provider supplies a delayed response when no OpenAI key is configured. The flag is off by default.

With [Kokoro Read Aloud enabled](deploy/kilo/README.md#enable-kokoro-read-aloud), join the table and click the speaker next to Copy on any saved AI-DM narration. The same button pauses and resumes. Use the square button to stop or select a different message to switch. Each player starts playback on their own browser. Set **Narrator voice** in **Options → Sound** for this browser, or use **Table default** to follow the host's setting. Playback reads the narration through the closing question and skips the suggested choices below it. Once anyone at the table has used Read Aloud, TableForge starts preparing each new narration in the voices used there in the last three hours, so the speaker usually plays at once. Players who press it together hear the same audio, made once. Recent completed audio stays in memory for replay. To hear each new narration without pressing the speaker, turn on **Read new narration aloud** above the voice. It applies to this browser only, waits for any narration already playing, and never plays older messages by itself. If the browser blocks sound because nobody has clicked the page yet, the speaker says so; press it to listen. For a table in one room, open **Options → Table** during play and choose **Be the speaker** on the device everyone can hear. While someone is the table speaker, only that device plays new narration by itself, and a speaker icon marks their row in the sidebar. Anyone can **Take over**. It ends when the speaker stops, leaves the table, or closes TableForge for about a minute and a half.

Turn on **Character voices** in **Options → Sound** to hear identified NPC dialogue in a different voice. This switch starts off and applies to your browser, including automatic playback when this device is the table speaker. Your narrator still reads the surrounding prose, uncertain lines and older messages without speaker information.

The AI-DM can identify speakers alongside new narration in the same response, even if you listen later. TableForge matches these labels to the saved words. Each adventure remembers a primary and an alternate voice per speaker. If your narrator matches a character, you hear the alternate. In Pilot Mode, open **Options → Sound → NPC voices** after a character speaks. Preview a voice and choose **Save for table** to change that character for everyone, including on replay. The original narration and cartridge stay unchanged.

Run the HTTP workflow tests with `python3 -m unittest discover -s tests -v`.
Run frontend tests with `node --test tests/*.cjs` and syntax checks with `node --check web/js/app.js` and `node --check web/js/request-log.js`.

Ask AI-DM and shared chat display a safe Markdown subset: headings, emphasis, lists, quotes, links, code, and pipe tables with column alignment. Wide tables scroll horizontally within the message. Raw HTML is shown as text, and saves retain the original message text.

The core model is simple:

- **AdventureForge** creates the adventure.
- **AdventureForge Stage 2 output** becomes the **cartridge**.
- **TableForge** is the **console**.
- **The TableForge save** is the **memory card**.
- **The AI-DM** runs the adventure.
- **Players** play their characters.
- **Pilot Mode** exposes supervisory controls when needed.

TableForge is designed for a cooperative table where the AI handles most narrative-DM work while the players collectively handle play, combat, rulings, reminders, and tactical decisions.

---

## Current Status

TableForge v2 is currently in design/prototyping.

The current direction is a standalone/shared web application rather than a Tampermonkey userscript embedded in ChatGPT.

The intended architecture is:

```text
Browser UI
    |
Python server
    |
SQLite / save data
    |
AI provider
```

The host runs TableForge locally, and other players may eventually connect over LAN through their browsers.

---

## Application Flow

TableForge starts like a game console:

```text
TableForge

New Adventure
Load Adventure
Options
Exit
```

### New Adventure

The user selects an AdventureForge cartridge.

TableForge validates the package, detects known Stage 2 resources, allows incorrect bindings to be fixed, and creates a new save when the adventure begins.

### Load Adventure

Loads an existing TableForge save and reconnects it to the cartridge it belongs to.

### Options

Application-wide settings such as:

- AI provider/model
- API configuration
- appearance
- storage
- LAN/network settings
- default player profile

### Exit

Closes the application in a packaged desktop build or returns to a shutdown state in the browser prototype.

---

## Cartridge Model

A cartridge is the authored adventure package produced by AdventureForge.

Current Stage 2 artifacts include:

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

The cartridge may also contain assets such as:

```text
assets/
    maps/
    portraits/
    scenes/
    handouts/
    audio/
```

TableForge should treat the cartridge as read-only during normal play.

The long-term goal is for AdventureForge to export one package such as:

```text
Dress-Rehearsal-at-Hollow-Well.tableforge.zip
```

with a `manifest.json` describing the resources inside.

See:

```text
docs/CARTRIDGE-SPEC.md
```

---

## Save / Memory Card

The save contains what happened during play.

It should preserve as much useful context as practical, including:

- full shared transcript
- player messages
- AI-DM messages
- Pilot-to-AI-DM messages
- session boundaries
- current adventure progress
- discovered NPCs and locations
- revealed maps
- combat outcomes
- current world state
- open threads
- images and attachments
- AI summaries/checkpoints where useful

The cartridge and save remain separate.

TableForge should not rely on an AI provider's chat history as the only campaign memory.

---

## Pilot Mode

Pilot is a **mode**, not a permanent role.

Any trusted player may enable Pilot Mode on their own client.

Any number of players may have Pilot Mode enabled at the same time.

Pilot Mode exposes controls such as:

- Ask AI-DM
- provide corrections/context
- review the context being sent
- Force Advance / Ready Override
- resume AI-DM after combat
- review/regenerate AI-DM output

Pilot Mode exists mainly to prevent accidental use of supervisory controls.

It is not intended as a strict permissions hierarchy.

---

## Ready System

Ready is a first-class part of normal play.

Ready means:

> I am satisfied with what I have contributed to this beat, including contributing nothing. The AI-DM does not need to wait for me.

A player may:

- send zero messages
- send one message
- send multiple messages
- Ready without sending anything
- Unready before generation begins
- continue editing or adding pending contributions while Ready
- edit or delete their own messages sent this beat, until the AI-DM starts narrating; this takes back their Ready, and only the corrected text reaches the AI-DM

During normal exploration, investigation, and roleplay:

```text
all active players Ready
        ↓
TableForge snapshots the selected context
        ↓
AI-DM generates the next response
```

Pilot Mode provides a **Force Advance** control when the table wants to continue without waiting for every Ready state.

---

## Combat

Combat intentionally changes the control model.

When initiative is called:

```text
AI-DM
   ↓
Combat Mode
   ↓
Humans run combat
```

The table collectively handles:

- player turns
- monster turns
- damage
- HP
- conditions
- movement
- tactics
- monster behavior

TableForge is not intended to become a full VTT. A shared map and a turn-order list show what the table decides, but TableForge does not run combat mechanics (see D-025 in `docs/DECISIONS.md`).

During combat:

- readiness resets; Ready and suggested replies pause during combat
- the map view shows a shared turn order with player-typed numbers, rounds, Next/Back, and a turn clock with an optional limit
- normal composer, Send, attachments, and auto-ready pause; drafts remain available for later review
- any player may claim the shared outcome draft; others see the reporter and can take over
- drafts autosave per encounter; Close hides reporting, Return to combat releases it
- the reporter submits a required nonblank outcome to resume narration once
- Pilot Mode may ask separate operational questions and correct outcomes afterward
- accepted reports appear in shared history, and failed aftermath can be retried

The AI-DM then narrates the aftermath and normal play resumes.

---

## Play Screen UX

The intended play-screen design is:

**ChatGPT conversation behavior + Discord layout familiarity**

The main shell includes:

```text
Top bar (with the sidebar toggle at the upper left)
Left sidebar | Main shared conversation
             | Bottom composer / Ready bar
```

There is one resizable, collapsible left sidebar and no right sidebar.

### Main Area

A continuous shared conversation:

```text
AI-DM
player response(s)
AI-DM
player response(s)
...
```

Players should not manually manage scene IDs or reply targets.

### Left Sidebar

Keep this light. Drag its right divider to resize it; drag past the minimum or use the upper-left toggle to hide it. Width and collapsed state are remembered per browser.

```text
Chat
[party rows with Ready/combat state]

Reference
- NPCs
- Locations
- Notes

Tools
- Cast Viewer
- Module Viewer
- Map

+ Add

Pilot Controls (only while Pilot Mode is on)
```

Do not add multiple Discord-like channels without a real use case.

### Bottom Bar

Contains:

- message composer
- attachments
- Send
- Ready / Unready
- Pilot-only Force Advance

---

## Party Knowledge and Spoiler Safety

The cartridge may contain information the players have not discovered.

TableForge must distinguish between:

- what the cartridge knows
- what the save says the party has learned

Player-facing reference views should only show known information.

Examples:

- NPCs the party has met
- locations they know about
- world notes they have discovered
- maps that have been acquired or revealed

Raw module secrets, hidden motives, encounter data, unrevealed maps, and future content should not be exposed to ordinary player views.

Pilot Mode may expose additional authored information where appropriate.

---

## Reference Views

TableForge may surface AdventureForge resources through useful reference tools.

Examples:

### NPCs

Built from `cast.json`, `cast.md`, transcript knowledge, and save-state discovery.

### Locations

Derived from `run-data.json`, `module.md`, `scenes.json`, or future dedicated location data.

### Notes

Shared, player-written notes for loot, clues, plans, and reminders. Everyone at the table can add and edit; Notes are kept in the playthrough save and are not sent to the AI-DM.

### Module Viewer

Human-readable access to `module.md`, primarily for Pilot use.

### Cast Viewer

Uses the authored cast data.

### Map

Loads map assets from the cartridge.

Player-facing map visibility depends on whether the map has actually been acquired/revealed in the save. In Pilot Mode, **GM Map → Send to table** reveals an image if needed and posts it in the shared chat with **Show on table map**. The post is a table event: it changes no Ready state or beat and is never sent to the AI-DM.

Players share a table map with a party token, added markers, and **Deploy party** / **Gather party**. A marker can wear an uploaded picture (PNG, JPEG or WebP), cropped in the browser and kept in the save; clear parts stay clear, and solid art is cut to a circle. **Delete** removes the selected marker or area and **Ctrl+Z** brings it back; **Clear shapes** is a Pilot Mode button. After **Set grid**, tokens and areas settle onto squares unless a player turns **Snap to grid** off on their own screen, and the table can show **Grid lines** in a chosen color, style, opacity and thickness, measure with a ruler, and draw shared circle, cone, line and square areas sized in feet, then resize, turn or recolor them. Hold right-click to point at a location in real time for everyone viewing the shared map; move the pointer and release to dismiss it. A fight starting leaves chat on screen; **Map** and **Chat** sit together at the top of the sidebar and switch at any time, and the screen returns to chat when the aftermath arrives. **Open map when combat starts** in Options switches to the map automatically.

---

## Development Principles

1. Build one vertical slice at a time.
2. Prefer simple implementations over speculative complexity.
3. Do not add features just because there is empty UI space.
4. Keep normal player interaction simpler than Pilot interaction.
5. Keep cartridge and save data separate.
6. Preserve session history where practical.
7. Keep AI-provider configuration server-side.
8. Never expose API keys in browser code.
9. Avoid silent AI actions that bypass human intent.
10. Avoid destructive mutation of historical messages unless explicitly designed later.
11. Keep the UI familiar and game-like without turning it into a full VTT.
12. AdventureForge builds adventures. TableForge runs them.

---

## Non-Goals

Unless later requirements change, TableForge is **not** intended to become:

- a full VTT (the shared map and turn order are limited by D-025)
- a character-sheet manager
- a dice roller
- an encounter builder
- a rules compendium
- a replacement for AdventureForge
- a traditional adversarial hidden-information DM tool

The table is cooperative and may openly share monster information, remind one another of triggers, help make tactical decisions, and collectively operate monsters.

---

## Current Milestones

### 1. Title Screen

```text
New Adventure
Load Adventure
Options
Exit
```

### 2. New Adventure / Cartridge Validation

- select/drop cartridge files
- auto-detect Stage 2 resources
- flag missing required and optional resources
- allow manual correction

### 3. Adventure Setup

- save/playthrough name
- player list
- character assignments
- cartridge summary
- Begin Adventure

### 4. Play Screen

- collapsible app shell
- shared AI-DM feed
- single sidebar: party, reference/tools, Pilot controls
- composer
- Ready system

### 5. Pilot Controls

- Ask AI-DM
- context review
- Force Advance
- combat handoff/resume

### 6. Save / Resume

- memory-card persistence
- Load Adventure
- reliable AI context restoration

---

## Project Documentation

Recommended project structure:

```text
TableForge/
├── AGENTS.md
├── README.md
├── ROADMAP.md
└── docs/
    ├── SESSION-WORKFLOW.md
    ├── UI-UX.md
    ├── CARTRIDGE-SPEC.md
    ├── SAVE-SPEC.md
    ├── ARCHITECTURE.md
    └── DECISIONS.md
```

Current key documents:

- `AGENTS.md` — coding-agent guidance and product invariants
- `docs/SESSION-WORKFLOW.md` — agreed play-session behavior
- `docs/CARTRIDGE-SPEC.md` — cartridge/package boundary and validation rules

---

## Historical Versions

For clarity:

- **TableForge Legacy / v0** — supervisory role called **Captain**
- **TableForge v1** — Tampermonkey relay version; supervisory role called **Director**
- **TableForge v2** — new standalone/shared runtime; supervisory controls called **Pilot Mode**

The product UI should normally display simply:

```text
TableForge
```

not `TableForge v2`.

## Campaign handoff

After **Wrap up adventure**, TableForge offers **Review now**, **Review later**
or **Skip**. Reopen **Pilot Mode → Campaign handoff** with the cartridge attached at any time.
**Mark reviewed and download** records review on this browser for that wrap-up. Keep the downloaded
file with your edits. Clicking outside the handoff dialog leaves it open. If you close it, reopening in the same
browser tab resumes preparation or restores the editable draft. Reloading the page or writing a new wrap-up
starts a new review.
AdventureForge cannot see this browser decision or tell whether you have imported a patch.
When you review, TableForge uses one AI request on the independently configurable **Campaign handoff** route
(default `gpt-6.2-sol` / high) to consolidate the latest wrap-up, fact ledger, records, loot journal and rewards.
It merges duplicate entries, reconciles final outcomes, and removes incidental observations and ordinary character
inventory. It preserves named recurring NPCs, consequential relationships, active narrative conditions, items
relevant to future adventures, and unresolved threads for human review.
Confirm the final location, rewards, consequential decisions, relationships, and unresolved hooks. An unmarked
main goal means unconfirmed. Hooks can include unpublished cartridge leads. Check and edit the draft before
downloading it. If generation fails, retry from the review dialog. Preparing and downloading the draft
does not modify adventure history or the campaign.

In AdventureForge's Campaign State Editor select the destination campaign, open **Session patch**,
paste the downloaded JSON, choose **Review patch**, check matches, then apply and save.
Use Session patch for this file. Whole-file import would replace campaign history.
