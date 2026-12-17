# LootForge catalog contract

The public [catalog endpoint](https://dnd-tools-hub.pages.dev/api/loot-table) allows cross-origin GET, PATCH and PUT without credentials.

**AdventureForge and TableForge** should read `GET /api/loot-table?view=rewards` and pin each reward selection to `eligibleRevision`. The full response (no `view`) is for the editor and existing catalog consumers. It is unchanged apart from the added fields below.

## Reading

| Request | Body |
| --- | --- |
| `GET /api/loot-table?view=rewards` | `schemaVersion`, `contentRevision`, `eligibleRevision`, `eligibleItems`, `warnings` (about 15 KB) |
| `GET /api/loot-table` | Those fields plus `items`, `meta`, `by_tier`, and `derivation` (about 3.8 MB) |

Any other `view` value returns 400.

- Reads send `Cache-Control: public, max-age=60, stale-while-revalidate=300`, so a read can be up to a minute behind a save.
- Reads send an `ETag` and answer a matching `If-None-Match` with 304.
  - The rewards view's `ETag` changes whenever `contentRevision` or `eligibleRevision` changes.
  - The full view's `ETag` changes with the stored object.
- Reads also send `LootForge-ETag`, the storage tag used for saving. It survives response compression, which can weaken `ETag`.
- Versions, `eligibleItems` and `meta` are computed when the catalog is saved and stored with it. A catalog stored by older code (an older `derivation`) is recomputed on read.

## Catalog fields

- `schemaVersion` is the integer version of the wire contract, currently `1`.
- `contentRevision` is an opaque lowercase SHA-256 revision for `items`, including archived and unclassified items.
  - View order and the `meta` and `by_tier` indexes do not affect it.
  - It changes on any item edit.
- `eligibleRevision` is the revision for `eligibleItems`.
  - Editing an unclassified, non-magical or archived item leaves it unchanged. So does marking an unclassified item non-magical.
  - Editing, archiving, unarchiving or reclassifying an eligible item changes it.
  - Consumers should pin to this one.
- A full write hashes the sorted rows. An incremental write hashes the previous revision and the changed rows or removals. Treat revisions as tokens for comparison. The same catalog can have a different token after a sequence of edits.
- `eligibleItems` contains the valid, complete `permanent` and `consumable` items whose `archived` flag is absent or false.
- `warnings` lists stored rows that fail validation, as `{ id, index, reasons }`.
  - Such rows stay in `items` unchanged and are left out of `eligibleItems`.
  - One bad row does not fail the request. It is normally empty.
- `meta` holds `total` (the item count), `rarities`, `tiers`, and `nextId`.
  - `nextId` is the lowest ID a new item may take. It never decreases, so a deleted ID is never reused.
- `by_tier` maps tiers `"0"` to `"5"` to item IDs. The loot-box chests draw from it.
  - It is passed through as saved, not rebuilt from `items`, so it can list fewer items than the catalog holds. A save without `by_tier` keeps the stored one.
  - Rebuilding it would change what chests hand out, so that is a separate decision.

## Item fields

- `id` is a non-negative integer that never changes.
  - Editing and archiving keep it.
  - Saves refuse to remove an existing ID, rename it, or reuse an old one.
- `name` is the canonical name. A saved item keeps its name. To rename, archive the item and add a new one.
- `concreteBaseForm` is labeled **Item form** in the editor. Use the specific kind of item, such as `Breastplate`, `Chain Mail`, or `+2 longsword`.
  - A permanent or consumable item needs at least two words.
  - Generic forms such as `weapon`, `shield, +2` or `armor (any)` are refused.
- `rarity` uses LootForge's labels: Unknown, Mundane, Common, Uncommon, Rare, Very Rare, Legendary.
  - Only Common through Legendary items can be permanent or consumable.
  - `tier` is derived from `rarity` (0 to 5).
- `category` is the catalog's category label.
  - The labels in use are Adventuring Gear, Armor, Book, Potion, Quest Hook, Ring, Treasure, Weapon, and Wondrous Item.
  - Wands, staffs, rods and scrolls are currently filed as Wondrous Item.
- `rewardType` is one of four values. The editor shows them in this order:

  | Value | Editor label | Meaning | In `eligibleItems` |
  | --- | --- | --- | --- |
  | `unclassified` | Unclassified | Not yet reviewed | Never |
  | `permanent` | Permanent magic item | Reviewed magic reward that lasts | When complete and not archived |
  | `consumable` | Consumable magic item | Reviewed magic reward used up on use | When complete and not archived |
  | `nonmagical` | Non-magical | Reviewed, not a magic reward | Never |

  - Older entries, and imports without the field, default to `unclassified`. Existing items were not changed when `nonmagical` was added.
  - Save and import refuse any other value, including case or spelling variants such as `Non-magical` or `mundane`.
  - Only `permanent` and `consumable` items must have the complete reward fields below. `unclassified` and `nonmagical` items may leave them empty and may have any rarity.
  - Classification describes the item's actual use. The uncommon Scroll of Mapping stays usable as a map and is permanent.
- `permanent` and `consumable` are refused for:
  - generic names such as `Weapon +2`, `Shield, +1`, `+2 Shield`, `Spell Scroll (1st Level)`, `Spell Scroll (Level 1)`, or any `(Any …)` variant
  - placeholder rules text
- `rulesText` says how to use the item and what it does: actions, charges, durations, save DCs, targets and limits.
  - A permanent or consumable item needs at least six words.
  - It cannot start with a cross-reference such as "See DMG".
  - It cannot contain placeholders such as `TBD`, `TODO`, `placeholder` or `lorem ipsum`.
- `attunement` is `{ "required": false }`, or `{ "required": true }` with an optional `prerequisite` string such as `"Spellcaster"`.
  - If `requirements` mentions "requires attunement" anywhere, the answer must be `true`, and any "by a …" prerequisite must be filled in.
  - Unreviewed records can have `null` for `concreteBaseForm`, `rulesText` or `attunement`.
- `value` is the item's price in GP, a non-negative number (zero where that is what the catalog has).
  - It is the field the editor shows and edits. TableForge owns Waterdeep rarity pricing and resale.
- `value_raw` is the original source price text from import, such as `"8,000. gp"`. It is display data.
  - It disagrees with `value` on 276 rows. **Which field is authoritative has not been decided yet.**
  - Until then, consumers should use `value` and not derive prices from `value_raw`.
- `specialRevealConditions` is optional free text. It describes exceptions to ordinary identification, such as how a curse becomes known. It is omitted when empty.
- `archived` is optional. When true, the item leaves `eligibleItems`, and keeps its ID and classification.
- Legacy display fields are passed through unchanged:
  - `description`: source text
  - `properties`: string or array
  - `requirements`: for example "Requires Attunement by a Spellcaster"
  - `weight`: number or text
  - `author`: source book
  - `icon`: image URL or data URL

## Saving

The editor uses `PATCH /api/loot-table` with `{ items }` to replace the listed rows by ID or add new IDs. The full replacement endpoint `PUT /api/loot-table` takes `{ items, meta?, by_tier? }`. Both are **unauthenticated by design for now**. The catalog has two trusted users. Authentication is planned for when the tools are combined into one app. Both methods use the same save protections.

| Situation | Response |
| --- | --- |
| No `If-Match` header | 428 |
| `If-Match` is not the current `LootForge-ETag` (`*` is not accepted) | 412 |
| An item is invalid, or an ID is duplicated | 400 |
| An existing ID is removed, its name changes, or a new item takes an ID below `meta.nextId` | 409, listing each problem |
| Success | 200 with `itemCount`, `schemaVersion`, `contentRevision`, `eligibleRevision`, `nextId`, and a new `LootForge-ETag` |

Name comparison ignores case, repeated spaces and curly versus straight apostrophes.

## Editing, import and export

Set the Reward type from the table dropdown in the [LootForge editor](https://dnd-tools-hub.pages.dev/tools/loot-box-tests/loot-editor.html). If details are missing, the dropdown opens the item form with the chosen type and highlights what needs review. You can also open the form by clicking the item's ID. Save the catalog to publish any changes. The editor and API validate the same fields. Classification needs a human check that the named variant and its mechanics are accurate.

**Previous** and **Next** follow the rows on the current table page in their displayed order. After an edit, **Save & previous** and **Save & next** apply valid changes to the grid before opening the neighboring item. Use the table's **Save** button to publish the changes.

**Description** holds the appearance, flavor or original source writeup. **Rules text** is the source for item mechanics and the field checked for magic rewards. Check **Use Description as Rules text** to mirror Description into Rules text. Uncheck it to edit the rules independently. The box starts checked when the saved text matches or when an older, unclassified item has only a description. An automatic preview becomes saved rules when the item is classified as a magic reward. An ordinary non-magical item can leave Rules text blank. Catalog cards show distinct rules in their own block and show identical text once.

Start a hidden curse section in **Rules text** with a `Curse:` heading on its own line. Include the complete effect there. TableForge withholds that section during ordinary identification, including a Short Rest. Use **Special reveal conditions** for an authored exception or the event that makes the hidden rule known, such as wearing or attuning to the item. Keep the appearance separate so the curse can come out in play.

Set attunement directly in the table’s **Attunement** column, then use the table’s **Save** button to publish. Open the item form to edit an attunement prerequisite. Use **Other requirements** for conditions such as a language requirement.

Use **Show columns** to choose which columns appear in the table. Drag the divider at the right edge of a column header to resize it, or focus the divider and press Left or Right. The editor remembers visibility and widths in the current browser. **Reset column widths** below the table restores automatic sizing.

- **Archive instead of delete.** Saved items are archived, not deleted. Only an item added since the last save can be deleted. Saved names are read-only.
- **Missing storage tag.** If the catalog loads without a `LootForge-ETag`, saving is blocked until you reload.
- **Someone else saved first (412).** The editor downloads the items you added or changed since loading as `loot-unsaved-edits-<date>.json`. Reload, then import that file to re-apply them by ID. That replaces any newer changes to those same items.
- **JSON import, rows with an ID:**
  - An ID already in the catalog under the same name updates that item. The result lists updated and unchanged counts.
  - An existing ID under a different name rejects the file. So does an ID that appears twice in the file.
  - An ID below `meta.nextId` that is not in the catalog is rejected, because it belonged to a deleted item.
- **JSON import, rows without an ID:** they get new IDs from `meta.nextId`, unless their name already exists. Those are skipped and listed by name. Distinct IDs can share a name only when the rows are imported with their IDs.
- **Export:** JSON and CSV export the rows matching the editor filters, across all pages.
  - A full export (Status set to All, no other filters) carries `schemaVersion`, `contentRevision` and `eligibleRevision`.
  - A filtered export carries `schemaVersion` and `exportRevision`, a digest of only the exported rows that never matches a live revision.
  - CSV repeats the version fields on every row, and flattens attunement into `attunementRequired` and `attunementPrerequisite`.
  - JSON is the editor's import format.

## Starter pool

The four starter groups each contain five existing items:

- Uncommon permanent
- Rare permanent
- Common consumable
- Uncommon consumable

The review uses these sources:

- [2024 D&D magic item rules](https://www.dndbeyond.com/sources/dnd/br-2024/magic-items-a-z)
- [SRD 5.2.1](https://www.dndbeyond.com/srd)
- the existing catalog's cited Dungeon Master's Guide entries
- [The Griffon's Saddlebag Scroll of Mapping](https://www.patreon.com/the_griffons_saddlebag/posts/scroll-of-47583953)

The physical forms of the two wands, the Ring of Protection and the Potion of Fire Resistance are descriptions written for LootForge, because the rules give these items no appearance. The migration matches reviewed items by ID, name and rarity, and keeps their stored GP values.

After deploying the Pages Function, run `node scripts/seed-lootforge-starter.mjs` to check the live rows and preview the counts. Pass `--apply` to save. It updates rows that still carry the first review's wording, refuses to overwrite later edits made in the editor, and verifies both views with the AdventureForge origin.
