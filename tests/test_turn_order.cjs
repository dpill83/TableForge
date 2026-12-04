const assert=require('node:assert/strict');
const {test}=require('node:test');
const {raisable,readNumber,turnSummary,tokenFor,LIMITS,clockText,clockState,limitText}=require('../web/js/turn-order.js');

const order={round:2,current:'b',entries:[
  {id:'a',name:'Shade',number:18,playerId:null,assetId:'upper',tokenId:'token-1'},
  {id:'b',name:'George',number:12,playerId:'p1',assetId:null,tokenId:null},
  {id:'c',name:'Wolf',number:12,playerId:null,assetId:null,tokenId:null}]};

test('only an entry tied with the one above can move up',()=>{
  assert.deepEqual(order.entries.map((_,index)=>raisable(order.entries,index)),[false,false,true]);
});

test('typed numbers are read as given, blank or refused',()=>{
  assert.equal(readNumber(' 17 '),17);
  assert.equal(readNumber('-2'),-2);
  assert.equal(readNumber('14.5'),14.5);
  assert.equal(readNumber(''),null);
  for(const text of ['twelve','1d20','1001','-101','Infinity'])assert.equal(readNumber(text),undefined,text);
});

test('the summary names the current turn, and nothing before the first',()=>{
  assert.equal(turnSummary(order),'Round 2 · George’s turn.');
  assert.equal(turnSummary({...order,current:null}),'');
  assert.equal(turnSummary(null),'');
});

test('a turn highlights the player’s character or its own token on this map',()=>{
  assert.equal(tokenFor(order.entries[1],'lower'),'character-p1');
  assert.equal(tokenFor(order.entries[0],'upper'),'token-1');
  assert.equal(tokenFor(order.entries[0],'lower'),null);
  assert.equal(tokenFor(order.entries[2],'upper'),null);
  assert.equal(tokenFor(null,'upper'),null);
});

test('marks read as words and short badges',()=>{
  const {markWords,markBadges,CONDITIONS}=require('../web/js/table-map.js');
  assert.equal(markWords({dead:true,conditions:['prone','stunned']}),'dead, prone, stunned');
  assert.equal(markWords({}),'');
  assert.deepEqual(markBadges({conditions:['concentrating']}),['CONC']);
  assert.equal(new Set(Object.values(CONDITIONS)).size,15);
});

test('the turn clock reads as minutes and seconds',()=>{
  assert.deepEqual([0,7.9,65,600,3725,-1].map(clockText),['0:00','0:07','1:05','10:00','1:02:05','0:00']);
  assert.deepEqual(LIMITS.map(limitText),['30 seconds','1 minute','1:30','2 minutes','3 minutes','5 minutes']);
});

test('a limit turns the clock amber near the end and red once reached',()=>{
  assert.deepEqual([89,90,119,120,500].map(seconds=>clockState(seconds,120)),['','near','near','over','over']);
  assert.equal(clockState(5000,undefined),'');
});
