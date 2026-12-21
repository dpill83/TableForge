const {test}=require('node:test');
const assert=require('node:assert/strict');
const {MapLink,newerMap,initials,symbolText,markerPixels,fitView,toImage,toStage,zoomAt,pinchView,TableMapView}=require('../web/js/table-map.js');

const close=(actual,expected)=>assert.ok(Math.abs(actual-expected)<1e-9,`${actual} != ${expected}`);

test('fit centers the whole map inside the panel',()=>{
  const view=fitView(800,400,1000,1000);
  close(view.scale,0.38);
  close(view.x,(800-380)/2);close(view.y,(400-380)/2);
  assert.deepEqual(fitView(0,400,1000,1000),{scale:1,x:0,y:0});
});

test('token coordinates are the same at any pan or zoom',()=>{
  const point={x:0.3,y:0.8};
  for(const view of [{scale:1,x:0,y:0},{scale:0.25,x:-40,y:90},{scale:3.5,x:-1200,y:-600}]){
    const stage=toStage(view,640,480,point),back=toImage(view,640,480,stage.x,stage.y);
    close(back.x,point.x);close(back.y,point.y);
  }
});

test('a token can be parked beside the map but not lost far from it',()=>{
  const view={scale:1,x:10,y:10};
  assert.deepEqual(toImage(view,100,100,0,125),{x:-0.1,y:1.15});
  assert.deepEqual(toImage(view,100,100,-50,500),{x:-0.25,y:1.25});
});

test('a token shows its icon, its characters, or the first letter of its label',()=>{
  assert.equal(symbolText({symbol:'icon:skull',label:'Goblin'}),'☠');
  assert.equal(symbolText({symbol:'G2',label:'Goblin'}),'G2');
  assert.equal(symbolText({symbol:'',label:'goblin'}),'G');
  assert.equal(symbolText({symbol:'',label:'Goblin 12'}),'G12');
  assert.equal(symbolText({symbol:'',label:''}),'');
});

test('a character without a portrait shows initials',()=>{
  assert.equal(initials('george'),'G');
  assert.equal(initials('  Mad  Dog McGraw '),'MD');
  assert.equal(initials(''),'?');
});

test('tokens scale with the map but stay big enough to grab',()=>{
  close(markerPixels({scale:2},1000,0.04,2),160);
  assert.equal(markerPixels({scale:0.01},1000,0.04,1),14);
});

test('zooming keeps the spot under the cursor in place and respects limits',()=>{
  const view={scale:1,x:20,y:30},image=toImage(view,1000,1000,300,200);
  const zoomed=zoomAt(view,300,200,2,0.5,4);
  close(zoomed.scale,2);
  const after=toImage(zoomed,1000,1000,300,200);
  close(after.x,image.x);close(after.y,image.y);
  close(zoomAt(view,0,0,100,0.5,4).scale,4);
  close(zoomAt(view,0,0,0.01,0.5,4).scale,0.5);
});

test('pinching keeps the map point between the fingers under them as they move',()=>{
  // Midpoint moves 100 -> 150 while the fingers spread to double the distance.
  const view=pinchView({scale:1,x:0,y:0},{x:100,y:100,distance:50},{x:150,y:150,distance:100},0.5,4);
  close(view.scale,2);close(view.x,-50);close(view.y,-50);
  const under=toStage(view,1000,1000,{x:0.1,y:0.1});
  close(under.x,150);close(under.y,150);
  // At the zoom limit the point still follows the fingers.
  const capped=pinchView({scale:4,x:0,y:0},{x:100,y:100,distance:50},{x:120,y:90,distance:100},0.5,4);
  close(capped.scale,4);close(capped.x,20);close(capped.y,-10);
});

test('an older revision never replaces a newer one from the same server run',()=>{
  const held={epoch:100,revision:5};
  assert.equal(newerMap(held,{epoch:100,revision:4}),held);
  assert.equal(newerMap(held,{epoch:100,revision:6}).revision,6);
  assert.equal(newerMap(null,held),held);
  // A restart or restore starts a higher epoch, where revisions can go backwards.
  assert.equal(newerMap(held,{epoch:200,revision:1}).revision,1);
});

test('a late reply from before a restore cannot undo the restored map',()=>{
  const before={epoch:100,revision:9},restored=newerMap(before,{epoch:200,revision:3},true);
  assert.equal(newerMap(restored,{epoch:100,revision:10}),restored);
});

test('the live stream is believed even if the server clock went backwards',()=>{
  const held={epoch:200,revision:5},restarted={epoch:100,revision:5};
  assert.equal(newerMap(held,restarted),held);
  assert.equal(newerMap(held,restarted,true),restarted);
});

const linkHarness=()=>{
  const log={sources:[],states:[],live:[],gone:[],fetches:0,time:0,fetchError:null};
  log.link=new MapLink({
    openStream:saveId=>{const source={saveId,readyState:0,closed:false,close(){this.closed=true;}};log.sources.push(source);return source;},
    fetchState:async()=>{log.fetches++;if(log.fetchError)throw log.fetchError;return {revision:log.fetches};},
    onState:(saveId,state,live=false)=>{log.states.push([saveId,state.revision]);log.live.push(live);},
    onGone:saveId=>log.gone.push(saveId),now:()=>log.time,retryMs:100});
  return log;
};
const send=(source,state)=>source.onmessage({data:JSON.stringify(state)});

test('polling covers a stream until it delivers, and again when it drops',async()=>{
  const log=linkHarness();log.link.watch('s1');
  await log.link.tick();
  assert.deepEqual(log.states,[['s1',1]]);
  send(log.sources[0],{revision:7});
  await log.link.tick();
  assert.equal(log.fetches,1);
  assert.deepEqual(log.live,[false,true],'only the stream counts as live');
  log.sources[0].onerror();
  await log.link.tick();
  assert.equal(log.fetches,2);
  assert.equal(log.sources.length,1,'the browser reconnects a dropped stream itself');
});

test('a refused stream is retried later',async()=>{
  const log=linkHarness();log.link.watch('s1');
  log.sources[0].readyState=2;log.sources[0].onerror();
  await log.link.tick();
  assert.equal(log.sources.length,1);
  log.time=100;await log.link.tick();
  assert.equal(log.sources.length,2);
});

test('leaving the map closes the stream and ignores anything late',()=>{
  const log=linkHarness();log.link.watch('s1');log.link.watch('s1');log.link.watch(null);
  assert.equal(log.sources.length,1);
  assert.ok(log.sources[0].closed);
  send(log.sources[0],{revision:3});
  assert.deepEqual(log.states,[]);
});

test('a deleted save stops the link',async()=>{
  const log=linkHarness();log.link.watch('s1');
  send(log.sources[0],null);
  assert.deepEqual(log.gone,['s1']);
  log.fetchError=Object.assign(Error('gone'),{code:'save_unavailable'});
  log.link.watch('s2');await log.link.tick();
  assert.deepEqual(log.gone,['s1','s2']);
});

test('Delete removes and Ctrl+Z undoes, but never while typing',()=>{
  const {keyCommand}=require('../web/js/table-map.js');
  const field={closest:selector=>selector.includes('input')?{}:null},button={closest:()=>null};
  const press=(key,extra={})=>keyCommand({key,target:button,...extra});
  assert.equal(press('Delete'),'remove');
  assert.equal(press('Backspace'),'remove');
  assert.equal(press('z',{ctrlKey:true}),'undo');
  assert.equal(press('z',{metaKey:true}),'undo');
  assert.equal(press('z'),null);
  assert.equal(press('Z',{ctrlKey:true,shiftKey:true}),null,'redo is not offered');
  assert.equal(press('Delete',{ctrlKey:true}),null);
  assert.equal(press('Delete',{repeat:true}),null,'holding the key removes once');
  assert.equal(press('Delete',{target:field}),null);
  assert.equal(press('z',{ctrlKey:true,target:field}),null);
  assert.equal(press('Backspace',{target:{isContentEditable:true}}),null);
});

test('pressing a token hands it the keyboard, and a press elsewhere takes it back',()=>{
  const page={activeElement:null};
  const token=id=>{
    const element={ownerDocument:page,classList:{add(){},remove(){}},contains:target=>target===element,
      focus(){page.activeElement=element;},blur(){page.activeElement=null;}};
    return {id,element,position:{x:0.5,y:0.5},locked:false};
  };
  const goblin=token('goblin'),door={...token('door'),locked:true},party={...token('party'),position:null};
  const view=Object.assign(Object.create(TableMapView.prototype),{party,items:new Map([['goblin',goblin],['door',door]]),
    pointers:new Map(),drawing:false,selected:null,stage:{setPointerCapture(){}},
    ready:()=>true,local:event=>event.at,select(id){this.selected=id;},onMove(){assert.fail('a click is no move');}});
  const press=(target,pointerType='mouse')=>{
    const event={pointerId:1,button:0,pointerType,target,at:{x:1,y:1},preventDefault(){}};
    view.pointerDown(event);view.pointerUp({...event,type:'pointerup'});
  };
  press(goblin.element);
  assert.deepEqual([view.selected,page.activeElement],['goblin',goblin.element]);
  // Empty map: nothing selected, and the arrows no longer reach the token.
  press({});
  assert.deepEqual([view.selected,page.activeElement],[null,null]);
  // A locked token and a first touch select by tapping, and get the keyboard too.
  press(door.element);
  assert.equal(page.activeElement,door.element);
  press(goblin.element,'touch');
  assert.equal(page.activeElement,goblin.element);
  // Something else holding the keyboard keeps it.
  const field={};page.activeElement=field;press({});
  assert.equal(page.activeElement,field);
});

test('starting a drawing hands keyboard focus from the tool button to the map stage',()=>{
  const toolButton={},page={activeElement:toolButton};
  const stage={
    setPointerCapture(){},
    focus(options){assert.deepEqual(options,{preventScroll:true});page.activeElement=this;},
  };
  const at={x:0.5,y:0.5};
  const view=Object.assign(Object.create(TableMapView.prototype),{
    stage,drawing:true,pointers:new Map(),ready:()=>true,local:()=>at,pointAt:point=>point,
    onSketch(){assert.equal(page.activeElement,stage);},
  });
  view.pointerDown({pointerId:1,button:0,preventDefault(){}});
  assert.equal(page.activeElement,stage);
  assert.deepEqual(view.sketch,{from:at,to:at});
});

test('an attached area outline selects its handle and can still be used to pan the map',()=>{
  const area={id:'area'},token={id:'dragon',position:{x:0.5,y:0.5},element:{classList:{add(){},remove(){}}}};
  const outline={closest:()=>({dataset:{mapArea:'area'}})};
  const focused=[],moves=[],pans=[];
  const view=Object.assign(Object.create(TableMapView.prototype),{items:new Map([['area',area],['dragon',token]]),
    pointers:new Map(),stage:{setPointerCapture(){}},view:{x:0,y:0},ready:()=>true,local:event=>event.at,
    hit:target=>target===token.element?token:null,select(id){this.selected=id;},hold(item){focused.push(item.id);},
    onMove(...args){moves.push(args);},setView(next){pans.push(next);}});
  const event=(target,at={x:10,y:10})=>({pointerId:1,button:0,pointerType:'mouse',target,at,preventDefault(){}});
  view.pointerDown(event(token.element));
  assert.equal(view.drag.item,token);
  view.pointerUp({...event(token.element),type:'pointerup'});
  view.pointerDown(event(outline));
  assert.equal(view.selected,'dragon');
  view.pointerUp({...event(outline),type:'pointerup'});
  assert.equal(view.selected,'area');
  assert.deepEqual(focused,['dragon','area']);
  view.pointerDown(event(outline));
  view.pointerMove(event(outline,{x:25,y:20}));
  view.pointerUp({...event(outline),type:'pointerup'});
  assert.deepEqual(pans,[{x:15,y:10}]);
  assert.deepEqual(moves,[]);
});


test('map pointer coalesces movement and sends release after an in-flight update', async()=>{
  const {PointerSender}=require('../web/js/table-map.js');
  const sent=[];let release;
  const gate=new Promise(resolve=>release=resolve);
  const sender=new PointerSender({interval:0,send:async value=>{sent.push(value);if(sent.length===1)await gate;}});
  const point=x=>({saveId:'save',playerId:'player',assetId:'map',point:{x,y:.5}});
  sender.move(point(.1));sender.move(point(.2));sender.move(point(.3));sender.stop();
  assert.equal(sender.active,null);
  assert.equal(sent.length,1);
  release();await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(sent,[point(.1),{...point(.3),point:null}]);
});

test('a stationary held pointer sends heartbeats and stops after release', async()=>{
  const {PointerSender}=require('../web/js/table-map.js');
  const sent=[];let now=0;
  const sender=new PointerSender({now:()=>now,interval:0,heartbeat:350,send:async value=>{sent.push(value);}});
  const point={saveId:'save',playerId:'player',assetId:'map',point:{x:.25,y:.75}};
  sender.move(point);await new Promise(resolve=>setImmediate(resolve));
  now=349;sender.tick();assert.equal(sent.length,1);
  now=350;sender.tick();await new Promise(resolve=>setImmediate(resolve));assert.deepEqual(sent,[point,point]);
  sender.stop();await new Promise(resolve=>setImmediate(resolve));
  now=1000;sender.tick();assert.equal(sent.length,3);assert.equal(sent[2].point,null);
});


test('right-click on the real map handlers points, follows zoom and clears on release',()=>{
  const fs=require('node:fs'),vm=require('node:vm');
  const source=fs.readFileSync(require.resolve('../web/js/app.js'),'utf8');
  const start=source.indexOf('  // Pointer traffic has its own tiny stream');
  const end=source.indexOf('  // Follow the shared map only while it is on screen:',start);
  assert.ok(start>=0&&end>start);
  const stageEvents={},windowEvents={},documentEvents={},overlay={innerHTML:''};
  const stage={addEventListener:(name,handler)=>stageEvents[name]=handler,setPointerCapture(){}};
  const view={view:{scale:1,x:10,y:20},size:()=>({w:100,h:100}),ready:()=>true,
    local:event=>({x:event.clientX,y:event.clientY}),pointAt(point){return toImage(this.view,100,100,point.x,point.y);}};
  const state={identity:'one',save:{save:{id:'save'},players:[{id:'one',character:'George'},{id:'two',character:'Ethereal'}]}};
  const sent=[],sender={active:null,move(value){this.active=value;sent.push(value);},stop(){this.active=null;},tick(){}};
  let link;
  class FakeLink {constructor(options){this.options=options;link=this;}watch(){}tick(){}}
  const context=vm.createContext({state,mapUi:{assetShown:'map'},mapView:view,mapOpen:()=>true,
    pointerUi:{remote:[],received:0,scope:null,pointerId:null},pointerSender:sender,
    TableForgeMap:{...require('../web/js/table-map.js'),MapLink:FakeLink},request(){},esc:value=>value,
    $:id=>id==='mapStage'?stage:id==='mapPointers'?overlay:{classList:{contains:()=>true}},
    window:{addEventListener:(name,handler)=>windowEvents[name]=handler},
    document:{hidden:false,addEventListener:(name,handler)=>documentEvents[name]=handler},setInterval(){}});
  vm.runInContext(source.slice(start,end)+'\nthis.paint=paintMapPointers;',context);
  const event=(x,y,buttons=2,button=2)=>({pointerId:1,button,buttons,clientX:x,clientY:y,preventDefault(){}});
  stageEvents.pointerdown(event(30,50));
  assert.equal(sent[0].point.x,.2);assert.equal(sent[0].point.y,.3);
  assert.match(overlay.innerHTML,/translate\(30 50\)/);assert.match(overlay.innerHTML,/George/);
  windowEvents.pointermove(event(50,70));assert.equal(sent.at(-1).point.x,.4);
  view.view={scale:2,x:0,y:0};context.paint();assert.match(overlay.innerHTML,/translate\(80 100\)/);
  link.options.onState('save|one',[{playerId:'two',assetId:'map',point:{x:.5,y:.5},color:1,name:'Ethereal'}]);
  assert.match(overlay.innerHTML,/Ethereal/);
  windowEvents.pointerup(event(50,70,0));assert.equal(sender.active,null);
  assert.doesNotMatch(overlay.innerHTML,/George/);assert.match(overlay.innerHTML,/Ethereal/);
  stageEvents.pointerdown(event(25,25,1,0));assert.equal(sender.active,null);
});
