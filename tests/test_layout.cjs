const assert=require('node:assert/strict');
const {test}=require('node:test');
const {readFileSync}=require('node:fs');
const {runInNewContext}=require('node:vm');
const layout=require('../web/js/layout.js');
const {DEFAULTS,maxWidth,isOverlay,dragStep,keyWidth,parsePrefs,serializePrefs,captureAnchor,anchorTop,readingTop,FeedAnchor,createSidebar,combatView,parseView,centerMap,unreadCount}=layout;

test('sidebar max leaves the minimum chat width and never drops below min',()=>{
  assert.equal(maxWidth(1366),400);
  assert.equal(maxWidth(760),340);// 760 - 420 chat
  assert.equal(maxWidth(500),DEFAULTS.min);
});

test('narrow windows switch to overlay below min sidebar plus min chat',()=>{
  assert.equal(isOverlay(640),false);
  assert.equal(isOverlay(639),true);
  assert.equal(isOverlay(683),false);// Half of a 1366 px laptop screen stays inline.
});

test('dragging holds at min, collapses past the travel threshold, and reopens only past min',()=>{
  const cfg={...DEFAULTS,max:400};
  assert.deepEqual(dragStep(300,cfg,false),{collapsed:false,width:300});
  assert.deepEqual(dragStep(900,cfg,false),{collapsed:false,width:400});
  // Resistance zone: hold at min.
  assert.deepEqual(dragStep(200,cfg,false),{collapsed:false,width:220});
  assert.deepEqual(dragStep(181,cfg,false),{collapsed:false,width:220});
  // Past min - travel: collapse.
  assert.equal(dragStep(179,cfg,false).collapsed,true);
  // Hysteresis: back in the resistance zone stays collapsed in the same gesture...
  assert.equal(dragStep(200,cfg,true).collapsed,true);
  assert.equal(dragStep(219,cfg,true).collapsed,true);
  // ...and reopens at min once the pointer passes the min line.
  assert.deepEqual(dragStep(220,cfg,true),{collapsed:false,width:220});
});

test('keyboard adjusts within bounds and never collapses',()=>{
  const cfg={...DEFAULTS,max:400};
  assert.equal(keyWidth('ArrowLeft',260,cfg),244);
  assert.equal(keyWidth('ArrowRight',260,cfg,true),308);
  assert.equal(keyWidth('ArrowLeft',225,cfg),220);
  assert.equal(keyWidth('Home',300,cfg),220);
  assert.equal(keyWidth('End',300,cfg),400);
  assert.equal(keyWidth('Enter',300,cfg),null);
});

test('preferences parse defensively and round-trip',()=>{
  assert.deepEqual(parsePrefs(null),{width:260,collapsed:false});
  assert.deepEqual(parsePrefs('not json'),{width:260,collapsed:false});
  assert.deepEqual(parsePrefs('{"width":0,"collapsed":true}'),{width:260,collapsed:true});
  assert.deepEqual(parsePrefs(serializePrefs({width:333.4,collapsed:true})),{width:333,collapsed:true});
});

/* Minimal fake DOM. Rects are computed from a layout function so tests can
   simulate reflow by changing what it returns. */
class FakeClassList{
  constructor(){this.set=new Set();}
  add(...names){names.forEach(n=>this.set.add(n));}
  remove(...names){names.forEach(n=>this.set.delete(n));}
  toggle(name,on){if(on===undefined)on=!this.set.has(name);if(on)this.set.add(name);else this.set.delete(name);return on;}
  contains(name){return this.set.has(name);}
}
class FakeElement{
  constructor({id='',rect=()=>({top:0,bottom:0,left:0,right:0}),children=[],blocks=[]}={}){
    this.id=id;this.rect=rect;this.children=children;this.blocks=blocks;this.attributes={};this.listeners={};
    this.classList=new FakeClassList();this.style={props:{},setProperty:(k,v)=>{this.style.props[k]=v;}};
    this.clientWidth=800;this.scrollTop=0;this.scrollHeight=5000;this.inert=false;this.title='';
  }
  getBoundingClientRect(){return this.rect();}
  setAttribute(k,v){this.attributes[k]=String(v);}
  removeAttribute(k){delete this.attributes[k];}
  getAttribute(k){return this.attributes[k];}
  addEventListener(type,fn){(this.listeners[type]||=[]).push(fn);}
  dispatch(type,event={}){for(const fn of this.listeners[type]||[])fn({preventDefault(){},button:0,pointerId:1,...event});}
  contains(other){return other===this||this.children.includes(other);}
  focus(){this.ownerDoc&&(this.ownerDoc.activeElement=this);}
  setPointerCapture(){}
}

test('docked chat swaps sides, remembers its width and side, and resizes toward the map',()=>{
  const key='tableforge-map-layout';
  const windowBox={x:80,y:30,width:600,height:400};
  let saved=JSON.stringify({chatWidth:400,window:windowBox});
  const storage={getItem:k=>k===key?saved:null,setItem:(k,v)=>{assert.equal(k,key);saved=v;}};
  const mount=()=>{
    const win=new FakeElement();
    runInNewContext(readFileSync(require.resolve('../web/js/layout.js'),'utf8'),{window:win});
    const workarea=new FakeElement(),chat=new FakeElement(),divider=new FakeElement();
    workarea.clientWidth=1400;divider.offsetWidth=12;
    Object.defineProperty(chat,'offsetWidth',{get:()=>parseInt(workarea.style.props['--split-chat-width'])});
    const api=win.TableForgeLayout.createMapLayout({workarea,chat,divider,storage,
      composer:new FakeElement(),panel:new FakeElement(),title:new FakeElement(),corner:new FakeElement(),
      sidebarWidth:()=>260,beforeChatResize:()=>{},preserveMapCenter:change=>change()});
    const drag=dx=>{
      divider.dispatch('pointerdown',{clientX:500,clientY:0});
      win.dispatch('pointermove',{clientX:500+dx,clientY:0});
      win.dispatch('pointerup',{clientX:500+dx,clientY:0});
    };
    return {api,workarea,chat,divider,drag};
  };
  let view=mount();
  assert.equal(view.workarea.classList.contains('chat-on-left'),false);
  view.drag(-40);
  assert.equal(view.chat.offsetWidth,440);
  view.divider.dispatch('keydown',{key:'ArrowRight'});
  assert.equal(view.chat.offsetWidth,424);

  view.api.swapSides();
  assert.equal(view.workarea.classList.contains('chat-on-left'),true);
  assert.deepEqual(JSON.parse(saved),{chatWidth:424,chatOnLeft:true,window:windowBox});
  view=mount();
  assert.equal(view.workarea.classList.contains('chat-on-left'),true);
  view.drag(40);
  assert.equal(view.chat.offsetWidth,464);
  view.divider.dispatch('keydown',{key:'ArrowRight'});
  assert.equal(view.chat.offsetWidth,480);
  view.api.swapSides();
  assert.equal(view.workarea.classList.contains('chat-on-left'),false);
  assert.deepEqual(JSON.parse(saved),{chatWidth:480,chatOnLeft:false,window:windowBox});
});

// A feed of rows; each row has paragraph blocks of a given height. Text
// reflow is simulated by changing the per-line height factor.
function fakeFeed(rowSpecs){
  const feed=new FakeElement();feed.scrollTop=0;
  let factor=1;
  const positions=()=>{
    let y=0;const out=[];
    for(const spec of rowSpecs){
      const start=y;const blocks=[];y+=20;// row header
      for(const lines of spec.blocks){blocks.push({top:y,height:lines*20*factor});y+=lines*20*factor+10;}
      out.push({start,end:y,blocks});
    }
    return out;
  };
  const rows=rowSpecs.map((spec,r)=>{
    const row=new FakeElement({id:spec.id,rect:()=>{const p=positions()[r];return {top:p.start-feed.scrollTop,bottom:p.end-feed.scrollTop};}});
    row.blocks=spec.blocks.map((_,b)=>new FakeElement({rect:()=>{const p=positions()[r].blocks[b];return {top:p.top-feed.scrollTop,bottom:p.top+p.height-feed.scrollTop};}}));
    row.querySelectorAll=()=>row.blocks;
    return row;
  });
  feed.rect=()=>({top:0,bottom:600});
  feed.querySelectorAll=()=>rows;
  feed.querySelector=selector=>rows.find(row=>selector.includes(`"${row.id}"`))||null;
  return {feed,rows,setFactor:f=>{factor=f;}};
}

test('anchor keeps the paragraph being read at the same offset after reflow',()=>{
  const {feed,rows,setFactor}=fakeFeed([
    {id:'message-1',blocks:[3,3]},
    {id:'message-2',blocks:[10,10,10]},// A reply taller than the viewport.
    {id:'event-7',blocks:[]},
    {id:'message-3',blocks:[2]},
  ]);
  feed.scrollTop=380;// Mid-way through message-2.
  const anchor=captureAnchor(feed,false);
  assert.equal(anchor.rowId,'message-2');
  assert.equal(anchor.index,1);// First paragraph at or below the top edge, not the row.
  const before=rows[1].blocks[1].getBoundingClientRect().top;
  setFactor(1.6);// Narrower column: text wraps onto more lines.
  feed.scrollTop=anchorTop(feed,anchor);
  assert.ok(Math.abs(rows[1].blocks[1].getBoundingClientRect().top-before)<1e-9);
});

test('combat-event rows anchor by the row itself',()=>{
  const {feed,rows,setFactor}=fakeFeed([
    {id:'message-1',blocks:[5]},
    {id:'event-7',blocks:[]},
    {id:'message-2',blocks:[5]},
  ]);
  feed.scrollTop=rows[1].getBoundingClientRect().top;// event row starts at the top edge
  const anchor=captureAnchor(feed,false);
  assert.equal(anchor.rowId,'event-7');
  assert.equal(anchor.index,-1);
  const before=rows[1].getBoundingClientRect().top;
  setFactor(2);
  feed.scrollTop=anchorTop(feed,anchor);
  assert.ok(Math.abs(rows[1].getBoundingClientRect().top-before)<1e-9);
});

test('following the latest message pins to the bottom; missing rows fall back',()=>{
  const {feed}=fakeFeed([{id:'message-1',blocks:[3]},{id:'message-2',blocks:[3]}]);
  assert.deepEqual(captureAnchor(feed,true),{pinned:true});
  assert.equal(anchorTop(feed,{pinned:true}),feed.scrollHeight);
  const fallback=anchorTop(feed,{pinned:false,rowId:'message-gone',index:0,offset:0,fallbacks:[{rowId:'message-2',offset:10}]});
  assert.equal(typeof fallback,'number');
  assert.equal(anchorTop(feed,{pinned:false,rowId:'message-gone',index:0,offset:0,fallbacks:[]}),null);
});

test('FeedAnchor ignores its own restoration scroll and pauses capture while a width change is pending',()=>{
  const {feed,setFactor}=fakeFeed([{id:'message-1',blocks:[10,10,10]},{id:'message-2',blocks:[10]}]);
  const frames=[];let clock=0;
  const anchor=new FeedAnchor({feed,isFollowing:()=>false,raf:fn=>frames.push(fn),now:()=>clock});
  feed.scrollTop=250;
  anchor.prepare();// Before a controlled width change: captures a fresh anchor.
  const captured=anchor.anchor;
  assert.equal(anchor.pending,true);
  // Reflow-driven scroll while pending must not overwrite the anchor.
  feed.scrollTop=400;assert.equal(anchor.handleScroll(),false);
  frames.splice(0).forEach(fn=>fn());// capture frame skipped while pending
  assert.equal(anchor.anchor,captured);
  // The observer restores after reflow; the resulting scroll event is ours.
  setFactor(1.5);feed.clientWidth=600;anchor.resized();
  assert.equal(anchor.pending,false);
  assert.equal(anchor.handleScroll(),true);
  // A later user scroll is treated normally and refreshes the anchor.
  feed.scrollTop+=40;assert.equal(anchor.handleScroll(),false);
});

function fakeSidebarDom(viewport=1366){
  const doc={activeElement:null,documentElement:{clientWidth:viewport},body:new FakeElement(),listeners:{},
    addEventListener(type,fn){(this.listeners[type]||=[]).push(fn);},querySelector:()=>null};
  const queue=[];let ids=0;
  const win={innerWidth:viewport,listeners:{},addEventListener(type,fn){(this.listeners[type]||=[]).push(fn);},
    requestAnimationFrame:fn=>{queue.push(fn);return ++ids;},cancelAnimationFrame(){},
    flush(){while(queue.length)queue.shift()();}};
  const workarea=new FakeElement({rect:()=>({left:0,top:58})});workarea.clientWidth=viewport;
  const focusable=new FakeElement();
  const sidebar=new FakeElement({children:[focusable]});
  const toggle=new FakeElement(),divider=new FakeElement();
  for(const el of [focusable,sidebar,toggle,divider])el.ownerDoc=doc;
  const store=new Map();
  const storage={getItem:k=>store.has(k)?store.get(k):null,setItem:(k,v)=>store.set(k,v)};
  const calls={before:0};
  const make=()=>createSidebar({workarea,sidebar,toggle,divider,storage,beforeWidthChange:()=>calls.before++,win,doc});
  return {flush:()=>win.flush(),doc,win,workarea,sidebar,toggle,divider,focusable,store,storage,calls,make,
    setViewport(w){doc.documentElement.clientWidth=w;win.innerWidth=w;workarea.clientWidth=w;}};
}
const prefsOf=dom=>JSON.parse(dom.store.get('tableforge-sidebar'));

test('toggle hides and restores the last expanded width without saving zero',()=>{
  const dom=fakeSidebarDom();const api=dom.make();
  assert.equal(dom.workarea.style.props['--sidebar-w'],'260px');
  assert.equal(dom.toggle.attributes['aria-expanded'],'true');
  dom.doc.activeElement=dom.focusable;
  dom.toggle.dispatch('click');
  assert.equal(api.width(),0);
  assert.equal(dom.sidebar.inert,true);
  assert.equal(dom.toggle.attributes['aria-label'],'Show sidebar');
  assert.equal(dom.doc.activeElement,dom.toggle);// Focus leaves the hidden sidebar.
  assert.deepEqual(prefsOf(dom),{width:260,collapsed:true});
  dom.toggle.dispatch('click');
  assert.equal(api.width(),260);
  assert.equal(dom.toggle.title,'Hide sidebar');
  assert.ok(dom.calls.before>=2);// Reading anchor captured before each change.
});

test('drag-to-collapse keeps the pre-drag width; resistance release stays at min',()=>{
  const dom=fakeSidebarDom();const api=dom.make();
  dom.divider.dispatch('pointerdown',{clientX:260});
  dom.divider.dispatch('pointermove',{clientX:320});dom.flush();
  assert.equal(api.width(),320);
  dom.divider.dispatch('pointermove',{clientX:150});dom.flush();// Past min - travel: collapses live.
  assert.equal(api.width(),0);
  dom.divider.dispatch('pointermove',{clientX:205});dom.flush();// Back in resistance zone: stays collapsed.
  assert.equal(api.width(),0);
  dom.divider.dispatch('pointerup',{clientX:170});
  assert.deepEqual(prefsOf(dom),{width:260,collapsed:true});
  dom.toggle.dispatch('click');
  assert.equal(api.width(),260);

  dom.divider.dispatch('pointerdown',{clientX:260});
  dom.divider.dispatch('pointerup',{clientX:200});// Resistance zone release.
  assert.equal(api.width(),220);
  assert.deepEqual(prefsOf(dom),{width:220,collapsed:false});
});

test('cancelled drags revert; keyboard adjusts and saves',()=>{
  const dom=fakeSidebarDom();const api=dom.make();
  dom.divider.dispatch('pointerdown',{clientX:260});
  dom.divider.dispatch('pointermove',{clientX:350});dom.flush();
  dom.divider.dispatch('pointercancel',{});
  assert.equal(api.width(),260);
  dom.divider.dispatch('keydown',{key:'ArrowRight',shiftKey:false});
  assert.equal(api.width(),276);
  assert.equal(prefsOf(dom).width,276);
  assert.equal(dom.divider.attributes['aria-valuenow'],'276');
});

test('window resizing clamps for display without overwriting the remembered width',()=>{
  const dom=fakeSidebarDom();
  dom.store.set('tableforge-sidebar',JSON.stringify({width:400,collapsed:false}));
  const api=dom.make();
  assert.equal(api.width(),400);
  dom.setViewport(700);dom.win.listeners.resize.forEach(fn=>fn());dom.flush();
  assert.equal(api.width(),280);// 700 - 420 chat
  assert.equal(dom.store.get('tableforge-sidebar'),JSON.stringify({width:400,collapsed:false}));
  dom.setViewport(1366);dom.win.listeners.resize.forEach(fn=>fn());dom.flush();
  assert.equal(api.width(),400);
});

test('overlay mode starts closed, opens without taking layout space, and never writes preferences',()=>{
  const dom=fakeSidebarDom(600);const api=dom.make();
  assert.equal(api.isOverlay(),true);
  assert.equal(dom.workarea.classList.contains('sidebar-collapsed'),true);
  assert.equal(dom.sidebar.inert,true);
  dom.toggle.dispatch('click');
  assert.equal(dom.workarea.classList.contains('sidebar-collapsed'),false);
  assert.equal(api.width(),0);
  dom.doc.listeners.keydown.forEach(fn=>fn({key:'Escape',defaultPrevented:false}));
  assert.equal(dom.workarea.classList.contains('sidebar-collapsed'),true);
  assert.equal(dom.store.has('tableforge-sidebar'),false);
  dom.setViewport(1366);dom.win.listeners.resize.forEach(fn=>fn());dom.flush();
  assert.equal(api.isOverlay(),false);
  assert.equal(api.width(),260);
});

test('a following browser gets the map when a fight starts and chat after the aftermath',()=>{
  let held=combatView(null,{encounter:null,follow:true});
  assert.equal(held.view,'chat');
  held=combatView(held,{encounter:'fight-1',follow:true});
  assert.equal(held.view,'map');
  // Reporting, takeover and a retry are all the same unfinished fight.
  assert.equal(combatView(held,{encounter:'fight-1',follow:true}),held);
  held=combatView(held,{encounter:null,follow:true});
  assert.equal(held.view,'chat');
});

test('a view chosen by hand holds until the next fight starts or ends',()=>{
  const chosen={encounter:'fight-1',view:'chat'};
  assert.equal(combatView(chosen,{encounter:'fight-1',follow:true}),chosen);
  assert.equal(combatView(parseView(JSON.stringify(chosen)),{encounter:'fight-1',follow:true}).view,'chat','kept across a refresh');
  assert.equal(combatView(chosen,{encounter:'fight-2',follow:true}).view,'map','a new fight, even if the gap was missed');
  const peaceful={encounter:null,view:'map'};
  assert.equal(combatView(peaceful,{encounter:null,follow:true}),peaceful);
  assert.equal(combatView(peaceful,{encounter:'fight-1',follow:true}).view,'map');
  assert.equal(combatView({encounter:'fight-1',view:'map'},{encounter:null,follow:true}).view,'chat');
});

test('a fight starting leaves the view alone unless the browser follows combat',()=>{
  assert.equal(combatView(null,{encounter:'fight-1',follow:true}).view,'map');
  assert.equal(combatView(null,{encounter:'fight-1',follow:false}).view,'chat');
  assert.deepEqual(combatView({encounter:null,view:'chat'},{encounter:'fight-1',follow:false}),{encounter:'fight-1',view:'chat'});
  assert.deepEqual(combatView({encounter:null,view:'map',chosen:true},{encounter:'fight-1',follow:false}),{encounter:'fight-1',view:'map',chosen:true});
});

test('the aftermath returns to chat even without following combat',()=>{
  assert.deepEqual(combatView({encounter:'fight-1',view:'map',chosen:true},{encounter:null,follow:false}),{encounter:null,view:'chat'});
});

test('a floating map is restored on refresh, stays floating at initiative, and closes after combat',()=>{
  const saved=parseView('{"view":"map","encounter":null,"chosen":true,"floating":true}');
  assert.deepEqual(saved,{view:'map',encounter:null,chosen:true,floating:true});
  const combat=combatView(saved,{encounter:'fight-1',follow:true});
  assert.deepEqual(combat,{...saved,encounter:'fight-1'});
  assert.deepEqual(combatView(combat,{encounter:null,follow:true}),{view:'chat',encounter:null});
  assert.deepEqual(parseView('{"view":"chat","encounter":null,"floating":true}'),{view:'chat',encounter:null});
});

test('stored views that cannot be trusted are ignored',()=>{
  for(const raw of [null,'','nonsense','{}','{"view":"dice","encounter":null}','{"view":"map","encounter":7}'])assert.equal(parseView(raw),null);
});

test('the map view waits for a map to show',()=>{
  assert.deepEqual(centerMap({view:'map',shared:'a',revealed:null}),{active:true,blocked:false});
  assert.deepEqual(centerMap({view:'map',shared:null,revealed:2}),{active:true,blocked:false},'the picker takes the center');
  assert.deepEqual(centerMap({view:'map',shared:null,revealed:null}),{active:false,blocked:false},'not known yet');
  assert.deepEqual(centerMap({view:'map',shared:null,revealed:0}),{active:false,blocked:true});
  assert.deepEqual(centerMap({view:'chat',shared:'a',revealed:2}),{active:false,blocked:false});
  // Chosen by hand, it opens with no map so the turn order stays reachable.
  assert.deepEqual(centerMap({view:'map',chosen:true,shared:null,revealed:0}),{active:true,blocked:false});
  assert.deepEqual(centerMap({view:'chat',chosen:true,shared:null,revealed:0}),{active:false,blocked:false});
  assert.equal(parseView('{"view":"map","encounter":"f","chosen":true}').chosen,true,'kept across a refresh');
});

test('unread counts only newer messages from others',()=>{
  const messages=[{id:1,player_id:null},{id:2,player_id:'me'},{id:3,player_id:'you'},{id:4,player_id:null}];
  assert.equal(unreadCount(messages,1,'me'),2);
  assert.equal(unreadCount(messages,4,'me'),0);
});

test('choosing an item can put away the floating sidebar, and never the docked one',()=>{
  const dom=fakeSidebarDom();const api=dom.make();
  api.dismiss();
  assert.equal(dom.toggle.attributes['aria-expanded'],'true');
  dom.setViewport(500);dom.win.listeners.resize.forEach(fn=>fn());dom.flush();
  dom.toggle.dispatch('click');
  assert.equal(dom.toggle.attributes['aria-expanded'],'true');
  api.dismiss();
  assert.equal(dom.toggle.attributes['aria-expanded'],'false');
});

test('a growing reply is followed until its first line reaches the top, then held',()=>{
  const view={rowTop:1000,clientHeight:500};
  // Still fits: follow to the bottom.
  assert.equal(readingTop({...view,before:700,scrollHeight:1300}),800);
  // Overflows: hold with the reply's first line at the top.
  assert.equal(readingTop({...view,before:800,scrollHeight:1900}),988);
  assert.equal(readingTop({...view,before:988,scrollHeight:2600}),988);
  // A reader who scrolled past the first line keeps following the bottom.
  assert.equal(readingTop({...view,before:1400,scrollHeight:2600}),2100);
  // Short feeds never scroll below zero.
  assert.equal(readingTop({rowTop:5,before:0,scrollHeight:300,clientHeight:500}),0);
});


test('occasional Pilot controls surface on chapter and adventure suggestions while More Controls stays closed',()=>{
  const source=readFileSync(require.resolve('../web/js/app.js'),'utf8');
  const html=readFileSync(require.resolve('../web/index.html'),'utf8');
  assert.match(html,/<details class="sidebar-section" id="pilotMoreControls">/);
  const names=['pilotPanel','pilotMoreControls','chapterSuggestion','chapterAccept','chapterDismiss','endChapter','adventureGoal','wrapUpAdventure','clearTravelPlan','campaignHandoff'];
  const nodes=Object.fromEntries(names.map(name=>[name,{dataset:{},classList:{toggle(key,value){this[key]=value;}},insertBefore(child){child.parentElement=this;},append(child){child.parentElement=this;}}]));
  const more=nodes.pilotMoreControls,panel=nodes.pilotPanel;
  nodes.endChapter.parentElement=nodes.wrapUpAdventure.parentElement=more;
  const part=(start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));
  const render=runInNewContext(part('  const pendingEnding=s=>{','  const wrapUpAdventure=')+part('  const adventureGoalMet=s=>{','  const toggleAdventureGoal=')+part('  function renderChapterControls(s,blocked){','  // Remember only the decision')+'\nrenderChapterControls',{$:name=>nodes[name],state:{identity:'player'},esc:x=>x,chapterName:c=>c.title,handoffStatus:()=>null});
  const state={save:{id:'s'},messages:[{kind:'ai'}],chapters:[{number:1,title:'Chapter 1'}],events:[]};
  render(state,false);assert.equal(nodes.endChapter.parentElement,more);assert.equal(nodes.wrapUpAdventure.parentElement,more);
  state.chapterSuggestion={number:2,title:'Chapter 2'};render(state,false);
  assert.equal(nodes.endChapter.parentElement,panel);assert.equal(nodes.chapterSuggestion.classList.hidden,false);
  state.chapterSuggestion=null;render(state,false);assert.equal(nodes.endChapter.parentElement,more);
  state.events=[{kind:'adventure_goal_met'}];render(state,false);assert.equal(nodes.wrapUpAdventure.parentElement,panel);
  state.events.push({kind:'adventure_goal_cleared'});render(state,false);assert.equal(nodes.wrapUpAdventure.parentElement,more);
  state.events=[{kind:'adventure_end_suggested',body:'{}'}];render(state,false);assert.equal(nodes.wrapUpAdventure.parentElement,panel);
  state.events.push({kind:'adventure_wrapup'});render(state,false);assert.equal(nodes.wrapUpAdventure.parentElement,more);assert.equal(nodes.campaignHandoff.classList.hidden,false);
});

test('campaign handoff reopens the same in-flight preparation and retains draft edits',async()=>{
  const source=readFileSync(require.resolve('../web/js/app.js'),'utf8');
  const start=source.indexOf('  const handoffPreparations=new Map();');
  const end=source.indexOf("  $('campaignHandoff').onclick",start);
  const calls=[];
  const prepare=runInNewContext(source.slice(start,end)+'\npreparedCampaignHandoff',{
    request:(path,body)=>new Promise((resolve,reject)=>calls.push({path,body,resolve,reject}))
  });
  const first=prepare('save',1,'pilot');
  const reopened=prepare('save',1,'pilot');
  assert.equal(reopened,first);
  assert.equal(calls.length,1);
  const draft={log:{summary:'Original'}};
  calls[0].resolve(draft);
  assert.equal(await reopened,draft);
  draft.log.summary='Reviewed edit';
  assert.equal((await prepare('save',1,'pilot')).log.summary,'Reviewed edit');
  assert.equal(calls.length,1);

  const next=prepare('save',2,'pilot');
  calls[1].reject(new Error('Provider failed'));
  await assert.rejects(next,/Provider failed/);
  const retry=prepare('save',2,'pilot');
  assert.equal(calls.length,3);
  calls[2].resolve({log:{summary:'New wrap'}});
  assert.equal((await retry).log.summary,'New wrap');
});

test('protected modals ignore backdrop clicks and retain explicit close controls',()=>{
  const source=readFileSync(require.resolve('../web/js/app.js'),'utf8');
  const start=source.indexOf('  const modal=(html');
  const end=source.indexOf('  // Editing or deleting',start);
  let overlay,button,closed=0;
  const root={set innerHTML(_){overlay={};button={};},querySelector:()=>overlay,
    querySelectorAll:()=>[button],replaceChildren:()=>{closed++;}};
  const modal=runInNewContext(source.slice(start,end)+'\nmodal',{$:()=>root,stopTableVoicePreview:()=>{}});
  const backdrop={target:{classList:{contains:name=>name==='overlay'}}};
  modal('ordinary');
  overlay.onclick(backdrop);
  assert.equal(closed,1);
  modal('handoff','',{closeOnBackdrop:false});
  overlay.onclick?.(backdrop);
  assert.equal(closed,1);
  button.onclick();
  assert.equal(closed,2);
  assert.match(source,/const handoffModal=\(html,size=''\)=>modal\(html,size,\{closeOnBackdrop:false\}\)/);
});
