# LootForge and Statblock Forge

TableForge owns both tools. The existing dnd-tools-hub Pages project still serves
the public pages, the catalog API, and the pack routes against the same R2 bucket
and D1 database. TableForge serves its own Statblock Forge editor for cartridge
monsters. The editor's saved monster and presets are stored in the browser
for the site where it runs; use the monster and catalog import controls to
bring files from the hub copy.

Edit the sources here. To refresh or verify the files in a sibling hub checkout,
run from the TableForge repo root:

    python tools/publish_hub_tools.py ../dnd-tools-hub
    python tools/publish_hub_tools.py ../dnd-tools-hub --check

The publisher writes to the existing hub paths and generates entry pages under
`/tools/statblockforge/` and `/tools/lootforge/`. The legacy URLs still work.
Publishing into a checkout does not deploy the site or write to R2 or D1. Keep shared Tetra-cube assets in sync when updating either
tool that uses them.

Run the tool tests from the TableForge repo root:

    node --test tools/lootforge/scripts/test-*.mjs
    node --test tools/statblockforge/site/js/*.test.js

The optional DOM tests use jsdom. The monster editor can also be served from a
local static server. The loot editor and pack builder use the Pages APIs.
