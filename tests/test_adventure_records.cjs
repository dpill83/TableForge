const {test} = require('node:test');
const assert = require('node:assert/strict');
const {noteMatches} = require('../web/js/adventure-records.js');

test('links a legacy NPC note only when its title identifies one tracked NPC', () => {
  const npc = {id:'npc-a',category:'npc',fields:{title:'Masked Courier'}};
  const note = {id:101,title:' masked   COURIER '};
  const loot = {id:'loot-a',category:'loot',fields:{title:'Masked Courier'}};
  assert.equal(noteMatches([npc,loot],[note]).get(npc.id),note);
  assert.equal(noteMatches([{...npc,fields:{title:'Mara',aliases:'Masked Courier'}}],[note]).get(npc.id),note);
  assert.equal(noteMatches([npc,{...npc,id:'npc-b'}],[note]).size,0);
  assert.equal(noteMatches([npc],[note,{...note,id:102}]).size,0);
});
