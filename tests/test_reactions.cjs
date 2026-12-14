const assert=require('node:assert/strict');
const {test}=require('node:test');
const {chipsFor,pendingKey}=require('../web/js/reactions.js');

const reactions=[
  {messageId:1,playerId:'a',emoji:'😂'},{messageId:1,playerId:'b',emoji:'❤️'},
  {messageId:1,playerId:'b',emoji:'😂'},{messageId:2,playerId:'a',emoji:'👍'},
];

test('chips group one message by emoji in picker order and mark your own',()=>{
  assert.deepEqual(chipsFor(reactions,1,'a'),[
    {emoji:'❤️',players:['b'],mine:false},{emoji:'😂',players:['a','b'],mine:true},
  ]);
  assert.deepEqual(chipsFor(undefined,1,'a'),[]);
  assert.deepEqual(chipsFor(reactions,3,'a'),[]);
});

test('an unconfirmed click shows at once without counting twice',()=>{
  const pending=new Map([[pendingKey(1,'❤️'),true],[pendingKey(1,'😂'),false]]);
  assert.deepEqual(chipsFor(reactions,1,'a',pending),[
    {emoji:'❤️',players:['b','a'],mine:true},{emoji:'😂',players:['b'],mine:false},
  ]);
  assert.deepEqual(chipsFor(reactions,2,'a',new Map([[pendingKey(2,'👍'),true]]))[0].players,['a']);
  assert.deepEqual(chipsFor(reactions,2,'a',new Map([[pendingKey(2,'👍'),false]])),[]);
  assert.equal(reactions.length,4);
});
