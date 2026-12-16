const {test} = require('node:test');
const assert = require('node:assert/strict');
const {noteMatches,renderLootItem} = require('../web/js/adventure-records.js');

test('links a legacy NPC note only when its title identifies one tracked NPC', () => {
  const npc = {id:'npc-a',category:'npc',fields:{title:'Masked Courier'}};
  const note = {id:101,title:' masked   COURIER '};
  const loot = {id:'loot-a',category:'loot',fields:{title:'Masked Courier'}};
  assert.equal(noteMatches([npc,loot],[note]).get(npc.id),note);
  assert.equal(noteMatches([{...npc,fields:{title:'Mara',aliases:'Masked Courier'}}],[note]).get(npc.id),note);
  assert.equal(noteMatches([npc,{...npc,id:'npc-b'}],[note]).size,0);
  assert.equal(noteMatches([npc],[note,{...note,id:102}]).size,0);
});

test('links a Location note only to a tracked location of the same name', () => {
  const place = {id:'loc-a',category:'location',fields:{title:'Hollow Wheel',aliases:'Silent mill'}};
  const npc = {id:'npc-a',category:'npc',fields:{title:'Hollow Wheel'}};
  const note = {id:201,category:'location',title:'silent  MILL'};
  assert.equal(noteMatches([place,npc],[note]).get(place.id),note);
  assert.equal(noteMatches([npc],[{...note,title:'Hollow Wheel'}]).size,0);
});

test('shows distinct matching loot, its published state, and shared narration links', () => {
  const escape = value => String(value).replaceAll('<', '&lt;');
  const known = renderLootItem({status:'Identified',number:1,identifiedName:'Potion of Healing',details:[
    {text:'Red vial (item 1).',messageId:10},
    {text:'Potion of Healing. <Recover> Hit Points.',messageId:12},
    {text:'Sale value 20 gp.',messageId:12},
  ]}, escape);
  const consumed = renderLootItem({status:'Consumed',details:[
    {text:'Red vial (item 2).',messageId:10},
    {text:'Your wounds close.',messageId:14},
  ]}, escape);
  assert.match(known, /<strong>Potion of Healing \(item 1\)<\/strong>.*Identified/s);
  assert.match(known, /<p class="record-details">Red vial \(item 1\)\.<\/p>/);
  assert.match(known, /Potion of Healing\. &lt;Recover>/);
  assert.match(known, /Sources \(2\)/);
  assert.equal((known.match(/data-source="message-12"/g)||[]).length, 1);
  assert.match(consumed, /Red vial \(item 2\).*Consumed/s);
  assert.match(consumed, /data-source="message-14"/);
  assert.doesNotMatch(consumed, /Potion of Healing|Sale value/);
});
