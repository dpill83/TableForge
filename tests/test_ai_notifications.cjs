const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs');
const vm=require('node:vm');

// Runs the real AI-DM notification code against a fake browser.
const source=fs.readFileSync(require.resolve('../web/js/app.js'),'utf8');
const section=(start,end)=>{
  const from=source.indexOf(start),to=source.indexOf(end,from);
  assert.ok(from>=0&&to>from,`Missing app code: ${start}`);
  return source.slice(from,to);
};

function browser({hidden=false,focused=true,awayOnly=false,audio='running',resumes=true}={}){
  const store=new Map([['tableforge-ai-dm-notifications','true']]);
  if(awayOnly)store.set('tableforge-ai-dm-notify-away-only','true');
  const played=[],popups=[],warnings=[];
  class FakeAudio{
    constructor(){this.state=audio;this.currentTime=0;this.destination={};}
    resume(){if(resumes)this.state='running';return resumes?Promise.resolve():new Promise(()=>{});}
    suspend(){this.state='suspended';return Promise.resolve();}
    createGain(){return {gain:{value:1,setValueAtTime(){},exponentialRampToValueAtTime(){}},connect(){},disconnect(){}};}
    createDynamicsCompressor(){return {connect(){},disconnect(){}};}
    createOscillator(){return {frequency:{setValueAtTime(){}},connect(){},start(){played.push('note');},stop(){}};}
  }
  class FakeNotification{constructor(title,options){popups.push({title,...options});}}
  FakeNotification.permission='granted';
  const document={hidden,hasFocus:()=>focused,addEventListener(){},querySelectorAll:()=>[]};
  const context=vm.createContext({
    document,state:{save:{save:{id:'save'}}},$:()=>null,esc:String,
    localStorage:{getItem:key=>store.has(key)?store.get(key):null,setItem:(key,value)=>store.set(key,String(value)),removeItem:key=>store.delete(key)},
    window:{AudioContext:FakeAudio,Notification:FakeNotification,focus(){}},
    Notification:FakeNotification,setTimeout,Promise,
    console:{warn:(...args)=>warnings.push(args.join(' ')),error(){}},
  });
  vm.runInContext(section('  const aiNotificationKey=','  const loadedUIBuild')+';this.announce=announceAIMessage;',context);
  const announce=async message=>{context.announce(message);await new Promise(resolve=>setTimeout(resolve,1100));};
  return {announce,played,popups,warnings};
}

test('a reply plays the sound while TableForge is the window in use, without a popup',async()=>{
  const b=browser();
  await b.announce({id:1});
  assert.ok(b.played.length>0);
  assert.equal(b.popups.length,0);
});

test('away from TableForge, a reply plays the sound and shows a popup',async()=>{
  for(const away of [{hidden:true},{focused:false}]){
    const b=browser(away);
    await b.announce({id:2});
    assert.ok(b.played.length>0);
    assert.equal(b.popups.length,1);
    assert.match(b.popups[0].tag,/save-2$/);
  }
});

test('"Only when I\'m away" stays quiet in the window in use but still notifies when away',async()=>{
  const quiet=browser({awayOnly:true});
  await quiet.announce({id:3});
  assert.equal(quiet.played.length,0);assert.equal(quiet.popups.length,0);
  const away=browser({awayOnly:true,focused:false});
  await away.announce({id:3});
  assert.ok(away.played.length>0);assert.equal(away.popups.length,1);
});

test('paused audio is resumed before the sound plays',async()=>{
  const b=browser({audio:'suspended'});
  await b.announce({id:4});
  assert.ok(b.played.length>0);
});

test('audio the browser will not resume is skipped with a reason, never played late',async()=>{
  const b=browser({audio:'suspended',resumes:false,hidden:true});
  await b.announce({id:5});
  assert.equal(b.played.length,0);
  assert.match(b.warnings.join('\n'),/Notification sound skipped: browser audio is suspended/);
  assert.equal(b.popups.length,1);
});
