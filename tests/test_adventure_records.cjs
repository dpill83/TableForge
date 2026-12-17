const {test} = require('node:test');
const assert = require('node:assert/strict');
const {noteMatches,renderLootItem,lootRows,correctionForm} = require('../web/js/adventure-records.js');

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

test('a Pilot location correction shows who made it and its cited message, apart from narration sources', () => {
  const escape = value => String(value).replaceAll('<', '&lt;');
  const item = {id:'gummies',status:'Handled',number:3,revision:3,details:[
    {text:'Paper bag (item 3).',messageId:10},
    {text:'Paper bag (item 3). It feels magical.',messageId:11},
    {text:'Paper bag (item 3). Location corrected by a Pilot: carried by the party.',messageId:7,
      correction:{place:'carried',playerId:'p1',playerName:'Dana',character:'Sharghruuk'}},
  ]};
  const player = renderLootItem(item, escape);
  const pilot = renderLootItem(item, escape, {pilot:true});
  assert.doesNotMatch(player, /data-loot-correct/);
  assert.match(pilot, /data-loot-correct>Correct location/);
  assert.match(player, /Corrected by Dana \(Sharghruuk\).*data-source="message-7">View cited message/s);
  assert.match(player, /Sources \(2\)/);
  assert.doesNotMatch(player.slice(player.indexOf('record-sources')), /message-7/);
  assert.doesNotMatch(renderLootItem({...item,status:'Consumed'}, escape, {pilot:true}), /data-loot-correct/);
});

test('the correction form offers only Carried or an adventure area, and a shared message to cite', () => {
  const escape = value => String(value).replaceAll('<', '&lt;');
  const form = correctionForm({id:'gummies',number:3,details:[{text:'Paper bag (item 3).'}]},
    [{value:1,label:'Area 1: Larder'},{value:7,label:'Area 7: Kitchen'}],
    [{id:42,name:'AI-DM',body:'Sharghruuk  jogs back\nto the larder.'}], escape);
  const places = [...form.matchAll(/<option value="([^"]*)">([^<]*)</g)].map(match=>[match[1],match[2]]);
  assert.deepEqual(places.slice(0,4), [['','Choose…'],['carried','Carried by the party'],
    ['1','Left in Area 1: Larder'],['7','Left in Area 7: Kitchen']]);
  assert.match(form, /<option value="42">AI-DM: Sharghruuk jogs back to the larder\.<\/option>/);
  assert.doesNotMatch(form, /Gone|Identified|Attuned|Consumed/);
});
