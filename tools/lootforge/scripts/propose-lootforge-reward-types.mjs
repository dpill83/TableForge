/**
 * Read a LootForge export and write reward-type proposals beside it.
 * Never overwrites the export, talks to the network, or saves the live catalog.
 *
 * Usage: node scripts/propose-lootforge-reward-types.mjs <loot-export.json>
 */
import { readFileSync, writeFileSync } from 'node:fs';
import { basename, dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { normalizeLootItem } from '../site/assets/js/loot-catalog.mjs';
import {
  proposeFromItems, proposalsToCsv, sampleHighConfidence,
} from './lootforge-reward-rules.mjs';

const CLASSIFIED = new Set(['permanent', 'consumable', 'nonmagical']);

function countBy(rows, field) {
  const counts = {};
  for (const row of rows) {
    const key = row[field] || '(blank)';
    counts[key] = (counts[key] || 0) + 1;
  }
  return counts;
}

function formatSummary({ sourceLabel, itemCount, skippedArchived, skippedClassified, rows, saveReady, csvPath }) {
  const proposed = countBy(rows, 'proposed rewardType');
  const confidence = countBy(rows, 'confidence');
  const flagged = rows.filter((row) => row.flag).length;
  const line = (label, value) => label.padEnd(28) + value;
  const block = (counts, order) => order.map((key) => line('  ' + key, counts[key] || 0)).join('\n');
  return [
    'LootForge reward-type proposals',
    line('Source', sourceLabel),
    line('Items in export', itemCount),
    line('Skipped archived', skippedArchived),
    line('Skipped already classified', skippedClassified),
    line('Proposal rows', rows.length),
    'Proposed type',
    block(proposed, ['needs review', 'permanent', 'consumable', 'nonmagical']),
    'Confidence',
    block(confidence, ['high', 'medium', 'low']),
    line('Flagged', flagged),
    line('Needs review', proposed['needs review'] || 0),
    line('Magic proposals save-ready', saveReady.ready + ' of ' + saveReady.magic),
    'nonmagical is a real LootForge reward type. It is never an eligible reward.',
    'CSV',
    csvPath,
  ].join('\n');
}

function formatSample(sample) {
  if (!sample.length) return 'High-confidence sample: none';
  const lines = ['High-confidence sample (' + sample.length + ' rows)'];
  for (const row of sample) {
    lines.push([row.id, row['proposed rewardType'], row.name, row.reason].join(' | '));
  }
  return lines.join('\n');
}

function skipCounts(items) {
  let skippedArchived = 0;
  let skippedClassified = 0;
  for (const item of items) {
    if (!item || typeof item !== 'object') continue;
    if (item.archived === true) skippedArchived++;
    else if (CLASSIFIED.has(item.rewardType)) skippedClassified++;
  }
  return { skippedArchived, skippedClassified };
}

function saveReadyCount(items, rows) {
  const byId = new Map(items.map((item) => [item.id, item]));
  let magic = 0;
  let ready = 0;
  for (const row of rows) {
    const proposed = row['proposed rewardType'];
    if (proposed !== 'permanent' && proposed !== 'consumable') continue;
    magic++;
    if (normalizeLootItem({ ...byId.get(row.id), rewardType: proposed }).item) ready++;
  }
  return { magic, ready };
}

function writeProposalFiles(doc, inputPath) {
  if (!doc || !Array.isArray(doc.items)) throw new Error('Export has no items array');
  const csvPath = join(dirname(inputPath), basename(inputPath, extname(inputPath)) + '-reward-proposals.csv');
  const summaryPath = csvPath.replace(/\.csv$/i, '.summary.txt');
  if (resolve(csvPath) === resolve(inputPath) || resolve(summaryPath) === resolve(inputPath)) {
    throw new Error('Refusing to overwrite the export');
  }
  const rows = proposeFromItems(doc.items);
  const report = {
    ...skipCounts(doc.items),
    rows,
    saveReady: saveReadyCount(doc.items, rows),
    sample: sampleHighConfidence(rows),
    sourceLabel: basename(inputPath),
    itemCount: doc.items.length,
    csvPath,
  };
  const summary = formatSummary({ ...report, csvPath: basename(csvPath) }) + '\n\n' + formatSample(report.sample) + '\n';
  writeFileSync(csvPath, proposalsToCsv(rows));
  writeFileSync(summaryPath, summary);
  return summary;
}

function main() {
  if (!process.argv[2]) {
    console.error('Usage: node scripts/propose-lootforge-reward-types.mjs <loot-export.json>');
    process.exit(1);
  }
  const inputPath = resolve(process.argv[2]);
  const doc = JSON.parse(readFileSync(inputPath, 'utf8'));
  console.log(writeProposalFiles(doc, inputPath));
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  main();
}
