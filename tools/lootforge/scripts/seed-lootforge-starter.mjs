import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  canonicalJson, isEligibleReward, SCHEMA_VERSION, validateAndNormalizeLootTable,
} from '../site/assets/js/loot-catalog.mjs';

const LIVE_ENDPOINT = 'https://dnd-tools-hub.pages.dev/api/loot-table';
const ADVENTUREFORGE_ORIGIN = 'https://adventure-forge.pages.dev';

// The IDs refer to existing R2 catalog rows. Mechanics are summarized from the
// cited catalog sources in docs/LOOTFORGE_CATALOG.md.
const starterGroups = [
  {
    rewardType: 'permanent', rarity: 'Uncommon', entries: [
      [846, 'Boots of Elvenkind', 'Pair of soft boots', false,
        'Your footsteps are silent on any surface while wearing the boots, and you have Advantage on Dexterity (Stealth) checks.'],
      [1873, 'Scroll of Mapping (Uncommon)', 'Parchment scroll covered in arcane script', false,
        'Read it as an action. The writing changes into a map of structures and terrain within 1 mile of where you read it. Touch the map to light up your current position, or gesture over it to pan or zoom. It remains usable as a map of that area and cannot generate another map.'],
      [3046, 'Cloak of Protection', 'Shoulder cloak', true,
        'While wearing the cloak, add 1 to your Armor Class and to each saving throw.'],
      [3085, 'Goggles of Night', 'Pair of goggles with dark lenses', false,
        'The goggles grant 60 feet of Darkvision while worn. If you already have Darkvision, extend its range by 60 feet instead.'],
      [3227, 'Wand of Magic Missiles', 'Slender birch wand tipped with a violet crystal', false,
        'The wand holds 7 charges. While holding it, take a Magic action and spend 1 to 3 charges to cast Magic Missile. One charge creates three glowing darts, and each additional charge adds one more dart. Each dart automatically hits a creature you choose that you can see within 120 feet and deals 1d4 + 1 Force damage. You can aim the darts at one creature or several. The wand restores 1d6 + 1 spent charges at dawn. After using its final charge, roll a d20. On a 1, the wand is destroyed.'],
    ],
  },
  {
    rewardType: 'permanent', rarity: 'Rare', entries: [
      [797, 'Amulet of Health', 'Gold disk on a necklace chain', true,
        'While wearing this amulet, your Constitution is 19 if it would otherwise be lower.'],
      [856, 'Bracers of Defense', 'Pair of forearm bracers', true,
        'While wearing these bracers, add 2 to Armor Class if you wear no armor and use no shield.'],
      [3377, 'Cape of the Mountebank', 'Cape with a faint brimstone scent', false,
        'While wearing the cape, take a Magic action to cast Dimension Door: you teleport to a space within 500 feet that you can see, picture, or describe by distance and direction. You can bring one willing creature within 5 feet of you, which arrives within 5 feet of your destination. If either of you would arrive in an occupied space, each of you takes 4d6 Force damage and the teleport fails. The cape cannot do this again until the next dawn. Smoke left behind makes the space you left Lightly Obscured until the end of your next turn.'],
      [3633, 'Ring of Protection', 'Silver band engraved with a small shield emblem', true,
        'While wearing the ring, add 1 to your Armor Class and to each saving throw.'],
      [3743, 'Wand of Paralysis', 'Polished bone wand with a blue glass tip', 'Spellcaster',
        'The wand holds 7 charges. While holding it, spend 1 charge as a Magic action and choose a creature you can see within 60 feet. On a failed DC 15 Constitution saving throw the target is Paralyzed for 1 minute. It repeats that save at the end of each of its turns, ending the effect on a success. At dawn the wand restores 1d6 + 1 spent charges. After spending the final charge, roll a d20. A 1 destroys the wand.'],
    ],
  },
  {
    rewardType: 'consumable', rarity: 'Common', entries: [
      [154, 'Potion of Healing', 'Vial of red liquid', false,
        'Drink it as a Bonus Action or use that action to give it to a creature within 5 feet. The drinker regains 2d4 + 2 Hit Points and the dose is spent.'],
      [2681, 'Bead of Nourishment', 'Small gelatinous bead', false,
        'Let the bead dissolve on your tongue. It is consumed and feeds you as much as one day of rations.'],
      [2682, 'Bead of Refreshment', 'Small gelatinous bead', false,
        'Dissolve the bead in up to one pint of liquid to turn it into cold, fresh drinking water. Magic liquids and harmful substances such as poison are unaffected. The bead is used up when dissolved.'],
      [2853, 'Potion of Climbing', 'Vial of banded brown, silver, and gray liquid', false,
        'Drink the dose as a Bonus Action. For 1 hour you have a Climb Speed equal to your Speed and Advantage on Strength (Athletics) checks to climb.'],
      [2854, 'Potion of Comprehension', 'Vial of clear liquid with salt and soot', false,
        'Drink the dose as a Bonus Action to gain the effects of Comprehend Languages for 1 hour. You understand the literal meaning of speech you hear and writing you can see and touch. Reading takes about 1 minute per page. The effect does not decode secret messages or symbols that are not part of written language.'],
    ],
  },
  {
    rewardType: 'consumable', rarity: 'Uncommon', entries: [
      [1465, 'Potion of Fire Breath', 'Vial of flickering orange liquid', false,
        'Drink the dose as a Bonus Action. For up to 1 hour, you can use a Bonus Action to breathe fire at one target within 30 feet. It makes a DC 13 Dexterity saving throw, taking 4d6 Fire damage on a failure or half on a success. The effect ends after the third breath.'],
      [1466, 'Potion of Healing (Greater)', 'Vial of glimmering red liquid', false,
        'Drink it as a Bonus Action or use that action to give it to a creature within 5 feet. The drinker regains 4d4 + 4 Hit Points and the dose is spent.'],
      [3164, 'Potion of Fire Resistance', 'Stoppered glass vial of warm, ember-red liquid', false,
        'Drink the dose as a Bonus Action to gain Resistance to Fire damage for 1 hour.'],
      [3166, 'Potion of Growth', 'Vial of clear liquid around an expanding red bead', false,
        'Drink the dose as a Bonus Action to gain the Enlarge effect of Enlarge/Reduce for 10 minutes without Concentration. You grow one size category and gain Advantage on Strength checks and saves. Your gear grows with you. Dropped gear returns to normal immediately, and thrown weapons and ammunition return to normal after a hit or miss. Attacks with your enlarged weapons or Unarmed Strikes deal an extra 1d4 damage on a hit.'],
      [3175, 'Potion of Water Breathing', 'Vial of cloudy green liquid', false,
        'Drink the dose as a Bonus Action. You can breathe underwater for the next 24 hours.'],
    ],
  },
];

// Wording published by the first starter review. A row still carrying it is
// updated to the current wording above; any other difference is a later
// review made in the editor, which this script refuses to overwrite.
const PREVIOUS_REVIEW = {
  3164: { concreteBaseForm: 'Vial of fire-resistance potion' },
  3227: {
    concreteBaseForm: 'Handheld wand',
    rulesText: 'The wand holds 7 charges. While holding it, spend 1 to 3 charges to cast Magic Missile at a spell level equal to the charges spent. It restores 1d6 + 1 spent charges at dawn. After using its final charge, roll a d20. A 1 destroys the wand.',
  },
  3377: {
    rulesText: 'While wearing the cape, take a Magic action to cast Dimension Door. The cape recharges at dawn. Smoke left behind makes the departure space Lightly Obscured through the end of your next turn.',
  },
  3633: { concreteBaseForm: 'Finger ring' },
  3743: { concreteBaseForm: 'Handheld wand' },
};

export function seedStarterPool(catalog) {
  const { items, ...metadata } = catalog;
  const byId = new Map(items.map((item) => [item.id, item]));
  for (const { rewardType, rarity, entries } of starterGroups) {
    for (const [id, name, concreteBaseForm, requirement, rulesText] of entries) {
      const current = byId.get(id);
      if (!current || current.name !== name || current.rarity !== rarity || current.archived) {
        throw new Error('Starter identity, rarity or archive status changed for ID ' + id + ' (' + name + ')');
      }
      const attunement = typeof requirement === 'string'
        ? { required: true, prerequisite: requirement }
        : { required: requirement };
      const review = { rewardType, concreteBaseForm, rulesText, attunement };
      if (current.rewardType && current.rewardType !== 'unclassified') {
        for (const [field, expected] of Object.entries(review)) {
          const previous = PREVIOUS_REVIEW[id]?.[field] ?? expected;
          const value = JSON.stringify(current[field]);
          if (value !== JSON.stringify(expected) && value !== JSON.stringify(previous)) {
            throw new Error('Starter ID ' + id + ' has a later review. Resolve the difference in ' + field + ' in the editor.');
          }
        }
      }
      byId.set(id, { ...current, ...review });
    }
  }
  const result = validateAndNormalizeLootTable({ ...metadata, items: [...byId.values()] });
  if (!result.ok) throw new Error(result.errors.join('\n'));
  return result.data;
}

function summarizePool(items) {
  const eligible = items.filter(isEligibleReward);
  return Object.fromEntries(starterGroups.map(({ rewardType, rarity }) => [
    rewardType + ' ' + rarity, eligible.filter((item) => item.rewardType === rewardType && item.rarity === rarity).length,
  ]));
}

async function main() {
  const request = { headers: { Origin: ADVENTUREFORGE_ORIGIN } };
  const response = await fetch(LIVE_ENDPOINT, request);
  if (!response.ok) throw new Error('Live GET failed: ' + response.status);
  const live = await response.json();
  const etag = response.headers.get('LootForge-ETag');
  if (live.schemaVersion !== SCHEMA_VERSION || !etag || !live.contentRevision || !live.eligibleRevision
    || !Array.isArray(live.eligibleItems)) {
    throw new Error('Deploy the catalog endpoint before seeding production');
  }
  const updated = seedStarterPool(live);
  console.log('Starter counts after review:', summarizePool(updated.items));
  if (!process.argv.includes('--apply')) return;
  const liveById = new Map(live.items.map((item) => [item.id, item]));
  const changed = updated.items.filter((item) => canonicalJson(item) !== canonicalJson(liveById.get(item.id)));
  if (!changed.length) {
    console.log('Starter pool already published at eligible revision ' + live.eligibleRevision);
    return;
  }
  console.log('Updating IDs: ' + changed.map((item) => item.id).join(', '));
  const saved = await fetch(LIVE_ENDPOINT, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', 'If-Match': etag },
    body: JSON.stringify(updated),
  });
  if (!saved.ok) throw new Error('Live PUT failed: ' + saved.status + ' ' + await saved.text());
  const receipt = await saved.json();
  const verified = await fetch(LIVE_ENDPOINT, request);
  const cors = verified.headers.get('Access-Control-Allow-Origin');
  const catalog = await verified.json();
  const rewards = await (await fetch(LIVE_ENDPOINT + '?view=rewards', request)).json();
  if (!verified.ok || !['*', ADVENTUREFORGE_ORIGIN].includes(cors) ||
    catalog.schemaVersion !== SCHEMA_VERSION || catalog.contentRevision !== receipt.contentRevision ||
    catalog.eligibleRevision !== receipt.eligibleRevision || rewards.eligibleRevision !== receipt.eligibleRevision ||
    JSON.stringify(rewards.eligibleItems) !== JSON.stringify(catalog.eligibleItems) ||
    JSON.stringify(catalog.eligibleItems) !== JSON.stringify(catalog.items.filter(isEligibleReward)) ||
    starterGroups.some(({ entries }) => entries.some(([id]) => !catalog.eligibleItems.some((item) => item.id === id)))) {
    throw new Error('Could not verify the deployed starter pool and AdventureForge CORS');
  }
  console.log('Verified content revision ' + catalog.contentRevision + ', eligible revision '
    + catalog.eligibleRevision + '. AdventureForge CORS: ' + cors);
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  await main();
}
