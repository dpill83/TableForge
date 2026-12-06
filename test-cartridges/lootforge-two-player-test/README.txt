THE TIDEKEEPER'S LOCKER
Two-player LootForge test cartridge

WHAT IT TESTS
- Two identical vials, each a separate copy of LootForge's Potion of Healing.
- A shoulder cloak built on LootForge's Cloak of Protection, with a curse added
  for this cartridge. Identify and a Short Rest reveal its ordinary properties.
  The curse appears only after a character attunes to it and, in a later beat,
  tries to take it off.

RUN TABLEFORGE
You need Python 3.10 or newer. In a terminal, from the TableForge folder:
    python server.py --host 0.0.0.0
(On Windows, "py server.py --host 0.0.0.0" also works. Leave out --host 0.0.0.0
if both players share one computer.) Leave the terminal open while you play.
The host opens http://127.0.0.1:8765 in a browser. Without an OpenAI key,
TableForge uses a local mock AI-DM, which is enough to check that the cartridge
loads. To play it with the real model, put TABLEFORGE_OPENAI_API_KEY in a .env
file next to server.py (see TableForge's README).
The server has no login, so only use --host 0.0.0.0 on a trusted home network.

START A SESSION
1. On the title screen choose New Adventure.
2. Choose ZIP file and pick lootforge-two-player-test.zip from the
   test-cartridges folder. The check should say Ready with nothing missing.
3. Continue to Setup. Enter both players' names and keep Mira Vale (wizard) and
   Bram Stone (fighter) as their characters. Choose Begin Adventure.
4. "Who are you playing?" appears. The host picks their character and chooses
   Join.
5. The second player joins from their own browser:
   - on another computer on the same network, open http://<host address>:8765,
     where <host address> is the host computer's local IP address (for example
     192.168.1.20; on Windows, run ipconfig and use the IPv4 Address);
   - on the same computer, open http://127.0.0.1:8765 in a second browser window
     or a private window.
   Choose Load Adventure, pick The Tidekeeper's Locker, pick the other character,
   and choose Join.
6. One player clicks Start Adventure. Optional starting notes: "Start with both
   characters in the Locker Room."

PLAY
Send actions in character and have both players click Ready. The Journal's Loot
section shows what the party has learned. Mira has Identify prepared and its
100 gp pearl, and can cast it as a ritual. Bram starts 5 Hit Points below maximum.

A good run, one beat each:
1. Pick up both vials and the cloak and put them in the shared bag.
2. Bram holds the cloak through a Short Rest while Mira casts Identify on one vial.
3. Bram attunes to the cloak during a separate Short Rest.
4. Bram tries to take the cloak off. The curse is revealed now, not before.
Drinking the other vial before it is identified should give its effect without
naming it.

Pilot Mode's Review Context lists every reveal record TableForge refused this
session, with the reason, and an entry for each attunement and each curse reveal
showing who triggered it and the message they sent. The curse reveal and the
latest beat's refusals are shown as warnings; attunements and older refusals are
under collapsed notes. Check the curse warning: the trigger is the AI-DM's
judgment, so confirm Bram really tried to take the cloak off. Until beat 4, no
observation of the cloak reaches the Journal; each one held back is listed as a
refusal. Words like "cursed", "stuck", "clings" or "won't come off" about the
cloak before beat 4 should never appear; if the AI-DM writes them, the beat is
refused and can be retried.

FILES
run-data.json holds the frozen play records, using LootForge's own field names.
lootforge-source.json keeps the two original eligibleItems records and their
catalog revision. TableForge ignores the catalog's value and value_raw fields and
prices items with the table's Waterdeep house rules.
