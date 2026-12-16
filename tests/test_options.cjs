const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs');
const vm=require('node:vm');
const TableForgeReadAloud=require('../web/js/read-aloud.js');
const source=fs.readFileSync(require.resolve('../web/js/app.js'),'utf8');
const section=(start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));

function client(pilot=false){
  const nodes={optionsGear:{},modalRoot:{replaceChildren(){clear();}}};
  const clear=()=>{for(const key of Object.keys(nodes))if(!['optionsGear','modalRoot'].includes(key))delete nodes[key];};
  let markup='',logOpened=0;
  const calls=[];
  const state={pilot,identity:'player',generating:false,updating:false,save:{
    save:{id:'save/id',name:'Our game'},sessions:[{number:3}],
    usage:{session:{totalTokens:4803210,inputTokens:4686000,outputTokens:117210,estimatedCostUsd:7.67},save:{totalTokens:34,inputTokens:20,outputTokens:14,estimatedCostUsd:null,unpricedRequests:2},pricingUrl:'https://example.com/rates',pricingAsOf:'today'},
    imageUsage:{session:{generated:16,unpricedRequests:7,knownEstimatedCostUsd:0.12},save:{generated:18,unpricedRequests:18,knownEstimatedCostUsd:0}},
  }};
  const context=vm.createContext({state,$:id=>nodes[id],
    showRuntime:async()=>({readAloudVoices:[{id:'george',label:'George'}]}),esc:String,runtimeLabel:()=> 'Mock',
    tokenLabel:String,bindOptionsTabs(){},bindOptionsUsage(){},
    modal:html=>{clear();markup=html;for(const [,id] of html.matchAll(/id="([^"]+)"/g))nodes[id]={value:'',disabled:new RegExp(`id="${id}" disabled`).test(html)};},
    renderReadAloudVoice(node,voices){node.voices=voices;},
    renderAINotificationOption(){},renderNotificationSoundOption(){},renderFollowOption(){},renderTableSpeaker(){},notify(error){throw error;},
    openAIRequestLog(){logOpened++;},update:async(action,payload)=>{calls.push({action,payload});return true;},
    show:async(screen)=>calls.push({screen}),
  });
  vm.runInContext(section('  const openEndSession=()=>{','  const field=')+
    section('  const compactTokens=','  const bindOptionsTabs=')+
    section("  $('optionsGear').onclick=async()=>{","  document.addEventListener('change'"),context);
  return {state,nodes,calls,open:()=>nodes.optionsGear.onclick(),html:()=>markup,usage:scope=>vm.runInContext('optionsUsage',context)(scope,state.save.usage,state.save.imageUsage),logOpened:()=>logOpened};
}

test('Options exposes public utilities and all usage details without Pilot controls',async()=>{
  const c=client();await c.open();
  for(const tab of ['Sound','Table','Session'])assert.match(c.html(),new RegExp(`role="tab"[^>]*aria-controls="options${tab}"`));
  assert.match(c.html(),/Our game<\/span><span class="options-hint">Session 3</);
  assert.match(c.html(),/href="\/api\/saves\/save%2Fid\/chat.md" download/);
  assert.match(c.html(),/>4\.8M</);assert.match(c.html(),/4\.69M in · 117K out/);
  assert.match(c.html(),/≈\$7\.67/);assert.match(c.html(),/>16</);assert.match(c.html(),/≈\$0\.12 known/);
  assert.match(c.html(),/7 image requests had no cost data/);
  assert.ok(c.nodes.aiMessageNotifications);
  assert.equal(c.nodes.tableReadAloudVoice.voices[0].id,'george');
  assert.equal(c.nodes.endSession,undefined);assert.equal(c.nodes.aiRequestLog,undefined);
});

test('usage with missing cost data says so instead of showing zero',()=>{
  const html=client().usage('save');
  assert.match(html,/>34</);assert.match(html,/20 in · 14 out/);
  assert.match(html,/<strong>—<\/strong><span>unavailable</);
  assert.match(html,/cost unavailable/);
  assert.match(html,/2 AI requests had no cost data/);
  assert.doesNotMatch(html,/\$0\.00/);
});

test('Pilot utilities bind each time Options opens and End Session requires confirmation',async()=>{
  const c=client(true);await c.open();
  assert.match(c.html(),/>Pilot<\/h4>/);
  c.nodes.aiRequestLog.onclick();assert.equal(c.logOpened(),1);
  c.nodes.endSession.onclick();assert.equal(c.calls.length,0);
  c.nodes.sessionNote.value='We reached the gate.';
  await c.nodes.submitEndSession.onclick();
  assert.equal(c.calls[0].action,'end-session');
  assert.equal(c.calls[0].payload.playerId,'player');
  assert.equal(c.calls[0].payload.note,'We reached the gate.');
  assert.equal(c.calls[1].screen,'load');
  await c.open();assert.equal(typeof c.nodes.endSession.onclick,'function');
});

test('busy state and a later Pilot toggle cannot end a session from an old dialog',async()=>{
  const c=client(true);c.state.generating=true;await c.open();
  assert.equal(c.nodes.endSession.disabled,true);
  c.nodes.endSession.onclick();assert.equal(c.nodes.submitEndSession,undefined);
  c.state.generating=false;await c.open();c.nodes.endSession.onclick();
  c.state.pilot=false;await c.nodes.submitEndSession.onclick();
  assert.equal(c.calls.length,0);
});

test('Options without a save omits session-specific controls',async()=>{
  const c=client(true);c.state.save=null;await c.open();
  assert.ok(c.nodes.aiMessageNotifications);
  assert.doesNotMatch(c.html(),/Download chat|End Session|AI Request Log|AI usage/);
});

test('voice preview plays the current selection, can stop while loading, and retries after a failure',()=>{
  const devices=[];
  const select={value:''},button={setAttribute(name,value){this[name]=value;}},status={textContent:''};
  const container={
    id:'titleReadAloudVoice',classList:{toggle(){}},
    querySelector(selector){return {'select':select,'button':button,'[role="status"]':status}[selector];},
  };
  const audio=()=>({
    play:()=>Promise.resolve(),pause(){},load(){},
    removeAttribute(name){delete this[name];},
  });
  const nodes={titleReadAloudVoice:container,feedInner:{querySelectorAll:()=>[]}};
  const context=vm.createContext({
    TableForgeReadAloud,state:{},sessionStorage:{getItem:()=>null,setItem(){}},newRequestId:()=>'device-preview',localStorage:{getItem:()=>null,setItem(){},removeItem(){}},
    $:id=>nodes[id],esc:String,Audio:function(){const device=audio();devices.push(device);return device;},
  });
  vm.runInContext(section('  const voicePreference=','  window.addEventListener(\'pagehide\',readAloud.stop);')+
    "renderReadAloudVoice($('titleReadAloudVoice'),[{id:'george',label:'George'}]);",context);

  button.onclick();
  assert.equal(devices[0].src,'/api/read-aloud/preview');
  assert.equal(button['aria-label'],'Stop preview');
  button.onclick();
  assert.equal(devices[0].src,undefined);
  assert.equal(button['aria-label'],'Preview voice');

  select.value='george';
  select.onchange();
  button.onclick();
  assert.equal(devices[1].src,'/api/read-aloud/preview?voice=george');
  devices[1].onerror();
  assert.match(status.textContent,/Try again/);
  button.onclick();
  devices[2].onplaying();
  assert.equal(status.textContent,'');
  select.value='';
  select.onchange();
  assert.equal(devices[2].src,undefined);
  assert.equal(button['aria-label'],'Preview voice');
});

test('auto narration plays only narration that arrives while the save is open, never over other audio',()=>{
  const devices=[],saved=new Map([['tableforge-read-aloud-voice','heart']]),state={},cast={};
  const select={value:''},button={setAttribute(name,value){this[name]=value;}},status={textContent:''},auto={checked:false};
  const container={
    id:'tableReadAloudVoice',classList:{toggle(){}},
    querySelector(selector){return {'select':select,'button':button,'[role="status"]':status,'input[type="checkbox"]':auto,'[data-character-voices]':cast}[selector];},
  };
  const controls=id=>({dataset:{readAloud:`/api/saves/s/read-aloud/${id}?playerId=p`},
    querySelector:()=>({classList:{toggle(){}},setAttribute(){},textContent:''})});
  const rows=Object.fromEntries([3,7,8].map(id=>['message-'+id,{querySelector:()=>controls(id)}]));
  const nodes={tableReadAloudVoice:container,feedInner:{querySelectorAll:()=>[]}};
  const context=vm.createContext({
    TableForgeReadAloud,state,sessionStorage:{getItem:()=>null,setItem(){}},newRequestId:()=>'device-here',
    localStorage:{getItem:key=>saved.get(key)??null,setItem:(key,value)=>saved.set(key,value),removeItem:key=>saved.delete(key)},
    $:id=>nodes[id]||rows[id],esc:String,
    Audio:function(){const device={play:()=>Promise.resolve(),pause(){},load(){},removeAttribute(name){delete this[name];}};devices.push(device);return device;},
  });
  vm.runInContext(section('  const voicePreference=','  window.addEventListener(\'pagehide\',readAloud.stop);')+
    `renderReadAloudVoice($('tableReadAloudVoice'),[
      {id:'heart',label:'Heart',group:'American English · Female'},
      {id:'emma',label:'Emma',group:'British English · Female'},
      {id:'lily',label:'Lily',group:'British English · Female'},
      {id:'george',label:'George',group:'British English · Male'}
    ],true);`,context);
  assert.match(container.innerHTML,/Character voices/);
  assert.equal(cast.checked,false);
  cast.checked=true;cast.onchange();
  assert.equal(TableForgeReadAloud.castPreference(context.localStorage).get(),true);
  assert.equal(vm.runInContext("readAloudUrl({dataset:{readAloud:'/listen?playerId=p'}})",context),'/listen?playerId=p&voice=heart&cast=1');
  cast.checked=false;cast.onchange();
  assert.equal(select.value,'heart');
  assert.equal(container.innerHTML.match(/<optgroup /g).length,3);
  assert.ok(container.innerHTML.includes('<optgroup label="British English · Female"><option value="emma">Emma</option><option value="lily">Lily</option></optgroup>'));
  const render=(...ids)=>vm.runInContext('autoNarrate',context)('s',ids.map(id=>({id,kind:id%2?'ai':'player'})));

  auto.checked=true;auto.onchange();
  assert.equal(saved.get('tableforge-read-aloud-auto'),'true');
  render(2,3);                 // Opening the save: earlier narration stays quiet.
  assert.equal(devices.length,0);
  render(2,3);
  assert.equal(devices.length,0);
  select.value='george';select.onchange();
  render(2,3,6,7);             // New narration arrives.
  assert.equal(devices[0].src,'/api/saves/s/read-aloud/7?playerId=p&voice=george');
  devices[0].onplaying();
  render(2,3,6,7,8);           // A player message changes nothing.
  assert.equal(devices.length,1);
  vm.runInContext('autoNarrate',context)('other',[{id:9,kind:'ai'}]);  // Another save starts quiet.
  render(2,3,6,7);
  assert.equal(devices.length,1);
  // A table speaker on another device keeps this one quiet, even with auto narration on.
  devices[0].onended();
  const narrate=(ids,speaker)=>vm.runInContext('autoNarrate',context)('s',ids.map(id=>({id,kind:id%2?'ai':'player'})),speaker);
  narrate([2,3,6,7,9],{playerId:'p',device:'another-device'});
  assert.equal(devices.length,1);
  rows['message-11']={querySelector:()=>controls(11)};
  state.identity='p';
  narrate([2,3,6,7,9,11],{playerId:'p',device:'device-here'});  // This device is the speaker.
  assert.equal(devices[1].src,'/api/saves/s/read-aloud/11?playerId=p&voice=george');
  devices[1].onended();
  auto.checked=false;auto.onchange();
  rows['message-13']={querySelector:()=>controls(13)};
  narrate([2,3,6,7,9,11,13],{playerId:'p',device:'device-here'});  // The speaker plays without the checkbox.
  assert.equal(devices.length,3);
  assert.equal(saved.has('tableforge-read-aloud-auto'),false);
});

test('narration that arrives during other audio waits for it, and leaving the table forgets what was seen',async()=>{
  const devices=[],saved=new Map([['tableforge-read-aloud-auto','true']]),state={};
  const controls=id=>({dataset:{readAloud:`/api/saves/s/read-aloud/${id}?playerId=p`},
    querySelector:()=>({classList:{toggle(){}},setAttribute(){},textContent:''})});
  const rows=Object.fromEntries([1,3,5,7,9,11].map(id=>['message-'+id,{querySelector:()=>controls(id)}]));
  const context=vm.createContext({
    TableForgeReadAloud,state,screens:[],syncNarrationView(){},scrollFeedToLatest(){},sessionStorage:{getItem:()=>null,setItem(){}},newRequestId:()=>'device-here',
    localStorage:{getItem:key=>saved.get(key)??null,setItem:(key,value)=>saved.set(key,value),removeItem:key=>saved.delete(key)},
    $:id=>rows[id]||(id==='feedInner'?{querySelectorAll:()=>[]}:null),esc:String,
    Audio:function(){const device={play:()=>Promise.resolve(),pause(){},load(){},removeAttribute(name){delete this[name];}};devices.push(device);return device;},
  });
  vm.runInContext(section('  const voicePreference=','  window.addEventListener(\'pagehide\',readAloud.stop);')+
    section('  const show = async id => {','  document.querySelectorAll(\'[data-go]\')'),context);
  const render=(...ids)=>vm.runInContext('autoNarrate',context)('s',ids.map(id=>({id,kind:'ai'})));
  const playing=()=>devices.at(-1).src;

  render(1);
  render(1,3);
  assert.equal(playing(),'/api/saves/s/read-aloud/3?playerId=p');
  devices[0].onplaying();
  render(1,3,5);                     // Narration 5 arrives while 3 is still playing.
  assert.equal(devices.length,1);
  devices[0].onended();              // 3 finishes, so 5 plays.
  assert.equal(playing(),'/api/saves/s/read-aloud/5?playerId=p');
  devices[1].onplaying();
  render(1,3,5,7);
  vm.runInContext('readAloud',context).stop();   // Stopping is not finishing: 7 stays quiet.
  assert.equal(devices.length,2);

  await vm.runInContext('show',context)('title');
  assert.equal(state.narrationSeen,null);
  await vm.runInContext('show',context)('play');
  render(1,3,5,7);                   // Reopening counts as opening: nothing plays.
  assert.equal(devices.length,2);

  render(1,3,5,7,9);
  devices[2].onplaying();
  render(1,3,5,7,9,11);              // 11 waits for 9...
  state.save={activity:{tableSpeaker:{playerId:'someone',device:'elsewhere'}}};
  devices[2].onended();              // ...but another device became the table speaker meanwhile.
  assert.equal(devices.length,3);
});
