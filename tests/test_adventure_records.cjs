const {test} = require('node:test');
const assert = require('node:assert/strict');
const {noteMatches,renderLootItem,lootRows} = require('../web/js/adventure-records.js');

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

test('only current, explicitly revealed magic appears in the identification list', () => {
  const magical = {id:'magic',status:'Handled',details:[{text:'A belt.'},{text:'A belt. It feels magical.'}]};
  const rows = lootRows([
    magical,
    {...magical,id:'gone',status:'Consumed'},
    {...magical,id:'known',status:'Identified',identifiedName:'Belt of Giant Strength',number:2},
    {id:'ordinary',status:'Handled',details:[{text:'A feather.'}]},
  ], [
    {id:'magic',category:'loot',fields:{title:'Key',holder:'Aria',location:'The bridge'}},
    {id:'fight',category:'encounter',fields:{title:'Patrol'}},
  ]);
  assert.deepEqual(rows.map(row=>[row.key,row.group]),[
    ['item:magic',0],['item:gone',3],['item:known',1],['item:ordinary',2],['record:magic',2],
  ]);
  assert.equal(rows[2].name,'Belt of Giant Strength (item 2)');
  assert.equal(rows[4].holder,'Aria');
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
