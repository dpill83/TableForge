const {test}=require('node:test');
const assert=require('node:assert/strict');
const {KEY,read,write,remember}=require('../web/js/saved-portrait.js');

const memory=()=>({items:{},getItem(k){return this.items[k]??null;},setItem(k,v){this.items[k]=v;}});
const image=(body='abc',type='image/webp')=>async()=>({ok:true,blob:async()=>new Blob([body],{type})});

test('a playthrough portrait is copied into this browser once',async()=>{
  const storage=memory();let calls=0;
  const fetcher=async url=>{calls++;return image()(url);};
  assert.equal(await remember(storage,'/api/saves/a/players/p/portrait?v=1',fetcher),true);
  assert.deepEqual(read(storage),{data:'data:image/webp;base64,'+Buffer.from('abc').toString('base64'),source:'/api/saves/a/players/p/portrait?v=1'});
  assert.equal(await remember(storage,'/api/saves/a/players/p/portrait?v=1',fetcher),false);
  assert.equal(calls,1);
});

test('a newer portrait replaces the saved one',async()=>{
  const storage=memory();
  await remember(storage,'/old',image('old'));
  await remember(storage,'/new',image('new'));
  assert.equal(read(storage).source,'/new');
});

test('failed or non-image downloads keep the saved portrait',async()=>{
  const storage=memory();write(storage,'data:image/png;base64,AA==','/kept');
  assert.equal(await remember(storage,'/missing',async()=>({ok:false})),false);
  assert.equal(await remember(storage,'/page',image('<html>','text/html')),false);
  assert.equal(await remember(storage,'/offline',async()=>{throw Error('offline');}),false);
  assert.equal(read(storage).source,'/kept');
});

test('damaged or foreign storage reads as nothing saved',()=>{
  const storage=memory();
  storage.setItem(KEY,'{not json');assert.equal(read(storage),null);
  storage.setItem(KEY,JSON.stringify({data:'javascript:alert(1)'}));assert.equal(read(storage),null);
  assert.equal(read({getItem(){throw Error('blocked');}}),null);
});

test('a full or blocked browser store reports that nothing was saved',()=>{
  assert.equal(write({setItem(){throw Error('quota');}},'data:image/png;base64,AA=='),false);
});
