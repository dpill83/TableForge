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

test('a slow download cannot replace a newer saved portrait',async()=>{
  const storage=memory();
  let release;
  const first=remember(storage,'/old',()=>new Promise(resolve=>{release=resolve;}));
  await remember(storage,'/new',image('new'));
  release(await image('old')());
  assert.equal(await first,false);
  assert.equal(read(storage).source,'/new');
});

test('a full portrait and its framing are kept for the next adventure',async()=>{
  const storage=memory(),crop={x:0.5,y:0.25,zoom:2.5};
  await remember(storage,'/avatar',async url=>{
    assert.equal(url,'/whole-image');
    return image('full')();
  },{sourceUrl:'/whole-image',crop});
  assert.deepEqual(read(storage),{
    data:'data:image/webp;base64,'+Buffer.from('full').toString('base64'),source:'/avatar',crop
  });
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
