(() => {
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  // Chat timestamp: time only for today, date + time otherwise; full date/time on hover.
  const chatTime = value => {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '';
    const now = new Date(), sameDay = date.toDateString() === now.toDateString();
    const label = sameDay
      ? date.toLocaleTimeString([], {hour:'numeric', minute:'2-digit'})
      : date.toLocaleString([], {month:'short', day:'numeric', ...(date.getFullYear() !== now.getFullYear() ? {year:'numeric'} : {}), hour:'numeric', minute:'2-digit'});
    return `<time class="time" datetime="${esc(value)}" title="${esc(date.toLocaleString([], {dateStyle:'full', timeStyle:'short'}))}">${esc(label)}</time>`;
  };
  const importTooltip = info => {
    const classes = info.classes || [];
    const level = classes.reduce((sum, cls) => sum + cls.level, 0);
    const classLine = classes.map(cls => classes.length > 1 ? cls.name + ' ' + cls.level : cls.name).join(' / ');
    const character = [level ? 'Level ' + level : '', info.species, classLine].filter(Boolean).join(' ');
    const date = info.exportedAt && new Date(info.exportedAt);
    const exported = date && !Number.isNaN(date.getTime())
      ? 'Exported ' + date.toLocaleDateString([], {dateStyle:'long'}) : 'Export date unavailable';
    return ['Character Sheet Imported', character, exported,
      'AI-DM sharing ' + (info.sharingEnabled ? 'enabled' : 'disabled')].filter(Boolean);
  };
  const avatar = (player, className, fallback, showImport = false) => {
    const info = showImport && player?.characterImport?.imported ? player.characterImport : null;
    const appearance = info ? ' imported-portrait' + (info.sharingEnabled ? ' shared-sheet' : '') : '';
    const lines = info ? importTooltip(info) : [];
    const badge = info ? `<span class="sheet-badge" role="img" aria-label="${esc(lines.join('. '))}" title="${esc(lines.join('\n'))}"><svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
      <path class="sheet-scroll" d="M4.5 2h7.8a1.7 1.7 0 0 1 0 3.4h-1v6.1A2.5 2.5 0 0 1 8.8 14H3.9a1.9 1.9 0 0 1 0-3.8h.6V2z"/>
      <path d="M4.5 10.2h4.3a1.9 1.9 0 0 0 0 3.8M11.3 5.4V3.6c0-.8.4-1.6 1-1.6M6.1 5.6h3.1m-3.1 2h3.1"/>
    </svg></span>` : '';
    return `<div class="${className}${appearance}">${esc(fallback ?? player?.character?.[0] ?? '?')}${player?.portraitUrl?`<img src="${esc(player.portraitUrl)}" alt="">`:''}${badge}</div>`;
  };
  const partyPortrait = player => {
    const portrait = avatar(player, 'party-avatar', undefined, true);
    if (player.id !== state.identity) return portrait;
    const label = esc('Edit ' + player.character + ' name and portrait');
    const info = player.characterImport;
    const description = info?.imported ? ` aria-description="${esc(importTooltip(info).join('. '))}"` : '';
    return `<button class="portrait-button" type="button" title="${label}" aria-label="${label}"${description}>${portrait}</button>`;
  };
  const screens = [...document.querySelectorAll('.screen')];
  const state = {cartridge:null, save:null, identity:sessionStorage.getItem('tableforge-player'), pilot:false, draft:null, pendingImages:[], locations:[], generating:false, asking:false, updating:false, bindingRequest:0,composerMode:'ic',publicSending:false};
  const combatPending=()=>state.save?.save.mode==='combat'||!!(state.save?.combat&&state.save.combat.phase!=='complete');
  const combatTokenKey=()=>`tableforge-combat-editor:${state.save?.save.id}:${state.save?.combat?.id}`;
  const combatToken=()=>sessionStorage.getItem(combatTokenKey());
  const ownsCombat=()=>state.save?.combat?.phase==='reporting'&&state.save.combat.reporter_id===state.identity&&state.save.combat.editor_token===combatToken();
  const autoReadyKey=()=>state.save&&state.identity?`tableforge-auto-ready:v2:${state.save.save.id}:${state.identity}`:null;
  const autoReadyPreference=()=>{const key=autoReadyKey();try{return !!key&&localStorage.getItem(key)==='true';}catch{return false;}};
  const autoReadyEnabled=()=>!combatPending()&&autoReadyPreference();
  const setAutoReady=enabled=>{const key=autoReadyKey();if(!key)return;try{if(enabled)localStorage.setItem(key,'true');else localStorage.removeItem(key);}catch(error){console.error(error);}};
  const aiNotificationKey='tableforge-ai-dm-notifications';
  const aiNotificationsEnabled=()=>{try{return localStorage.getItem(aiNotificationKey)==='true';}catch{return false;}};
  const setAINotificationsEnabled=enabled=>{try{if(enabled)localStorage.setItem(aiNotificationKey,'true');else localStorage.removeItem(aiNotificationKey);return true;}catch(error){console.error(error);return false;}};
  let notificationAudio=null;
  const prepareNotificationAudio=()=>{
    const Audio=window.AudioContext||window.webkitAudioContext;
    if(!Audio)return false;
    try{
      if(!notificationAudio)notificationAudio=new Audio();
      if(notificationAudio.state==='suspended')notificationAudio.resume().catch(error=>console.warn('Notification sound is unavailable.',error));
      return true;
    }catch(error){console.warn('Notification sound is unavailable.',error);return false;}
  };
  // Notification sound choice and volume are per-browser preferences.
  const notificationSoundKey='tableforge-ai-dm-sound',notificationVolumeKey='tableforge-ai-dm-volume';
  // Each preset is a list of notes: [start seconds, frequency, length seconds, waveform, loudness, partials].
  const notificationSoundPresets={
    chime:{label:'Chime',notes:[[0,880,0.25,'sine',0.7],[0.11,660,0.35,'sine',0.7]]},
    bell:{label:'Bell',notes:[[0,784,1.6,'sine',0.8,[[1,1],[2,0.4],[2.76,0.3],[5.4,0.12]]]]},
    doorbell:{label:'Doorbell',notes:[[0,659,0.7,'triangle',1],[0.45,523,1,'triangle',1]]},
    fanfare:{label:'Fanfare',notes:[[0,523,0.14,'square',0.35],[0.13,659,0.14,'square',0.35],[0.26,784,0.14,'square',0.35],[0.39,1047,0.6,'square',0.35]]},
    gong:{label:'Gong',notes:[[0,110,2.6,'sine',1,[[1,1],[1.5,0.5],[2.3,0.35],[3.9,0.2]]]]},
    alert:{label:'Alert beeps',notes:[[0,1175,0.12,'square',0.35],[0.18,1175,0.12,'square',0.35],[0.36,1568,0.22,'square',0.35]]},
  };
  const notificationSoundChoice=()=>{try{return localStorage.getItem(notificationSoundKey)||'chime';}catch{return 'chime';}};
  const notificationVolume=()=>{try{const value=Number(localStorage.getItem(notificationVolumeKey));return localStorage.getItem(notificationVolumeKey)!==null&&Number.isFinite(value)?Math.min(1,Math.max(0,value)):0.8;}catch{return 0.8;}};
  const setNotificationPreference=(key,value)=>{try{localStorage.setItem(key,String(value));}catch(error){console.error(error);}};
  const notificationSoundBuffers=new Map();
  const notificationSoundFile=name=>{
    if(!notificationSoundBuffers.has(name))notificationSoundBuffers.set(name,fetch('/sounds/'+name.split('/').map(encodeURIComponent).join('/'),{cache:'no-store'})
      .then(response=>{if(!response.ok)throw Error(`Sound file unavailable (${response.status})`);return response.arrayBuffer();})
      .then(bytes=>new Promise((resolve,reject)=>notificationAudio.decodeAudioData(bytes,resolve,reject)))
      .catch(error=>{notificationSoundBuffers.delete(name);throw error;}));
    return notificationSoundBuffers.get(name);
  };
  // A new sound cuts off the one still playing, so stepping through the list never stacks them.
  let notificationSoundOutput=null,notificationSoundPlay=0;
  const playAINotificationSound=async(choice=notificationSoundChoice(),volume=notificationVolume())=>{
    if(!notificationAudio)return;
    // A device change or sleep can pause audio. Try to resume it, but never let a
    // blocked resume play the sound late, when someone next clicks.
    if(notificationAudio.state!=='running'){
      await Promise.race([notificationAudio.resume().catch(()=>{}),new Promise(resolve=>setTimeout(resolve,1000))]);
      if(notificationAudio.state!=='running'){console.warn(`Notification sound skipped: browser audio is ${notificationAudio.state}. Click in TableForge to allow sound.`);return;}
    }
    const play=++notificationSoundPlay;
    try{notificationSoundOutput?.disconnect();}catch{}
    notificationSoundOutput=null;
    if(volume<=0)return;
    try{
      const ctx=notificationAudio,master=ctx.createGain(),limiter=ctx.createDynamicsCompressor();
      master.gain.value=volume;master.connect(limiter);limiter.connect(ctx.destination);
      if(choice.startsWith('file:')){
        try{
          const buffer=await notificationSoundFile(choice.slice(5)),source=ctx.createBufferSource();
          if(play!==notificationSoundPlay){limiter.disconnect();return;}
          notificationSoundOutput=limiter;
          source.buffer=buffer;source.connect(master);source.start();return;
        }catch(error){console.warn('Notification sound file could not play; using Chime.',error);}
      }
      if(play!==notificationSoundPlay){limiter.disconnect();return;}
      notificationSoundOutput=limiter;
      const preset=notificationSoundPresets[choice]||notificationSoundPresets.chime,now=ctx.currentTime;
      for(const [start,frequency,length,type,loudness,partials=[[1,1]]] of preset.notes){
        for(const [ratio,share] of partials){
          const oscillator=ctx.createOscillator(),gain=ctx.createGain(),at=now+start,peak=Math.max(0.0002,loudness*share);
          oscillator.type=type;oscillator.frequency.setValueAtTime(frequency*ratio,at);
          gain.gain.setValueAtTime(0.0001,at);gain.gain.exponentialRampToValueAtTime(peak,at+0.012);gain.gain.exponentialRampToValueAtTime(0.0001,at+length);
          oscillator.connect(gain);gain.connect(master);oscillator.start(at);oscillator.stop(at+length+0.02);
        }
      }
    }catch(error){console.warn('Notification sound could not play.',error);}
  };
  const renderNotificationSoundOption=(files=[],renames={})=>{
    const container=$('aiNotificationSound');if(!container)return;
    let choice=notificationSoundChoice();
    const volume=notificationVolume();
    if(choice.startsWith('file:')&&Object.hasOwn(renames,choice.slice(5))){
      const renamed=renames[choice.slice(5)];
      if(files.includes(renamed)){
        choice='file:'+renamed;
        setNotificationPreference(notificationSoundKey,choice);
      }
    }
    // "twin-rune-chime.mp3" reads as "Twin Rune Chime"; a subfolder becomes its own group.
    const soundLabel=name=>name.split('/').pop().replace(/\.[^.]+$/,'').replace(/[-_]+/g,' ').trim().replace(/\b\w/g,letter=>letter.toUpperCase());
    const groups=new Map();
    for(const name of files){const folder=name.includes('/')?name.slice(0,name.lastIndexOf('/')):'Sound files';if(!groups.has(folder))groups.set(folder,[]);groups.get(folder).push(name);}
    const options=`<optgroup label="Built in">${Object.entries(notificationSoundPresets).map(([id,preset])=>`<option value="${esc(id)}">${esc(preset.label)}</option>`).join('')}</optgroup>`+
      [...groups].map(([folder,names])=>`<optgroup label="${esc(folder)}">${names.map(name=>`<option value="${esc('file:'+name)}">${esc(soundLabel(name))}</option>`).sort((a,b)=>a.replace(/<[^>]+>/g,'').localeCompare(b.replace(/<[^>]+>/g,''))).join('')}</optgroup>`).join('');
    container.innerHTML=`<div class="options-row"><label class="options-name" for="aiNotificationSoundChoice">Sound</label><div class="options-controls"><select id="aiNotificationSoundChoice">${options}</select><button class="options-button icon" type="button" id="aiNotificationPreview" title="Preview sound" aria-label="Preview sound">${TableForgeReadAloud.icons.play}</button></div></div>
      <div class="options-row"><label class="options-name" for="aiNotificationVolume">Volume</label><div class="options-controls"><input id="aiNotificationVolume" type="range" min="0" max="1" step="0.05"><output class="options-volume" for="aiNotificationVolume"></output></div></div>`;
    const select=$('aiNotificationSoundChoice'),slider=$('aiNotificationVolume');
    select.value=[...select.options].some(option=>option.value===choice)?choice:'chime';slider.value=String(volume);
    const showVolume=()=>{container.querySelector('output').textContent=`${Math.round(Number(slider.value)*100)}%`;};
    showVolume();slider.oninput=showVolume;
    const preview=()=>{if(prepareNotificationAudio())notificationAudio.resume().then(()=>playAINotificationSound(select.value,Number(slider.value))).catch(error=>console.warn(error));};
    select.onchange=()=>{setNotificationPreference(notificationSoundKey,select.value);preview();};
    slider.onchange=()=>{setNotificationPreference(notificationVolumeKey,slider.value);preview();};
    $('aiNotificationPreview').onclick=preview;
  };
  const unlockNotificationAudio=()=>{if(aiNotificationsEnabled())prepareNotificationAudio();};
  document.addEventListener('pointerdown',unlockNotificationAudio,{once:true});
  document.addEventListener('keydown',unlockNotificationAudio,{once:true});
  const notificationStatus=()=>{
    if(!('Notification' in window))return {tone:'warn',text:'Browser notifications are unavailable in this browser or connection.'};
    if(Notification.permission==='denied')return {tone:'warn',text:'Blocked in browser settings. Allow notifications there before turning this on.'};
    if(Notification.permission==='granted')return {tone:'good',text:'Allowed in this browser'};
    return {tone:'',text:'Your browser will ask for permission when you turn this on.'};
  };
  const showNotificationStatus=(node,{tone,text})=>{node.dataset.tone=tone;node.textContent=text;};
  // Notifications play for every new reply unless this browser asks for quiet while
  // TableForge is the window in use. Away means another tab, minimized, or another app.
  const aiNotificationAwayKey='tableforge-ai-dm-notify-away-only';
  const aiNotificationAwayOnly=()=>{try{return localStorage.getItem(aiNotificationAwayKey)==='true';}catch{return false;}};
  const awayFromTableForge=()=>document.hidden||!document.hasFocus();
  const renderAINotificationOption=()=>{
    if(!('Notification' in window)||Notification.permission!=='granted')setAINotificationsEnabled(false);
    document.querySelectorAll('[data-ai-notification-toggle]').forEach(checkbox=>{checkbox.checked=aiNotificationsEnabled();});
    document.querySelectorAll('[data-ai-notification-status]').forEach(status=>showNotificationStatus(status,notificationStatus()));
    // The away, sound and volume choices only matter while alerts are on.
    if($('aiNotificationDetails'))$('aiNotificationDetails').disabled=!aiNotificationsEnabled();
    const away=$('aiNotificationAwayOnly');
    if(away){
      away.checked=aiNotificationAwayOnly();
      away.onchange=()=>{try{if(away.checked)localStorage.setItem(aiNotificationAwayKey,'true');else localStorage.removeItem(aiNotificationAwayKey);}catch(error){console.error(error);away.checked=!away.checked;}};
    }
  };
  const announceAIMessage=message=>{
    if(!aiNotificationsEnabled())return;
    const away=awayFromTableForge();
    if(aiNotificationAwayOnly()&&!away)return;
    if(!('Notification' in window)||Notification.permission!=='granted'){
      setAINotificationsEnabled(false);
      if(notificationAudio?.state==='running')notificationAudio.suspend().catch(error=>console.warn(error));
      renderAINotificationOption();return;
    }
    if(prepareNotificationAudio())playAINotificationSound();
    // The popup is for bringing someone back; it adds nothing over the window in use.
    if(!away)return;
    try{
      const notification=new Notification('TableForge · AI-DM replied',{body:'A new AI-DM message is waiting in your table.',tag:`tableforge-ai-${state.save?.save.id||'table'}-${message.id}`});
      notification.onclick=()=>{window.focus();notification.close();};
    }catch(error){console.warn('Browser notification could not be shown.',error);}
  };
  const loadedUIBuild = document.querySelector('meta[name="tableforge-ui-build"]')?.content;
  const checkBuild = async () => {
    try {
      const response = await fetch('/api/version', {cache:'no-store'});
      if(!response.ok) throw Error('Version unavailable');
      const info = await response.json();
      const refreshRequired = loadedUIBuild !== info.uiBuild;
      const action = info.restartRequired ? ' · Restart server' : refreshRequired ? ' · Refresh page' : '';
      document.querySelectorAll('[data-build-info]').forEach(label => {
        label.textContent = `v${info.version} · Server ${info.serverBuild.slice(0,8)} · UI ${(loadedUIBuild || 'unknown').slice(0,8)}${action}`;
        label.classList.toggle('build-outdated', info.restartRequired || refreshRequired);
        label.title = `Running server: ${info.serverBuild}\nInstalled server: ${info.installedServerBuild}\nLoaded UI: ${loadedUIBuild}\nInstalled UI: ${info.uiBuild}\n${info.restartRequired ? 'Restart the server, then refresh this page.' : refreshRequired ? 'Refresh this page to load the updated UI.' : 'Matches the files installed on this host.'}`;
      });
    } catch {
      document.querySelectorAll('[data-build-info]').forEach(label => {
        label.textContent = 'Version unavailable';
        label.title = 'The server could not report its version. It may need an update or be offline.';
      });
    }
  };
  checkBuild();
  setInterval(checkBuild, 30000);
  window.addEventListener('focus', checkBuild);
  const request = async (path, body) => {
    const controller=new AbortController();
    const zip=typeof Blob!=='undefined'&&body instanceof Blob;
    const generating=body!==undefined&&/\/(images|advance|start|ask|summary-draft|campaign-handoff|combat-outcome|combat-retry|combat-correction)$/.test(path);
    const bulky=!!body?.image||!!body?.images?.length;
    const timer=setTimeout(()=>controller.abort(),zip?300000:generating?210000:bulky?120000:15000);
    try{
      const response = await fetch('/api/' + path, {method:body === undefined ? 'GET':'POST', signal:controller.signal, headers:{'Content-Type':zip?'application/zip':'application/json'}, body: zip?body:body === undefined ? undefined : JSON.stringify(body)});
      if(zip&&response.status===413) throw Error('The upload is too large for the server. Choose a smaller ZIP cartridge.');
      if(response.status===404&&path.endsWith('/portrait')) throw Error('Portraits need the updated TableForge server. Restart the server and refresh this page.');
      const result = await response.json();
      if(!response.ok) throw Object.assign(Error(result.error || `Request failed (${response.status})`), {code:result.code});
      // The turn clock counts on from the age the server reported.
      if(result?.turnOrder)result.turnOrder.receivedAt=performance.now();
      return result;
    }catch(error){
      if(error.name==='AbortError')throw Error(zip?'The ZIP upload timed out. Check your connection, then select the ZIP again.':body===undefined?'The server is taking too long to respond.':'The request timed out. The server may still be working; check its status before retrying.');
      throw error;
    }finally{clearTimeout(timer);}
  };
  const notify = error => alert(error.message || String(error));
  const copyText = async text => {
    if(navigator.clipboard&&window.isSecureContext){
      try{await navigator.clipboard.writeText(text);return true;}
      catch{/* The browser may expose the API but still reject the write. */}
    }
    const field=document.createElement('textarea');
    field.value=text;field.setAttribute('readonly','');
    field.style.cssText='position:fixed;top:0;left:0;width:1px;height:1px;padding:0;border:0;opacity:0';
    document.body.append(field);field.focus();field.select();field.setSelectionRange(0,field.value.length);
    let copied=false;
    try{copied=document.execCommand('copy');}
    catch{/* Clipboard access is browser controlled. */}
    field.remove();
    return copied;
  };
  // Request IDs let the server recognize a retry of something it already did.
  const newRequestId = () => typeof crypto.randomUUID==='function'?crypto.randomUUID():'10000000-1000-4000-8000-100000000000'.replace(/[018]/g,c=>(Number(c)^crypto.getRandomValues(new Uint8Array(1))[0]&15>>Number(c)/4).toString(16));
  const runtimeLabel = info => (info.provider === 'openai' ? 'OpenAI' : 'Mock AI') + ' · ' + info.model;
  const tokenLabel = value => new Intl.NumberFormat().format(value || 0);
  const costLabel = usage => {
    if(usage.unpricedRequests) return 'Cost unavailable';
    const value=Number(usage.estimatedCostUsd || 0);
    return value>0 && value<0.0001?'≈<$0.0001':`≈$${value.toFixed(4)}`;
  };
  const usageLine = usage => `${tokenLabel(usage.totalTokens)} tokens · ${costLabel(usage)}`;
  const imageUsageLine = usage => {
    const count=`${usage.generated} image${usage.generated===1?'':'s'} / ${usage.requests} request${usage.requests===1?'':'s'}`;
    const known=usage.knownEstimatedCostUsd ?? usage.estimatedCostUsd;
    const cost=known==null?'Refresh after restarting the server to see known costs':
      `${usage.unpricedRequests?'Known estimated cost: ':'Estimated cost: '}${costLabel({estimatedCostUsd:known})}`;
    const missing=usage.unpricedRequests?` · ${usage.unpricedRequests} request${usage.unpricedRequests===1?'':'s'} without cost data`:'';
    return `${count} · ${cost}${missing}`;
  };
  const showRuntime = async () => {
    const info = await request('runtime');
    $('runtimeProvider').textContent = info.provider === 'openai' ? 'OpenAI' : 'Mock AI';
    $('runtimeModel').textContent = info.model;
    if($('options').classList.contains('active'))renderReadAloudVoice($('titleReadAloudVoice'),info.readAloudVoices,info.characterVoices);
    return info;
  };
  const showUsage = async () => {
    try {
      const result=await request('usage');
      $('globalUsage').innerHTML=`<strong>All saved adventures</strong><div>${esc(usageLine(result.usage))}</div><div>${tokenLabel(result.usage.inputTokens)} input · ${tokenLabel(result.usage.outputTokens)} output · ${result.usage.requests} AI requests</div><div class="muted">${result.usage.unmeteredRequests?'Some requests did not return token counts. ':''}Tracked requests only; earlier activity is unavailable. Costs are estimates using standard text rates from ${esc(result.pricingAsOf)}. <a href="${esc(result.pricingUrl)}" target="_blank" rel="noopener">Pricing</a></div>`;
      if(result.imageUsage) $('globalUsage').insertAdjacentHTML('beforeend',`<p><strong>Scene images (separate)</strong><br>${esc(imageUsageLine(result.imageUsage))}</p>`);
    } catch(error) { $('globalUsage').textContent='Restart the TableForge server to enable AI usage tracking.'; }
  };
  // Backups copy the whole save database on the host; restore always backs up the current data first.
  const byteLabel = n => n<1024*1024?`${Math.max(1,Math.round(n/1024))} KB`:`${(n/1024/1024).toFixed(1)} MB`;
  const backupCounts = c => [[c.saves,'save'],[c.messages,'message'],[c.portraits,'portrait'],[c.images,'illustration'],[c.attachments,'attachment'],[c.maps||0,'added map'],[c.notes,'party note']].map(([n,word])=>`${tokenLabel(n)} ${word}${n===1?'':'s'}`).join(' · ');
  const showBackups = async () => {
    const list=$('backupList');
    let result;
    try{result=await request('backups');}
    catch(error){list.textContent='Restart the TableForge server to enable backups.';return;}
    list.innerHTML=(result.backups.length?result.backups.map(b=>`<div class="backup-row"><div><strong>${esc(b.name)}</strong><div class="muted">${new Date(b.modifiedAt).toLocaleString()} · ${byteLabel(b.bytes)}</div></div><div class="actions" style="margin-top:0"><a class="btn small" href="/api/backups/${encodeURIComponent(b.name)}" download>Download</a><button class="btn small warn restore-backup" data-name="${esc(b.name)}">Restore…</button></div></div>`).join(''):'<p class="muted">No backups yet.</p>')+
      `<div class="muted backup-folder">Stored on the host in ${esc(result.folder)}. To restore a downloaded backup, copy it into that folder and reopen Options.</div>`;
    list.querySelectorAll('.restore-backup').forEach(button=>button.onclick=()=>restoreBackup(button.dataset.name));
  };
  const restoreBackup = async name => {
    let details;
    try{details=await request('backups/'+encodeURIComponent(name)+'/verify',{});}
    catch(error){return notify(error);}
    const missing=details.missingCartridges.length;
    const saves=details.saves.map(s=>`<li>${esc(s.name)}${s.title&&s.title!==s.name?` <span class="muted">· ${esc(s.title)}</span>`:''}${s.cartridgeAvailable?'':' <span class="binding-issue">cartridge missing</span>'}</li>`).join('');
    modal(`<h3>Restore backup</h3><p><strong>${esc(name)}</strong> passed its integrity check.</p><p>${esc(backupCounts(details.counts))}</p><ul class="backup-saves">${saves||'<li>No saves</li>'}</ul>${missing?`<p class="binding-issue">${missing} cartridge${missing===1?' is':'s are'} not on this host. Those saves will ask you to locate the original package.</p>`:''}<p>Restoring replaces <strong>every</strong> save on this host with this backup. Your current data is backed up first, so this can be undone.</p><div class="actions"><button class="btn" data-close>Cancel</button><button class="btn warn" id="confirmRestore">Restore</button></div>`);
    $('confirmRestore').onclick=async()=>{
      $('confirmRestore').disabled=true;
      try{
        const result=await request('backups/'+encodeURIComponent(name)+'/restore',{});
        state.save=null;state.feedKey=null;state.draft=null;state.narrationSeen=null;state.narrationPending=null;
        $('modalRoot').replaceChildren();
        $('backupStatus').textContent=`Restored ${result.restored} and verified it (${backupCounts(result.live.counts)}). The previous data was saved as ${result.safetyBackup}.`;
        await showBackups();
      }catch(error){$('confirmRestore').disabled=false;notify(error);}
    };
  };
  $('createBackup').onclick=async()=>{
    const button=$('createBackup');button.disabled=true;$('backupStatus').textContent='Backing up…';
    try{
      const result=await request('backups',{});
      $('backupStatus').textContent=`Saved and verified ${result.name} (${backupCounts(result.counts)}).`;
      await showBackups();
    }catch(error){$('backupStatus').textContent='';notify(error);}
    finally{button.disabled=false;}
  };
  const show = async id => {
    // Narration that arrived while another screen was open stays quiet, as on first opening.
    if(id !== 'play'){
      state.narrationSeen=null;state.narrationPending=null;
      readAloud.stop();
      if(speakingHere())changeTableSpeaker('release');
    }
    screens.forEach(el => el.classList.toggle('active', el.id === id));
    syncNarrationView();
    if(id === 'load') await refreshSaves();
    if(id === 'options') {renderAINotificationOption();await showRuntime();await showUsage();await showBackups();}
    if(id === 'play') scrollFeedToLatest();
  };
  document.querySelectorAll('[data-go]').forEach(btn => btn.onclick = () => show(btn.dataset.go).catch(notify));

  // Cartridge selection happens on the server; no file is assumed valid by its name.
  const bytes64 = async file => {
    const bytes = new Uint8Array(await file.arrayBuffer());
    let out = '';
    for(let i=0;i<bytes.length;i+=8192) out += String.fromCharCode(...bytes.subarray(i,i+8192));
    return btoa(out);
  };
  const cartridgePayload = async items => {
    if(items.length === 1 && /\.zip$/i.test(items[0].name)) {
      if(items[0].size > 90*1024*1024) throw Error('Choose a ZIP cartridge up to 90 MB.');
      return items[0];
    }
    return {kind:'files', files:await Promise.all(items.map(async file => ({name:file.webkitRelativePath || file.name,data:await bytes64(file)})))};
  };
  const selectedFiles = async files => {
    if($('browseFiles').disabled) return;
    const items = [...files];
    if(!items.length) return;
    if(items.length!==1 || !/\.zip$/i.test(items[0].name)) return notify(Error('Choose one ZIP cartridge containing all adventure files.'));
    const upload=++state.bindingRequest;
    state.cartridge=null;
    renderCartridge();
    $('cartridgeUploadStatus').textContent=`Uploading and checking ${items[0].name}… This may take a few minutes.`;
    $('browseFiles').disabled=true;
    try {
      const cartridge = await request('cartridges', await cartridgePayload(items));
      if(upload!==state.bindingRequest) return;
      state.cartridge = cartridge;
      $('setupSaveName').value=state.cartridge.title;
      setSetupPlayers(cartridge.setupPlayers);
      renderCartridge();
      $('cartridgeUploadStatus').textContent='';
      if($('new').classList.contains('active')) $('insertedCartridgeTitle').focus();
    } catch(error) { if(upload===state.bindingRequest) $('cartridgeUploadStatus').textContent=error.message || String(error); }
    finally { if(upload===state.bindingRequest) $('browseFiles').disabled=false; }
  };
  $('browseFiles').onclick = () => $('filesInput').click();
  $('filesInput').onchange = event => {selectedFiles(event.target.files);event.target.value='';};
  $('removeCartridge').onclick = () => {
    state.cartridge=null;
    state.bindingRequest++;
    renderCartridge();
    $('browseFiles').focus();
  };
  const drop = $('dropZone');
  drop.ondragover = event => {event.preventDefault(); drop.classList.add('dragover');};
  drop.ondragleave = () => drop.classList.remove('dragover');
  drop.ondrop = event => {event.preventDefault(); drop.classList.remove('dragover'); selectedFiles(event.dataTransfer.files);};
  const renderCartridge = () => {
    const c=state.cartridge;
    const card=$('cartridgeSummary');
    const details=$('cartridgeDetails');
    card.classList.toggle('hidden', !c);
    drop.classList.toggle('hidden', !!c);
    $('cartridgeHelpTitle').textContent=c?'Wrong adventure?':'No cartridge yet?';
    $('cartridgeHelpText').textContent=c
      ?'Eject this cartridge to choose a different ZIP or build another adventure in AdventureForge.'
      :'Build an adventure in AdventureForge, then export the cartridge ZIP and bring it back here.';
    if(!c) {
      details.open=false;
      return;
    }
    $('insertedCartridgeTitle').textContent=c.title;
    const manifestPath=c.manifest || c.files.find(path=>path.split('/').at(-1).toLowerCase()==='manifest.json');
    const manifestIssue=c.invalid?.['manifest.json'];
    const manifestMissing=c.missing.includes('manifest.json') || !manifestPath;
    $('manifestBinding').className='binding '+(manifestIssue||manifestMissing?'bad':'ok');
    $('manifestBinding').innerHTML=`<div class="row"><strong>manifest.json · required</strong><span>${manifestIssue?'Invalid':manifestMissing?'Missing':'Found'}</span></div><div class="muted">${esc(manifestPath || 'No manifest.json in this ZIP')}</div>${manifestIssue?`<span class="binding-issue">${esc(manifestIssue)}</span>`:manifestMissing?'<span class="binding-issue">Add manifest.json to the ZIP before starting an adventure.</span>':''}`;
    $('cartridgeFiles').innerHTML=c.files.map(path=>`<li>${esc(path)}</li>`).join('');
    const grid=card.querySelector('.grid');
    grid.innerHTML=Object.entries(c.resources).map(([label,file]) => {
      const issue=c.invalid?.[label];
      const warning=c.warnings?.[label];
      const required=c.missing.includes(label);
      const status=issue?'Invalid':required?'Required':warning?'Review':file?'Found':'Optional';
      const tone=issue||required?'bad':warning?'warn':file?'ok':'warn';
      const missingOption=file && !c.files.includes(file) ? `<option value="${esc(file)}">Missing: ${esc(file)}</option>` : '';
      return `<label class="binding ${tone}"><div class="row"><strong>${esc(label)}</strong><span>${status}</span></div><select data-resource="${esc(label)}"><option value="">${required?'Select required file':'Not selected'}</option>${missingOption}${c.files.map(path=>`<option value="${esc(path)}">${esc(path)}</option>`).join('')}</select>${issue?`<span class="binding-issue">${esc(issue)}</span>`:warning?`<span class="muted">${esc(warning)}</span>`:''}</label>`;
    }).join('');
    grid.querySelectorAll('select[data-resource]').forEach(select=>{
      select.value=c.resources[select.dataset.resource] || '';
      select.onchange=async()=>{
        const current=state.cartridge;
        current.resources[select.dataset.resource]=select.value || null;
        current.validating=true;
        current.validationError=null;
        const sequence=++state.bindingRequest;
        card.querySelector('[data-go="setup"]').disabled=true;
        const status=$('cartridgeCheckStatus');
        status.textContent='Checking bindings';
        status.dataset.tone='';
        try {
          const previousTitle=current.title;
          const result=await request('cartridges/'+current.id+'/validate',{resources:current.resources});
          if(state.cartridge!==current || sequence!==state.bindingRequest) return;
          Object.assign(current,result);
          setSetupPlayers(result.setupPlayers);
          if($('setupSaveName').value===previousTitle) $('setupSaveName').value=current.title;
        } catch(error) {
          if(state.cartridge!==current || sequence!==state.bindingRequest) return;
          current.validationError=error.message;
          notify(error);
        } finally {
          if(state.cartridge===current && sequence===state.bindingRequest) {
            current.validating=false;
            const restoreFocus=document.activeElement===select;
            renderCartridge();
            if(restoreFocus) {
              const rebound=[...grid.querySelectorAll('select[data-resource]')]
                .find(input=>input.dataset.resource===select.dataset.resource);
              rebound?.focus();
            }
          }
        }
      };
    });
    const requiredMissing=manifestMissing || c.missing.length>0;
    const invalid=Object.keys(c.invalid || {}).length>0;
    const blocked=requiredMissing || invalid || !!c.validationError;
    const warnings=Object.keys(c.warnings || {}).length;
    const optionalMissing=Object.entries(c.resources).filter(([label,path])=>!path && !c.missing.includes(label)).length;
    const status=$('cartridgeCheckStatus');
    status.textContent=c.validating?'Checking bindings':c.validationError?'Validation failed'
      :requiredMissing?'Required content missing':invalid?'Invalid binding':warnings?'Ready · review warning':'Ready';
    status.dataset.tone=c.validating?'':blocked?'bad':warnings?'warn':'ok';
    $('cartridgeDetailStatus').textContent=optionalMissing?`· ${optionalMissing} optional missing`:'';
    const next=card.querySelector('[data-go="setup"]');
    next.disabled=blocked || !!c.validating;
    if(blocked) details.open=true;
    $('setupAdventureTitle').textContent=c.title;
    $('setupResourceSummary').innerHTML=Object.entries(c.resources).map(([label,file])=>`<div class="binding ${c.invalid?.[label]||c.missing.includes(label)?'bad':c.warnings?.[label]?'warn':file?'ok':'warn'}"><strong>${esc(label)}</strong><div class="muted">${esc(file || 'Not selected')}</div>${c.warnings?.[label]?`<div class="muted">${esc(c.warnings[label])}</div>`:''}</div>`).join('');
  };
  // The setup retains the approved player list, but never writes it until Begin Adventure.
  const rows=$('playerRows');
  const addRow=(name='',character='')=>{
    const row=document.createElement('div'); row.className='player-row';
    row.innerHTML='<label>Player<input placeholder="Player name"></label><label>Character<input placeholder="Character name"></label><button class="btn" type="button" title="Remove">×</button>';
    row.querySelectorAll('input')[0].value=name;
    row.querySelectorAll('input')[1].value=character;
    row.querySelector('button').onclick=()=>row.remove(); rows.append(row);
  };
  const setSetupPlayers=players=>{
    rows.replaceChildren();
    const roster=Array.isArray(players)&&players.length?players:[{player:'',character:''}];
    roster.forEach(player=>addRow(player.player || '',player.character || ''));
  };
  setSetupPlayers([]);
  $('addPlayer').onclick=()=>addRow();
  $('beginAdventure').onclick=async()=>{
    if(!state.cartridge || state.cartridge.validating || state.cartridge.validationError ||
       !state.cartridge.files.some(path=>path.split('/').at(-1).toLowerCase()==='manifest.json') ||
       state.cartridge.missing.length || Object.keys(state.cartridge.invalid || {}).length) return notify(Error('Choose a playable cartridge first'));
    const players=[...rows.querySelectorAll('.player-row')].map(row=>{
      const inputs=row.querySelectorAll('input');
      return {name:inputs[0].value.trim(),character:inputs[1].value.trim()};
    });
    try {state.save=await request('saves',{cartridgeId:state.cartridge.id,resources:state.cartridge.resources,name:$('setupSaveName').value,players});state.identity=null;renderJoin('setup');show('join');}
    catch(error){notify(error);}
  };
  const leaveUnavailableSave=async()=>{
    state.save=null;state.identity=null;state.draft=null;state.pendingImages=[];
    sessionStorage.removeItem('tableforge-player');
    askDialog=null;sceneDialog=null;
    $('modalRoot').replaceChildren();showTool(null);
    for(const tool of toolFrames){$(tool.id).onload=null;$(tool.id).src='about:blank';$(tool.id).dataset.ready='false';}
    await show('load');
  };
  const deleteSave=save=>{
    confirmBox('Delete playthrough?',`Are you sure you want to delete “${save.name}”? Its transcript, players, notes, images, and usage records will be removed. The cartridge and other playthroughs will stay available.`,()=>{
      modal(`<h3>Permanently delete ${esc(save.name)}?</h3><p>A database backup will be created before deletion. Type <strong>DELETE</strong> exactly to confirm.</p><label>Confirmation<input id="deleteConfirmation" autocomplete="off" spellcheck="false"></label><p id="deleteError" role="alert"></p><div class="actions"><button class="btn" id="cancelDelete" data-close>Cancel</button><button class="btn warn" id="deletePermanently" disabled>Delete permanently</button></div>`);
      const field=$('deleteConfirmation'),button=$('deletePermanently'),cancel=$('cancelDelete'),errorLabel=$('deleteError');
      field.oninput=()=>{button.disabled=field.value!=='DELETE';};field.focus();
      button.onclick=async()=>{
        if(button.disabled||field.value!=='DELETE')return;
        button.disabled=true;field.disabled=true;cancel.disabled=true;errorLabel.textContent='';
        try{
          await request(`saves/${save.id}/delete`,{confirmed:true,confirmation:field.value,name:save.name});
          $('modalRoot').replaceChildren();
          if(state.save?.save.id===save.id)await leaveUnavailableSave();
          else await refreshSaves();
        }catch(error){
          errorLabel.textContent=error.message;
          field.disabled=false;cancel.disabled=false;button.disabled=field.value!=='DELETE';
        }
      };
    });
  };
  const refreshSaves=async()=>{
    const result=await request('saves');
    const panel=$('load').querySelector('.card'); panel.replaceChildren();
    if(!result.saves.length){panel.textContent='No saved adventures yet.'; return;}
    result.saves.forEach(save=>{
      const row=document.createElement('div');row.className='binding '+(save.cartridgeAvailable?'ok':'bad');
      const session=save.session_ended_at?`Session ${save.session_number} ended · Next: Session ${save.session_number+1}`:`Session ${save.session_number} open`;
      row.innerHTML=`<div class="row"><div><strong>${esc(save.name)}</strong><div class="muted">${esc(save.title)} · ${esc(session)} · ${new Date(save.updated_at).toLocaleString()}</div>${save.cartridgeAvailable?'':'<div class="binding-issue">Cartridge missing. Locate the original package to continue.</div>'}</div><div class="actions" style="margin-top:0"><button class="btn primary continue-save" ${save.cartridgeAvailable?'':'disabled'}>Continue</button>${save.cartridgeAvailable?'':'<button class="btn locate-zip">Locate ZIP</button><button class="btn locate-folder">Locate Folder</button>'}</div></div>`;
      row.querySelector('.continue-save').onclick=async()=>{try{state.save=await request('saves/'+save.id);renderJoin('load');show('join');}catch(error){notify(error);}};
      const deleteButton=document.createElement('button');deleteButton.className='btn warn';deleteButton.textContent='Delete…';
      deleteButton.onclick=()=>deleteSave(save);row.querySelector('.actions').append(deleteButton);
      if(!save.cartridgeAvailable){
        for(const [selector,folder] of [['.locate-zip',false],['.locate-folder',true]]){
          const input=document.createElement('input');input.type='file';input.className='hidden';
          if(folder){input.multiple=true;input.setAttribute('webkitdirectory','');}else input.accept='.zip';
          row.append(input);
          row.querySelector(selector).onclick=()=>input.click();
          input.onchange=async()=>{
            const items=[...input.files];if(!items.length)return;
            row.querySelectorAll('button').forEach(button=>button.disabled=true);
            try{await request('saves/'+save.id+'/locate-cartridge',await cartridgePayload(items));await refreshSaves();}
            catch(error){notify(error);row.querySelectorAll('button').forEach(button=>button.disabled=false);}
          };
        }
      }
      panel.append(row);
    });
  };
  const renderJoin=backScreen=>{
    const back=$('joinBack');
    back.dataset.go=backScreen;
    back.setAttribute('aria-label',backScreen==='setup'?'Back to Adventure Setup':'Back to Load Adventure');
    const wrap=$('identityChoices');wrap.replaceChildren();
    state.save?.players.forEach(player=>{
      const button=document.createElement('button');button.className='identity-choice';
      button.innerHTML=`${avatar(player,'party-avatar')}<div><strong>${esc(player.character)}</strong><span>${esc(player.name)}</span></div><span class="pill">Join</span>`;
      button.onclick=async()=>{
        button.disabled=true;
        try{
          if(state.save.sessions.at(-1)?.ended_at) state.save=await request('saves/'+state.save.save.id+'/start-session',{playerId:player.id});
          state.identity=player.id;sessionStorage.setItem('tableforge-player',player.id);restoreDraft();render();await show('play');
        }catch(error){notify(error);button.disabled=false;}
      };wrap.append(button);
    });
  };
  const update=async (action,body,onError) => {
    if(state.updating || state.generating) return false;
    state.updating=true;
    render();
    try {state.save=await request('saves/'+state.save.save.id+'/'+action,body);return true;}
    catch(error){if(!onError?.(error))notify(error);return false;}
    finally {state.updating=false;render();}
  };
  let askDialog=null;
  const askDialogActive=dialog=>dialog&&askDialog===dialog&&state.pilot&&state.identity===dialog.playerId&&state.save?.save.id===dialog.saveId&&$('pilotThread')===dialog.thread;
  const renderAskThread = () => {
    const thread=$('pilotThread');
    if(!thread) return;
    const dialog=askDialog;
    if(!askDialogActive(dialog)){
      thread.replaceChildren();
      if($('pilotAsk')){$('pilotAsk').value='';$('pilotAsk').disabled=true;}
      if($('pilotSend'))$('pilotSend').disabled=true;
      return;
    }
    const atBottom=thread.scrollHeight-thread.scrollTop-thread.clientHeight<48;
    thread.replaceChildren();
    if(!dialog.messages.length){
      const empty=document.createElement('div');
      empty.className='muted';
      empty.textContent=dialog.loaded?'Ask a question about the adventure, rules, or what happens next.':'Loading your private conversation…';
      thread.append(empty);
    }
    for(const m of dialog.messages){
      const row=document.createElement('div');
      row.className='pilot-line'+(m.kind==='ai'?' ai':'');
      const name=document.createElement('strong');
      name.textContent=m.name;
      const header=document.createElement('div');
      header.className='pilot-line-header';
      header.append(name);
      const date=new Date(m.created_at);
      if(!Number.isNaN(date.getTime())){
        const time=document.createElement('time');
        time.dateTime=m.created_at;
        time.textContent=date.toLocaleTimeString([], {hour:'numeric',minute:'2-digit'});
        time.title=date.toLocaleString();
        header.append(time);
      }
      const body=document.createElement('div');
      body.className='markdown-body';
      body.innerHTML=TableForgeMarkdown.render(m.body);
      row.append(header, body);
      thread.append(row);
    }
    if(atBottom) thread.scrollTop=thread.scrollHeight;
    const send=$('pilotSend'), field=$('pilotAsk');
    const busy=state.asking||state.generating||!!state.save.activity?.aiDm;
    if(send) send.disabled=!dialog.loaded||!state.identity||!state.pilot||busy;
    if(field) field.disabled=busy;
  };
  const refreshAskThread=async(dialog=askDialog)=>{
    if(!askDialogActive(dialog)||dialog.loading)return;
    const revision=dialog.revision;
    dialog.loading=true;
    try{
      const result=await request(`saves/${dialog.saveId}/ask?playerId=${encodeURIComponent(dialog.playerId)}&pilot=true`);
      if(!askDialogActive(dialog)||revision!==dialog.revision)return;
      dialog.messages=result.pilot;dialog.loaded=true;
      $('askHistoryError').textContent='';renderAskThread();
    }catch(error){if(askDialogActive(dialog)&&revision===dialog.revision)$('askHistoryError').textContent=error.message;}
    finally{dialog.loading=false;}
  };
  const fillPilotThread=()=>{renderAskThread();refreshAskThread();};
  // Presence comes from the server so every browser sees the AI-DM and other players typing.
  const aiDmBusy=purpose=>(purpose==='advance'&&state.generating)||(purpose==='ask'&&state.asking)||state.save?.activity?.aiDm===purpose;
  const refreshChoiceButtons=()=>{
    for(const button of $('feedInner').querySelectorAll('.choice-button')){
      const message=state.save?.messages.find(item=>item.id===Number(button.dataset.messageId));
      button.disabled=!TableForgeMessageActions.canChoose(state,message,draftStale());
    }
  };
  const addChoiceToDraft=(messageId,playerId,letter)=>{
    if(state.publicSending)return;
    const message=state.save?.messages.find(item=>item.id===messageId);
    if(!TableForgeMessageActions.canChoose(state,message,draftStale()))return;
    const group=TableForgeMessageActions.groupsFor(message.choices,state.identity).find(item=>item.playerId===playerId);
    const option=group?.options.find(item=>item.letter===letter);
    if(!option)return;
    if(state.composerMode==='ooc')switchComposerMode('ic');
    if(draftStale())return;
    const composer=$('composer'),text=TableForgeMessageActions.appendText(composer.value,option.text);
    if(text.length>20000){notify(Error('This choice would exceed the 20,000-character message limit.'));return;}
    composer.value=text;
    composer.dispatchEvent(new Event('input',{bubbles:true}));
    composer.focus();
    composer.setSelectionRange(text.length,text.length);
  };
  let dotCount=1;
  const dots=()=>`<span class="typing-dots">${'.'.repeat(dotCount)}</span>`;
  const renderActivity=()=>{
    refreshChoiceButtons();
    const s=state.save,el=$('typingIndicator');if(!s||!el)return;
    const sceneImageIndicator=$('sceneImageIndicator');
    const sceneImageText=s.sceneImageGenerating?'Scene image incoming':'';
    if(sceneImageIndicator&&sceneImageIndicator.dataset.text!==sceneImageText){
      sceneImageIndicator.dataset.text=sceneImageText;
      sceneImageIndicator.innerHTML=sceneImageText?`<strong>${esc(sceneImageText)}</strong> ${dots()}`:'';
    }
    const names=s.players.filter(p=>p.id!==state.identity&&s.activity?.typing?.includes(p.id)).map(p=>p.character);
    const live=currentNarration();
    // An Advance past the normal context cap waits for an automatic summary first.
    // A summary before an Advance, or the end-of-adventure wrap-up, shows its own status line.
    const busyText=s.activity?.aiDm==='summary-advance'?'Summarizing the adventure':s.activity?.aiDm==='wrapup'?'Writing the adventure wrap-up':'';
    const summarizing=!!busyText;
    const narrating=!summarizing&&(aiDmBusy('advance')||live?.status==='waiting'||live?.status==='streaming')&&live?.status!=='failed';
    const who=summarizing||narrating&&!live?.text?'AI-DM':names.length>2?'Several players':names.join(' and ');
    const text=summarizing?busyText:who?`${who} ${names.length>1&&who!=='AI-DM'?'are':'is'} typing`:'';
    if(el.dataset.text!==text){
      el.dataset.text=text;
      el.classList.toggle('ai',who==='AI-DM');
      el.innerHTML=!text?'':summarizing?`<strong>${esc(text)}</strong> ${dots()}`:`<strong>${esc(who)}</strong>${esc(text.slice(who.length))} ${dots()}`;
    }
    $('tableStatus').textContent=summarizing?busyText+'…':narrating?(live?.text?'The AI-DM is narrating':'The AI-DM is typing'):`Session ${s.sessions.at(-1)?.number || 1} · ${combatPending()?'Combat paused':`${s.players.filter(p=>p.ready).length} of ${s.players.length} Ready`}`;
    const status=$('pilotAskStatus');
    if(status) status.innerHTML=aiDmBusy('ask')?'The AI-DM is typing '+dots():'';
  };
  const feedAtBottom=()=>{const feed=$('feed');return feed.scrollHeight-feed.scrollTop-feed.clientHeight<48;};
  // Shown whenever the reader is scrolled meaningfully above the latest message,
  // not only when something new arrives; the label notes unseen messages.
  const syncJumpLatest=()=>{
    const feed=$('feed'),button=$('jumpLatest');
    if(state.followLatest!==false)state.feedHasNew=false;
    const away=feed.scrollHeight-feed.scrollTop-feed.clientHeight>Math.max(160,feed.clientHeight/3);
    button.classList.toggle('hidden',state.followLatest!==false||!(away||state.feedHasNew));
    button.textContent=state.feedHasNew?'New messages · Jump to latest ↓':'Back to latest ↓';
  };
  const scrollFeedToLatest=()=>{$('feed').scrollTop=$('feed').scrollHeight;state.followLatest=true;syncJumpLatest();};
  // Follow a new or growing reply without pushing its start off screen (see readingTop).
  const followReply=(row,before=$('feed').scrollTop)=>{
    const feed=$('feed');
    const rowTop=row.getBoundingClientRect().top-feed.getBoundingClientRect().top+feed.scrollTop;
    feed.scrollTop=TableForgeLayout.readingTop({rowTop,before,scrollHeight:feed.scrollHeight,clientHeight:feed.clientHeight});
    state.followLatest=feedAtBottom();
    syncJumpLatest();
  };

  // The live row sits outside saved history. Save polling stays authoritative.
  let narrationView=null;
  const currentNarration=()=>{
    const event=narrationView?.event;
    const save=state.save,session=save?.sessions.at(-1);
    if(!event||narrationView.saveId!==save?.save.id||event.beat!==save.save.beat||
      event.sessionId!==session?.id||session.ended_at)return null;
    return event;
  };
  const renderNarration=()=>{
    const event=currentNarration(),row=$('narrationPreview'),body=$('narrationPreviewBody');
    const text=event?.text||'';
    const changed=body.narrationText!==text;
    if(changed){
      body.narrationText=text;
      body.innerHTML=text?TableForgeMarkdown.render(text,{preview:true}):'';
    }
    row.classList.toggle('hidden',!text);
    const status=$('narrationFailure');
    const failure=event?.status==='failed'?'The AI-DM narration was discarded.':'';
    if(status.textContent!==failure)status.textContent=failure;
    if(changed&&text){
      if(state.followLatest!==false)followReply(row);
      else{state.feedHasNew=true;syncJumpLatest();}
    }
  };
  const syncNarrationView=()=>{
    const save=state.save;
    const watch=save?.activity?.narrationStream && $('play').classList.contains('active') &&
      !document.hidden && typeof EventSource==='function';
    const saveId=watch?save.save.id:null;
    if((narrationView?.saveId??null)===saveId)return;
    if(narrationView)narrationView.source.close();
    narrationView=null;
    renderNarration();
    if(!saveId)return;

    const source=new EventSource('/api/saves/'+encodeURIComponent(saveId)+'/narration');
    const view={saveId,source,event:null};
    narrationView=view;
    source.onmessage=message=>{
      if(narrationView!==view || state.save?.save.id!==saveId)return;
      const next=JSON.parse(message.data),previous=view.event;
      if(next && previous?.attempt===next.attempt && previous.revision>=next.revision)return;
      if(next?.status==='committed' && previous?.attempt===next.attempt)next.text=previous.text;
      view.event=next;
      renderNarration();
      renderActivity();
      if(next && next.status!=='streaming')refreshTable(true);
    };
    source.onerror=()=>{
      if(narrationView!==view || state.save?.save.id!==saveId)return;
      view.event=null;
      renderNarration();
      renderActivity();
      refreshTable(true);
    };
  };
  document.addEventListener('visibilitychange',syncNarrationView);

  // Single left sidebar. Every width change TableForge makes first captures the
  // paragraph being read; a resize observer restores it after the text reflows.
  const feedAnchor=new TableForgeLayout.FeedAnchor({feed:$('feed'),isFollowing:()=>state.followLatest!==false});
  // The map view can be docked or float above the full conversation.
  const layoutUi={held:null,active:false,floating:false,collapsed:true,seenId:0,dismissed:false};
  let storage=null;try{storage=localStorage;}catch{/* Layout preferences are not remembered. */}
  const sidebar=TableForgeLayout.createSidebar({workarea:$('workarea'),sidebar:$('leftSidebar'),toggle:$('sidebarToggle'),divider:$('sidebarResize'),storage,beforeWidthChange:()=>feedAnchor.prepare()});
  const flag=(key,fallback)=>{try{const value=localStorage.getItem(key);return value===null?fallback:value==='true';}catch{return fallback;}};
  const keepFlag=(key,value)=>{try{localStorage.setItem(key,String(value));}catch{/* Not remembered. */}};
  // Whether this browser places things on the grid. It changes nothing for others.
  const SNAP_KEY='tableforge-map-snap';
  // Shared table map, shown in the map view. Pan and zoom stay on this screen;
  // the chosen map and the party token are shared through the save.
  const mapUi={assets:[],assetsFor:null,triedFor:null,loading:null,loadError:'',moves:new Map(),sending:null,edits:new Map(),editing:null,editTimer:null,linesOpen:false,lineJobs:new Map(),lineSending:null,lineTimer:null,linePreview:null,snap:flag(SNAP_KEY,true),undo:null,previewScale:null,timer:null,status:'',error:false,selectKey:'',restoredFor:null,revealsFor:null,live:null,seen:new WeakSet(),outline:[],lastColor:'red'};
  // The shared map arrives in save snapshots, action replies, and live updates,
  // in any order. Each report is weighed once against the newest one held.
  const applyMap=(saveId,incoming,live=false)=>{
    if(!incoming||mapUi.seen.has(incoming))return false;
    mapUi.seen.add(incoming);
    const held=mapUi.live?.saveId===saveId?mapUi.live.map:null,map=TableForgeMap.newerMap(held,incoming,live);
    mapUi.live={saveId,map};
    return map!==held;
  };
  const sharedMap=()=>{
    const s=state.save;if(!s)return {assetId:null,tokens:{}};
    applyMap(s.save.id,s.tableMap);
    return mapUi.live?.saveId===s.save.id?mapUi.live.map:{assetId:null,tokens:{}};
  };
  // A cartridge map is named by its file, shown without the extension ("Amberrun Cathedral battlemap").
  const mapAssetName=asset=>asset.name||asset.path.split('/').at(-1).replace(/\.(png|jpe?g|webp|gif)$/i,'');
  const mapOpen=()=>!$('mapPanel').classList.contains('hidden');
  const mapHasKeyboard=event=>!layoutUi.floating||$('mapPanel').contains(event.target);
  const showMapPanel=()=>{$('mapPanel').classList.toggle('hidden',!layoutUi.active);sidebar.refresh();};
  const restoreTableMap=()=>{
    const saveId=state.save?.save.id;if(!saveId||mapUi.restoredFor===saveId)return;
    mapUi.restoredFor=saveId;mapUi.assets=[];mapUi.assetsFor=null;mapUi.triedFor=null;mapUi.revealsFor=null;mapUi.status='';mapUi.live=null;mapUi.seen=new WeakSet();mapUi.moves.clear();mapUi.edits.clear();mapUi.lineJobs.clear();mapUi.linesOpen=false;mapUi.linePreview=null;mapUi.undo=null;mapUi.previewScale=null;setMapTool(null);mapUi.assetShown=null;mapView.setImage(null);
    let held=null;
    try{held=TableForgeLayout.parseView(localStorage.getItem(viewKey(saveId)));}catch{/* Starts in chat. */}
    Object.assign(layoutUi,{held,active:false,floating:false,collapsed:true,seenId:latestMessageId(),dismissed:false});
    $('workarea').classList.remove('map-view','map-floating','chat-collapsed','tool-open');$('mainChat').inert=false;
    $('mapChatResize').classList.add('hidden');
    showMapPanel();syncMapLink();
  };
  // Moves are sent one at a time. Until the server answers, this screen keeps
  // showing each token where it was put.
  const heldMove=(id,assetId)=>{
    const move=mapUi.moves.get(id)||(mapUi.sending?.id===id?mapUi.sending:null);
    return move?.assetId===assetId?move:null;
  };
  const mapAction=async(saveId,body,failure)=>{
    try{
      // The Pilot flag lets the server keep fog changes to Pilot Mode.
      const next=await request(`saves/${saveId}/table-map`,{playerId:state.identity,reply:'map',pilot:state.pilot===true,...body});
      if(state.save?.save.id!==saveId)return false;
      applyMap(saveId,next);mapUi.status='';mapUi.error=false;
      // A renamed or recolored token may be listed in the turn order.
      if((body.op==='update'||body.op==='duplicate')&&state.save.turnOrder)refreshTable(true);
      return true;
    }catch(error){
      // The map keeps showing what the server last confirmed.
      mapUi.status=`${failure}: ${error.message}`;mapUi.error=true;return false;
    }finally{renderTableMap();}
  };
  const sendTokenMoves=async()=>{
    if(mapUi.sending)return;
    const job=mapUi.moves.values().next().value;if(!job)return;
    mapUi.moves.delete(job.id);mapUi.sending=job;
    try{
      const next=await request(`saves/${job.saveId}/table-map`,{playerId:job.playerId,op:'move',objectId:job.id,reply:'map',pilot:state.pilot===true,assetId:job.assetId,x:job.point.x,y:job.point.y});
      if(state.save?.save.id===job.saveId){
        applyMap(job.saveId,next);mapUi.status='';mapUi.error=false;
        // Undo expects the object where the server put it: a drawing pushed against
        // the parking edge stops short of where it was dragged.
        const placed=next.objects?.[job.assetId]?.find(object=>object.id===job.id);
        const after=placed?{x:placed.x,y:placed.y}:job.point;
        if(job.before)mapUi.undo={type:'move',saveId:job.saveId,assetId:job.assetId,id:job.id,before:job.before,after,fog:fogAmong([job.id])};
      }
    }catch(error){
      mapUi.status=`Couldn’t move the token: ${error.message}`;mapUi.error=true;mapUi.moves.delete(job.id);
    }finally{mapUi.sending=null;}
    renderTableMap();
    if(mapUi.moves.size)return sendTokenMoves();
  };
  const moveToken=(id,point,before=null)=>{
    const saveId=state.save?.save.id,assetId=sharedMap().assetId;
    if(!saveId||!assetId||!state.identity)return;
    // Arrow-key presses are batched briefly: the last position wins, and undo returns to the first.
    const queued=mapUi.moves.get(id);
    // Settling back where it was is no move; the redraw returns it.
    if(before&&!queued&&Math.abs(before.x-point.x)<1e-9&&Math.abs(before.y-point.y)<1e-9)return renderTableMap();
    mapUi.moves.set(id,{saveId,assetId,id,point,before:queued?queued.before:before,playerId:state.identity});
    renderTableMap();
    clearTimeout(mapUi.timer);mapUi.timer=setTimeout(sendTokenMoves,150);
  };
  const pointerUi={remote:[],received:0,scope:null,pointerId:null};
  const pointerSender=new TableForgeMap.PointerSender({send:({saveId,...payload})=>request(`saves/${saveId}/map-pointer`,payload)});
  const mapView=new TableForgeMap.TableMapView({stage:$('mapStage'),layer:$('mapLayer'),image:$('mapImage'),token:$('mapToken'),markers:$('mapMarkers'),
    onMove:(id,point,before)=>id.endsWith(END)?resizeShape(id.slice(0,-END.length),point):moveToken(id,snappedMove(id,point),before),onSelect:()=>{mapUi.status='';mapUi.opacityPreview=null;renderTableMap();},
    onPaint:()=>{paintOverlay();paintMapPointers();},onSketch:(sketch,done)=>sketched(sketch,done)});
  const mapPieces=()=>{const shared=sharedMap();return (shared.objects?.[shared.assetId]||[]).filter(object=>object.kind==='marker'||object.kind==='character');};
  const mapShapes=()=>{const shared=sharedMap();return (shared.objects?.[shared.assetId]||[]).filter(object=>object.kind==='shape');};
  // Boxes and outlines drawn by hand, fog among them.
  const mapDrawings=()=>{const shared=sharedMap();return (shared.objects?.[shared.assetId]||[]).filter(object=>object.kind==='drawing');};
  const isFog=drawing=>drawing.props.color===TableForgeShapes.FOG;
  const defaultOpacity=color=>color===TableForgeShapes.FOG ? .75 : .28;
  const newOpacity={area:defaultOpacity('red'),fog:defaultOpacity(TableForgeShapes.FOG)};
  const newOpacityKey=()=>$('mapShapeColor').value===TableForgeShapes.FOG?'fog':'area';
  const fillOpacity=props=>props.opacity??defaultOpacity(props.color);
  const drawingStyle=()=>({color:$('mapShapeColor').value,opacity:newOpacity[newOpacityKey()]});
  const opacitySliderValue=id=>Number($(id).value)/100;
  const displayOpacity=(id,opacity)=>{
    const slider=$(id);
    if(opacity!==undefined)slider.value=String(Math.round(opacity*100));
    slider.nextElementSibling.value=`${slider.value}%`;
  };
  const fogAmong=ids=>mapDrawings().some(drawing=>isFog(drawing)&&ids.includes(drawing.id));
  // Players never select or move fog; Pilot Mode does.
  const handledDrawings=()=>mapDrawings().filter(drawing=>state.pilot||!isFog(drawing));
  const DRAW_TOOLS=TableForgeShapes.DRAW_KINDS,AREA_TOOLS=[...TableForgeShapes.KINDS,...DRAW_TOOLS];
  const mapGridNow=()=>{const shared=sharedMap();return shared.grids?.[shared.assetId]||null;};
  const imageSize=()=>({w:$('mapImage').naturalWidth,h:$('mapImage').naturalHeight});
  // A placed area as this screen should show it: with its changes still on the way.
  const shownShape=shape=>({...shape,props:{...shape.props,
    ...(mapUi.editing?.id===shape.id?mapUi.editing.changes:{}),...mapUi.edits.get(shape.id)?.changes}});
  const shapeNow=id=>{const shape=mapShapes().find(item=>item.id===id);return shape?shownShape(shape):null;};
  const drawingNow=id=>{const drawing=handledDrawings().find(item=>item.id===id);return drawing?shownShape(drawing):null;};
  // An area attached to a token is shown beside it while that token is dragged or its move is on the way.
  const carried=shape=>{
    const id=shape.props.attachedTo,token=id&&mapPieces().find(piece=>piece.id===id);
    const item=token&&mapView.item(id),own=mapView.item(shape.id);
    if(!token||(own&&mapView.dragging(own)))return shape;
    const live=(mapView.dragging(item)?item.position:null)||heldMove(id,sharedMap().assetId)?.point;
    return live?{...shape,x:shape.x+live.x-token.x,y:shape.y+live.y-token.y}:shape;
  };
  // The second dot on a selected area, at its far end.
  const END='~end';
  const endHandle=shape=>{
    const grid=mapGridNow(),size=imageSize();
    return {id:shape.id+END,owner:shape.id,kind:'shape',...TableForgeShapes.farEnd(shape,grid,size),spaces:0.45,
      step:()=>TableForgeShapes.squareStep(grid,size),name:`Resize ${TableForgeShapes.describe(shape.props)}`,
      hint:'Drag, or use the arrow keys, to resize and turn it for everyone.',props:{color:'gold'}};
  };
  const editShape=(id,changes)=>{
    const saveId=state.save?.save.id,assetId=sharedMap().assetId,shape=shapeNow(id)||drawingNow(id);
    if(!saveId||!assetId||!state.identity||!shape)return;
    const before=key=>key==='opacity'?fillOpacity(shape.props):shape.props[key]??null;
    const differing=Object.entries(changes).filter(([key,value])=>before(key)!==value);
    if(differing.length){
      // Quick presses are batched: the last value wins, and undo returns to the first.
      const queued=mapUi.edits.get(id),job=queued||{saveId,assetId,id,playerId:state.identity,fog:isFog(shape),changes:{},before:{}};
      // Undo puts back null for a detail that was unset, such as an area that was not attached.
      for(const [key,value] of differing){if(!(key in job.before))job.before[key]=before(key);job.changes[key]=value;}
      mapUi.edits.set(id,job);
      clearTimeout(mapUi.editTimer);mapUi.editTimer=setTimeout(sendShapeEdits,150);
    }
    // Redrawn either way, so a handle dropped between squares returns to the end.
    renderTableMap();
  };
  const sendShapeEdits=async()=>{
    if(mapUi.editing)return;
    const job=mapUi.edits.values().next().value;if(!job)return;
    mapUi.edits.delete(job.id);mapUi.editing=job;
    try{
      const next=await request(`saves/${job.saveId}/table-map`,{playerId:job.playerId,op:'update',objectId:job.id,reply:'map',assetId:job.assetId,props:job.changes,pilot:state.pilot===true});
      if(state.save?.save.id===job.saveId){
        applyMap(job.saveId,next);mapUi.status='';mapUi.error=false;
        mapUi.undo={type:'edit',saveId:job.saveId,assetId:job.assetId,id:job.id,before:job.before,after:job.changes,fog:job.fog};
      }
    }catch(error){
      mapUi.status=`Couldn’t change the area: ${error.message}`;mapUi.error=true;mapUi.edits.delete(job.id);
    }finally{mapUi.editing=null;}
    renderTableMap();
    if(mapUi.edits.size)return sendShapeEdits();
  };
  const resizeShape=(id,point)=>{
    const shape=shapeNow(id),grid=mapGridNow();if(!shape||!grid)return;
    const start={...shape,...heldMove(id,sharedMap().assetId)?.point};
    editShape(id,TableForgeShapes.reshape(shape.props.shape,start,point,grid,imageSize())||{});
  };
  // A shape is moved by the dot at its start.
  const shapeHandle=shape=>({id:shape.id,kind:'shape',x:shape.x,y:shape.y,updatedBy:shape.updatedBy,spaces:0.45,
    attached:!!shape.props.attachedTo&&mapPieces().some(piece=>piece.id===shape.props.attachedTo),
    step:()=>{const grid=snapGrid();return grid?TableForgeShapes.anchorStep(grid,imageSize()):null;},name:TableForgeShapes.describe(shape.props),props:{color:shape.props.color}});
  // The grid to place things on here: none while snapping is off or unset.
  const snapGrid=()=>mapUi.snap&&mapView.ready()?mapGridNow():null;
  const settled=(point,spaces)=>{const grid=snapGrid();return grid?TableForgeShapes.snapToken(point,spaces,grid,imageSize()):point;};
  // One arrow press moves a snapping token a square.
  const tokenStep=()=>{const grid=snapGrid();return grid?TableForgeShapes.squareStep(grid,imageSize()):null;};
  mapView.party.step=tokenStep;
  const snappedMove=(id,point)=>{
    const grid=snapGrid();if(!grid||mapDrawings().some(drawing=>drawing.id===id))return point;
    if(mapShapes().some(shape=>shape.id===id))return TableForgeShapes.snapAnchor(point,grid,imageSize());
    // A dragged token may also stand where grid lines cross; new tokens start in a square.
    return TableForgeShapes.snapToken(point,mapPieces().find(piece=>piece.id===id)?.props.size||1,grid,imageSize(),{crossings:true});
  };
  // What the server needs to settle the pieces it places itself.
  const snapRequest=()=>snapGrid()?{snap:true,aspect:imageSize().w/imageSize().h}:{};
  const LINE_COLORS={white:'#ffffff',...TableForgeMap.COLORS};
  // A map's grid lines as this screen should show them: with its changes still on the way.
  const shownLines=grid=>{
    const assetId=sharedMap().assetId;
    return {...TableForgeShapes.linesOf(grid),
      ...(mapUi.lineSending?.assetId===assetId?mapUi.lineSending.lines:{}),...mapUi.lineJobs.get(assetId)?.lines,
      ...(mapUi.linePreview?.assetId===assetId?mapUi.linePreview.lines:{})};
  };
  const changeLines=lines=>{
    const saveId=state.save?.save.id,assetId=sharedMap().assetId;
    if(!saveId||!assetId||!state.identity||!mapGridNow())return;
    // Quick changes are batched, and the last value of each wins.
    const job=mapUi.lineJobs.get(assetId)||{saveId,assetId,playerId:state.identity,lines:{}};
    Object.assign(job.lines,lines);mapUi.lineJobs.set(assetId,job);mapUi.linePreview=null;
    clearTimeout(mapUi.lineTimer);mapUi.lineTimer=setTimeout(sendLines,150);
    renderTableMap();
  };
  const sendLines=async()=>{
    if(mapUi.lineSending)return;
    const job=mapUi.lineJobs.values().next().value;if(!job)return;
    mapUi.lineJobs.delete(job.assetId);mapUi.lineSending=job;
    try{
      const next=await request(`saves/${job.saveId}/table-map`,{playerId:job.playerId,op:'lines',reply:'map',assetId:job.assetId,lines:job.lines});
      if(state.save?.save.id===job.saveId){applyMap(job.saveId,next);mapUi.status='';mapUi.error=false;}
    }catch(error){
      mapUi.status=`Couldn’t change the grid lines: ${error.message}`;mapUi.error=true;
    }finally{mapUi.lineSending=null;}
    renderTableMap();
    if(mapUi.lineJobs.size)return sendLines();
  };
  const gridPaths=(grid,size,view)=>{
    const stage=$('mapStage'),drawn=TableForgeShapes.gridLines({...grid,lines:shownLines(grid)},size,view,{w:stage.clientWidth,h:stage.clientHeight});
    if(!drawn)return '';
    const dashes=drawn.dash?` stroke-dasharray="${drawn.dash.join(' ')}"`:'';
    const path=strokes=>`<path d="${strokes.d}"${dashes} stroke-dashoffset="${strokes.offset}"/>`;
    // The group fades as one, so crossings are no darker than the rest.
    return `<g class="grid-lines" opacity="${drawn.opacity}" stroke="${LINE_COLORS[drawn.color]||LINE_COLORS.black}" stroke-width="${drawn.width}" stroke-linecap="${drawn.round?'round':'butt'}">${path(drawn.upright)}${path(drawn.level)}</g>`;
  };
  // Grid lines and areas are drawn under the tokens; the ruler and the grid box over them.
  const paintOverlay=()=>{
    const overlay=$('mapOverlay'),above=$('mapRuler');
    if(!mapView.ready()){overlay.innerHTML=above.innerHTML='';return;}
    const size=imageSize(),grid=mapGridNow(),view=mapView.view;
    const at=p=>({x:view.x+p.x*view.scale,y:view.y+p.y*view.scale});
    const onScreen=point=>at({x:point.x*size.w,y:point.y*size.h});
    const label=(point,text)=>`<text x="${point.x}" y="${point.y}">${esc(text)}</text>`;
    const opacityAttr=(props,id)=>{
      const preview=mapUi.opacityPreview;
      const value=preview&&preview.id===id?preview.value:fillOpacity(props);
      return `fill-opacity="${value}"`;
    };
    const area=(shape,classes)=>{
      const drawn=TableForgeShapes.outline(shape,grid,size),color=TableForgeMap.COLORS[shape.props.color]||TableForgeMap.COLORS.red;
      const style=`class="area${classes}" fill="${color}" stroke="${color}" ${opacityAttr(shape.props,shape.id)}`;
      let tag,geometry,middle;
      if(drawn.circle){
        middle=at(drawn.circle);tag='circle';geometry=`cx="${middle.x}" cy="${middle.y}" r="${drawn.circle.r*view.scale}"`;
        middle={x:middle.x,y:middle.y-Math.min(drawn.circle.r*view.scale/2,40)};
      }else{
        const points=drawn.points.map(at);
        tag='polygon';geometry=`points="${points.map(p=>`${p.x},${p.y}`).join(' ')}"`;
        middle={x:points.reduce((sum,p)=>sum+p.x,0)/points.length,y:points.reduce((sum,p)=>sum+p.y,0)/points.length};
      }
      // An attached area's start can be covered by a token. Its outline is another way to select it.
      const hit=shape.props.attachedTo?`<${tag} class="map-area-hit" data-map-area="${esc(shape.id)}" ${geometry}/>`:'';
      return `<${tag} ${style} ${geometry}/>`+label(middle,TableForgeShapes.describe(shape.props))+hit;
    };
    const corners=points=>points.map(point=>{const p=onScreen(point);return `${p.x},${p.y}`;}).join(' ');
    // A drawing follows its handle while that is dragged or its move is on the way.
    const drawing=item=>{
      item=shownShape(item);
      const handle=mapView.item(item.id),live=(handle&&mapView.dragging(handle)?handle.position:null)||heldMove(item.id,sharedMap().assetId)?.point;
      const points=corners(TableForgeShapes.drawingCorners(item.props,live?live.x-item.x:0,live?live.y-item.y:0));
      const selected=mapView.selected===item.id?' selected':'';
      if(isFog(item)){
        if(!state.pilot)return `<polygon class="fog" points="${points}"/>`;
        return `<polygon class="fog see-through${selected}" ${opacityAttr(item.props,item.id)} points="${points}"/><polygon class="map-area-hit" data-map-area="${esc(item.id)}" points="${points}"/>`;
      }
      const color=TableForgeMap.COLORS[item.props.color]||TableForgeMap.COLORS.red;
      return `<polygon class="area${selected}" fill="${color}" stroke="${color}" ${opacityAttr(item.props,item.id)} points="${points}"/><polygon class="map-area-hit" data-map-area="${esc(item.id)}" points="${points}"/>`;
    };
    // What a box or outline being drawn will look like.
    const draft=props=>{
      const points=corners(TableForgeShapes.drawingCorners(props));
      if(props.color===TableForgeShapes.FOG)return state.pilot?`<polygon class="fog sketch" ${opacityAttr(props)} points="${points}"/>`:'';
      const color=TableForgeMap.COLORS[props.color]||TableForgeMap.COLORS.red;
      return `<polygon class="area sketch" fill="${color}" stroke="${color}" ${opacityAttr(props)} points="${points}"/>`;
    };
    let html='',over='';
    if(grid)html+=gridPaths(grid,size,view);
    for(const item of mapDrawings())html+=drawing(item);
    if(grid){
      for(const shape of mapShapes()){
        let drawn={...shownShape(shape),...mapView.item(shape.id)?.position};
        const riding=carried(shownShape(shape));
        if(riding.x!==shape.x||riding.y!==shape.y){drawn={...drawn,x:riding.x,y:riding.y};mapView.follow(shape.id,riding);}
        const end=mapView.item(shape.id+END);
        if(end&&mapView.dragging(end)){
          const next=TableForgeShapes.reshape(drawn.props.shape,drawn,end.position,grid,size);
          if(next)drawn={...drawn,props:{...drawn.props,...next}};
        }else if(end)mapView.follow(end.id,TableForgeShapes.farEnd(drawn,grid,size));
        html+=area(drawn,mapView.selected===shape.id?' selected':'');
      }
    }
    const sketch=mapUi.sketch;
    if(sketch&&mapUi.tool==='grid'){
      const a=onScreen(sketch.from),b=onScreen(sketch.to);
      over=`<rect class="grid-box" x="${Math.min(a.x,b.x)}" y="${Math.min(a.y,b.y)}" width="${Math.abs(b.x-a.x)}" height="${Math.abs(b.y-a.y)}"/>`;
    }else if(sketch&&grid&&mapUi.tool==='ruler'){
      const end=point=>mapUi.snap?TableForgeShapes.snapCenter(point,grid,size):point;
      const from=end(sketch.from),to=end(sketch.to);
      const a=onScreen(from),b=onScreen(to);
      over=`<line class="rule" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"/><circle class="end" cx="${a.x}" cy="${a.y}" r="4"/><circle class="end" cx="${b.x}" cy="${b.y}" r="4"/>`+
        label({x:b.x,y:b.y-12},TableForgeShapes.measureText(TableForgeShapes.measure(from,to,grid,size)));
    }else if(sketch&&mapUi.tool==='rect'){
      const box=TableForgeShapes.boxFromDrag(sketch.from,sketch.to);
      if(box)html+=draft({...box,...drawingStyle()});
    }else if(sketch&&grid&&TableForgeShapes.KINDS.includes(mapUi.tool)){
      const shape=TableForgeShapes.shapeFromDrag(mapUi.tool,sketch.from,sketch.to,grid,size,mapUi.snap);
      if(shape)html+=area({...shape,props:{...shape.props,...drawingStyle()}},' sketch');
    }
    if(mapUi.tool==='polygon'&&mapUi.outline.length){
      // The outline so far, to where the pointer is pressed now. The first corner closes it.
      const placed=[...mapUi.outline,...(sketch?[sketch.to]:[])],screen=placed.map(onScreen);
      over+=`<polyline class="outline-draft" points="${screen.map(p=>`${p.x},${p.y}`).join(' ')}"/>`+
        screen.slice(0,mapUi.outline.length).map((p,i)=>`<circle class="outline-corner${i?'':' first'}" cx="${p.x}" cy="${p.y}" r="4"/>`).join('');
    }
    overlay.innerHTML=html;above.innerHTML=over;
  };
  const TOOL_HINTS={ruler:'Drag across the map to measure. Only you see the ruler.',circle:'Drag from the center outward.',
    cone:'Drag from the caster toward where the cone points.',line:'Drag from the start of the line to its end.',
    square:'Drag from one corner toward the opposite corner.',
    rect:'Drag from one corner to the opposite corner. Press Escape when you’re done drawing.',
    polygon:'Click each corner. Click the first corner again, or press Enter, to finish. Backspace takes back a corner; Escape stops drawing.',grid:'Drag a box across a block of the map’s squares, corner to corner. Zoom in first for a closer fit.'};
  // Fog is a color for drawings, offered only in Pilot Mode.
  const syncShapeColors=()=>{
    const select=$('mapShapeColor'),offer=state.pilot===true&&DRAW_TOOLS.includes(mapUi.tool);
    const option=select.querySelector('option[value="fog"]');
    if(offer&&!option){select.insertAdjacentHTML('afterbegin','<option value="fog">fog</option>');}
    if(!offer&&option){const fog=select.value==='fog';option.remove();if(fog)select.value=mapUi.lastColor||'red';}
    displayOpacity('mapNewOpacity',newOpacity[newOpacityKey()]);
  };
  const toolHint=()=>(TOOL_HINTS[mapUi.tool]||'')+(DRAW_TOOLS.includes(mapUi.tool)&&$('mapShapeColor').value==='fog'?' Players see fog as solid black; in Pilot Mode you see through it.':'');
  function setMapTool(tool){
    mapUi.tool=tool;mapUi.sketch=null;mapUi.outline=[];mapView.setDrawing(!!tool);syncShapeColors();
    if(tool&&mapUi.linesOpen)setLinesOpen(false);
    for(const button of document.querySelectorAll('[data-map-tool]'))button.setAttribute('aria-pressed',String(button.dataset.mapTool===tool));
    // Move is the rail's resting tool; Area shows its shapes only while one is chosen.
    const area=AREA_TOOLS.includes(tool);
    if(area)mapUi.lastArea=tool;
    $('mapMove').setAttribute('aria-pressed',String(!tool));
    $('mapAreaButton').setAttribute('aria-pressed',String(area));
    $('mapAreaOptions').classList.toggle('hidden',!area);
    $('mapDrawHint').textContent=toolHint();$('mapDrawHint').classList.toggle('hidden',!tool);
    paintOverlay();
  }
  const sketched=(sketch,done)=>{
    const saveId=state.save?.save.id,assetId=sharedMap().assetId,grid=mapGridNow(),tool=mapUi.tool;
    // The ruler's last reading and the grid box stay up after the drag.
    mapUi.sketch=done&&tool!=='ruler'&&tool!=='grid'?null:sketch;
    paintOverlay();
    if(!done||!sketch||!saveId||!assetId||tool==='ruler')return;
    if(tool==='grid')return gridForm(saveId,assetId,sketch);
    if(tool==='rect'){
      const box=TableForgeShapes.boxFromDrag(sketch.from,sketch.to);
      // Drawing stays on, so room after room can be covered in a row.
      return box?drawOnMap(box):undefined;
    }
    if(tool==='polygon')return addCorner(sketch.to);
    const shape=TableForgeShapes.shapeFromDrag(tool,sketch.from,sketch.to,grid,imageSize(),mapUi.snap);
    if(!shape)return;
    // One shape per choice of tool, so a stray drag afterwards pans the map.
    const props={...shape.props,...drawingStyle()};
    setMapTool(null);
    mapAction(saveId,{op:'shape',assetId,objectId:newRequestId(),x:shape.x,y:shape.y,props},'Couldn’t add the area');
  };
  const drawOnMap=async shape=>{
    const saveId=state.save?.save.id,assetId=sharedMap().assetId,objectId=newRequestId();if(!saveId||!assetId)return;
    const props={...shape,...drawingStyle()};
    if(await mapAction(saveId,{op:'draw',assetId,objectId,props},'Couldn’t draw that')){
      mapUi.undo={type:'draw',saveId,assetId,ids:[objectId],fog:props.color===TableForgeShapes.FOG};renderTableMap();
    }
  };
  // A press near the first corner closes the outline. "Near" is on screen, so it works at any zoom.
  const addCorner=point=>{
    const first=mapUi.outline[0],size=imageSize(),scale=mapView.view.scale;
    if(first&&mapUi.outline.length>=3&&Math.hypot((point.x-first.x)*size.w*scale,(point.y-first.y)*size.h*scale)<=12)return finishOutline();
    if(mapUi.outline.length>=64){mapUi.status='An outline has up to 64 corners. Click the first corner to finish it.';mapUi.error=true;renderTableMap();return;}
    mapUi.outline.push(point);paintOverlay();
  };
  function finishOutline(){
    const points=mapUi.outline;
    if(points.length<3||TableForgeShapes.outlineArea(points)<1e-6){mapUi.status='An outline needs at least 3 corners that enclose some ground.';mapUi.error=true;renderTableMap();return;}
    mapUi.outline=[];paintOverlay();
    drawOnMap({shape:'polygon',points:points.map(point=>[point.x,point.y])});
  }
  const gridForm=(saveId,assetId,sketch)=>{
    const size=imageSize(),held=mapGridNow();
    if(!TableForgeShapes.gridFromDrag(sketch.from,sketch.to,1,5,size))return;
    modal(`<h3>Set the grid</h3><form id="gridForm"><label>Squares across the box you dragged<input id="gridCount" type="number" min="1" max="100" step="1" value="1" required></label><label>Feet per square<input id="gridFeet" type="number" min="1" max="1000" step="any" value="${held?.feet||5}" required></label><p id="gridError" class="binding-issue" role="alert"></p><div class="actions"><button class="btn" type="button" data-close>Cancel</button>${held?'<button class="btn warn" type="button" id="gridRemove">Remove grid</button>':''}<button class="btn primary" type="submit">Save grid</button></div></form>`);
    $('gridCount').select();
    const send=grid=>{$('modalRoot').replaceChildren();setMapTool(null);mapAction(saveId,{op:'grid',assetId,grid},'Couldn’t set the grid');};
    if(held)$('gridRemove').onclick=()=>send(null);
    $('gridForm').onsubmit=event=>{
      event.preventDefault();
      const grid=TableForgeShapes.gridFromDrag(sketch.from,sketch.to,Number($('gridCount').value),Number($('gridFeet').value),size);
      if(!grid||grid.size<0.005||grid.size>0.5){$('gridError').textContent='Those squares come out too small or too large. Check the count, or drag the box again.';return;}
      send(grid);
    };
  };
  const paintLinesPanel=()=>{
    const grid=mapGridNow();
    if(!grid)mapUi.linesOpen=false;
    $('mapLines').classList.toggle('hidden',!mapUi.linesOpen);
    $('mapLinesButton').setAttribute('aria-expanded',String(mapUi.linesOpen));
    if(!mapUi.linesOpen)return;
    const lines=shownLines(grid);
    $('mapLinesShow').checked=lines.show;
    $('mapLinesColor').value=lines.color;$('mapLinesStyle').value=lines.style;
    $('mapLinesOpacity').value=String(Math.round(lines.opacity*100));$('mapLinesWidth').value=String(lines.width);
    for(const id of ['mapLinesColor','mapLinesStyle','mapLinesOpacity','mapLinesWidth'])$(id).disabled=!lines.show;
  };
  function setLinesOpen(open){
    mapUi.linesOpen=open;mapUi.linePreview=null;
    paintLinesPanel();paintOverlay();
  }
  const options=(names,chosen)=>names.map(name=>`<option value="${name}"${name===chosen?' selected':''}>${name}</option>`).join('');
  $('mapLinesColor').innerHTML=options(Object.keys(LINE_COLORS),TableForgeShapes.NEW_LINES.color);
  $('mapLinesStyle').innerHTML=options(TableForgeShapes.LINE_STYLES,TableForgeShapes.NEW_LINES.style);
  $('mapLinesButton').onclick=()=>{
    if(mapUi.linesOpen)return setLinesOpen(false);
    if(!state.pilot)return;
    setMapTool(null);
    // Lines are drawn from the grid, so it comes first.
    if(!mapGridNow()){setMapTool('grid');$('mapDrawHint').textContent=`First, set this map’s grid. ${TOOL_HINTS.grid}`;return;}
    setLinesOpen(true);
  };
  // Pieces already on the map stay put until someone moves them.
  $('mapSnap').onclick=()=>{mapUi.snap=!mapUi.snap;keepFlag(SNAP_KEY,mapUi.snap);renderTableMap();paintOverlay();};
  $('mapLinesShow').onchange=()=>changeLines({show:$('mapLinesShow').checked});
  $('mapLinesColor').onchange=()=>changeLines({color:$('mapLinesColor').value});
  $('mapLinesStyle').onchange=()=>changeLines({style:$('mapLinesStyle').value});
  // A slider shows its effect here while dragged, and is shared when let go.
  for(const [id,key,scale] of [['mapLinesOpacity','opacity',100],['mapLinesWidth','width',1]]){
    const slider=$(id),value=()=>({[key]:Number(slider.value)/scale});
    slider.oninput=()=>{
      const assetId=sharedMap().assetId;
      mapUi.linePreview={assetId,lines:{...(mapUi.linePreview?.assetId===assetId?mapUi.linePreview.lines:{}),...value()}};
      paintOverlay();
    };
    slider.onchange=()=>changeLines(value());
  }
  $('mapShapeColor').innerHTML=$('mapShapeRecolor').innerHTML=Object.keys(TableForgeMap.COLORS).map(name=>`<option value="${name}"${name==='red'?' selected':''}>${name}</option>`).join('');
  $('mapShapeColor').onchange=()=>{
    if($('mapShapeColor').value!=='fog')mapUi.lastColor=$('mapShapeColor').value;
    displayOpacity('mapNewOpacity',newOpacity[newOpacityKey()]);
    if(mapUi.tool)$('mapDrawHint').textContent=toolHint();
    paintOverlay();
  };
  $('mapNewOpacity').oninput=()=>{
    newOpacity[newOpacityKey()]=opacitySliderValue('mapNewOpacity');
    displayOpacity('mapNewOpacity');paintOverlay();
  };
  $('mapSelectedOpacity').oninput=()=>{
    mapUi.opacityPreview={id:mapView.selected,value:opacitySliderValue('mapSelectedOpacity')};
    displayOpacity('mapSelectedOpacity');paintOverlay();
  };
  $('mapSelectedOpacity').onchange=()=>{
    const preview=mapUi.opacityPreview;
    mapUi.opacityPreview=null;
    if(preview?.id&&preview.id===mapView.selected)editShape(preview.id,{opacity:preview.value});
  };
  $('mapShapeRecolor').onchange=()=>editShape(mapView.selected,{color:$('mapShapeRecolor').value});
  // The area then moves along whenever that token moves, for everyone.
  $('mapShapeAttach').onchange=()=>{
    const id=mapView.selected,shape=shapeNow(id),to=$('mapShapeAttach').value||null;
    if(shape&&(shape.props.attachedTo??null)!==to)editShape(id,{attachedTo:to});
  };
  $('mapShapeDetach').onclick=()=>editShape(mapView.selected,{attachedTo:null});
  $('mapShapeFeet').onchange=()=>{
    const field=$('mapShapeFeet'),feet=Number(field.value),id=field.dataset.shape;
    if(field.value.trim()&&feet>=1&&feet<=1000)return editShape(id,{feet});
    mapUi.status='A shape runs 1 to 1000 feet.';mapUi.error=true;field.dataset.shape='';renderTableMap();
  };
  const chooseMapTool=tool=>{
    if(!tool||mapUi.tool===tool)return setMapTool(null);
    if(DRAW_TOOLS.includes(tool)){
      if(mapUi.setupOpen!==false&&state.pilot){mapUi.setupOpen=false;renderTableMap();}
      return setMapTool(tool);
    }
    // Setting the grid is map setup, which is a Pilot control.
    if(!mapGridNow()&&!state.pilot){setMapTool(null);mapUi.status='A Pilot needs to set this map’s grid first.';mapUi.error=true;renderTableMap();return;}
    // Sizes in feet need to know how big a square is on this map.
    if(tool!=='grid'&&!mapGridNow()){openMapSetup(true);setMapTool('grid');$('mapDrawHint').textContent=`First, set this map’s grid. ${TOOL_HINTS.grid}`;return;}
    // Measuring or marking closes the setup panel, so only one panel floats over the map.
    if(tool!=='grid'&&mapUi.setupOpen!==false&&state.pilot){mapUi.setupOpen=false;renderTableMap();}
    setMapTool(tool);
  };
  for(const button of document.querySelectorAll('[data-map-tool]'))button.onclick=()=>chooseMapTool(button.dataset.mapTool);
  $('mapMove').onclick=()=>chooseMapTool(null);
  // Without a grid, Area opens on drawing, which needs none, rather than on grid setup.
  $('mapAreaButton').onclick=()=>chooseMapTool(AREA_TOOLS.includes(mapUi.tool)?null:
    mapGridNow()||DRAW_TOOLS.includes(mapUi.lastArea)?mapUi.lastArea||'circle':'rect');
  // The setup panel opens by itself until a map is showing; after that it stays as the Pilot left it.
  const openMapSetup=open=>{
    if(open&&mapUi.tool&&mapUi.tool!=='grid')setMapTool(null);
    mapUi.setupOpen=open;renderTableMap();
  };
  $('mapSetupButton').onclick=()=>openMapSetup(!$('mapSetupButton').getAttribute('aria-expanded').startsWith('t'));
  document.addEventListener('keydown',event=>{
    if(document.querySelector('#modalRoot .overlay')||!mapHasKeyboard(event))return;
    // An outline in progress takes Enter and Backspace, unless a field has the keyboard.
    if(mapUi.tool==='polygon'&&mapOpen()&&(event.key==='Enter'||event.key==='Backspace')&&!event.target?.closest?.('button,input,textarea,select')){
      event.preventDefault();
      if(event.key==='Enter')finishOutline();else{mapUi.outline.pop();paintOverlay();}
      return;
    }
    if(event.key!=='Escape')return;
    if(mapUi.tool)setMapTool(null);
    else if(mapUi.linesOpen)setLinesOpen(false);
  });
  const mapMarkers=()=>mapPieces().filter(object=>object.kind==='marker');
  const deployedParty=()=>mapPieces().filter(object=>object.kind==='character');
  const tokenImageUrl=(saveId,imageId)=>`/api/saves/${saveId}/token-images/${imageId}`;
  // Character tokens show the player's current name and portrait.
  const shownPiece=piece=>{
    if(piece.kind==='marker'&&piece.props.image)return {...piece,props:{...piece.props,art:true,image:tokenImageUrl(state.save.save.id,piece.props.image)}};
    if(piece.kind!=='character')return piece;
    const player=state.save?.players.find(item=>item.id===piece.props.playerId),name=player?.character||'Character';
    return {...piece,props:{playerId:piece.props.playerId,label:name,color:'blue',symbol:TableForgeMap.initials(name),image:player?.portraitUrl||'',size:1,locked:piece.props.locked,conditions:piece.props.conditions,dead:piece.props.dead}};
  };
  const selectedPiece=()=>mapPieces().find(piece=>piece.id===mapView.selected)||null;
  const selectedMarker=()=>mapMarkers().find(marker=>marker.id===mapView.selected)||null;
  const mapScaleFor=assetId=>sharedMap().scales?.[assetId]||TableForgeMap.DEFAULT_SCALE;
  let paintingMap=false;
  const renderTableMap=()=>{
    const s=state.save;
    // Repainting can drop the selection, which asks for another repaint.
    if(!s||paintingMap)return;
    paintingMap=true;
    try{paintTableMap(s);}finally{paintingMap=false;}
  };
  const paintTableMap=s=>{
    const shared=sharedMap(),key=`${s.save.id}|${state.identity}`;
    const assets=mapUi.assetsFor===key?mapUi.assets:[],current=assets.find(asset=>asset.id===shared.assetId)||null;
    const selectKey=JSON.stringify([assets.map(asset=>asset.id),current?.id]);
    if(selectKey!==mapUi.selectKey){
      mapUi.selectKey=selectKey;
      $('mapSelect').innerHTML=(current?'':`<option value="">${assets.length?'Choose a map for the table…':'No maps revealed yet'}</option>`)+
        assets.map(asset=>`<option value="${esc(asset.id)}"${asset.id===current?.id?' selected':''}>${esc(mapAssetName(asset))}</option>`).join('');
    }
    $('mapSelect').disabled=!assets.length;
    if(mapUi.assetShown!==(current?.id||null)){mapUi.assetShown=current?.id||null;mapUi.opacityPreview=null;setMapTool(null);}
    mapView.setImage(current?.url||null);
    // Loose shapes have dots above tokens. Attached shapes can also be selected by their outlines.
    const areas=current&&mapGridNow()?mapShapes().map(shownShape).map(carried):[];
    // A drawing is moved by a dot at its middle. Players get none for fog.
    const drawingHandles=current?handledDrawings().map(item=>({id:item.id,kind:'shape',x:item.x,y:item.y,updatedBy:item.updatedBy,spaces:0.45,
      name:TableForgeShapes.describeDrawing(item.props),props:{color:isFog(item)?'black':item.props.color}})):[];
    const markers=current?[...drawingHandles,...areas.map(shapeHandle),...mapPieces().map(piece=>({...shownPiece(piece),step:tokenStep}))].map(piece=>({...piece,...heldMove(piece.id,current.id)?.point})):[];
    const chosenArea=areas.find(shape=>shape.id===mapView.selected);
    if(chosenArea)markers.push(endHandle({...chosenArea,...heldMove(chosenArea.id,current.id)?.point}));
    const deployed=current?deployedParty().length>0:false;
    const scale=current?mapScaleFor(current.id):TableForgeMap.DEFAULT_SCALE;
    mapView.setMarkers(markers,mapUi.previewScale||scale);
    const turnToken=current?TableForgeTurns.tokenFor(currentTurn(),current.id):null;
    for(const marker of markers){
      const element=mapView.item(marker.id).element;
      element.classList.toggle('pending',!!heldMove(marker.id,current.id));
      element.classList.toggle('turn',marker.id===turnToken);
    }
    const token=current?shared.tokens?.[current.id]||null:null,partyMove=current?heldMove('party',current.id):null;
    mapView.setPosition(partyMove?partyMove.point:token);
    $('mapToken').classList.toggle('pending',!!partyMove);
    // Everyone gets the tools for playing on the map. Unavailable tools are hidden rather than grayed out.
    const pilot=state.pilot,found=!!(token||partyMove||deployed);
    syncShapeColors();
    for(const element of $('mapPanel').querySelectorAll('.needs-map'))element.classList.toggle('hidden',!current);
    // Placing the party is setup; finding it is anyone's.
    $('mapPlace').classList.toggle('hidden',!current||(!found&&!pilot));
    const placeLabel=found?'Find party':'Place party token';
    $('mapPlace').title=placeLabel;$('mapPlace').setAttribute('aria-label',placeLabel);
    // Map setup is a Pilot drawer: choosing the map, the grid, and deploying or clearing pieces.
    const setupOpen=pilot&&(mapUi.setupOpen??!current);
    $('mapSetupButton').classList.toggle('hidden',!pilot);
    $('mapSetupButton').setAttribute('aria-expanded',String(setupOpen));
    $('mapSetup').classList.toggle('hidden',!setupOpen);
    if(!pilot&&mapUi.tool==='grid')setMapTool(null);
    $('mapDeploy').textContent=deployed?'Gather party':'Deploy party';
    $('mapDeploy').classList.toggle('hidden',!current||(!deployed&&!token));
    $('mapClear').classList.toggle('hidden',!current||!mapMarkers().length);
    $('mapScale').closest('.map-scale').classList.toggle('hidden',!markers.length);
    $('mapGrid').textContent=mapGridNow()?'Change grid':'Set grid';
    // Snapping needs squares to snap to.
    $('mapSnap').classList.toggle('hidden',!current||!mapGridNow());
    $('mapSnap').setAttribute('aria-pressed',String(mapUi.snap));
    if(!current||!setupOpen)mapUi.linesOpen=false;
    paintLinesPanel();
    // Clearing every area at once is a supervisory control; one at a time is anyone's.
    $('mapClearShapes').classList.toggle('hidden',!current||!mapShapes().length);
    $('mapClearFog').classList.toggle('hidden',!current||!mapDrawings().some(isFog));
    if(!mapUi.previewScale)$('mapScale').value=String(scale*100);
    // Undoing a fog change is a Pilot Mode action too.
    const undo=mapUi.undo&&mapUi.undo.saveId===s.save.id&&mapUi.undo.assetId===current?.id&&(state.pilot||!mapUi.undo.fog)?mapUi.undo:null;
    $('mapUndo').classList.toggle('hidden',!undo);
    const undoLabel=!undo?'Undo':undo.type==='move'?'Undo move':undo.type==='edit'?'Undo edit':undo.type==='draw'?'Undo drawing':undo.ids.length>1?'Undo clear':'Undo remove';
    $('mapUndo').title=undoLabel+' (Ctrl+Z)';$('mapUndo').setAttribute('aria-label',undoLabel);
    const selected=markers.find(marker=>marker.id===mapView.selected)||null;
    $('mapSelection').classList.toggle('hidden',!selected);
    const selectedShape=selected?.kind==='shape'?shapeNow(selected.id):null;
    const selectedDrawing=selected?drawingNow(selected.id):null;
    const selectedArea=selectedShape||selectedDrawing;
    $('mapSelectedOpacityControl').classList.toggle('hidden',!selectedArea);
    if(selectedArea){
      const preview=mapUi.opacityPreview;
      const fog=isFog(selectedArea);
      $('mapSelectedOpacity').setAttribute('aria-label',fog?'Fog fill opacity in Pilot Mode':'Selected shape fill opacity');
      $('mapSelectedOpacityControl').title=fog?'Players always see solid black fog.':'';
      displayOpacity('mapSelectedOpacity',preview?.id===selectedArea.id?preview.value:fillOpacity(selectedArea.props));
    }
    $('mapShapeDetach').classList.toggle('hidden',!selectedShape?.props.attachedTo);
    if(selected){
      const area=!!selectedShape,plain=area||!!selectedDrawing;
      $('mapSelectionName').textContent=selected.name||selected.props.label||'Unnamed token';
      for(const id of ['mapLock','mapDead','mapConditions'])$(id).classList.toggle('hidden',plain);
      for(const id of ['mapShapeSize','mapShapeRecolor','mapShapeAttachBox'])$(id).classList.toggle('hidden',!area);
      if(area){
        const shape=selectedShape,feet=$('mapShapeFeet');
        feet.step=String(mapGridNow().feet);
        // A number being typed is left alone while the map updates around it.
        if(document.activeElement!==feet||feet.dataset.shape!==shape.id){feet.value=String(shape.props.feet);feet.dataset.shape=shape.id;}
        $('mapShapeRecolor').value=shape.props.color;
        const pieces=mapPieces().map(shownPiece),attach=$('mapShapeAttach');
        const options='<option value="">Nothing</option>'+pieces.map(piece=>`<option value="${esc(piece.id)}">${esc(piece.props.label||'Unnamed token')}</option>`).join('');
        if(attach.dataset.options!==options){attach.innerHTML=options;attach.dataset.options=options;}
        attach.value=pieces.some(piece=>piece.id===shape.props.attachedTo)?shape.props.attachedTo:'';
      }
      $('mapLock').textContent=selected.props.locked?'Unlock':'Lock';
      $('mapDead').textContent=selected.props.dead?'Revive':'Dead';
      for(const id of ['mapEdit','mapDuplicate'])$(id).classList.toggle('hidden',selected.kind!=='marker');
      $('mapRemove').classList.toggle('hidden',selected.kind==='character');
      $('mapRemove').textContent=area?'Remove shape':selectedDrawing?(isFog(selectedDrawing)?'Remove fog':'Remove drawing'):'Remove';
      // The token also offers a way to select a shape whose outline is covered or off screen.
      const riders=plain?[]:areas.filter(shape=>shape.props.attachedTo===selected.id);
      const ridersKey=riders.map(shape=>shape.id+':'+TableForgeShapes.describe(shape.props)).join();
      if($('mapAttachedAreas').dataset.key!==ridersKey){
        $('mapAttachedAreas').dataset.key=ridersKey;
        $('mapAttachedAreas').innerHTML=riders.map(shape=>`<button class="btn small" type="button" data-shape="${esc(shape.id)}" title="Edit this attached shape">Edit ${esc(TableForgeShapes.describe(shape.props))}</button>`).join('');
      }
      $('mapAttachedAreas').classList.toggle('hidden',!riders.length);
      $('mapTurn').classList.toggle('hidden',plain||!s.turnOrder||listedInTurns(selected,current.id));
    }
    $('mapEmpty').classList.toggle('hidden',!!current);
    if(!current)$('mapEmpty').innerHTML=mapUi.loadError?`<p class="binding-issue">${esc(mapUi.loadError)}</p>`:
      assets.length?(state.pilot?'<p>Choose a map in <strong>Set up map</strong> to share it with the table.</p>':'<p>Waiting for a Pilot to choose a map.</p>'):
      `<p>No maps have been revealed to the party yet.</p><p>${state.pilot?'Reveal one from <strong>GM Map</strong> in Pilot Controls.':'A player in Pilot Mode can reveal one.'}</p>`;
    const subject=selected?{name:selected.name||selected.props.label||'Token',by:selected.updatedBy,verb:'changed'}:
      token?{name:'Party token',by:token.movedBy,verb:'moved'}:null;
    const who=subject?.by&&s.players.find(p=>p.id===subject.by)?.character;
    $('mapStatus').textContent=mapUi.status||(current?(subject?(who?`${subject.name} last ${subject.verb} by ${who}.`:`${subject.name} placed.`):deployed?'The party is deployed.':state.pilot?'Place the party token where the party is.':'Waiting for a Pilot to place the party.'):'');
    $('mapStatus').classList.toggle('error',mapUi.error&&!!mapUi.status);
  };
  // "monsters/vtt-goblin_boss.png" → "Goblin Boss", for a token label.
  const tokenLabelFromPath=path=>path.split('/').at(-1).replace(/\.[a-z0-9]+$/i,'').split(/[^a-z0-9']+/i)
    .filter(word=>word&&!/^(token|tokens|vtt|npc|portrait|art|image|img|final|v\d+|\d+)$/i.test(word))
    .map(word=>word[0].toUpperCase()+word.slice(1)).join(' ').slice(0,40);
  const markerForm=marker=>{
    const saveId=state.save?.save.id,assetId=sharedMap().assetId;if(!saveId||!assetId||!state.identity)return;
    const props=marker?.props||{label:'',color:'red',symbol:'',size:1};
    const icon=props.symbol.startsWith('icon:')?props.symbol:'';
    const swatches=Object.entries(TableForgeMap.COLORS).map(([name,value])=>`<label title="${name}"><input type="radio" name="markerColor" value="${name}" aria-label="${name}"${props.color===name?' checked':''}><span style="background:${value}"></span></label>`).join('');
    const icons=Object.entries(TableForgeMap.ICONS).map(([name,glyph])=>`<option value="icon:${name}"${icon===`icon:${name}`?' selected':''}>${glyph} ${name}</option>`).join('');
    modal(`<h3>${marker?'Edit token':'Add token'}</h3><form id="markerForm"><label>Label<input id="markerLabel" maxlength="40" autocomplete="off" value="${esc(props.label)}" placeholder="e.g. Goblin"></label><p>Color</p><div class="map-swatches" role="radiogroup" aria-label="Token color">${swatches}</div><label>Icon<select id="markerIcon"><option value="">None (use a letter or number)</option>${icons}</select></label><label>Letter or number<input id="markerSymbol" maxlength="2" autocomplete="off" value="${esc(icon?'':props.symbol)}" placeholder="First letter of the label"></label><label>Size<select id="markerSize">${[1,2,3,4].map(n=>`<option value="${n}"${props.size===n?' selected':''}>${n} space${n>1?'s':''}</option>`).join('')}</select></label><p>Image</p><div class="token-images" id="markerImages" role="radiogroup" aria-label="Token image"></div><div class="token-image-sources"><button class="btn small" id="markerUpload" type="button">Upload image</button>${state.pilot?'<button class="btn small" id="markerCartridge" type="button" aria-expanded="false" aria-controls="markerCartridgeImages">From cartridge</button>':''}</div><div id="markerCartridgeImages" class="token-cartridge hidden" role="group" aria-label="Cartridge images"></div><input id="markerFile" class="hidden" type="file" accept="image/png,image/jpeg,image/webp"><div id="markerCropBox" class="hidden"><p class="hint">Drag to position the picture and zoom to crop it. It replaces the color and symbol on the map.</p><canvas id="markerCrop" class="portrait-crop empty" width="512" height="512" tabindex="0" role="button" aria-label="Choose token image"></canvas><label class="portrait-zoom">Zoom<input id="markerZoom" type="range" min="1" max="4" step="0.01" value="1"></label></div><p class="binding-issue" id="markerError" role="alert"></p><div class="actions"><button class="btn" type="button" data-close>Cancel</button><button class="btn primary" type="submit">${marker?'Save':'Add token'}</button></div></form>`);
    const symbolState=()=>{$('markerSymbol').disabled=!!$('markerIcon').value;};
    $('markerIcon').onchange=symbolState;symbolState();$('markerLabel').focus();
    const choose=()=>{$('markerFile').value='';$('markerFile').click();};
    const crop=new TableForgeCrop.SquareCrop({canvas:$('markerCrop'),zoom:$('markerZoom'),label:'Token image crop preview',onChoose:choose});
    const form=$('markerForm');
    // 'new' stands for the picture in the crop, which is uploaded on saving.
    let picture=props.image||'',library=picture?[picture]:[],chosenFile=false;
    const paintImages=()=>{
      const option=(value,label,inside)=>`<label title="${label}"><input type="radio" name="markerImage" value="${value}" aria-label="${label}"${picture===value?' checked':''}><span>${inside}</span></label>`;
      $('markerImages').innerHTML=option('','No image','None')+(chosenFile?option('new','New upload','New'):'')+
        library.map((id,index)=>option(id,`Uploaded image ${index+1}`,`<img src="${esc(tokenImageUrl(saveId,id))}" alt="" loading="lazy">`)).join('');
      $('markerCropBox').classList.toggle('hidden',picture!=='new');
    };
    paintImages();
    $('markerImages').onchange=event=>{picture=event.target.value;paintImages();document.querySelector('input[name="markerImage"]:checked')?.focus();};
    $('markerUpload').onclick=choose;
    // Pilot Mode can use artwork already in the cartridge (it may hold spoilers, so players cannot browse it).
    if($('markerCartridge')){
      let loaded=false;
      $('markerCartridge').onclick=async()=>{
        const box=$('markerCartridgeImages'),open=box.classList.contains('hidden');
        box.classList.toggle('hidden',!open);$('markerCartridge').setAttribute('aria-expanded',String(open));
        if(!open||loaded)return;
        loaded=true;box.innerHTML='<p class="muted">Loading cartridge images…</p>';
        try{
          const {assets}=await request(`saves/${saveId}/image-references?playerId=${encodeURIComponent(state.identity)}&pilot=true`);
          if(!form.isConnected)return;
          // Token-looking files first.
          const tokenish=asset=>/token|vtt|monster|creature|enemy|npc/i.test(asset.path)?0:1;
          const sorted=[...assets].sort((a,b)=>tokenish(a)-tokenish(b)||a.path.localeCompare(b.path));
          box.innerHTML=sorted.map(asset=>`<button type="button" class="token-cartridge-pick" data-url="${esc(asset.url)}" data-path="${esc(asset.path)}" title="${esc(asset.path)}"><img src="${esc(asset.url)}" alt="" loading="lazy"><span>${esc(asset.path.split('/').at(-1))}</span></button>`).join('')||'<p class="muted">This cartridge has no PNG, JPEG, or WebP images up to 5 MB.</p>';
          box.querySelectorAll('.token-cartridge-pick').forEach(button=>button.onclick=()=>{
            crop.load(button.dataset.url).then(()=>{
              if(!form.isConnected)return;
              chosenFile=true;picture='new';paintImages();
              if(!$('markerLabel').value.trim())$('markerLabel').value=tokenLabelFromPath(button.dataset.path);
            }).catch(()=>{if(form.isConnected)$('markerError').textContent='That cartridge image could not be opened.';});
          });
        }catch(error){loaded=false;if(form.isConnected)box.innerHTML=`<p class="binding-issue">Couldn’t list cartridge images: ${esc(error.message)}</p>`;}
      };
    }
    $('markerFile').onchange=event=>{if(openImage(crop,event.target.files[0])){chosenFile=true;picture='new';paintImages();}};
    request(`saves/${saveId}/token-images`).then(result=>{
      if(!form.isConnected)return;
      library=[...new Set([...result.images,...library])];paintImages();
    }).catch(error=>{if(form.isConnected)$('markerError').textContent=`Couldn’t list earlier uploads: ${error.message}`;});
    // Chosen once per form, so submitting it twice cannot make two tokens.
    const objectId=newRequestId();
    let uploading=false;
    $('markerForm').onsubmit=async event=>{
      event.preventDefault();
      if(uploading)return;
      const next={label:$('markerLabel').value,color:document.querySelector('input[name="markerColor"]:checked')?.value||'red',
        symbol:$('markerIcon').value||$('markerSymbol').value,size:Number($('markerSize').value),image:picture};
      if(picture==='new'){
        if(!crop.image){$('markerError').textContent='That image is still opening, or could not be opened.';return;}
        uploading=true;$('markerError').textContent='Uploading…';
        try{
          const blob=await crop.blob({round:true});
          next.image=(await request(`saves/${saveId}/token-images`,{playerId:state.identity,mime:blob.type,data:await bytes64(blob)})).id;
        }catch(error){
          uploading=false;if(form.isConnected)$('markerError').textContent=`Couldn’t upload the image: ${error.message}`;
          return;
        }
        // Closing the form during the upload cancels it.
        if(!form.isConnected)return;
      }
      crop.close();$('modalRoot').replaceChildren();
      if(marker){
        const saved=await mapAction(saveId,{op:'update',assetId,objectId:marker.id,props:next},'Couldn’t edit the token');
        // A token that changed width settles again, to cover whole squares.
        const piece=mapMarkers().find(item=>item.id===marker.id);
        if(saved&&next.size!==marker.props.size&&sharedMap().assetId===assetId&&piece&&!piece.props.locked)
          moveToken(piece.id,settled({x:piece.x,y:piece.y},next.size),{x:piece.x,y:piece.y});
        return;
      }
      // Start in the middle of this screen's view, beside anything already there.
      const point={...settled(mapView.center()||{x:0.5,y:0.5},next.size)},grid=snapGrid();
      const step=(grid?grid.size:mapScaleFor(assetId))*next.size;
      const taken=[...mapPieces(),sharedMap().tokens?.[assetId]].filter(Boolean);
      while(point.x+step<=1.25&&taken.some(other=>Math.abs(other.x-point.x)<step/2&&Math.abs(other.y-point.y)<step/2))point.x+=step;
      if(await mapAction(saveId,{op:'create',assetId,objectId,props:next,x:point.x,y:point.y},'Couldn’t add the token')){mapView.select(objectId);renderTableMap();}
    };
  };
  const removeMarkers=async ids=>{
    const saveId=state.save?.save.id,assetId=sharedMap().assetId;if(!saveId||!assetId||!ids.length)return;
    const fog=fogAmong(ids);
    if(await mapAction(saveId,{op:'remove',assetId,objectIds:ids},'Couldn’t remove')){mapUi.undo={type:'remove',saveId,assetId,ids,fog};renderTableMap();}
  };
  const changeSelected=(body,failure)=>{
    const saveId=state.save?.save.id,assetId=sharedMap().assetId,piece=selectedPiece();
    return saveId&&piece?mapAction(saveId,{assetId,...body(piece)},failure):false;
  };
  $('mapAddToken').onclick=()=>markerForm(null);
  $('mapEdit').onclick=()=>{const marker=selectedMarker();if(marker)markerForm(marker);};
  $('mapAttachedAreas').onclick=event=>{
    const item=mapView.item(event.target.closest('[data-shape]')?.dataset.shape);
    if(item){mapView.select(item.id);mapView.hold(item);}
  };
  $('mapLock').onclick=()=>changeSelected(marker=>({op:'update',objectId:marker.id,props:{locked:!marker.props.locked}}),'Couldn’t change the lock');
  // Marks are what the table says about a creature; nothing here has rules effects.
  const conditionsForm=(name,marks,save)=>{
    const boxes=Object.keys(TableForgeMap.CONDITIONS).map(condition=>`<label><input type="checkbox" name="condition" value="${condition}"${marks.conditions?.includes(condition)?' checked':''}>${condition}</label>`).join('');
    modal(`<h3>Conditions: ${esc(name)}</h3><form id="conditionsForm"><div class="condition-grid">${boxes}</div><div class="condition-grid"><label><input type="checkbox" id="conditionDead"${marks.dead?' checked':''}>dead</label></div><div class="actions"><button class="btn" type="button" data-close>Cancel</button><button class="btn primary" type="submit">Save</button></div></form>`);
    $('conditionsForm').onsubmit=event=>{
      event.preventDefault();
      const conditions=[...document.querySelectorAll('#conditionsForm input[name="condition"]:checked')].map(box=>box.value),dead=$('conditionDead').checked;
      $('modalRoot').replaceChildren();
      save({conditions,dead});
    };
  };
  $('mapConditions').onclick=()=>{
    const piece=selectedPiece(),saveId=state.save?.save.id,assetId=sharedMap().assetId;if(!piece||!saveId)return;
    const shown=shownPiece(piece).props;
    conditionsForm(shown.label||'Unnamed token',shown,props=>mapAction(saveId,{op:'update',assetId,objectId:piece.id,props},'Couldn’t mark the token'));
  };
  $('mapDead').onclick=()=>changeSelected(piece=>({op:'update',objectId:piece.id,props:{dead:!piece.props.dead}}),'Couldn’t mark the token');
  // The shared turn order. Players type every number and press every Next.
  const TURNS_KEY='tableforge-turns-collapsed';
  const turnUi={busy:false,status:'',listKey:'',collapsed:null};
  const turnOrder=()=>state.save?.turnOrder||null;
  const currentTurn=()=>turnOrder()?.entries.find(entry=>entry.id===turnOrder().current)||null;
  const listedInTurns=(piece,assetId)=>!!turnOrder()?.entries.some(entry=>piece.kind==='character'?
    entry.playerId===piece.props.playerId:entry.assetId===assetId&&entry.tokenId===piece.id);
  const turnAction=async body=>{
    const s=state.save,order=turnOrder();if(!s||!order||!state.identity)return false;
    const saveId=s.save.id;
    try{
      const next=await request(`saves/${saveId}/turn-order`,{playerId:state.identity,handoffId:order.encounterId,...body});
      if(state.save?.save.id!==saveId)return false;
      state.save=next;turnUi.status='';render();return true;
    }catch(error){
      turnUi.status=error.message;renderTurns();return false;
    }
  };
  const stepTurn=async op=>{
    const order=turnOrder();if(!order||turnUi.busy)return;
    turnUi.busy=true;renderTurns();
    try{await turnAction({op,from:order.current,round:order.round});}
    // A short pause so the second half of a double click lands on a disabled button.
    finally{setTimeout(()=>{turnUi.busy=false;renderTurns();},350);}
  };
  // How long the current turn and the whole fight have run. They do nothing else.
  const paintClock=()=>{
    const order=turnOrder(),since=order?(performance.now()-order.receivedAt)/1000:0;
    const age=seconds=>seconds==null?null:seconds+since;
    const text=order?TableForgeTurns.clocksText(age(order.elapsed),age(order.fightElapsed)):'';
    for(const id of ['turnClock','turnClockBar']){
      const clock=$(id);
      clock.classList.toggle('hidden',!text);
      if(clock.textContent!==text)clock.textContent=text;
      clock.title='Time on this turn, and since the first turn of this fight';
    }
  };
  setInterval(paintClock,500);
  const turnRows=order=>order.entries.map((entry,index)=>{
    const on=entry.id===order.current;
    const badges=TableForgeMap.markBadges(entry).join(' '),words=TableForgeMap.markWords(entry);
    return `<li class="turn-entry${on?' current':''}${entry.dead?' dead':''}" data-id="${esc(entry.id)}"${on?' aria-current="step"':''}><span class="turn-dot" style="background:${TableForgeMap.COLORS[entry.color]||TableForgeMap.COLORS.gray}"></span><button class="turn-name" type="button" title="Edit or remove ${esc(entry.name)}${words?` (${esc(words)})`:''}"><span class="turn-label">${esc(entry.name)}</span>${badges?`<span class="turn-marks">${esc(badges)}</span>`:''}</button>${TableForgeTurns.raisable(order.entries,index)?`<button class="turn-raise" type="button" title="Move ahead of the tie above" aria-label="Move ${esc(entry.name)} ahead of the tie above">↑</button>`:''}<input class="turn-number" inputmode="decimal" maxlength="6" autocomplete="off" placeholder="–" aria-label="Turn number for ${esc(entry.name)}" value="${entry.number??''}"></li>`;
  }).join('');
  const renderTurns=()=>{
    const order=turnOrder();
    // Kept over the map; the combat status names the turn, and offers Next while the map is away.
    const mapShown=layoutUi.active&&!$('mainChat').classList.contains('showing-tool');
    $('turnPanel').classList.toggle('hidden',!order);
    const summary=TableForgeTurns.turnSummary(order);
    $('turnSummary').textContent=summary;$('turnSummary').classList.toggle('hidden',!summary);
    $('turnNextBar').classList.toggle('hidden',!order?.entries.length||mapShown);
    $('turnBar').classList.toggle('hidden',!summary&&(!order?.entries.length||mapShown));
    $('turnNextBar').textContent=order?.current?'Next turn':'Start turns';
    paintClock();
    if(!order){turnUi.listKey='';turnUi.status='';return;}
    // Open by default, except on narrow screens where it would cover the map.
    turnUi.collapsed??=flag(TURNS_KEY,!!narrowScreen?.matches);
    $('turnPanel').classList.toggle('collapsed',turnUi.collapsed);
    $('turnToggle').setAttribute('aria-expanded',String(!turnUi.collapsed));
    const current=order.entries.find(entry=>entry.id===order.current);
    $('turnRound').textContent=(order.round?`Round ${order.round}`:'Turn order')+(turnUi.collapsed&&current?` · ${current.name}`:'');
    $('turnNext').textContent=order.current?'Next':'Start';
    $('turnNext').disabled=$('turnNextBar').disabled=turnUi.busy||!order.entries.length;
    $('turnBack').disabled=turnUi.busy||!order.current||order.round===1&&order.entries[0]?.id===order.current;
    $('turnParty').disabled=!!state.save.players.every(player=>order.entries.some(entry=>entry.playerId===player.id));
    $('turnStatus').textContent=turnUi.status||(order.entries.length?'':'Add the party and anyone they are fighting, then type their numbers.');
    const key=JSON.stringify([order.encounterId,order.current,order.entries]);
    if(key===turnUi.listKey)return;
    turnUi.listKey=key;
    // Keep a number being typed when someone else changes the list.
    const active=document.activeElement,typing=active?.classList?.contains('turn-number')?
      {id:active.closest('li').dataset.id,value:active.value,changed:active.value!==active.defaultValue}:null;
    $('turnList').innerHTML=turnRows(order);
    if(typing){
      const input=[...$('turnList').children].find(row=>row.dataset.id===typing.id)?.querySelector('.turn-number');
      if(input){if(typing.changed)input.value=typing.value;input.focus();}
    }
  };
  const turnForm=entry=>{
    const order=turnOrder();if(!order||!state.identity)return;
    const assetId=sharedMap().assetId;
    const free=entry||!assetId?[]:mapMarkers().filter(marker=>!listedInTurns(marker,assetId));
    const color=entry?.color||'red';
    const swatches=Object.entries(TableForgeMap.COLORS).map(([name,value])=>`<label title="${name}"><input type="radio" name="turnColor" value="${name}" aria-label="${name}"${color===name?' checked':''}><span style="background:${value}"></span></label>`).join('');
    const links=free.length?`<label>Map token<select id="turnLink"><option value="">None</option>${free.map(marker=>`<option value="${esc(marker.id)}">${esc(marker.props.label||'Unnamed token')}</option>`).join('')}</select></label>`:'';
    const identity=entry?.playerId?`<p><strong>${esc(entry.name)}</strong> takes its name from the player.</p>`:
      `${links}<label>Name<input id="turnName" maxlength="40" autocomplete="off" value="${esc(entry?.name||'')}" placeholder="e.g. Goblin"></label><p>Color</p><div class="map-swatches" role="radiogroup" aria-label="Turn color">${swatches}</div>`;
    modal(`<h3>${entry?'Edit turn':'Add combatant'}</h3><form id="turnForm">${identity}<label>Turn number<input id="turnValue" inputmode="decimal" maxlength="6" autocomplete="off" value="${entry?.number??''}" placeholder="Leave blank to add it later"></label><p id="turnFormError" class="binding-issue" role="alert"></p><div class="actions"><button class="btn" type="button" data-close>Cancel</button>${entry?'<button class="btn" type="button" id="turnMarks">Conditions</button><button class="btn warn" type="button" id="turnRemove">Remove from order</button>':''}<button class="btn primary" type="submit">${entry?'Save':'Add'}</button></div></form>`);
    const chosenColor=()=>document.querySelector('input[name="turnColor"]:checked')?.value||'red';
    if($('turnLink'))$('turnLink').onchange=()=>{
      const marker=free.find(item=>item.id===$('turnLink').value);if(!marker)return;
      $('turnName').value=marker.props.label||'Unnamed token';
      const swatch=document.querySelector(`input[name="turnColor"][value="${marker.props.color}"]`);if(swatch)swatch.checked=true;
    };
    ($('turnName')||$('turnValue')).focus();
    if(entry)$('turnMarks').onclick=()=>conditionsForm(entry.name,entry,marks=>turnAction({op:'status',entryId:entry.id,...marks}));
    if(entry)$('turnRemove').onclick=()=>{$('modalRoot').replaceChildren();turnAction({op:'remove',entryId:entry.id});};
    // Chosen once per form, so submitting it twice cannot add two entries.
    const entryId=entry?.id||newRequestId();
    $('turnForm').onsubmit=async event=>{
      event.preventDefault();
      const number=TableForgeTurns.readNumber($('turnValue').value);
      if(number===undefined){$('turnFormError').textContent='Enter a number from -100 to 1000, or leave it blank.';return;}
      const body={entryId,number,...(entry?.playerId?{}:{name:$('turnName').value,color:chosenColor()})};
      if(!entry&&$('turnLink')?.value)body.link={assetId,tokenId:$('turnLink').value};
      if(!entry&&!body.link&&!body.name.trim()){$('turnFormError').textContent='Enter a name.';return;}
      $('modalRoot').replaceChildren();
      await turnAction({op:entry?'update':'add',...body});
    };
  };
  $('turnNext').onclick=$('turnNextBar').onclick=()=>stepTurn('next');
  $('turnBack').onclick=()=>stepTurn('back');
  $('turnToggle').onclick=()=>{turnUi.collapsed=!turnUi.collapsed;keepFlag(TURNS_KEY,turnUi.collapsed);renderTurns();};
  $('turnAdd').onclick=()=>turnForm(null);
  $('turnParty').onclick=()=>turnAction({op:'party'});
  $('turnList').addEventListener('click',event=>{
    const row=event.target.closest('li'),order=turnOrder();if(!row||!order)return;
    const index=order.entries.findIndex(entry=>entry.id===row.dataset.id);if(index<0)return;
    if(event.target.closest('.turn-name'))turnForm(order.entries[index]);
    else if(event.target.closest('.turn-raise'))turnAction({op:'raise',entryId:row.dataset.id,aboveId:order.entries[index-1]?.id});
  });
  $('turnList').addEventListener('change',event=>{
    if(!event.target.classList.contains('turn-number'))return;
    const number=TableForgeTurns.readNumber(event.target.value),entryId=event.target.closest('li').dataset.id;
    if(number===undefined){turnUi.status='Enter a number from -100 to 1000.';turnUi.listKey='';event.target.blur();return renderTurns();}
    event.target.defaultValue=event.target.value;
    turnAction({op:'update',entryId,number});
  });
  $('turnList').addEventListener('keydown',event=>{if(event.key==='Enter'&&event.target.classList.contains('turn-number'))event.target.blur();});
  $('mapTurn').onclick=()=>{
    const piece=selectedPiece(),assetId=sharedMap().assetId;if(!piece||!assetId)return;
    const shown=shownPiece(piece).props;
    turnAction({op:'add',entryId:newRequestId(),name:shown.label||'Unnamed token',color:shown.color,link:{assetId,tokenId:piece.id}});
  };
  // Deploying or gathering ends this browser's chance to undo an earlier change.
  const partyAction=async(saveId,body,failure)=>{
    if(await mapAction(saveId,body,failure)){mapUi.undo=null;renderTableMap();}
  };
  $('mapDeploy').onclick=async()=>{
    if(!state.pilot)return;
    const saveId=state.save?.save.id,assetId=sharedMap().assetId,image=$('mapImage');if(!saveId||!assetId||!state.identity)return;
    if(deployedParty().length){
      modal(`<h3>Gather party?</h3><p>Everyone’s character tokens become one party token again, at the middle of where they stand now. Shapes attached to those tokens detach and stay in place.</p><div class="actions"><button class="btn" data-close>Cancel</button><button class="btn warn" id="confirmGather">Gather party</button></div>`);
      $('confirmGather').onclick=()=>{$('modalRoot').replaceChildren();partyAction(saveId,{op:'gather',assetId,...snapRequest()},'Couldn’t gather the party');};
      return;
    }
    if(!image.naturalWidth||!image.naturalHeight)return;
    const button=$('mapDeploy');button.disabled=true;
    try{await partyAction(saveId,{op:'deploy',assetId,aspect:image.naturalWidth/image.naturalHeight,...snapRequest()},'Couldn’t deploy the party');}
    finally{button.disabled=false;}
  };
  $('mapDuplicate').onclick=async()=>{
    const objectId=newRequestId(),button=$('mapDuplicate');button.disabled=true;
    try{if(await changeSelected(marker=>({op:'duplicate',sourceId:marker.id,objectId,...snapRequest()}),'Couldn’t duplicate the token')){mapView.select(objectId);renderTableMap();}}
    finally{button.disabled=false;}
  };
  // Character and party tokens are not removed; Gather party handles those.
  const removableSelection=()=>selectedMarker()||mapShapes().find(shape=>shape.id===mapView.selected)||
    handledDrawings().find(item=>item.id===mapView.selected)||null;
  $('mapRemove').onclick=()=>{const piece=removableSelection();if(piece)removeMarkers([piece.id]);};
  document.addEventListener('keydown',event=>{
    const command=TableForgeMap.keyCommand(event);
    // Only while the map is what this screen is showing. Leaving the play screen,
    // as ending a session does, keeps the map panel and its selection as they were.
    if(!command||!$('play').classList.contains('active')||!mapOpen()||!mapHasKeyboard(event)||$('workarea').classList.contains('tool-open')||document.querySelector('#modalRoot .overlay'))return;
    const button=$(command==='undo'?'mapUndo':'mapRemove');
    if(command==='undo'?button.classList.contains('hidden'):!removableSelection())return;
    event.preventDefault();button.click();
  });
  $('mapClearShapes').onclick=()=>state.pilot&&removeMarkers(mapShapes().map(shape=>shape.id));
  // Uncovering the whole map at once. Undo puts the fog back.
  $('mapClearFog').onclick=()=>{
    if(!state.pilot)return;
    const ids=mapDrawings().filter(isFog).map(item=>item.id);if(!ids.length)return;
    modal(`<h3>Clear fog?</h3><p>This uncovers the whole map for everyone by removing ${ids.length} fog drawing${ids.length>1?'s':''}. Undo brings ${ids.length>1?'them':'it'} back.</p><div class="actions"><button class="btn" data-close>Cancel</button><button class="btn warn" id="confirmClearFog">Clear fog</button></div>`);
    $('confirmClearFog').onclick=()=>{$('modalRoot').replaceChildren();removeMarkers(ids);};
  };
  $('mapClear').onclick=()=>{
    if(!state.pilot)return;
    const ids=mapMarkers().map(marker=>marker.id);if(!ids.length)return;
    modal(`<h3>Clear markers?</h3><p>This removes ${ids.length} token${ids.length>1?'s':''} from this map for everyone. The party token stays.</p><div class="actions"><button class="btn" data-close>Cancel</button><button class="btn warn" id="confirmClear">Clear markers</button></div>`);
    $('confirmClear').onclick=()=>{$('modalRoot').replaceChildren();removeMarkers(ids);};
  };
  $('mapUndo').onclick=async()=>{
    const undo=mapUi.undo;if(!undo)return;mapUi.undo=null;
    if(undo.type==='move')await mapAction(undo.saveId,{op:'move',assetId:undo.assetId,objectId:undo.id,x:undo.before.x,y:undo.before.y,expect:undo.after},'Couldn’t undo');
    else if(undo.type==='edit')await mapAction(undo.saveId,{op:'update',assetId:undo.assetId,objectId:undo.id,props:undo.before,expect:undo.after},'Couldn’t undo');
    else if(undo.type==='draw')await mapAction(undo.saveId,{op:'remove',assetId:undo.assetId,objectIds:undo.ids},'Couldn’t undo');
    else await mapAction(undo.saveId,{op:'restore',assetId:undo.assetId,objectIds:undo.ids},'Couldn’t undo');
  };
  $('mapScale').oninput=()=>{mapUi.previewScale=Number($('mapScale').value)/100;renderTableMap();};
  $('mapScale').onchange=async()=>{
    if(!state.pilot)return;
    const saveId=state.save?.save.id,assetId=sharedMap().assetId,scale=Number($('mapScale').value)/100;
    mapUi.previewScale=scale;
    if(saveId&&assetId)await mapAction(saveId,{op:'scale',assetId,scale},'Couldn’t resize tokens');
    mapUi.previewScale=null;renderTableMap();
  };
  const syncTableMap=async(refresh=false)=>{
    const s=state.save;if(!s||!state.identity||layoutUi.held?.view!=='map')return;
    const shared=sharedMap(),key=`${s.save.id}|${state.identity}`;
    const missing=!!shared.assetId&&!(mapUi.assetsFor===key&&mapUi.assets.some(asset=>asset.id===shared.assetId))&&mapUi.triedFor!==shared.assetId;
    // A Pilot revealing or removing a map adds a session event; refresh the list then.
    const reveals=(s.events||[]).filter(event=>event.kind==='asset_revealed'||event.kind==='map_removed').map(event=>event.id).join(',');
    if(refresh||mapUi.assetsFor!==key||missing||mapUi.revealsFor!==reveals){
      if(missing)mapUi.triedFor=shared.assetId;
      mapUi.loading??=request(`saves/${s.save.id}/assets?playerId=${encodeURIComponent(state.identity)}`)
        .then(result=>{mapUi.assets=result.assets;mapUi.assetsFor=key;mapUi.revealsFor=reveals;mapUi.loadError='';})
        .catch(error=>{mapUi.loadError=`Couldn’t load maps: ${error.message}`;})
        .finally(()=>{mapUi.loading=null;});
      await mapUi.loading;
      if(state.save?.save.id!==s.save.id)return;
    }
    renderTableMap();applyLayout();
  };
  const FOLLOW_KEY='tableforge-follow-combat';
  const viewKey=saveId=>`tableforge-center-view:${saveId}`;
  const narrowScreen=window.matchMedia?.('(max-width:900px)');
  const preserveMapCenter=change=>{
    const middle=mapView.center();
    change();
    mapView.focusOn(middle);
  };
  const mapLayout=TableForgeLayout.createMapLayout({workarea:$('workarea'),composer:$('composerWrap'),chat:$('mainChat'),
    divider:$('mapChatResize'),panel:$('mapPanel'),title:$('mapWindowMove'),corner:$('mapWindowResize'),
    storage,sidebarWidth:sidebar.width,beforeChatResize:()=>feedAnchor.prepare(),preserveMapCenter});
  $('mapStage').addEventListener('pointerdown',event=>{
    if(layoutUi.floating&&event.defaultPrevented&&!$('mapStage').contains(document.activeElement))$('mapStage').focus({preventScroll:true});
  });
  const latestMessageId=()=>state.save?.messages?.at(-1)?.id||0;
  const encounterNow=()=>combatPending()?String(state.save.combat?.id||'combat'):null;
  const holdView=held=>{
    layoutUi.held=held;layoutUi.dismissed=false;
    if(state.save)try{localStorage.setItem(viewKey(state.save.save.id),JSON.stringify(held));}catch{/* Not remembered. */}
  };
  const applyLayout=()=>{
    const s=state.save;if(!s||!layoutUi.held)return;
    const known=mapUi.assetsFor===`${s.save.id}|${state.identity}`&&!mapUi.loadError;
    const {active,blocked}=TableForgeLayout.centerMap({view:layoutUi.held.view,chosen:layoutUi.held.chosen,shared:sharedMap().assetId,revealed:known?mapUi.assets.length:null});
    const tool=$('mainChat').classList.contains('showing-tool');
    const floating=active&&layoutUi.held.floating===true;
    const viewChanged=active!==layoutUi.active,placementChanged=floating!==layoutUi.floating;
    const middle=placementChanged&&!viewChanged?mapView.center():null;
    if(viewChanged||placementChanged)feedAnchor.prepare();
    if(viewChanged&&active)layoutUi.collapsed=true;
    if(viewChanged&&!active&&$('mapPanel').contains(document.activeElement))$('sidebarToggle').focus();
    Object.assign(layoutUi,{active,floating});
    $('workarea').classList.toggle('map-view',active);
    $('workarea').classList.toggle('map-floating',floating);
    // An open tool takes the center, and shows even while chat is put away.
    $('workarea').classList.toggle('tool-open',active&&tool);
    const docked=active&&!floating;
    $('workarea').classList.toggle('chat-collapsed',docked&&layoutUi.collapsed);
    const hidden=docked&&layoutUi.collapsed&&!tool;
    $('mapChatResize').classList.toggle('hidden',!docked||layoutUi.collapsed||tool);
    $('mapPopOut').classList.toggle('hidden',floating);
    if(viewChanged)showMapPanel();
    if(viewChanged||placementChanged){
      mapLayout.refresh();
      if(viewChanged&&active)mapView.fit();
      else if(middle)mapView.focusOn(middle);
      if(viewChanged)syncMapLink();
    }
    $('mainChat').inert=hidden;
    if(!hidden&&!(active&&tool))layoutUi.seenId=latestMessageId();
    const unread=TableForgeLayout.unreadCount(s.messages||[],layoutUi.seenId,state.identity);
    $('chatToggle').classList.toggle('hidden',!docked||tool);
    $('swapMapChat').classList.toggle('hidden',!docked||layoutUi.collapsed||tool||!!narrowScreen?.matches);
    $('chatToggle').textContent=layoutUi.collapsed?(unread?`Show chat (${unread} new)`:'Show chat'):'Hide chat';
    $('chatToggle').classList.toggle('unread',layoutUi.collapsed&&unread>0);
    $('chatToggle').setAttribute('aria-expanded',String(!layoutUi.collapsed));
    $('layoutNotice').classList.toggle('hidden',!blocked||layoutUi.dismissed);
    // Chat means chat in the center; Tools → Map means the map view.
    $('showTable').classList.toggle('active',!tool&&!active);
    document.querySelector('.ref-open[data-ref="map"]')?.classList.toggle('active',!tool&&active);
    renderTurns();
  };
  // Called with every snapshot. Only a fight starting or ending moves the view.
  const syncCombatLayout=()=>{
    if(!state.save)return;
    const next=TableForgeLayout.combatView(layoutUi.held,{encounter:encounterNow(),follow:flag(FOLLOW_KEY,false)});
    if(next!==layoutUi.held)holdView(next);
    applyLayout();
  };
  const chooseView=view=>{
    if(!state.save)return;
    holdView({encounter:encounterNow(),view,...(view==='map'?{chosen:true}:{})});applyLayout();
    if(view==='map')syncTableMap(true);
  };
  const setMapFloating=floating=>{
    if(!layoutUi.active)return;
    holdView({...layoutUi.held,view:'map',chosen:true,floating:floating||undefined});
    applyLayout();
    $(floating?'mapDock':'mapPopOut').focus({preventScroll:true});
    if(floating&&state.followLatest!==false)scrollFeedToLatest();
  };
  $('mapPopOut').onclick=()=>setMapFloating(true);
  $('mapDock').onclick=()=>setMapFloating(false);
  $('mapWindowClose').onclick=()=>chooseView('chat');
  const setChatCollapsed=collapsed=>{
    const middle=mapView.center();
    feedAnchor.prepare();layoutUi.collapsed=collapsed;
    applyLayout();
    mapLayout.refresh();
    // The map's width changed: keep the same spot in its middle, at the same zoom.
    mapView.focusOn(middle);
    if(!collapsed&&state.followLatest!==false)scrollFeedToLatest();
  };
  $('chatToggle').onclick=()=>setChatCollapsed(!layoutUi.collapsed);
  $('swapMapChat').onclick=()=>mapLayout.swapSides();
  // Searching is reading chat, so bring it back if it is put away.
  $('messageSearch').addEventListener('input',()=>{if($('messageSearch').value.trim()&&layoutUi.active&&!layoutUi.floating&&layoutUi.collapsed)setChatCollapsed(false);});
  const renderFollowOption=()=>{
    $('followCombat').checked=flag(FOLLOW_KEY,false);
    $('followCombat').onchange=()=>keepFlag(FOLLOW_KEY,$('followCombat').checked);
  };
  $('layoutNoticeClose').onclick=()=>{layoutUi.dismissed=true;applyLayout();};
  narrowScreen?.addEventListener?.('change',()=>{if(!layoutUi.active||layoutUi.floating)return;applyLayout();mapView.fit();});
  const showOnTableMap=async assetId=>{
    if(!state.save||!state.identity)return;
    const saveId=state.save.save.id;
    try{applyMap(saveId,await request(`saves/${saveId}/table-map`,{playerId:state.identity,op:'select',reply:'map',assetId}));}
    catch(error){notify(error);}
    if(state.save?.save.id!==saveId)return;
    openMapView();
    syncTableMap();refreshTable(true);
  };
  const mapLink=new TableForgeMap.MapLink({
    openStream:saveId=>typeof EventSource==='function'?new EventSource('/api/saves/'+encodeURIComponent(saveId)+'/map-events'):null,
    fetchState:saveId=>request(`saves/${saveId}/map`),
    onState:(saveId,map,live)=>{if(state.save?.save.id===saveId&&applyMap(saveId,map,live))syncTableMap();},
    onGone:()=>refreshTable(true)});
  // Pointer traffic has its own tiny stream, independent of map objects and save polling.
  const pointerPath=(scope,route)=>{const [saveId,playerId]=scope.split('|');return `saves/${encodeURIComponent(saveId)}/${route}?playerId=${encodeURIComponent(playerId)}`;};
  const pointerLink=new TableForgeMap.MapLink({
    openStream:scope=>typeof EventSource==='function'?new EventSource('/api/'+pointerPath(scope,'map-pointer-events')):null,
    fetchState:scope=>request(pointerPath(scope,'map-pointers')),
    onState:(scope,points)=>{if(scope===pointerUi.scope){pointerUi.remote=points;pointerUi.received=Date.now();paintMapPointers();}},
    onGone:()=>{pointerUi.remote=[];paintMapPointers();},retryMs:2000});
  function paintMapPointers(){
    const overlay=$('mapPointers');
    if(!mapView.ready()||!mapOpen()||!mapUi.assetShown){overlay.innerHTML='';return;}
    const size=mapView.size(),assetId=mapUi.assetShown;
    const points=Date.now()-pointerUi.received<2200?pointerUi.remote.filter(p=>p.playerId!==state.identity&&p.assetId===assetId):[];
    const local=pointerSender.active;
    if(local&&local.saveId===state.save?.save.id&&local.assetId===assetId){
      const color=state.save.players.findIndex(p=>p.id===local.playerId);
      points.push({...local,color,name:state.save.players[color]?.character||''});
    }
    overlay.innerHTML=points.map(p=>{
      const {x,y}=TableForgeMap.toStage(mapView.view,size.w,size.h,p.point);
      const color=TableForgeMap.POINTER_COLORS[p.color%TableForgeMap.POINTER_COLORS.length]||TableForgeMap.POINTER_COLORS[0];
      return `<g transform="translate(${x} ${y})"><circle class="pointer-halo" r="12" stroke="${color}"/><circle class="pointer-dot" r="6" fill="${color}"/><text y="-17">${esc(p.name)}</text></g>`;
    }).join('');
  }
  const stopMapPointer=()=>{pointerUi.pointerId=null;pointerSender.stop();paintMapPointers();};
  const syncMapPointers=()=>{
    const scope=state.save&&state.identity&&mapOpen()&&!document.hidden&&$('play').classList.contains('active')?`${state.save.save.id}|${state.identity}`:null;
    if(scope!==pointerUi.scope){stopMapPointer();pointerUi.scope=scope;pointerUi.remote=[];pointerLink.watch(scope);paintMapPointers();}
    if(pointerSender.active&&pointerSender.active.assetId!==mapUi.assetShown)stopMapPointer();
    pointerSender.tick();pointerLink.tick();
    if(pointerUi.remote.length&&Date.now()-pointerUi.received>=2200){pointerUi.remote=[];paintMapPointers();}
  };
  const pointOnMap=event=>{
    const point=mapView.pointAt(mapView.local(event));
    return {x:Math.min(1,Math.max(0,point.x)),y:Math.min(1,Math.max(0,point.y))};
  };
  $('mapStage').addEventListener('contextmenu',event=>{if(mapView.ready())event.preventDefault();});
  $('mapStage').addEventListener('pointerdown',event=>{
    if(event.button!==2||!mapView.ready()||!mapOpen()||!state.identity||!mapUi.assetShown)return;
    const point=mapView.pointAt(mapView.local(event));
    if(point.x<0||point.x>1||point.y<0||point.y>1)return;
    syncMapPointers();
    event.preventDefault();pointerUi.pointerId=event.pointerId;
    try{$('mapStage').setPointerCapture(event.pointerId);}catch{/* Window release handling still applies. */}
    pointerSender.move({saveId:state.save.save.id,playerId:state.identity,assetId:mapUi.assetShown,point});
    paintMapPointers();
  });
  window.addEventListener('pointermove',event=>{
    if(pointerUi.pointerId!==event.pointerId)return;
    if(!(event.buttons&2)||!pointerSender.active||!mapView.ready()){stopMapPointer();return;}
    event.preventDefault();pointerSender.move({...pointerSender.active,point:pointOnMap(event)});paintMapPointers();
  });
  window.addEventListener('pointerup',event=>{if(pointerUi.pointerId===event.pointerId&&!(event.buttons&2))stopMapPointer();});
  window.addEventListener('pointercancel',event=>{if(pointerUi.pointerId===event.pointerId)stopMapPointer();});
  $('mapStage').addEventListener('lostpointercapture',event=>{if(pointerUi.pointerId===event.pointerId)stopMapPointer();});
  window.addEventListener('blur',stopMapPointer);
  document.addEventListener('visibilitychange',syncMapPointers);
  setInterval(syncMapPointers,100);
  // Follow the shared map only while it is on screen: browsers limit connections.
  const syncMapLink=()=>mapLink.watch(
    state.save&&state.identity&&mapOpen()&&!document.hidden&&$('play').classList.contains('active')?state.save.save.id:null);
  document.addEventListener('visibilitychange',syncMapLink);
  setInterval(()=>{syncMapLink();mapLink.tick();},1000);
  $('mapSelect').onchange=()=>{if(state.pilot&&$('mapSelect').value)showOnTableMap($('mapSelect').value);};
  $('mapFit').onclick=()=>mapView.fit();
  $('mapPlace').onclick=()=>{
    if(mapView.position)return mapView.focusToken();
    const party=deployedParty();
    if(party.length){
      const middle=axis=>party.reduce((sum,piece)=>sum+piece[axis],0)/party.length;
      return mapView.focusOn({x:middle('x'),y:middle('y')});
    }
    const point=mapView.center();if(!point||!state.pilot)return;
    moveToken('party',settled(point,1));
  };
  const voicePreference=TableForgeReadAloud.voicePreference(localStorage);
  const autoNarration=TableForgeReadAloud.autoPreference(localStorage);
  const characterVoices=TableForgeReadAloud.castPreference(localStorage);
  const device=TableForgeReadAloud.deviceId(sessionStorage,newRequestId);
  const speakingHere=()=>{
    const speaker=state.save?.activity?.tableSpeaker;
    return !!speaker&&speaker.device===device&&speaker.playerId===state.identity;
  };
  const readAloudUrl=controls=>voicePreference.url(controls.dataset.readAloud)+(characterVoices.get()?'&cast=1':'');
  const voicePreviewUrl=voice=>'/api/read-aloud/preview'+(voice?'?voice='+encodeURIComponent(voice):'');
  const updateVoicePreview=(container)=>{
    const button=container?.querySelector('button');
    if(!button)return;
    const mode=readAloud.status(voicePreviewUrl(container.querySelector('select').value));
    const previewing=mode==='loading'||mode==='playing',label=previewing?'Stop preview':'Preview voice';
    button.innerHTML=TableForgeReadAloud.icons[previewing?'stop':'play'];
    button.title=label;
    button.setAttribute('aria-label',label);
    const status=container.querySelector('[role="status"]');
    const text=mode==='loading'?'Preparing preview…':mode==='error'?'Voice preview couldn’t play. Try again.':'';
    if(status.textContent!==text)status.textContent=text;
  };
  const stopTableVoicePreview=()=>{
    for(const id of ['tableReadAloudVoice','castPreview']){
      const select=$(id)?.querySelector('select');
      if(select&&readAloud.status(voicePreviewUrl(select.value))!=='idle')readAloud.stop();
    }
  };
  const voiceOptions=voices=>{
    const groups=new Map();
    for(const voice of voices){
      if(!groups.has(voice.group))groups.set(voice.group,[]);
      groups.get(voice.group).push(`<option value="${esc(voice.id)}">${esc(voice.label)}</option>`);
    }
    return Array.from(groups,([group,items])=>group
      ?`<optgroup label="${esc(group)}">${items.join('')}</optgroup>`:items.join('')).join('');
  };
  const renderReadAloudVoice=(container,voices=[],supportsCast=false)=>{
    container.classList.toggle('hidden',!voices.length);
    if(!voices.length){container.replaceChildren();return;}
    const selectId=container.id+'Select';
    container.innerHTML=`<h4 class="options-heading">Narration</h4><div class="options-card">
      <div class="options-row"><label class="options-text" for="${container.id}Auto"><span class="options-name">Read new narration aloud</span><span class="options-hint">Earlier messages play when you tap their speaker icon.</span></label><input class="options-switch" id="${container.id}Auto" type="checkbox" role="switch" aria-label="Read new narration aloud"></div>
      <div class="options-row"><label class="options-name" for="${selectId}">Narrator voice</label><div class="options-controls"><select id="${selectId}"><option value="">Table default</option>
      ${voiceOptions(voices)}</select>
      <button class="options-button icon" type="button"></button></div></div>
      ${supportsCast?`<div class="options-row"><label class="options-text" for="${container.id}Cast"><span class="options-name">Character voices</span><span class="options-hint">Use distinct voices for identified NPC dialogue in this browser. Your narrator reads everything else.</span></label><input class="options-switch" id="${container.id}Cast" type="checkbox" role="switch" data-character-voices></div>`:''}</div>
      <div class="options-note" role="status"></div>`;
    const auto=container.querySelector('input[type="checkbox"]');
    const cast=container.querySelector('[data-character-voices]');
    if(cast){
      cast.checked=characterVoices.get();
      cast.onchange=()=>{
        readAloud.stop();
        characterVoices.set(cast.checked);
      };
    }
    if(auto){
      auto.checked=autoNarration.get();
      auto.onchange=()=>autoNarration.set(auto.checked);
    }
    const select=container.querySelector('select');
    select.value=voices.some(voice=>voice.id===voicePreference.get())?voicePreference.get():'';
    select.onchange=()=>{
      readAloud.stop();
      voicePreference.set(select.value);
    };
    bindVoicePreview(container,select);
  };
  const bindVoicePreview=(container,select)=>{
    container.querySelector('button').onclick=()=>{
      state.narrationPending=null;
      const url=voicePreviewUrl(select.value);
      const mode=readAloud.status(url);
      if(mode==='loading'||mode==='playing')readAloud.stop();
      else readAloud.toggle(url);
    };
    updateVoicePreview(container);
  };
  const renderCastOptions=async(container,voices)=>{
    const path=`saves/${state.save.save.id}/character-voices`,playerId=state.identity;
    let roster=await request(`${path}?playerId=${encodeURIComponent(playerId)}&pilot=true`);
    if(!container.isConnected||!state.pilot)return;
    container.innerHTML=`<h4 class="options-heading">NPC voices · Pilot</h4>`;
    if(!roster.length){
      container.innerHTML+='<p class="options-note">Characters appear here after their first identified line of dialogue.</p>';
      return;
    }
    container.innerHTML+=`<div class="options-card">
      <div class="options-row"><label class="options-name" for="castName">Character</label><select id="castName">${roster.map(item=>`<option value="${esc(item.name)}">${esc(item.name[0].toUpperCase()+item.name.slice(1))}</option>`).join('')}</select></div>
      <div id="castPreview"><div class="options-row"><label class="options-name" for="castVoice">Voice</label><div class="options-controls"><select id="castVoice">${voiceOptions(voices)}</select><button type="button" class="options-button icon"></button></div></div><div class="options-note" role="status"></div></div>
      <div class="options-row"><span class="options-hint" id="castHint"></span><button type="button" class="options-button" id="saveCastVoice">Save for table</button></div></div>`;
    const names=$('castName'),select=$('castVoice'),save=$('saveCastVoice'),hint=$('castHint'),preview=$('castPreview');
    const current=()=>roster.find(item=>item.name===names.value);
    const refresh=()=>{
      const item=current(),alternate=select.value===item.alternate?item.voice:item.alternate;
      hint.textContent=`If the narrator uses this voice, ${voices.find(v=>v.id===alternate)?.label} reads this character instead.`;
      save.disabled=select.value===item.voice;
      updateVoicePreview(preview);
    };
    select.value=current().voice;
    bindVoicePreview(preview,select);
    refresh();
    names.onchange=()=>{stopTableVoicePreview();select.value=current().voice;refresh();};
    select.onchange=()=>{readAloud.stop();refresh();};
    save.onclick=async()=>{
      if(!state.pilot||state.identity!==playerId)return;
      names.disabled=select.disabled=save.disabled=true;
      try{
        roster=await request(path,{playerId,pilot:true,name:names.value,voice:select.value,previous:current().voice});
        refresh();
        hint.textContent='Saved for the table. '+hint.textContent;
      }catch(error){hint.textContent=error.message;save.disabled=false;}
      finally{names.disabled=select.disabled=false;}
    };
  };
  const updateReadAloud=()=>{
    updateVoicePreview($('titleReadAloudVoice'));
    updateVoicePreview($('tableReadAloudVoice'));
    updateVoicePreview($('castPreview'));
    for(const controls of $('feedInner').querySelectorAll('[data-read-aloud]')){
      const mode=readAloud.status(readAloudUrl(controls));
      const button=controls.querySelector('button');
      const label=mode==='loading'?'Preparing audio':mode==='playing'?'Pause Read Aloud':mode==='paused'?'Resume Read Aloud':'Read Aloud';
      button.innerHTML=TableForgeReadAloud.icons[mode==='playing'?'pause':mode==='paused'?'play':'speaker'];
      button.title=label;
      button.setAttribute('aria-label',label);
      button.disabled=mode==='loading';
      controls.querySelector('.read-aloud-stop').classList.toggle('hidden',!['loading','playing','paused'].includes(mode));
      const status=controls.querySelector('[role="status"]');
      const text=mode==='loading'?'Preparing audio…':mode==='error'?'Read Aloud couldn’t play. Try again.':
        mode==='blocked'?'Your browser blocked autoplay. Press the speaker to listen.':'';
      if(status.textContent!==text)status.textContent=text;
    }
  };
  const readAloud=TableForgeReadAloud.create(()=>new Audio(),updateReadAloud,()=>playPendingNarration());
  const narrate=id=>{
    const controls=$('message-'+id)?.querySelector('[data-read-aloud]');
    if(controls)readAloud.toggle(readAloudUrl(controls));
  };
  // New narration plays by itself where this browser chose it. Only narration that arrives
  // while this browser has the save open counts. It never cuts off audio already playing:
  // it waits, and plays when that audio finishes unless the player stops or picks other audio.
  const autoPlaysHere=speaker=>TableForgeReadAloud.autoPlays(speaker,device,state.identity,autoNarration.get());
  const autoNarrate=(saveId,messages,speaker)=>{
    const newest=messages.filter(m=>m.kind==='ai').at(-1)?.id??0;
    const seen=state.narrationSeen;
    state.narrationSeen={saveId,id:newest};
    if(seen?.saveId!==saveId||newest<=seen.id||!autoPlaysHere(speaker))return;
    if(readAloud.busy())state.narrationPending={saveId,id:newest};
    else narrate(newest);
  };
  const playPendingNarration=()=>{
    const pending=state.narrationPending;
    state.narrationPending=null;
    if(pending&&pending.saveId===state.narrationSeen?.saveId&&autoPlaysHere(state.save?.activity?.tableSpeaker)&&!readAloud.busy())narrate(pending.id);
  };
  window.addEventListener('pagehide',readAloud.stop);
  let readAloudScope=null;
  // One device in a shared room can narrate for everyone; anyone may take it over.
  const changeTableSpeaker=async action=>{
    if(!state.save||!state.identity)return;
    const saveId=state.save.save.id;
    try{
      const activity=await request(`saves/${saveId}/table-speaker`,{playerId:state.identity,device,action});
      if(state.save?.save.id===saveId){state.save.activity=activity;render();}
    }catch(error){if(action!=='renew')notify(error);}
  };
  // Renew even from a background tab, which still polls and narrates. The claim lapses only
  // once this device stops running TableForge, such as a closed tab or sleeping laptop.
  setInterval(()=>{if(speakingHere())changeTableSpeaker('renew');},20000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden&&speakingHere())changeTableSpeaker('renew');});
  const renderTableSpeaker=()=>{
    const container=$('tableSpeakerSetting');if(!container)return;
    const s=state.save,available=!!s?.activity?.readAloud&&s.players.some(p=>p.id===state.identity);
    const speaker=available?s.activity.tableSpeaker:null,holder=speaker&&s.players.find(p=>p.id===speaker.playerId);
    const mode=!available?'off':!speaker?'none':speakingHere()?'mine':'other';
    const key=mode+':'+(holder?.id||'');
    if(container.dataset.mode===key)return;
    container.dataset.mode=key;
    container.classList.toggle('hidden',!available);
    if(!available){container.replaceChildren();return;}
    const who=holder?`${esc(holder.character)} (${esc(holder.name)})`:'Another player';
    const [title,detail,label]={none:['Nobody is the table speaker','Each device reads on its own','Be the speaker'],
      mine:['You are the table speaker','This device reads narration for the room','Stop'],
      other:[`${who} is the table speaker`,'Their device reads narration for the room','Take over']}[mode];
    container.innerHTML=`<h4 class="options-heading">Table speaker</h4><div class="options-card options-speaker">
      <div class="options-speaker-head"><span class="options-speaker-icon${mode==='none'?'':' on'}">${TableForgeReadAloud.icons.speaker}</span><div class="options-text"><span class="options-name">${title}</span><span class="options-hint">${detail}</span></div><button class="options-button${mode==='none'?' primary':''}" type="button">${label}</button></div>
      <p class="options-hint">For a table in one room. The speaker’s device reads each new narration for everyone, and other devices go quiet. Anyone can take over. It ends when the speaker leaves or closes TableForge.</p></div>`;
    container.querySelector('button').onclick=()=>changeTableSpeaker(mode==='mine'?'release':'claim');
  };
  const openChatImage=(src,alt)=>{
    const dialog=document.createElement('dialog');
    dialog.className='chat-image-viewer';
    dialog.setAttribute('aria-label',alt);
    dialog.innerHTML='<div class="chat-image-scroll"><div class="chat-image-stage"><button type="button" aria-label="Zoom image" aria-pressed="false"><img></button></div></div>';
    const stage=dialog.querySelector('.chat-image-stage');
    const zoom=dialog.querySelector('button'),img=dialog.querySelector('img');
    img.alt=alt;img.src=src;
    zoom.addEventListener('click',()=>{
      const width=img.getBoundingClientRect().width;
      if(!img.naturalWidth||!width)return;
      const zoomed=zoom.getAttribute('aria-pressed')==='false';
      img.style.width=zoomed?`${width*2}px`:'';
      zoom.setAttribute('aria-pressed',String(zoomed));
      if(zoomed)zoom.scrollIntoView({block:'center',inline:'center'});
    });
    dialog.addEventListener('click',event=>{
      if(event.target===dialog||event.target===stage)dialog.close();
    });
    dialog.addEventListener('close',()=>dialog.remove());
    $('modalRoot').append(dialog);
    dialog.showModal();
  };
  const chatImageThumbnail=(src,alt)=>{
    const button=document.createElement('button');
    button.type='button';button.className='chat-image-thumbnail';button.title='Enlarge image';
    const img=document.createElement('img');
    img.src=src;img.alt=alt;img.className='scene-image';img.loading='lazy';
    img.addEventListener('load',()=>{if(state.followLatest!==false)$('feed').scrollTop=$('feed').scrollHeight;});
    button.addEventListener('click',()=>openChatImage(img.src,img.alt));
    button.append(img);
    return button;
  };
  // Reactions update their own chips, never the whole feed, so a click elsewhere cannot
  // close a picker or move anyone's reading position. They also skip update(), which
  // refuses clicks while this browser waits for the AI-DM.
  const reactionUi={pending:new Map(),version:0,settled:0,queue:Promise.resolve(),picker:null,messageId:null};
  const canReact=()=>!!state.save?.players.some(p=>p.id===state.identity);
  const paintReactions=(row,messageId)=>{
    const holder=row?.querySelector('.reactions');if(!holder)return;
    const s=state.save,chips=TableForgeReactions.chipsFor(s.reactions,messageId,state.identity,reactionUi.pending);
    const names=chips.map(chip=>chip.players.map(id=>s.players.find(p=>p.id===id)?.character||'A player').join(', '));
    const key=JSON.stringify([chips,names,canReact()]);
    if(holder.dataset.key===key)return;
    holder.dataset.key=key;
    const focused=holder.contains(document.activeElement)?document.activeElement.dataset.emoji:null;
    holder.replaceChildren(...chips.map((chip,index)=>{
      const button=document.createElement('button');button.type='button';button.className='reaction-chip'+(chip.mine?' mine':'');
      button.dataset.emoji=chip.emoji;button.disabled=!canReact();button.title=names[index];
      button.setAttribute('aria-pressed',String(chip.mine));
      button.setAttribute('aria-label',`${TableForgeReactions.label(chip.emoji)}: ${names[index]}`);
      const face=document.createElement('span'),count=document.createElement('span');
      face.className='reaction-emoji';face.textContent=chip.emoji;count.textContent=chip.players.length;
      button.append(face,count);
      button.onclick=()=>setReaction(messageId,chip.emoji,!chip.mine);
      return button;
    }));
    if(focused)([...holder.children].find(el=>el.dataset.emoji===focused)||row.querySelector('.react-message'))?.focus({preventScroll:true});
  };
  const renderReactions=()=>{
    if(!state.save)return;
    const feed=$('feed'),atBottom=state.followLatest!==false&&feed.scrollHeight-feed.scrollTop-feed.clientHeight<4;
    for(const m of state.save.messages)paintReactions($('message-'+m.id),m.id);
    if(atBottom)feed.scrollTop=feed.scrollHeight;
    placeReactionPicker();
  };
  const setReaction=(messageId,emoji,on)=>{
    if(!canReact())return;
    const saveId=state.save.save.id,playerId=state.identity,key=TableForgeReactions.pendingKey(messageId,emoji);
    reactionUi.pending.set(key,on);const version=++reactionUi.version;
    renderReactions();
    // One at a time, so a quick on-then-off always reaches the server in that order.
    reactionUi.queue=reactionUi.queue.then(async()=>{
      const here=()=>state.save?.save.id===saveId&&state.identity===playerId;
      try{
        const result=await request(`saves/${saveId}/messages/${messageId}/reaction`,{playerId,emoji,on});
        if(here())state.save.reactions=result.reactions;
      }catch(error){if(here())notify(error);}
      finally{
        if(version===reactionUi.version)reactionUi.pending.clear();
        reactionUi.settled++;
        renderReactions();
      }
    });
  };
  const reactButton=()=>reactionUi.messageId===null?null:$('message-'+reactionUi.messageId)?.querySelector('.react-message');
  const closeReactionPicker=(refocus=false)=>{
    if(!reactionUi.picker)return;
    const button=reactButton();
    reactionUi.picker.remove();reactionUi.picker=null;reactionUi.messageId=null;
    button?.setAttribute('aria-expanded','false');
    if(refocus)button?.focus({preventScroll:true});
  };
  // The picker floats over the feed, so a redraw or a new message moves it instead of closing it.
  const placeReactionPicker=()=>{
    const picker=reactionUi.picker;if(!picker)return;
    const button=reactButton(),area=$('feed').getBoundingClientRect(),spot=button?.getBoundingClientRect();
    if(!spot||!canReact()||!spot.width||spot.bottom<area.top||spot.top>area.bottom)return closeReactionPicker();
    button.setAttribute('aria-expanded','true');
    const box=picker.getBoundingClientRect(),above=spot.top-box.height-6;
    picker.style.left=Math.max(8,Math.min(spot.left,window.innerWidth-box.width-8))+'px';
    picker.style.top=(above>=area.top?above:spot.bottom+6)+'px';
  };
  const openReactionPicker=messageId=>{
    const again=reactionUi.messageId===messageId;
    closeReactionPicker();
    if(again||!canReact())return;
    const mine=new Set(TableForgeReactions.chipsFor(state.save.reactions,messageId,state.identity,reactionUi.pending)
      .filter(chip=>chip.mine).map(chip=>chip.emoji));
    const picker=document.createElement('div');picker.className='reaction-picker';
    picker.setAttribute('role','group');picker.setAttribute('aria-label','Reactions');
    for(const emoji of TableForgeReactions.EMOJI){
      const button=document.createElement('button');button.type='button';button.textContent=emoji;
      button.title=TableForgeReactions.label(emoji);button.setAttribute('aria-label',button.title);
      button.setAttribute('aria-pressed',String(mine.has(emoji)));
      button.onclick=()=>{closeReactionPicker(true);setReaction(messageId,emoji,!mine.has(emoji));};
      picker.append(button);
    }
    picker.onkeydown=event=>{
      const step={ArrowRight:1,ArrowLeft:-1}[event.key],buttons=[...picker.children];
      if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closeReactionPicker(true);}
      else if(step){event.preventDefault();buttons[(buttons.indexOf(document.activeElement)+step+buttons.length)%buttons.length].focus();}
    };
    picker.addEventListener('focusout',event=>{
      if(event.relatedTarget&&!picker.contains(event.relatedTarget)&&!event.relatedTarget.closest('.react-message'))closeReactionPicker();
    });
    $('play').append(picker);
    reactionUi.picker=picker;reactionUi.messageId=messageId;
    placeReactionPicker();
    picker.firstElementChild.focus({preventScroll:true});
  };
  const render=()=>{
    const s=state.save;if(!s)return;
    const canRead=!!s.activity?.readAloud&&s.players.some(p=>p.id===state.identity);
    const scope=canRead?s.save.id+'/'+state.identity:null;
    if(scope!==readAloudScope){readAloudScope=scope;readAloud.stop();}
    // Read before the live reply is hidden: removing it can pull the scroll position
    // up into older history, and the saved reply should open where the live one was read.
    const feedTop=$('feed').scrollTop;
    syncNarrationView();
    renderNarration();
    restoreTableMap();syncCombatLayout();syncTableMap();renderTurns();
    $('play').querySelector('.top-title strong').textContent=s.cartridge.title;
    const area=$('tableArea');
    const areaLabel=Number.isInteger(s.save.location)?`Area ${s.save.location}`:'';
    if(area.textContent!==areaLabel)area.textContent=areaLabel;
    $('partyList').innerHTML=s.players.map(p=>`<div class="party-card" style="${p.id===state.identity?'border-color:var(--accent2)':''}"><div class="party-top">${partyPortrait(p)}<div class="party-name"><strong>${esc(p.character)}</strong><span>${esc(p.name)}</span></div>${s.activity?.tableSpeaker?.playerId===p.id?`<span class="table-speaker-badge" title="Table speaker: plays new narration for the room" role="img" aria-label="Table speaker">${TableForgeReadAloud.icons.speaker}</span>`:''}<span class="ready-badge ${p.ready?'ready':''}">${combatPending()?'Combat':(p.ready?'Ready':'Not Ready')}</span></div></div>`).join('');
    renderTableSpeaker();
    $('partyList').querySelector('.portrait-button')?.addEventListener('click',openPortraitEditor);
    // Keep a copy of your own portrait in this browser for your next adventure.
    const ownPortrait=s.players.find(p=>p.id===state.identity);
    if(ownPortrait?.portraitUrl){
      try{TableForgeSavedPortrait.remember(localStorage,ownPortrait.portraitUrl,fetch,{
        sourceUrl:ownPortrait.portraitSourceUrl||ownPortrait.portraitUrl,crop:ownPortrait.portraitCrop
      });}catch{/* Not remembered. */}
    }
    $('illustrateScene').disabled=!state.identity||!s.messages.some(m=>m.kind==='ai');
    // Rebuild the feed only when its content changes, so Ready/typing updates keep the reading position.
    const feed=$('feed'),feedKey=JSON.stringify([s.save.id,state.identity,canRead,s.messages.map(m=>[m.id,m.body.length,m.edited_at,m.ooc,m.choices,m.image_id,!!s.images?.some(i=>i.id===m.image_id),s.attachments?.filter(a=>a.messageId===m.id).map(a=>`${a.id}:${!!a.inMaps}`).join()]),state.pilot,s.players.map(p=>[p.id,p.character,p.portraitUrl,p.characterImport]),s.events.filter(e=>['adventure_start','combat_outcome','combat_skipped','combat_override','combat_correction','character_rename','asset_shared','adventure_wrapup'].includes(e.kind)),pendingTravelOffer(s),pendingEnding(s),TableForgeMessageActions.revisable(s,state.identity)]);
    const feedChanged=feedKey!==state.feedKey,sameSave=state.feedSaveId===s.save.id,previousIds=new Set(state.feedKey?[...$('feedInner').children].map(el=>el.id):[]);
    const followLatest=state.followLatest!==false;
    if(feedChanged){
    state.feedKey=feedKey;
    const top=state.followLatest===false?feedTop:feed.scrollTop;
    $('feedInner').replaceChildren();
    const overrides=new Map();
    for(const e of s.events||[]){
      if(e.kind!=='ready_override')continue;
      try{const detail=JSON.parse(e.body);overrides.set(detail.messageId,{...detail,playerId:e.player_id});}catch(error){console.error(error);}
    }
    const character=id=>s.players.find(p=>p.id===id)?.character||'A player';
    const combatEvents=(s.events||[]).filter(e=>['adventure_start','combat_outcome','combat_skipped','combat_override','combat_correction','character_rename','asset_shared','adventure_wrapup'].includes(e.kind));
    let combatEventIndex=0;
    const revisable=new Set(TableForgeMessageActions.revisable(s,state.identity));
    const appendCombatEvent=e=>{
      const row=document.createElement('div');row.className='message combat-event';row.id='event-'+e.id;
      if(e.kind==='adventure_wrapup'){
        let detail={};try{detail=JSON.parse(e.body);}catch(error){console.error(error);}
        row.classList.add('adventure-wrapup');
        row.innerHTML=`<div class="avatar">🏆</div><div><div class="message-head"><strong>Adventure complete</strong>${chatTime(e.created_at)}</div><div class="message-body markdown-body"></div><div class="message-actions"><button class="copy-message" type="button" title="Copy wrap-up" aria-label="Copy wrap-up">${TableForgeMessageActions.copyIcon}</button></div></div>`;
        row.querySelector('.message-body').innerHTML=TableForgeMarkdown.render(detail.text||'');
        row.querySelector('.copy-message').onclick=async event=>{
          const button=event.currentTarget,copied=await copyText('Adventure wrap-up:\n\n'+(detail.text||''));
          button.innerHTML=copied?TableForgeMessageActions.checkIcon:TableForgeMessageActions.errorIcon;
          if(!copied)notify(Error('Copy failed. Select the text to copy it.'));
          setTimeout(()=>{button.innerHTML=TableForgeMessageActions.copyIcon;},1200);
        };
        row.dataset.searchText=('adventure complete '+(detail.text||'')).toLowerCase();
        $('feedInner').append(row);return;
      }
      if(e.kind==='asset_shared'){
        // A Pilot sent a GM Map image to the table. It is revealed, so anyone can open it or put it on the table map.
        let detail={};try{detail=JSON.parse(e.body);}catch(error){console.error(error);}
        const name=mapAssetName({path:String(detail.name||'Image')});
        row.classList.add('shared-image');
        row.innerHTML=`<div class="avatar">🗺</div><div><div class="message-head"><strong>${esc(character(e.player_id))} shared ${esc(name)}</strong>${chatTime(e.created_at)}</div><div class="message-body"></div><div class="message-actions"><button class="btn small" type="button">Show on table map</button></div></div>`;
        row.querySelector('.message-body').append(chatImageThumbnail(`/api/saves/${encodeURIComponent(s.save.id)}/shared-images/${encodeURIComponent(e.id)}?playerId=${encodeURIComponent(state.identity||'')}`,name));
        row.querySelector('.message-actions button').onclick=()=>showOnTableMap(detail.assetId);
        row.dataset.searchText=(character(e.player_id)+' shared '+name).toLowerCase();
        $('feedInner').append(row);return;
      }
      if(e.kind==='character_rename'){
        row.innerHTML=`<div class="avatar">✎</div><div><div class="message-head"><strong>${esc(e.body)}</strong>${chatTime(e.created_at)}</div></div>`;
        row.dataset.searchText=e.body.toLowerCase();
        $('feedInner').append(row);return;
      }
      const label=e.kind==='adventure_start'?(e.body?'started the adventure with these notes':'started the adventure'):e.kind==='combat_correction'?'corrected the combat outcome':e.kind==='combat_outcome'?'reported the combat outcome':e.kind==='combat_skipped'?'skipped the combat outcome':'used Combat Finished Override';
      row.innerHTML=`<div class="avatar">${e.kind==='adventure_start'?'▶':'✓'}</div><div><div class="message-head"><strong>${esc(character(e.player_id))} ${label}</strong>${chatTime(e.created_at)}</div><div class="message-body markdown-body"></div></div>`;
      if(['adventure_start','combat_outcome','combat_correction'].includes(e.kind))row.querySelector('.message-body').innerHTML=TableForgeMarkdown.render(e.body);
      row.dataset.searchText=(character(e.player_id)+' '+label+' '+(['adventure_start','combat_outcome'].includes(e.kind)?e.body:'')).toLowerCase();
      $('feedInner').append(row);
    };
    for(const m of s.messages){
      while(combatEventIndex<combatEvents.length&&combatEvents[combatEventIndex].created_at<=m.created_at)appendCombatEvent(combatEvents[combatEventIndex++]);
      const row=document.createElement('div');row.className='message '+(m.kind==='ai'?'ai':'player');
      row.innerHTML=`${avatar(s.players.find(p=>p.id===m.player_id),'avatar',m.kind==='ai'?'AI':m.name[0],true)}<div><div class="message-head"><strong>${esc(m.name)}</strong>${chatTime(m.created_at)}</div><div class="message-body"></div><div class="reactions"></div><div class="message-actions"><button class="copy-message" type="button" title="Copy message" aria-label="Copy message">${TableForgeMessageActions.copyIcon}</button>${canReact()?`<button class="react-message" type="button" title="Add reaction" aria-label="Add reaction" aria-expanded="false">${TableForgeReactions.icon}</button>`:''}</div></div>`;
      row.querySelector('.message-body').innerHTML=TableForgeMarkdown.render(m.body);
      row.querySelector('.message-body').classList.add('markdown-body');
      if(m.edited_at){
        const edited=document.createElement('span');edited.className='edited-tag';edited.textContent='Edited';
        edited.title='Edited '+new Date(m.edited_at).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'});
        row.querySelector('.message-head').append(edited);
      }
      if(m.ooc){
        row.classList.add('ooc-exchange');
        const label=document.createElement('span');label.className='ooc-label';label.textContent='OOC';
        row.querySelector('.message-head').prepend(label);
        const answer=document.createElement('div');answer.className='ooc-answer';
        const heading=document.createElement('strong');heading.textContent='AI-DM · OOC';answer.append(heading);
        const body=document.createElement('div');body.className='markdown-body';
        if(m.ooc.status==='complete')body.innerHTML=TableForgeMarkdown.render(m.ooc.answer);
        else body.textContent=m.ooc.status==='pending'?'Answering…':m.ooc.error;
        answer.append(body);
        if(m.ooc.status==='failed'&&m.player_id===state.identity){
          const retry=document.createElement('button');retry.className='btn small';retry.textContent='Retry question';
          retry.onclick=async()=>{retry.disabled=true;try{await request(`saves/${s.save.id}/public-question`,{playerId:state.identity,requestId:m.ooc.id});await refreshPublicQuestions(s.save.id);}catch(error){notify(error);}finally{retry.disabled=false;}};
          answer.append(retry);
        }
        row.querySelector('.message-body').after(answer);
      }
      row.id='message-'+m.id;
      paintReactions(row,m.id);
      row.querySelector('.react-message')?.addEventListener('click',()=>openReactionPicker(m.id));
      const choices=m.kind==='ai'?TableForgeMessageActions.groupsFor(m.choices,state.identity):[];
      for(const group of choices){
        const controls=document.createElement('span');controls.className='choice-group';
        const label=group.playerId===null?'Party':character(group.playerId);
        controls.setAttribute('role','group');controls.setAttribute('aria-label',`${label} choices`);
        if(choices.length>1){const heading=document.createElement('span');heading.className='choice-audience';heading.textContent=label;controls.append(heading);}
        for(const option of group.options){
          const button=document.createElement('button');button.type='button';button.className='choice-button';
          button.textContent=option.letter;button.title=option.text;
          button.setAttribute('aria-label',`${label} choice ${option.letter}: ${option.text}`);
          button.dataset.messageId=m.id;
          button.onclick=()=>addChoiceToDraft(m.id,group.playerId,option.letter);
          controls.append(button);
        }
        row.querySelector('.message-actions').append(controls);
      }
      const ending=pendingEnding(s);
      if(ending&&ending.messageId===m.id){
        // The AI-DM thinks the story is over; a Pilot confirms with the wrap-up.
        const note=document.createElement('div');note.className='travel-offer ending-offer';
        note.innerHTML=`<span><strong>The adventure seems complete.</strong> ${state.pilot?'Wrap it up for an epilogue and a tally of XP, gold and loot. You can keep playing either way.':'A Pilot can wrap it up for an epilogue and a tally of XP, gold and loot.'}</span>${state.pilot?'<button class="btn small" type="button">Wrap up the adventure</button>':''}`;
        note.querySelector('button')?.addEventListener('click',wrapUpAdventure);
        row.querySelector('.message-body').after(note);
      }
      const travel=pendingTravelOffer(s);
      if(travel&&travel.messageId===m.id){
        // The AI-DM stopped at the departure; the travel tool is optional.
        const note=document.createElement('div');note.className='travel-offer';
        note.innerHTML=`<span><strong>Setting out${travel.destination?` for ${esc(travel.destination)}`:''}.</strong> If you like, roll the road in Travel first; a Pilot can send the itinerary to the AI-DM. Or just carry on and the AI-DM will narrate the journey.</span><button class="btn small" type="button">Open Travel</button>`;
        note.querySelector('button').onclick=()=>showTool('showTravelViewer');
        row.querySelector('.message-body').after(note);
      }
      const override=overrides.get(m.id);
      if(override){
        const note=document.createElement('div');note.className='override-note';
        note.textContent=`${character(override.playerId)} used Ready Override`+
          (override.waitingOn?.length?` · not Ready: ${override.waitingOn.map(character).join(', ')}`:' · everyone was Ready');
        row.querySelector('.message-head').after(note);
      }
      if(m.kind==='image'){
        const record=s.images?.find(i=>i.id===m.image_id);
        if(record){
          const thumbnail=chatImageThumbnail(`/api/saves/${encodeURIComponent(s.save.id)}/images/${encodeURIComponent(record.id)}`,'Scene illustration');
          row.querySelector('.message-body').prepend(thumbnail);
          const source=document.createElement('button');source.className='btn small';source.textContent='View source narration';
          source.onclick=()=>openSceneSource(record.source_message_id);
          row.querySelector('.message-actions').append(source);
        }
      }
      // A message may carry several images; more than one shows as a small gallery.
      const attachments=(s.attachments||[]).filter(a=>a.messageId===m.id).sort((a,b)=>(a.position||0)-(b.position||0));
      if(attachments.length){
        const holder=document.createElement('div');holder.className=attachments.length>1?'attachment-gallery':'attachment-single';
        attachments.forEach((attachment,index)=>{
          const alt=(m.body.trim()||'Attached image')+(attachments.length>1?` (${index+1} of ${attachments.length})`:'');
          holder.append(chatImageThumbnail(`/api/saves/${encodeURIComponent(s.save.id)}/attachments/${encodeURIComponent(attachment.id)}`,alt));
        });
        row.querySelector('.message-body').prepend(holder);
        if(state.pilot&&s.mapAdditions)attachments.forEach((attachment,index)=>{
          const which=attachments.length>1?` image ${index+1}`:'';
          const promote=document.createElement('button');
          promote.type='button';promote.className='btn small add-to-maps';
          promote.textContent=attachment.inMaps?`In Maps${which&&':'+which}`:`Add${which} to Maps`;
          promote.disabled=!!attachment.inMaps;
          promote.onclick=()=>promoteToMap(attachment.id,m.body);
          row.querySelector('.message-actions').append(promote);
        });
      }
      row.querySelector('.copy-message').onclick=async event=>{
        const button=event.currentTarget;
        if(button.disabled)return;
        button.disabled=true;
        const copied=await copyText(TableForgeMessageActions.copyText(m)),label=copied?'Copied':'Copy failed';
        button.innerHTML=copied?TableForgeMessageActions.checkIcon:TableForgeMessageActions.errorIcon;
        button.classList.toggle('copied',copied);button.classList.toggle('copy-failed',!copied);
        button.title=label;button.setAttribute('aria-label',label);
        if(!copied)notify(Error('Copy failed. Select the message text to copy it.'));
        setTimeout(()=>{button.innerHTML=TableForgeMessageActions.copyIcon;button.title='Copy message';button.setAttribute('aria-label','Copy message');button.classList.remove('copied','copy-failed');button.disabled=false;},1200);
      };
      if(revisable.has(m.id)){
        const holder=document.createElement('span');holder.className='revise-controls';
        holder.innerHTML=`<button class="edit-message" type="button" title="Edit message" aria-label="Edit message">${TableForgeMessageActions.editIcon}</button>`+
          `<button class="delete-message" type="button" title="Delete message" aria-label="Delete message">${TableForgeMessageActions.deleteIcon}</button>`;
        holder.querySelector('.edit-message').onclick=()=>openMessageEditor(m.id);
        holder.querySelector('.delete-message').onclick=()=>deleteOwnMessage(m.id);
        row.querySelector('.copy-message').after(holder);
      }
      if(canRead&&m.kind==='ai'){
        const controls=document.createElement('span');
        controls.className='read-aloud-controls';
        controls.dataset.readAloud='/api/saves/'+encodeURIComponent(s.save.id)+'/read-aloud/'+
          encodeURIComponent(m.id)+'?playerId='+encodeURIComponent(state.identity);
        controls.innerHTML='<button class="read-aloud-button" type="button"></button>'+
          '<button class="read-aloud-button read-aloud-stop hidden" type="button" title="Stop Read Aloud" aria-label="Stop Read Aloud">'+
          TableForgeReadAloud.icons.stop+'</button><span class="muted" role="status"></span>';
        controls.querySelector('button').onclick=()=>{state.narrationPending=null;readAloud.toggle(readAloudUrl(controls));};
        controls.querySelector('.read-aloud-stop').onclick=()=>{state.narrationPending=null;readAloud.stop();};
        row.querySelector('.copy-message').after(controls);
      }
      if(state.identity&&m.kind==='ai'){
        const illustrate=document.createElement('button');
        illustrate.type='button';illustrate.className='illustrate-message';
        illustrate.title='Illustrate this narration';illustrate.setAttribute('aria-label','Illustrate this narration');
        illustrate.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="M21 16l-5-5-8 8"/></svg>';
        illustrate.onclick=()=>openSceneDialog(m);
        row.querySelector('.message-actions').append(illustrate);
      }
      if(state.pilot&&state.identity&&m.kind==='ai'){
        const inspect=document.createElement('button');
        inspect.type='button';inspect.className='inspect-message';
        inspect.title='Inspect: raw reply and what TableForge changed';inspect.setAttribute('aria-label','Inspect this AI-DM message');
        inspect.innerHTML=TableForgeMessageDiagnostics.icon;
        inspect.onclick=()=>openMessageDiagnostics(m.id);
        row.querySelector('.message-actions').append(inspect);
      }
      row.dataset.searchText=[m.name,m.body,m.ooc?.status==='complete'?m.ooc.answer:''].join(' ').toLowerCase();$('feedInner').append(row);
    }
    while(combatEventIndex<combatEvents.length)appendCombatEvent(combatEvents[combatEventIndex++]);
    updateReadAloud();
    applySearch();
    const added=s.messages.filter(m=>!previousIds.has('message-'+m.id));
    // One notification per update, for the newest reply, and never for history shown on first load.
    const newestReply=added.filter(m=>m.kind==='ai').at(-1);
    if(sameSave&&previousIds.size&&newestReply)announceAIMessage(newestReply);
    autoNarrate(s.save.id,s.messages,s.activity?.tableSpeaker);
    state.feedSaveId=s.save.id;
    const reply=added.find(m=>m.kind==='ai'),own=added.some(m=>m.player_id&&m.player_id===state.identity&&m.kind!=='ai');
    if(!previousIds.size||own)scrollFeedToLatest();
    else if(followLatest&&reply)followReply($('message-'+reply.id),top);
    else if(followLatest)scrollFeedToLatest();
    else{feed.scrollTop=top;if(added.length)state.feedHasNew=true;syncJumpLatest();}
    feedAnchor.capture();
    }
    renderReactions();
    const current=s.players.find(p=>p.id===state.identity);
    const locked=combatPending(),combatMode=s.save.mode==='combat',busy=state.generating||state.updating||!!s.activity?.aiDm;
    // Edit and Delete hide while the AI-DM is reading the beat; the server refuses them then too.
    $('feedInner').classList.toggle('revise-locked',state.generating||!!s.activity?.aiDm);
    const unstarted=s.started===false;
    $('readyBtn').disabled=!current||busy||locked||unstarted;
    $('readyBtn').classList.toggle('hidden',locked||unstarted);
    renderStartCard(s,current,busy);
    const ooc=state.composerMode==='ooc';
    $('sendBtn').disabled=!current||(ooc?state.publicSending:busy||locked);
    $('composer').disabled=!current||(ooc?state.publicSending:busy||locked);
    $('emojiBtn').disabled=$('composer').disabled;
    $('attachmentBtn').disabled=$('composer').disabled;
    $('composerMode').disabled=state.publicSending;
    $('composerMode').textContent=ooc?'OOC ▾':'IC ▾';
    $('composerMode').setAttribute('aria-label',`Message mode: ${ooc?'Out of Character':'In Character'}`);
    $('modeIC').textContent=ooc?'In Character':'✓ In Character';
    $('modeOOC').textContent=ooc?'✓ Out of Character':'Out of Character';
    $('modeIC').setAttribute('aria-checked',String(!ooc));
    $('modeOOC').setAttribute('aria-checked',String(ooc));
    $('composer').placeholder=ooc?'Ask the AI-DM in table chat…':'Message the table...';
    if($('attachmentBtn').disabled)$('attachmentMenu').classList.add('hidden');
    const readyLabel=current?.ready?'Unready':'Ready';
    $('readyBtn').querySelector('.ready-label').textContent=readyLabel;
    $('readyBtn').classList.toggle('ready',!!current?.ready);
    $('readyBtn').classList.toggle('auto-ready',autoReadyEnabled());
    $('readyBtn').title=locked?readyLabel:`Click to ${current?.ready?'Unready':'Ready without sending'} · hold to turn auto-ready ${autoReadyEnabled()?'off':'on'} (Ready after sending)`;
    $('readyBtn').setAttribute('aria-label',`${readyLabel}${autoReadyEnabled()?', auto-ready on':''}`);
    $('combatToggle').classList.toggle('hidden',s.save.mode==='combat');
    $('correctCombat').classList.toggle('hidden',s.combat?.phase!=='complete');
    $('clearTravelPlan')?.classList.toggle('hidden',!travelPlanActive(s));
    $('correctCombat').disabled=busy||locked;
    $('combatToggle').disabled=busy||locked;
    renderChapterControls(s,busy||locked||unstarted);
    $('readyOverride').disabled=busy||locked;
    $('readyOverride').classList.toggle('hidden',locked||unstarted);
    $('combatStatus').classList.toggle('hidden',!locked);
    const reporting=s.combat?.phase==='reporting',reporter=s.players.find(p=>p.id===s.combat?.reporter_id);
    $('combatExplanation').textContent=state.generating&&combatPending()?'The AI-DM is narrating the aftermath.':s.combat?.phase==='failed'?'The outcome is saved. Aftermath narration failed or stalled; anyone can retry.':s.combat?.phase==='resuming'?'The AI-DM is narrating the aftermath.':reporting?`${reporter?.name||'A player'} is recording the combat outcome.`:'Combat is at the table. Report the outcome when the fight is resolved.';
    $('combatOutcomeOpen').classList.toggle('hidden',!['fighting','reporting'].includes(s.combat?.phase)||reporting&&!ownsCombat());
    $('combatOutcomeOpen').textContent=ownsCombat()?'Reopen outcome':'Report combat outcome';
    $('combatOutcomeOpen').disabled=!current||busy;
    $('combatTakeover').classList.toggle('hidden',!reporting||ownsCombat());
    $('combatTakeover').disabled=!current||busy;
    $('combatRetry').classList.toggle('hidden',s.combat?.phase!=='failed');
    $('combatRetry').disabled=!current||busy;
    if($('endSession'))$('endSession').disabled=state.generating||state.updating;
    renderDraft();
    renderLocation();
    refreshContextFlag();
    fillPilotThread();
    renderActivity();
    syncCombatDialog();
  };
  // A draft belongs to the beat it was started in. If the table moves on, keep the
  // text but hold it until the player confirms it still fits the new beat.
  const draftStale=()=>state.composerMode!=='ooc'&&!!state.draft&&!!state.save&&(state.draft.saveId!==state.save.save.id||state.draft.beat!==state.save.save.beat);
  const pendingContribution=()=>!!$('composer').value.trim()||state.pendingImages.length>0;
  // Pending images show as square tiles inside the composer box, above the text line.
  const renderPending=()=>{
    const tray=$('attachmentTray'),pending=state.pendingImages;
    tray.classList.toggle('hidden',!pending.length);
    $('composerBody')?.classList.toggle('has-attachments',pending.length>0);
    if(!pending.length){tray.replaceChildren();return;}
    // A small preview per image; drafts saved before previews existed fall back to the full image.
    tray.innerHTML=pending.map((image,index)=>`<div class="attachment-chip" title="${esc(image.name)}"><button type="button" class="attachment-preview" data-preview="${index}" aria-label="Preview ${esc(image.name)}"><img class="attachment-thumb" alt="" src="${esc(image.thumb||`data:${image.mime};base64,${image.data}`)}"></button><button type="button" class="remove-attachment" data-index="${index}" aria-label="Remove ${esc(image.name)}">×</button></div>`).join('');
    tray.querySelectorAll('.remove-attachment').forEach(button=>button.onclick=()=>{
      state.pendingImages=state.pendingImages.filter((_,index)=>index!==Number(button.dataset.index));
      if(state.draft)state.draft.requestId=null;renderPending();syncDraft();
    });
    tray.onclick=event=>{
      const button=event.target.closest?.('.attachment-preview'),image=button&&state.pendingImages[Number(button.dataset.preview)];
      if(image)modal(`<h3>${esc(image.name)}</h3><img class="attachment-preview-full" alt="${esc(image.name)}" src="data:${esc(image.mime)};base64,${esc(image.data)}"><div class="actions"><button class="btn" data-close>Close</button></div>`,'wide');
    };
  };
  const clearPendingImage=()=>{state.pendingImages=[];renderPending();};
  const syncDraft=()=>{
    if(!pendingContribution()) state.draft=null;
    else if(!state.draft&&state.save) state.draft={saveId:state.save.save.id,beat:state.save.save.beat,requestId:null};
    storeDraft();
    renderDraft();
  };
  // Drafts survive a refresh in this browser, keyed by save and player. The stored beat
  // keeps the review requirement: a draft from an earlier beat comes back held for review.
  const draftKey=()=>state.save&&state.identity?`tableforge-draft:${state.save.save.id}:${state.identity}${state.composerMode==='ooc'?':ooc':''}`:null;
  const draftCache=new Map();
  const storeDraft=()=>{
    const key=draftKey();if(!key)return;
    const saved=state.draft&&state.draft.saveId===state.save.save.id&&pendingContribution()
      ?{text:$('composer').value,images:state.pendingImages,beat:state.draft.beat,requestId:state.draft.requestId}:null;
    draftCache.set(key,saved);
    try{
      if(saved)
        localStorage.setItem(key,JSON.stringify(saved));
      else localStorage.removeItem(key);
    }catch(error){console.error(error);}
  };
  const restoreDraft=(modeOnly=false)=>{
    if(!modeOnly)state.composerMode='ic';
    const key=draftKey();if(!key)return;
    let saved=null;
    try{saved=draftCache.has(key)?draftCache.get(key):JSON.parse(localStorage.getItem(key)||'null');}catch(error){console.error(error);}
    // A send whose reply was lost may have landed; the save is the record of what was sent.
    if(saved?.requestId&&state.save.messages.some(m=>m.request_id===saved.requestId)) saved=null;
    // Drafts saved before multi-image support hold a single `image`.
    const savedImages=Array.isArray(saved?.images)?saved.images:saved?.image?[saved.image]:[];
    const usable=saved&&typeof saved.text==='string'&&(saved.text.trim()||savedImages.length)&&Number.isInteger(saved.beat);
    $('composer').value=usable?saved.text:'';
    state.draft=usable?{saveId:state.save.save.id,beat:saved.beat,requestId:saved.requestId||null}:null;
    state.pendingImages=usable?savedImages:[];renderPending();
    storeDraft();resize();renderDraft();
  };
  const clearDraft=()=>{$('composer').value='';state.draft=null;clearPendingImage();storeDraft();resize();renderDraft();};
  const switchComposerMode=mode=>{
    if(state.publicSending||mode===state.composerMode)return;
    storeDraft();state.composerMode=mode;restoreDraft(true);render();$('composer').focus();
  };
  const refreshPublicQuestions=async saveId=>{
    const next=await request('saves/'+saveId);
    if(state.save?.save.id===saveId){state.save=next;render();}
  };
  const sendPublicQuestion=async()=>{
    const body=$('composer').value.replace(/^\s*OOC:\s*/i,'').trim();
    if(!body||state.publicSending)return;
    syncDraft();state.draft.requestId||=newRequestId();storeDraft();
    const saveId=state.save.save.id,playerId=state.identity,requestId=state.draft.requestId;
    const payload={playerId,requestId,text:body};
    if(state.pendingImages.length)payload.images=state.pendingImages.map(({mime,data})=>({mime,data}));
    state.publicSending=true;render();
    let sent=false;
    try{await request(`saves/${saveId}/public-question`,payload);sent=true;}
    catch(error){notify(error);}
    finally{
      state.publicSending=false;
      if(state.save?.save.id===saveId&&state.identity===playerId){
        if(sent&&state.draft?.requestId===requestId){clearDraft();switchComposerMode('ic');}
        render();
        refreshPublicQuestions(saveId).catch(console.error);
      }
    }
  };
  const renderDraft=()=>{
    const stale=draftStale();
    $('draftNotice').classList.toggle('hidden',!stale);
    $('keepDraft').disabled=combatPending();
    $('composerWrap').classList.toggle('draft-stale',stale);
    if(state.composerMode==='ooc')$('sendBtn').disabled=!state.identity||state.publicSending||!$('composer').value.replace(/^\s*OOC:\s*/i,'').trim();
    refreshChoiceButtons();
  };
  $('keepDraft').onclick=()=>{if(combatPending())return;state.draft=null;syncDraft();$('composer').focus();};  // Before the first AI-DM narration only Start Adventure begins play; Ready waits for the first beat.
  const startNotesKey=()=>state.save?`tableforge-start-notes:${state.save.save.id}`:null;
  const readStartNotes=()=>{try{return localStorage.getItem(startNotesKey())||'';}catch{return '';}};
  const storeStartNotes=value=>{const key=startNotesKey();if(!key)return;try{if(value)localStorage.setItem(key,value);else localStorage.removeItem(key);}catch(error){console.error(error);}};
  const startPromptPreview=s=>{
    const extra=$('startNotes').value.trim();
    return (s.startPrompt||'')+(extra?'\n\nThe table added these notes before starting. Follow them; they take precedence over the instructions above where they conflict:\n'+extra:'');
  };
  const renderStartCard=(s,current,busy)=>{
    const card=$('startCard'),show=s.started===false&&s.save.mode==='normal'&&!combatPending();
    card.classList.toggle('hidden',!show);
    if(!show)return;
    $('startTitle').textContent=s.cartridge.title;
    const notes=$('startNotes');
    if(notes.dataset.saveId!==s.save.id){notes.dataset.saveId=s.save.id;notes.value=readStartNotes();}
    const starting=!!state.starting||s.activity?.aiDm==='advance';
    // Only Pilot Mode starts play, so a player waiting for the table cannot begin it by accident.
    const pilot=state.pilot;
    $('startIntro').textContent=pilot?'When the table is set, press Start and the AI-DM will open the adventure.':'The adventure begins when a Pilot starts it.';
    $('startNotesLabel').classList.toggle('hidden',!pilot);
    $('startAdventure').classList.toggle('hidden',!pilot);
    $('startAdventure').disabled=!pilot||!current||busy;
    notes.disabled=starting;
    $('startStatus').textContent=starting?'The AI-DM is opening the adventure…':!pilot?'Waiting for a Pilot to start the adventure.':!current?'Join as a player to start.':'';
    $('startPromptDetails').classList.toggle('hidden',!state.pilot);
    $('startPromptText').textContent=startPromptPreview(s);
  };
  $('startNotes').addEventListener('input',()=>{
    storeStartNotes($('startNotes').value);
    if(state.save)$('startPromptText').textContent=startPromptPreview(state.save);
  });
  $('startAdventure').onclick=async()=>{
    if(!state.pilot||$('startAdventure').disabled||state.generating||!state.save||state.save.started!==false)return;
    const saveId=state.save.save.id,notes=$('startNotes').value.trim();
    state.generating=true;state.starting=true;render();
    try{
      state.save=await request(`saves/${saveId}/start`,{playerId:state.identity,notes,beat:state.save.save.beat});
      if(state.save.started){storeStartNotes('');$('startNotes').value='';}
    }catch(error){notify(error);}
    finally{state.generating=false;state.starting=false;if(state.save)render();}
  };
  const advanceTable = async (extra={}) => {
    if(state.generating || state.updating || state.asking || combatPending() || state.save?.started===false) return;
    state.generating = true;
    render();
    try {
      state.save = await request('saves/'+state.save.save.id+'/advance', {beat:state.save.save.beat, ...extra});
    } catch(error) { notify(error); }
    finally {
      state.generating = false;
      if(state.save) render();
    }
  };
  $('feed').addEventListener('scroll',()=>{if(feedAnchor.handleScroll())return;state.followLatest=feedAtBottom();syncJumpLatest();},{passive:true});
  document.addEventListener('pointerdown',event=>{
    if(reactionUi.picker&&!reactionUi.picker.contains(event.target)&&!event.target.closest?.('.react-message'))closeReactionPicker();
  });
  $('feed').addEventListener('scroll',placeReactionPicker,{passive:true});
  window.addEventListener('resize',placeReactionPicker);
  $('jumpLatest').onclick=()=>$('feed').scrollTo({top:$('feed').scrollHeight,behavior:'smooth'});
  $('sendBtn').onclick=async()=>{
    if(state.composerMode==='ooc'){if(!$('sendBtn').disabled)await sendPublicQuestion();return;}
    if(combatPending()||$('sendBtn').disabled)return;
    const field=$('composer'),body=field.value.trim(),images=state.pendingImages;if(!body&&!images.length)return;
    syncDraft();
    if(draftStale()) return;
    const staleBeat=error=>{
      if(error.code!=='stale_beat') return false;
      // The server saw the table advance first; the render after this refresh shows the review notice.
      request('saves/'+state.save.save.id).then(next=>{state.save=next;render();}).catch(console.error);
      return true;
    };
    const saveId=state.save.save.id;
    // One ID per contribution, kept with the draft until it is sent, so any retry is recognized.
    state.draft.requestId||=newRequestId();storeDraft();
    const requestId=state.draft.requestId;
    const landed=error=>{
      if(staleBeat(error)) return true;
      // The reply may be lost after the server saved the message; check before telling the player it failed.
      request('saves/'+saveId).then(next=>{
        if(state.save?.save.id!==saveId) return;
        state.save=next;
        const sent=next.messages.some(m=>m.request_id===requestId);
        if(sent&&state.draft?.requestId===requestId)clearDraft();
        render();
        if(!sent) notify(error);
        else if(next.save.mode==='normal'&&next.players.every(p=>p.ready)) advanceTable();
      }).catch(()=>notify(error));
      return true;
    };
    const payload={playerId:state.identity,text:body,beat:state.draft.beat,requestId,autoReady:autoReadyEnabled()};
    if(images.length) payload.images=images.map(({mime,data})=>({mime,data}));
    try {
      if(await update('messages',payload,landed)) {
        typingSentAt=0;
        if(state.draft?.requestId===requestId) clearDraft();
        if(state.save.save.mode==='normal' && state.save.players.every(p=>p.ready)) await advanceTable();
      }
    } finally {
      // Sending and automatic advancement disable the field, which drops focus.
      if(state.save?.save.id===saveId && $('play').classList.contains('active') &&
         !$('modalRoot').childElementCount && !field.disabled &&
         [document.body,field,$('sendBtn')].includes(document.activeElement)) field.focus();
    }
  };
  const readyButton=$('readyBtn'),autoReadyHoldMs=800;
  let readyHoldStarted=0,readyHoldPointer=null,readyHoldFrame=0,readyHoldActivated=false,suppressReadyClick=false;
  const clearReadyHold=()=>{
    if(readyHoldFrame)cancelAnimationFrame(readyHoldFrame);
    readyHoldFrame=0;readyHoldStarted=0;readyHoldPointer=null;
    readyButton.classList.remove('holding-auto-ready');
    readyButton.style.removeProperty('--hold-progress');
  };
  const updateReadyHold=now=>{
    if(combatPending()||readyButton.disabled){clearReadyHold();return;}
    if(!readyHoldStarted)return;
    const progress=Math.min(1,(now-readyHoldStarted)/autoReadyHoldMs);
    readyButton.style.setProperty('--hold-progress',progress);
    if(progress>=1){
      readyHoldActivated=true;
      setAutoReady(!autoReadyPreference());
      if(readyHoldFrame)cancelAnimationFrame(readyHoldFrame);
      readyHoldFrame=0;readyHoldStarted=0;
      readyButton.classList.remove('holding-auto-ready');
      readyButton.style.removeProperty('--hold-progress');
      render();
      return;
    }
    readyHoldFrame=requestAnimationFrame(updateReadyHold);
  };
  readyButton.addEventListener('pointerdown',event=>{
    if(event.button!==0||readyButton.disabled||combatPending())return;
    readyHoldPointer=event.pointerId;
    readyHoldStarted=performance.now();
    readyHoldActivated=false;
    readyButton.classList.add('holding-auto-ready');
    readyButton.style.setProperty('--hold-progress',0);
    readyButton.setPointerCapture(event.pointerId);
    readyHoldFrame=requestAnimationFrame(updateReadyHold);
  });
  readyButton.addEventListener('pointerup',event=>{
    if(event.pointerId!==readyHoldPointer)return;
    if(readyHoldActivated)suppressReadyClick=true;
    readyHoldPointer=null;
    clearReadyHold();
  });
  readyButton.addEventListener('pointercancel',()=>{
    readyHoldPointer=null;
    clearReadyHold();
  });
  readyButton.addEventListener('lostpointercapture',()=>{
    if(readyHoldStarted)clearReadyHold();
  });
  $('readyBtn').onclick=async()=>{
    if(suppressReadyClick){suppressReadyClick=false;return;}
    const current=state.save.players.find(p=>p.id===state.identity);
    if(!current||combatPending()) return;
    if(await update('ready',{playerId:state.identity,ready:!current.ready,...(state.save.save.mode==='combat'?{handoffId:state.save.combat.id}:{})}) &&
       state.save.save.mode==='normal' && state.save.players.every(p=>p.ready)) await advanceTable();
  };
  $('readyOverride').onclick=()=>{
    const waiting=state.save.players.filter(p=>!p.ready).map(p=>p.character);
    const who=state.save.players.find(p=>p.id===state.identity)?.character||'you';
    confirmBox('Ready Override',`${waiting.length?`Advance without waiting for ${waiting.join(', ')}?`:'Advance the table now?'} The table will see that ${who} used Ready Override.`,
      ()=>advanceTable({override:true,playerId:state.identity}));
  };
  $('combatToggle').onclick=()=>update('mode',{mode:'combat',playerId:state.identity});
  let outcomeEditor=null;
  const outcomeStatus=message=>{if($('combatOutcomeSave'))$('combatOutcomeSave').textContent=message;};
  const editorPayload=editor=>({playerId:editor.playerId,handoffId:editor.id,editorToken:editor.token,revision:editor.revision});
  const saveOutcomeDraft=async(editor=outcomeEditor)=>{
    if(!editor||editor.closed||editor.conflict)return false;
    clearTimeout(editor.timer);
    if(editor.saving){const saved=await editor.saving;if(!saved)return false;return saveOutcomeDraft(editor);}
    if(editor.text===editor.saved)return true;
    const text=editor.text;
    outcomeStatus('Saving…');
    editor.saving=(async()=>{
      try{
        const next=await request(`saves/${editor.saveId}/combat-report`,{...editorPayload(editor),action:'draft',text});
        editor.revision=next.combat.revision;editor.saved=text;editor.error=null;
        if(state.save?.save.id===editor.saveId){state.save=next;render();}
        outcomeStatus(editor.text===text?'Saved':'Unsaved changes');
        return true;
      }catch(error){
        // A lost response may still have committed. Reconcile before retrying.
        try{
          const next=await request('saves/'+editor.saveId),h=next.combat;
          if(h?.id===editor.id&&h.editor_token===editor.token&&h.reporter_id===editor.playerId&&h.phase==='reporting'){
            if(h.draft===text){editor.revision=h.revision;editor.saved=text;editor.error=null;outcomeStatus('Saved');return true;}
            if(h.revision!==editor.revision)editor.conflict=true;
          }else editor.conflict=true;
          if(state.save?.save.id===editor.saveId){state.save=next;render();}
        }catch(refreshError){console.error(refreshError);}
        editor.error='Not saved: '+error.message+(editor.conflict?' Close and reopen the saved draft.':'');
        outcomeStatus(editor.error);syncCombatDialog();return false;
      }
    })();
    const saved=await editor.saving;editor.saving=null;
    if(saved&&editor.text!==editor.saved)return saveOutcomeDraft(editor);
    return saved;
  };
  const closeOutcome=()=>{
    saveOutcomeDraft();
    $('modalRoot').replaceChildren();
  };
  const openCombatOutcome=()=>{
    if(!ownsCombat())return;
    const h=state.save.combat;
    if(!outcomeEditor||outcomeEditor.closed||outcomeEditor.conflict||outcomeEditor.id!==h.id||outcomeEditor.token!==combatToken())
      outcomeEditor={id:h.id,saveId:state.save.save.id,playerId:state.identity,token:combatToken(),revision:h.revision,text:h.draft,saved:h.draft,closed:false};
    modal('<div id="combatOutcomeDialog"><h3>Combat outcome</h3><label>How did the fight end, and what’s still unresolved?<textarea id="combatOutcome" rows="5" maxlength="20000"></textarea></label><p id="combatOutcomeSave" role="status" aria-live="polite"></p><div class="actions"><button class="btn" id="closeCombatOutcome">Close</button><button class="btn" id="returnCombat">Return to combat</button><button class="btn good" id="submitCombatOutcome">Send outcome &amp; Continue</button></div></div>');
    $('combatOutcome').value=outcomeEditor.text;
    outcomeStatus(outcomeEditor.error||(outcomeEditor.text===outcomeEditor.saved?'Saved':'Unsaved changes'));
    $('combatOutcome').oninput=()=>{
      const editor=outcomeEditor;editor.text=$('combatOutcome').value;outcomeStatus('Unsaved changes');
      clearTimeout(editor.timer);editor.timer=setTimeout(()=>saveOutcomeDraft(editor),350);syncCombatDialog();
    };
    $('closeCombatOutcome').onclick=closeOutcome;
    $('modalRoot').querySelector('.overlay').onclick=e=>{if(e.target.classList.contains('overlay'))closeOutcome();};
    $('returnCombat').onclick=async()=>{
      const editor=outcomeEditor;if(!editor||editor.busy)return;editor.busy=true;syncCombatDialog();
      try{
        if(!await saveOutcomeDraft(editor))return;
        state.save=await request(`saves/${editor.saveId}/combat-report`,{...editorPayload(editor),action:'return',text:editor.text});
        editor.closed=true;$('modalRoot').replaceChildren();render();
      }catch(error){outcomeStatus(error.message);}finally{editor.busy=false;syncCombatDialog();}
    };
    $('submitCombatOutcome').onclick=submitCombatOutcome;
    syncCombatDialog();
  };
  const claimCombat=async takeover=>{
    if(state.updating||!state.identity)return;
    const h=state.save.combat,saveId=state.save.save.id,token=newRequestId();
    state.updating=true;render();
    try{
      const next=await request(`saves/${saveId}/combat-report`,{playerId:state.identity,handoffId:h.id,revision:h.revision,editorToken:token,action:takeover?'takeover':'claim'});
      sessionStorage.setItem(combatTokenKey(),token);state.save=next;outcomeEditor=null;openCombatOutcome();
    }catch(error){notify(error);state.save=await request('saves/'+saveId);}
    finally{state.updating=false;render();}
  };
  const submitCombatOutcome=async()=>{
    const editor=outcomeEditor;
    if(!editor||editor.busy||!ownsCombat()||!editor.text.trim())return;
    editor.busy=true;syncCombatDialog();
    try{
      // Submission carries the latest text itself, after queued saves settle.
      if(!await saveOutcomeDraft(editor))return;
      state.generating=true;render();
      state.save=await request(`saves/${editor.saveId}/combat-outcome`,{...editorPayload(editor),requestId:newRequestId(),text:editor.text});
      editor.closed=true;$('modalRoot').replaceChildren();
    }catch(error){
      try{state.save=await request('saves/'+editor.saveId);}catch(refreshError){console.error(refreshError);}
      notify(error);
    }finally{editor.busy=false;state.generating=false;render();}
  };
  const syncCombatDialog=()=>{
    if(!$('combatOutcomeDialog'))return;
    if(!ownsCombat()||outcomeEditor?.id!==state.save.combat?.id){
      if(outcomeEditor)outcomeEditor.closed=true;
      $('modalRoot').replaceChildren();return;
    }
    const busy=!!outcomeEditor?.busy||!!outcomeEditor?.conflict||state.generating||!!state.save.activity?.aiDm;
    $('combatOutcome').disabled=busy;
    $('submitCombatOutcome').disabled=busy||!outcomeEditor.text.trim();
    $('returnCombat').disabled=busy;
  };
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&$('combatOutcomeDialog')){event.preventDefault();closeOutcome();}});
  $('combatOutcomeOpen').onclick=()=>ownsCombat()?openCombatOutcome():claimCombat(false);
  $('combatTakeover').onclick=()=>claimCombat(true);
  $('correctCombat').onclick=()=>{
    const handoffId=state.save.combat.id;
    modal('<h3>Correct combat outcome</h3><p>The original report stays saved. This sends a labeled correction to the AI-DM without replaying the aftermath.</p><label>Correction<textarea id="combatCorrection" rows="4" maxlength="19000"></textarea></label><p id="combatCorrectionStatus" role="status"></p><div class="actions"><button class="btn" data-close>Close</button><button class="btn good" id="sendCombatCorrection" disabled>Send correction</button></div>');
    $('combatCorrection').oninput=()=>{$('sendCombatCorrection').disabled=!$('combatCorrection').value.trim();};
    $('sendCombatCorrection').onclick=async()=>{
      const text=$('combatCorrection').value.trim();if(!text)return;
      $('sendCombatCorrection').disabled=true;$('combatCorrection').disabled=true;
      $('combatCorrectionStatus').textContent='Sending correction…';
      try{state.save=await request(`saves/${state.save.save.id}/combat-correction`,{handoffId,playerId:state.identity,pilot:state.pilot,text});$('modalRoot').replaceChildren();render();}
      catch(error){if($('combatCorrectionStatus'))$('combatCorrectionStatus').textContent='Could not complete the AI-DM acknowledgment. Check saved history before sending again. '+error.message;}
    };
  };
  $('combatRetry').onclick=async()=>{
    if(state.generating||state.save?.combat?.phase!=='failed')return;
    state.generating=true;render();
    try{state.save=await request('saves/'+state.save.save.id+'/combat-retry',{playerId:state.identity,handoffId:state.save.combat.id});}
    catch(error){try{state.save=await request('saves/'+state.save.save.id);}catch(refreshError){console.error(refreshError);}notify(error);}
    finally{state.generating=false;render();}
  };
  const openEndSession=()=>{
    if(!state.pilot||!state.save||!state.identity||state.generating||state.updating)return;
    modal('<h3>End Session</h3><p>Save a checkpoint and close this session. Continuing later opens the next session.</p><label>Session note (optional)<textarea id="sessionNote" rows="4" maxlength="10000" placeholder="Where did the table leave off?"></textarea></label><div class="actions"><button class="btn" data-close>Cancel</button><button class="btn warn" id="submitEndSession">End Session</button></div>');
    $('submitEndSession').onclick=async()=>{
      if(!state.pilot||!state.save||!state.identity||state.generating||state.updating)return;
      const note=$('sessionNote').value.trim();
      if(await update('end-session',{playerId:state.identity,note})){$('modalRoot').replaceChildren();await show('load');}
    };
  };
  const field=$('composer');
  function resize(){field.style.height='auto';field.style.height=(field.value?Math.min(Math.max(field.scrollHeight,48),184):48)+'px';field.style.overflowY=field.scrollHeight>184?'auto':'hidden';}
  // Editing makes it a different contribution, so a later send gets a fresh request ID.
  field.addEventListener('input',()=>{
    if(state.composerMode!=='ooc'&&/^\s*OOC:/i.test(field.value)){
      const text=field.value.replace(/^\s*OOC:\s*/i,''),images=state.pendingImages;
      clearDraft();switchComposerMode('ooc');field.value=text;state.pendingImages=images;state.draft=null;renderPending();
    }
    if(state.draft)state.draft.requestId=null;resize();syncDraft();
  });
  // Heartbeat while composing; the server forgets a typist after a few quiet seconds.
  let typingSentAt=0;
  const sendTyping=typing=>{if(!state.save||!state.identity)return;typingSentAt=typing?Date.now():0;request('saves/'+state.save.save.id+'/typing',{playerId:state.identity,typing}).catch(()=>{});};
  field.addEventListener('input',()=>{if(state.composerMode==='ooc')return;const typing=!!field.value.trim();if(typing&&Date.now()-typingSentAt>2500)sendTyping(true);else if(!typing&&typingSentAt)sendTyping(false);});
  const sendOnEnter=event=>{
    if(event.key!=='Enter'||event.shiftKey||event.isComposing)return;
    event.preventDefault();
    if(event.repeat||(combatPending()&&state.composerMode!=='ooc'))return;
    field.focus();
    $('sendBtn').click();
  };
  field.addEventListener('keydown',sendOnEnter);
  $('emojiBtn').onclick=()=>{$('attachmentMenu').classList.add('hidden');field.value+=' 🙂';field.dispatchEvent(new Event('input',{bubbles:true}));field.focus();};
  const closeModeMenu=()=>{$('composerModeMenu').classList.add('hidden');$('composerMode').setAttribute('aria-expanded','false');};
  $('composerMode').onclick=event=>{event.stopPropagation();const open=$('composerModeMenu').classList.contains('hidden');$('composerModeMenu').classList.toggle('hidden',!open);$('composerMode').setAttribute('aria-expanded',String(open));if(open)$(state.composerMode==='ooc'?'modeOOC':'modeIC').focus();};
  $('modeIC').onclick=()=>{closeModeMenu();switchComposerMode('ic');};
  $('modeOOC').onclick=()=>{closeModeMenu();switchComposerMode('ooc');};
  $('composerModeMenu').addEventListener('keydown',event=>{
    if(event.key==='Escape'){closeModeMenu();$('composerMode').focus();}
    if(['ArrowUp','ArrowDown','Home','End'].includes(event.key)){event.preventDefault();$(document.activeElement===$('modeIC')?'modeOOC':'modeIC').focus();}
  });
  document.addEventListener('click',closeModeMenu);
  $('attachmentBtn').onclick=event=>{
    event.stopPropagation();
    if($('attachmentBtn').disabled)return;
    $('attachmentMenu').classList.toggle('hidden');
  };
  $('attachmentMenu').onclick=event=>event.stopPropagation();
  $('addPhotosFiles').onclick=event=>{
    event.stopPropagation();
    $('attachmentMenu').classList.add('hidden');
    $('attachmentInput').value='';
    $('attachmentInput').click();
  };
  document.addEventListener('click',()=>$('attachmentMenu').classList.add('hidden'));
  // Clicking empty space in the composer box focuses the text field, like other chat apps.
  $('composerBody').addEventListener('click',event=>{
    if(event.target.closest('button,textarea,input,a,.attachment-menu')||$('composer').disabled)return;
    $('composer').focus();
  });
  // The + picker and clipboard paste share one path: up to 4 PNG, JPEG, or WebP images per
  // message, 20 MB each and 40 MB in total (the server enforces the same limits).
  const maxImages=4,maxImageBytes=20*1024*1024,maxImagesTotal=40*1024*1024;
  const attachableImage=file=>['image/png','image/jpeg','image/webp'].includes(file.type)&&file.size<=maxImageBytes;
  const imageBytes=image=>image.size??Math.floor((image.data?.length||0)*3/4);
  // A small JPEG preview for the tray, so large images do not slow the composer down.
  const imageThumbnail=async(file,size=128)=>{
    if(typeof createImageBitmap!=='function'||typeof document==='undefined')return null;
    try{
      const bitmap=await createImageBitmap(file),scale=Math.min(1,size/Math.max(bitmap.width,bitmap.height));
      const canvas=document.createElement('canvas');
      canvas.width=Math.max(1,Math.round(bitmap.width*scale));canvas.height=Math.max(1,Math.round(bitmap.height*scale));
      canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);bitmap.close?.();
      return canvas.toDataURL('image/jpeg',0.8);
    }catch{return null;}
  };
  const limitProblem=file=>state.pendingImages.length>=maxImages?`Attach up to ${maxImages} images per message.`
    :state.pendingImages.reduce((total,image)=>total+imageBytes(image),0)+file.size>maxImagesTotal?'Attached images must total 40 MB or less.':'';
  const addImages=async entries=>{
    const problems=new Set();let added=0;
    for(const {file,name=file.name} of entries){
      if(!attachableImage(file)){problems.add('Choose PNG, JPEG, or WebP images up to 20 MB each.');continue;}
      if(limitProblem(file)){problems.add(limitProblem(file));continue;}
      try{
        const [data,thumb]=await Promise.all([bytes64(file),imageThumbnail(file)]);
        // Check again just before adding: the pending list may have changed while the file was read.
        if(limitProblem(file)){problems.add(limitProblem(file));continue;}
        state.pendingImages=[...state.pendingImages,{name,mime:file.type,size:file.size,data,thumb}];added++;
      }catch(error){problems.add(error.message);}
    }
    if(added){if(state.draft)state.draft.requestId=null;renderPending();syncDraft();}
    if(problems.size)notify(Error([...problems].join(' ')));
  };
  // Pastes and picks are added one batch at a time, so overlapping additions can never
  // pass the limit checks against the same pending list and exceed the count or total.
  let attachQueue=Promise.resolve();
  const attachImages=entries=>attachQueue=attachQueue.then(()=>addImages(entries)).catch(error=>notify(error));
  $('attachmentInput').onchange=async event=>{
    const files=[...(event.target.files||[])];
    event.target.value='';
    if(files.length)await attachImages(files.map(file=>({file})));
  };
  // Clipboard images get a readable name; browsers usually call every one "image.png".
  const pastedImageName=(mime,now=new Date(),number=0)=>{
    const pad=n=>String(n).padStart(2,'0');
    return `Pasted image ${pad(now.getHours())}-${pad(now.getMinutes())}-${pad(now.getSeconds())}${number?` (${number})`:''}.${{'image/jpeg':'jpg','image/webp':'webp'}[mime]||'png'}`;
  };
  // Pasting images attaches them like the + picker; pasting text is unchanged.
  $('composer').addEventListener('paste',event=>{
    const files=[...(event.clipboardData?.items||[])].filter(item=>item.kind==='file'&&item.type.startsWith('image/')).map(item=>item.getAsFile()).filter(Boolean);
    if(!files.length)return;
    event.preventDefault();
    if($('attachmentBtn').disabled)return;
    attachImages(files.map((file,index)=>({file,name:pastedImageName(file.type,new Date(),files.length>1?index+1:0)})));
  });
  // Mirrors travel_offer.pending on the server: the offer on the latest AI-DM message, until an itinerary is sent.
  const pendingTravelOffer=s=>{
    const latest=s.messages.findLast(m=>m.kind==='ai')?.id;let offer=null;
    for(const event of s.events||[]){
      if(event.kind==='travel_offered'){try{offer=JSON.parse(event.body);}catch{offer=null;}}
      else if(event.kind==='travel_plan')offer=null;
    }
    return offer&&offer.messageId===latest?offer:null;
  };
  // Mirrors adventure_end.pending: the AI-DM's ending call, until a wrap-up is written.
  const pendingEnding=s=>{
    let offer=null;
    for(const event of s.events||[]){
      if(event.kind==='adventure_end_suggested'){try{offer=JSON.parse(event.body);}catch{offer=null;}}
      else if(event.kind==='adventure_wrapup')offer=null;
    }
    return offer;
  };
  const wrapUpAdventure=async()=>{
    const s=state.save;if(!s||!state.identity)return;
    if(!state.pilot)return notify(Error('Enable Pilot Mode to wrap up the adventure.'));
    const again=s.events.some(event=>event.kind==='adventure_wrapup');
    if(!confirm(`${again?'Write another wrap-up':'Wrap up the adventure'}? The AI-DM writes an epilogue and tallies XP, gold and loot for everyone to see. It uses one AI request and does not end the session.`))return;
    const playerId=state.identity;
    try{
      const wrapped=await request('saves/'+s.save.id+'/wrap-up',{playerId,pilot:true});
      if(state.save?.save.id!==s.save.id)return;
      state.save=wrapped;
      render();
      if(state.pilot&&state.identity===playerId)await openCampaignHandoff(true);
    }
    catch(error){notify(error);}
  };
  // Mirrors adventure_end.goal: the latest goal-met record, unless a Pilot cleared it since.
  const adventureGoalMet=s=>{
    let met=false;
    for(const event of s?.events||[]){
      if(event.kind==='adventure_goal_met')met=true;
      else if(event.kind==='adventure_goal_cleared')met=false;
    }
    return met;
  };
  const toggleAdventureGoal=async()=>{
    const s=state.save;if(!s||!state.identity)return;
    if(!state.pilot)return notify(Error('Enable Pilot Mode to change the adventure goal.'));
    const met=!adventureGoalMet(s);
    if(!confirm(met?'Mark the main goal met? The AI-DM treats the adventure as won: remaining areas stay open, earned rewards get settled, and the open thread is left for the next adventure.':'Undo main goal met? The AI-DM goes back to treating the main goal as unfinished.'))return;
    try{state.save=await request(`saves/${s.save.id}/adventure-goal`,{playerId:state.identity,pilot:true,met});render();}
    catch(error){notify(error);}
  };
  const travelPlanActive=s=>{
    let active=false;
    for(const event of s?.events||[]){
      if(event.kind==='travel_plan')active=true;
      else if(event.kind==='travel_plan_clear')active=false;
    }
    return active;
  };
  const modal=(html,size='',{closeOnBackdrop=true}={})=>{
    const root=$('modalRoot');
    stopTableVoicePreview();
    const close=()=>{stopTableVoicePreview();root.replaceChildren();};
    root.innerHTML=`<div class="overlay"><div class="modal ${size}">${html}</div></div>`;
    root.querySelectorAll('[data-close]').forEach(b=>b.onclick=close);
    if(closeOnBackdrop)root.querySelector('.overlay').onclick=e=>{if(e.target.classList.contains('overlay'))close();};
  };
  // Editing or deleting your contribution takes back your Ready, so the table waits for the change.
  const unreadyForChange=async()=>{
    const current=state.save?.players.find(p=>p.id===state.identity);
    return !current?.ready||await update('ready',{playerId:state.identity,ready:false});
  };
  const ownPending=id=>TableForgeMessageActions.revisable(state.save,state.identity).includes(id)&&
    state.save.messages.find(m=>m.id===id);
  const openMessageEditor=async id=>{
    if(!ownPending(id)||!await unreadyForChange())return;
    const message=ownPending(id);
    if(!message)return notify(Error('The AI-DM has already answered that message.'));
    modal(`<h3>Edit message</h3><p class="muted">The table sees your change. You are no longer Ready; press Ready when you are done.</p><textarea id="editMessageText" rows="6" maxlength="20000"></textarea><p id="editMessageError" role="alert"></p><div class="actions"><button class="btn" data-close>Cancel</button><button class="btn primary" id="editMessageSave">Save</button></div>`);
    const field=$('editMessageText'),save=$('editMessageSave');
    field.value=message.body;field.focus();field.setSelectionRange(field.value.length,field.value.length);
    field.addEventListener('keydown',event=>{if(event.key==='Enter'&&(event.ctrlKey||event.metaKey)){event.preventDefault();save.click();}});
    save.onclick=async()=>{
      if(save.disabled)return;
      save.disabled=true;
      const saved=await update(`messages/${id}/edit`,{playerId:state.identity,text:field.value},error=>{
        // Keep the text so nothing typed is lost when the AI-DM answered first.
        if($('editMessageError'))$('editMessageError').textContent=error.message;return true;});
      if(saved)$('modalRoot').replaceChildren();
      else if(save.isConnected)save.disabled=false;
    };
  };
  const deleteOwnMessage=id=>{
    if(!ownPending(id))return;
    confirmBox('Delete message','Delete this message for everyone? The AI-DM will not see it, and you will no longer be Ready.',async()=>{
      if(await unreadyForChange())await update(`messages/${id}/delete`,{playerId:state.identity});
    });
  };
  const openSceneSource=messageId=>{
    const source=state.save?.messages.find(message=>message.id===messageId&&message.kind==='ai');
    modal('<h3>Source narration</h3><div id="sceneSourceNarration" class="markdown-body"></div><div class="actions"><button class="btn" data-close>Close</button></div>','wide');
    const body=$('sceneSourceNarration');
    if(source)body.innerHTML=TableForgeMarkdown.render(source.body);
    else body.textContent='The source narration is unavailable in this save.';
  };
  // Put a chosen file in a crop, refusing what the server would not keep.
  const openImage=(crop,file)=>{
    if(!file)return false;
    if(!TableForgeCrop.TYPES.includes(file.type)||file.size>20*1024*1024){
      notify(Error('Choose a PNG, JPEG, or WebP image up to 20 MB.'));
      return false;
    }
    crop.load(file).catch(()=>notify(Error('This image could not be opened.')));
    return true;
  };
  const openPortraitEditor=(justSaved=false)=>{
    const player=state.save?.players.find(p=>p.id===state.identity);
    if(!player)return;
    const supported=Object.hasOwn(player,'portraitUrl');
    let saved=null;try{saved=TableForgeSavedPortrait.read(localStorage);}catch{/* Browser storage is unavailable. */}
    modal(`<header><h3>Edit character</h3></header>
      <div id="profileFields">
        <div class="profile-left">
          <div class="profile-name">
            <label for="characterNameInput">Character name</label>
            <input id="characterNameInput" maxlength="80" autocomplete="off" aria-describedby="profileNameHelp" value="${esc(player.character)}">
            <p id="profileNameHelp"></p>
          </div>
          <div id="ddbProfile"></div>
        </div>
        <section class="profile-portrait">
          <div class="profile-row"><h4>Portrait</h4><button id="choosePortrait" ${supported?'':'disabled'}>Choose image</button></div>
          <input id="portraitInput" hidden type="file" aria-label="Portrait image file" accept="image/png,image/jpeg,image/webp">
          <div id="portraitFields">
            <canvas id="portraitCrop" class="portrait-crop empty" width="320" height="320" tabindex="0" role="button" aria-label="Choose portrait image"></canvas>
            <div id="portraitCropTools" class="hidden">
              <div class="profile-row"><label for="portraitZoom">Zoom</label><input id="portraitZoom" type="range" min="1" max="4" step="0.01" value="1"><output for="portraitZoom" id="portraitPercent"></output></div>
              <div class="profile-row"><p id="cropHint"></p><button class="quiet" id="resetCrop">Reset crop</button></div>
              <p>Scene illustrations use the full uploaded image.</p>
            </div>
          </div>
          <div class="profile-chat"><canvas width="88" height="88" id="chatCrop"></canvas><div><strong id="chatName"></strong><p>How you will appear in chat</p></div></div>
          ${supported?'':'<p>Restart TableForge and refresh to enable portrait uploads.</p>'}
          ${supported&&saved&&saved.source!==player.portraitUrl?'<div class="saved-portrait"><img src="'+esc(saved.data)+'" alt=""><span>Saved on this device from an earlier adventure.</span><button class="btn small" id="useSavedPortrait" type="button">Use my saved portrait</button></div>':''}
          ${player.portraitUrl?'<button class="quiet" id="removePortrait">Remove portrait</button>':''}
        </section>
      </div>
      <footer class="profile-footer"><div role="status"><span id="profileStatus"></span><span id="profileError" role="alert"></span></div>
      <div><button data-close>Discard</button><button id="saveProfile" disabled>Save changes</button></div></footer>`,'profile-editor');
    const root=$('modalRoot'),canvas=$('portraitCrop'),playerId=player.id,saveId=state.save.save.id;
    const editor=$('profileFields'),saveButton=$('saveProfile'),nameInput=$('characterNameInput');
    const imported=TableForgeCharacterImport($('ddbProfile'),player,saveId,request,esc,refresh);
    let saving=false,loading=false,removed=false,portraitSource=null,initialSource=null,initialCrop=null;
    const changedPortrait=()=>{
      if(!portraitSource)return false;
      if(portraitSource!==initialSource)return true;
      const {x,y,zoom}=crop.framing();
      return x!==initialCrop.x||y!==initialCrop.y||zoom!==initialCrop.zoom;
    };
    const crop=new TableForgeCrop.SquareCrop({canvas,zoom:$('portraitZoom'),label:'Portrait crop preview',wheelZoom:true,
      onChoose:()=>{if(!supported||saving||loading)return;$('portraitInput').value='';$('portraitInput').click();},
      onDraw:refresh,onLoad:()=>$('portraitCropTools').classList.remove('hidden')});
    const leave=root.querySelector('[data-close]');
    function refresh(){
      if(!editor.isConnected)return;
      const name=nameInput.value.trim().replace(/\s+/g,' '),changes=[];
      if(name!==player.character)changes.push('name');
      if(['save','remove'].includes(imported.change()?.op))changes.push('character sheet');
      if(imported.sharingChanged)changes.push('AI-DM sharing');
      if(removed||changedPortrait())changes.push('portrait');
      if(changes.length&&!loading)justSaved=false;
      nameInput.setAttribute('aria-invalid',String(!name));
      $('profileNameHelp').textContent=name?'Everyone sees the new name in chat. Earlier messages keep the old name.':'Enter a name so people know who is speaking.';
      $('chatName').textContent=name||'No name';
      const ctx=$('chatCrop').getContext('2d');
      ctx.clearRect(0,0,88,88);
      if(crop.image&&!removed)ctx.drawImage(canvas,0,0,88,88);
      else{ctx.fillStyle='#ecf1f9';ctx.font='bold 36px sans-serif';ctx.textAlign='center';ctx.fillText(name.slice(0,1).toUpperCase(),44,56);}
      $('choosePortrait').textContent=crop.image&&!removed?'Replace image':'Choose image';
      const percent=Math.round(crop.zoom*100)+'%';
      $('portraitZoom').setAttribute('aria-valuetext',percent);
      $('portraitPercent').textContent=percent;
      $('cropHint').textContent='Scroll to zoom. Drag to position.';
      $('resetCrop').hidden=crop.zoom===1&&(!crop.image||crop.center.x===crop.image.width/2&&crop.center.y===crop.image.height/2);
      $('profileStatus').textContent=!name?'Add a name to save.':changes.length?'Unsaved: '+changes.join(', '):justSaved===true?'Changes saved':'No unsaved changes';
      $('profileError').textContent='';
      leave.textContent=changes.length?'Discard':'Close';
      saveButton.disabled=saving||!changes.length||!name;
    }
    nameInput.oninput=refresh;
    $('choosePortrait').onclick=()=>crop.onChoose();
    $('resetCrop').onclick=()=>{
      crop.zoom=1;crop.zoomInput.value='1';
      crop.center={x:crop.image.width/2,y:crop.image.height/2};crop.draw();
    };
    refresh();
    const close=()=>{
      if(saving)return;
      crop.close();
      root.replaceChildren();
    };
    leave.onclick=()=>{
      if(saving)return;
      const discard=leave.textContent==='Discard';
      close();
      if(discard)openPortraitEditor();
    };
    root.querySelector('.overlay').onclick=event=>{
      if(saving||!event.target.classList.contains('overlay'))return;
      const dirty=nameInput.value!==player.character||removed||changedPortrait()||imported.change();
      if(!dirty||confirm('Discard unsaved character changes?'))close();
    };
    const loadPortrait=async(source,{initial=false,framing,upload=false}={})=>{
      if(loading||saving)return;
      loading=true;
      try{
        const blob=await crop.load(upload?await TableForgeCrop.portraitSource(source):source,framing);
        if(!blob||!editor.isConnected)return;
        portraitSource=blob;
        if(initial){initialSource=blob;initialCrop=crop.framing();}
        if(removed)$('removePortrait').click();
      }catch(error){notify(error);}
      finally{loading=false;refresh();}
    };
    if(player.portraitUrl)loadPortrait(player.portraitSourceUrl||player.portraitUrl,{
      initial:true,framing:player.portraitCrop||undefined
    });
    $('portraitInput').onchange=event=>{
      const file=event.target.files[0];
      if(!file)return;
      if(!TableForgeCrop.TYPES.includes(file.type)||file.size>20*1024*1024)return notify(Error('Choose a PNG, JPEG, or WebP image up to 20 MB.'));
      loadPortrait(file,{upload:true});
    };
    if($('useSavedPortrait'))$('useSavedPortrait').onclick=()=>loadPortrait(saved.data,{framing:saved.crop||undefined});
    if($('removePortrait'))$('removePortrait').onclick=event=>{
      removed=!removed;
      $('portraitFields').hidden=removed;
      event.target.textContent=removed?'Undo portrait removal':'Remove portrait';refresh();
    };
    saveButton.onclick=async()=>{
      if(saving)return;
      const error=$('profileError');
      error.textContent='';
      if(loading||imported.loading){error.textContent='Wait for the file to finish loading.';return;}
      if(state.generating||state.updating){error.textContent='Wait for the current update to finish, then save.';return;}
      const name=nameInput.value.trim().replace(/\s+/g,' ');
      if(!name){error.textContent='Enter a character name.';nameInput.focus();return;}
      const payload={playerId},change=imported.change();
      if(change)payload.import=change;
      if(name!==player.character)payload.character=name;
      saving=true;saveButton.disabled=true;editor.inert=true;
      try{
        if(removed)payload.portrait={remove:true};
        else if(changedPortrait()){
          const blob=await crop.blob();
          const [data,sourceData]=await Promise.all([bytes64(blob),bytes64(portraitSource)]);
          payload.portrait={mime:blob.type,data,source:{mime:portraitSource.type,data:sourceData},crop:crop.framing()};
        }
        if(state.save?.save.id!==saveId||state.identity!==playerId||!editor.isConnected)return;
        if(Object.keys(payload).length===1||await update('players/'+playerId+'/profile',payload,e=>{error.textContent=e.message;return true;})){
          saving=false;close();openPortraitEditor(true);
        }
      }catch(e){error.textContent=e.message;}
      finally{saving=false;saveButton.disabled=false;editor.inert=false;}
    };
  };
  const confirmBox=(title,message,callback)=>{modal(`<h3>${esc(title)}</h3><p>${esc(message)}</p><div class="actions"><button class="btn" data-close>Cancel</button><button class="btn warn" id="confirmAction">Continue</button></div>`);$('confirmAction').onclick=()=>{$('modalRoot').replaceChildren();callback();};};
  // AI usage tiles for this session or the whole playthrough. Unknown costs are never shown as zero.
  const compactTokens=value=>new Intl.NumberFormat('en',{notation:'compact',maximumSignificantDigits:3}).format(value||0);
  const shortCost=value=>value>0&&value<0.005?'<$0.01':`≈$${Number(value||0).toFixed(2)}`;
  const requestCount=(count,kind)=>`${tokenLabel(count)} ${kind} request${count===1?'':'s'}`;
  const optionsUsage=(scope,usage,imageUsage)=>{
    const text=usage[scope],images=imageUsage?.[scope];
    const known=images?.knownEstimatedCostUsd??images?.estimatedCostUsd??null;
    const imageCost=!images||images.unpricedRequests&&!known?'cost unavailable':`${shortCost(known)}${images.unpricedRequests?' known':''}`;
    const tile=(label,value,detail,title='')=>`<div class="options-tile"${title?` title="${esc(title)}"`:''}><span>${label}</span><strong>${esc(value)}</strong><span>${esc(detail)}</span></div>`;
    const notes=[
      text.unmeteredRequests?`${requestCount(text.unmeteredRequests,'AI')} returned no token counts.`:'',
      text.unpricedRequests?`${requestCount(text.unpricedRequests,'AI')} had no cost data.`:'',
      images?.unpricedRequests?`${requestCount(images.unpricedRequests,'image')} had no cost data.`:'',
    ].filter(Boolean).map(note=>note+' ').join('');
    return `<div class="options-tiles">${tile('Tokens',compactTokens(text.totalTokens),`${compactTokens(text.inputTokens)} in · ${compactTokens(text.outputTokens)} out`,`${tokenLabel(text.inputTokens)} input · ${tokenLabel(text.outputTokens)} output`)}${text.unpricedRequests?tile('Text cost','—','unavailable'):tile('Text cost',shortCost(text.estimatedCostUsd),'estimated')}${images?tile('Scene images',tokenLabel(images.generated),imageCost):''}</div>
      <p class="options-note">${notes}Estimates use <a href="${esc(usage.pricingUrl)}" target="_blank" rel="noopener">rates from ${esc(usage.pricingAsOf)}</a>. Earlier activity is unavailable.</p>`;
  };
  const bindOptionsTabs=()=>{
    const tabs=[...$('optionsDialog').querySelectorAll('[role="tab"]')];
    const pick=tab=>{
      for(const item of tabs){
        item.setAttribute('aria-selected',String(item===tab));item.tabIndex=item===tab?0:-1;
        $(item.getAttribute('aria-controls')).classList.toggle('hidden',item!==tab);
      }
      tab.focus();
    };
    tabs.forEach((tab,index)=>{
      tab.onclick=()=>pick(tab);
      tab.onkeydown=event=>{
        const next={ArrowLeft:index-1,ArrowRight:index+1,Home:0,End:tabs.length-1}[event.key];
        if(next===undefined)return;
        event.preventDefault();pick(tabs.at(next%tabs.length));
      };
    });
    tabs[0].focus();
  };
  const bindOptionsUsage=(usage,imageUsage)=>{
    const scopes=[...$('optionsDialog').querySelectorAll('[data-usage-scope]')];
    for(const button of scopes)button.onclick=()=>{
      for(const item of scopes)item.setAttribute('aria-pressed',String(item===button));
      $('optionsUsage').innerHTML=optionsUsage(button.dataset.usageScope,usage,imageUsage);
    };
  };
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&$('optionsDialog')){event.preventDefault();$('optionsDialog').querySelector('[data-close]').click();}});
  $('optionsGear').onclick=async()=>{
    try {
      const info = await showRuntime();
      const usage=state.save?.usage,imageUsage=state.save?.imageUsage;
      modal(`<div id="optionsDialog" role="dialog" aria-modal="true" aria-labelledby="optionsTitle">
        <header class="options-head"><h3 id="optionsTitle">Options</h3><button type="button" class="options-close" data-close aria-label="Close options"><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg></button></header>
        <div class="options-tabs" role="tablist" aria-label="Options sections">${['Sound','Table','Session'].map((label,index)=>`<button type="button" role="tab" id="options${label}Tab" aria-controls="options${label}" aria-selected="${!index}" tabindex="${index?-1:0}">${label}</button>`).join('')}</div>
        <div class="options-body">
          <div id="optionsSound" class="options-panel" role="tabpanel" aria-labelledby="optionsSoundTab">
            <section class="options-group hidden" id="tableReadAloudVoice"></section>
            ${info.characterVoices&&state.pilot&&state.save&&state.identity?'<section class="options-group" id="castOptions"></section>':''}
            <section class="options-group"><h4 class="options-heading">Alerts</h4>
              <div class="options-card notification-setting">
                <div class="options-row"><div class="options-text"><label for="aiMessageNotifications"><span class="options-name">AI-DM message alerts</span><span class="options-hint">Plays a sound. Shows a browser notification when you’re in another tab or app.</span></label><div data-ai-notification-status class="options-status" role="status" aria-live="polite"></div></div><input class="options-switch" id="aiMessageNotifications" data-ai-notification-toggle type="checkbox" role="switch" aria-label="AI-DM message alerts"></div>
                <fieldset id="aiNotificationDetails" aria-label="Alert details">
                  <div class="options-row"><label class="options-text" for="aiNotificationAwayOnly"><span class="options-name">Only when I’m away</span><span class="options-hint">Stay quiet while TableForge is the active window.</span></label><input class="options-switch" id="aiNotificationAwayOnly" type="checkbox" role="switch" aria-label="Only alert when I’m away"></div>
                  <div id="aiNotificationSound"></div>
                </fieldset>
              </div>
              <p class="options-note">Custom sounds: add .wav, .mp3 or .ogg files to web/sounds on the host, then reopen Options.</p>
            </section>
          </div>
          <div id="optionsTable" class="options-panel hidden" role="tabpanel" aria-labelledby="optionsTableTab">
            <section class="options-group hidden" id="tableSpeakerSetting"></section>
            <section class="options-group"><h4 class="options-heading">Combat</h4><div class="options-card"><div class="options-row"><label class="options-text" for="followCombat"><span class="options-name">Open map when combat starts</span><span class="options-hint">The map takes the center of the screen, then returns to chat after the aftermath.</span></label><input class="options-switch" id="followCombat" type="checkbox" role="switch" aria-label="Open map when combat starts"></div></div></section>
          </div>
          <div id="optionsSession" class="options-panel hidden" role="tabpanel" aria-labelledby="optionsSessionTab">
            ${state.save?`<div class="options-card options-row"><div class="options-text"><span class="options-save">${esc(state.save.save.name)}</span><span class="options-hint">Session ${state.save.sessions.at(-1)?.number||1}</span></div><a class="options-button" href="/api/saves/${encodeURIComponent(state.save.save.id)}/chat.md" download title="Download the full public conversation across all saved sessions as Markdown"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></svg>Download chat</a></div>
            <section class="options-group"><div class="options-group-head"><h4 class="options-heading">AI usage</h4>${usage?'<div class="options-segments" role="group" aria-label="Usage range"><button type="button" data-usage-scope="session" aria-pressed="true">This session</button><button type="button" data-usage-scope="save" aria-pressed="false">Playthrough</button></div>':''}</div>
              ${usage?`<div id="optionsUsage" class="options-group">${optionsUsage('session',usage,imageUsage)}</div>`:'<p class="options-note">Restart the TableForge server to enable usage tracking.</p>'}</section>`:''}
            <section class="options-group"><h4 class="options-heading">Setup</h4><div class="options-card"><div class="options-row options-fact"><span>AI model</span><strong>${esc(runtimeLabel(info))}</strong></div><div class="options-row options-fact"><span>Saves</span><strong>Local</strong></div></div></section>
            ${state.save&&state.pilot?`<section class="options-group"><h4 class="options-heading">Pilot</h4><div class="options-card"><div class="options-row"><div class="options-text"><span class="options-name">AI Request Log</span><span class="options-hint">What was sent to the AI-DM and what it cost.</span></div><button type="button" class="options-button" id="aiRequestLog">Open log</button></div><div class="options-row"><div class="options-text"><span class="options-name">End this session</span><span class="options-hint">Save a checkpoint. Continuing later opens the next session.</span></div><button type="button" class="options-button warn" id="endSession" ${state.generating||state.updating?'disabled':''}>End Session</button></div></div></section>`:''}
          </div>
        </div>
        <footer class="options-foot"><span>Changes save automatically</span><button type="button" class="options-button primary" data-close>Done</button></footer></div>`,'options');
      if(usage)bindOptionsUsage(usage,imageUsage);
      if($('endSession'))$('endSession').onclick=openEndSession;
      if($('aiRequestLog'))$('aiRequestLog').onclick=openAIRequestLog;
      renderReadAloudVoice($('tableReadAloudVoice'),info.readAloudVoices,info.characterVoices);
      if($('castOptions'))renderCastOptions($('castOptions'),info.readAloudVoices).catch(notify);
      renderTableSpeaker();
      renderFollowOption();
      renderAINotificationOption();
      renderNotificationSoundOption(info.notificationSounds,info.notificationSoundRenames);
      bindOptionsTabs();
    } catch(error) { notify(error); }
  };
  document.addEventListener('change',async event=>{
    const checkbox=event.target.closest?.('[data-ai-notification-toggle]');
    if(!checkbox)return;
    const status=checkbox.closest('.notification-setting')?.querySelector('[data-ai-notification-status]');
    if(!checkbox.checked){
      setAINotificationsEnabled(false);
      if(notificationAudio?.state==='running')notificationAudio.suspend().catch(error=>console.warn(error));
      renderAINotificationOption();return;
    }
    prepareNotificationAudio();
      if(!('Notification' in window)){
        checkbox.checked=false;renderAINotificationOption();return;
      }
    if(Notification.permission==='denied'){
      checkbox.checked=false;renderAINotificationOption();return;
    }
    try{
      const permission=Notification.permission==='granted'?'granted':await Notification.requestPermission();
      if(permission!=='granted'){
        checkbox.checked=false;renderAINotificationOption();return;
      }
      if(!setAINotificationsEnabled(true)){
        checkbox.checked=false;if(status)showNotificationStatus(status,{tone:'warn',text:'Browser storage is unavailable, so this setting could not be saved.'});return;
      }
      renderAINotificationOption();
    }catch(error){
      console.warn('Notification permission could not be requested.',error);
      checkbox.checked=false;if(status)showNotificationStatus(status,{tone:'warn',text:'Browser notification permission could not be requested. Check your browser settings.'});
    }
  });
  window.addEventListener('storage',event=>{
    if(event.key!==aiNotificationKey)return;
    renderAINotificationOption();
    if(!aiNotificationsEnabled()&&notificationAudio?.state==='running')notificationAudio.suspend().catch(error=>console.warn(error));
  });
  $('pilotToggle').onclick=()=>{
    state.pilot=!state.pilot;
    if($('optionsDialog')||$('submitEndSession')){
      stopTableVoicePreview();
      $('modalRoot').replaceChildren();
    }
    $('pilotToggle').textContent='Pilot Mode: '+(state.pilot?'On':'Off');
    $('pilotPanel').classList.toggle('hidden',!state.pilot);
    for(const tool of toolFrames) $(tool.button).classList.toggle('hidden',!state.pilot&&!tool.public);
    $('showMonsters').classList.toggle('hidden',!state.pilot);
    $('startPromptDetails').classList.toggle('hidden',!state.pilot);
    refreshContextFlag();
    if(!state.pilot){
      if($('pilotThread')||$('monstersDialog')||(sceneDialog?.pilot&&$('sceneImageDialog'))||$('moduleViewerLoading')||$('moduleViewerMessage')||$('moduleValidatorDialog')||$('aiRequestLogDialog')||$('messageDiagnosticsDialog'))$('modalRoot').replaceChildren();
      askDialog=null;
      const pilotTools=toolFrames.filter(tool=>!tool.public);
      if(pilotTools.some(tool=>!$(tool.id).classList.contains('hidden')))showTool(null);
      for(const tool of pilotTools){
        const frame=$(tool.id);
        frame.onload=null;
        frame.src='about:blank';
        frame.dataset.ready='false';
      }
    }
    // Pilot-only message actions follow the toggle without waiting for new table activity.
    render();
  };
  // Illustrate Scene: any player can draft a picture of the latest narration; drafts stay private until shared.
  let sceneDialog=null;
  const imageDialogActive = dialog => sceneDialog===dialog&&!!$('sceneImageDialog')&&(!dialog.pilot||state.pilot)&&state.identity===dialog.playerId&&state.save?.save.id===dialog.saveId;
  const SCENE_CAMERAS=[['pov','Party view'],['shoulder','Over shoulder'],['wide','Wide shot']];
  const SCENE_PRESETS=['Lantern light','Mist','Low angle','Torchlit','Ominous'];
  const SCENE_REFERENCE_LIMIT=8;
  const sceneTime=iso=>iso?new Date(iso).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'}):'';
  const sceneTile=(data,{img,name,sub})=>`<button type="button" class="scene-tile" ${data} aria-pressed="false">${img?`<img src="${esc(img)}" alt="" loading="lazy">`:'<span class="scene-tile-blank" aria-hidden="true"></span>'}<span class="scene-tile-text"><span class="scene-tile-name">${esc(name)}</span>${sub?`<span class="scene-tile-sub">${esc(sub)}</span>`:''}</span><span class="scene-tile-check" aria-hidden="true"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L19 7"/></svg></span></button>`;
  const sceneSelection=dialog=>{
    const characterIds=dialog.camera==='pov'?[]:state.save.players.filter(p=>p.portraitUrl&&dialog.characters.has(p.id)).map(p=>p.id);
    const npcReferences=[];
    for(const group of dialog.npcGroups)if(dialog.npcs.has(group.name))for(const asset of group.assets)npcReferences.push({assetId:asset.id,name:group.name});
    for(const row of $('sceneOtherList').querySelectorAll('.scene-other'))
      if(row.querySelector('input[type="checkbox"]').checked)npcReferences.push({assetId:row.dataset.assetId,name:row.querySelector('input[type="text"]').value.trim(),referenceType:row.querySelector('select').value});
    return {characterIds,npcReferences};
  };
  // Chosen direction chips follow whatever the player typed.
  const sceneDirection=dialog=>[$('sceneDirection').value.trim().replace(/[.\s]+$/,''),SCENE_PRESETS.filter(p=>dialog.presets.has(p)).join(', ').toLowerCase()].filter(Boolean).join('. ');
  // Why Generate cannot run right now, or '' when it can.
  const sceneProblem=dialog=>{
    if(!state.save.imageSettings?.enabled)return 'Configure the OpenAI API key on the host, then restart the server.';
    if(state.save.sessions.at(-1)?.ended_at)return 'Start the next session to illustrate a scene.';
    const selection=sceneSelection(dialog);
    if(dialog.camera!=='pov'&&!selection.characterIds.length)return 'Pick at least one party member with a portrait for this camera.';
    if(selection.characterIds.length+selection.npcReferences.length>SCENE_REFERENCE_LIMIT)return `Choose at most ${SCENE_REFERENCE_LIMIT} references.`;
    if(selection.npcReferences.some(ref=>!ref.name))return 'Name each selected NPC.';
    if(sceneDirection(dialog).length>2000)return 'Shorten the visual direction to 2,000 characters.';
    return '';
  };
  const syncSceneSettings=dialog=>{
    if(!imageDialogActive(dialog))return;
    const root=$('sceneImageDialog'),locked=dialog.submitting,pov=dialog.camera==='pov';
    root.querySelectorAll('[data-camera]').forEach(button=>{button.setAttribute('aria-checked',String(button.dataset.camera===dialog.camera));button.tabIndex=button.dataset.camera===dialog.camera?0:-1;button.disabled=locked;});
    root.querySelectorAll('[data-character]').forEach(button=>{
      const player=state.save.players.find(p=>p.id===button.dataset.character);
      button.setAttribute('aria-pressed',String(!pov&&!!player?.portraitUrl&&dialog.characters.has(button.dataset.character)));
      button.disabled=locked||pov||!player?.portraitUrl;
    });
    root.querySelectorAll('[data-npc]').forEach(button=>{button.setAttribute('aria-pressed',String(dialog.npcs.has(button.dataset.npc)));button.disabled=locked;});
    root.querySelectorAll('[data-preset]').forEach(button=>{button.setAttribute('aria-pressed',String(dialog.presets.has(button.dataset.preset)));button.disabled=locked;});
    $('sceneOtherList').querySelectorAll('input, select').forEach(control=>control.disabled=locked);
    $('sceneDirection').disabled=locked;
    $('sceneModel').disabled=locked;$('sceneQuality').disabled=locked;$('sceneAutoShare').disabled=locked;
    $('sceneBase').disabled=locked;
    const base=dialog.pilot?$('sceneBase').value:(dialog.hasSceneBase?'default':'none');
    $('sceneBaseHint').textContent=!base||base==='none'?'':dialog.pilot&&$('sceneBase').selectedOptions[0]?.closest('optgroup')?.label==='Other areas'
      ?'Pilot Mode only. This view is not where the party is tracked and may show what they have not seen.'
      :"Starts from this room's authored view in the cartridge, as Scene Viewer does, then applies the narration.";
    const selection=sceneSelection(dialog),refs=selection.characterIds.length+selection.npcReferences.length;
    $('sceneRefCount').textContent=`${refs} / ${SCENE_REFERENCE_LIMIT} references`;
    $('sceneRefCount').classList.toggle('over',refs>SCENE_REFERENCE_LIMIT);
    const portraits=state.save.players.some(p=>p.portraitUrl);
    $('sceneCameraHint').textContent=pov?'Party view shows what the party sees, so the party stays off-camera.'
      :!portraits?'Upload a portrait from the party list to put a character in the frame.'
      :!selection.characterIds.length?'Pick who the camera includes.':'Character images guide appearance, including visible clothing and gear.';
    renderScenePreview(dialog);
  };
  const resolveSceneImage=async(dialog,id,action)=>{
    if(!imageDialogActive(dialog)||dialog.acting)return;
    dialog.acting=true;dialog.rendered=null;renderScenePreview(dialog);
    try{
      await request(`saves/${dialog.saveId}/images/${id}/${action}`,{playerId:dialog.playerId});
      if(action==='share'){
        const updated=await request('saves/'+dialog.saveId);
        if(state.save?.save.id===dialog.saveId){state.save=updated;render();}
        // The shared picture is now in chat behind this window.
        if(imageDialogActive(dialog)){$('sceneImageDialog').querySelector('[data-close]').click();return;}
      }
      await refreshSceneImages(dialog);
    }catch(error){if(imageDialogActive(dialog))$('sceneImageError').textContent=error.message;}
    finally{dialog.acting=false;dialog.rendered=null;renderScenePreview(dialog);}
  };
  const generateScene=async dialog=>{
    if(!imageDialogActive(dialog)||dialog.submitting||sceneProblem(dialog))return;
    const selection=sceneSelection(dialog),direction=sceneDirection(dialog);
    dialog.submitting=true;$('sceneImageError').textContent='';syncSceneSettings(dialog);
    try{
      const requestId=newRequestId();
      const result=await request('saves/'+dialog.saveId+'/images',{playerId:dialog.playerId,pilot:dialog.pilot,requestId,sourceMessageId:dialog.sourceId,camera:dialog.camera,direction,model:$('sceneModel').value||null,quality:$('sceneQuality').value,autoShare:$('sceneAutoShare').checked,...(dialog.pilot?{sceneBase:$('sceneBase').value}:{}),...selection});
      dialog.selectedId=null;  // Show the newest draft.
      if(result.images?.find(image=>image.id===requestId)?.status==='shared'){
        const updated=await request('saves/'+dialog.saveId);
        if(state.save?.save.id===dialog.saveId){state.save=updated;render();}
        // Auto-shared: the picture is now in chat behind this window.
        if(imageDialogActive(dialog)){$('sceneImageDialog').querySelector('[data-close]').click();return;}
      }
    }catch(error){if(imageDialogActive(dialog))$('sceneImageError').textContent=error.message;}
    finally{
      dialog.submitting=false;
      if(imageDialogActive(dialog)){try{await refreshSceneImages(dialog);}catch(error){$('sceneImageError').textContent=error.message;}syncSceneSettings(dialog);}
    }
  };
  const sceneButton=(label,className,onclick,disabled=false)=>{
    const button=document.createElement('button');button.type='button';button.className='btn '+className;button.innerHTML=label;button.disabled=disabled;button.onclick=onclick;return button;
  };
  // Image model and quality, remembered per browser. The model list comes from the server,
  // which asks the provider which image models this API key can use.
  const SCENE_QUALITIES=[['low','Low'],['medium','Medium'],['high','High']];
  // Use cases from the OpenAI image prompting guide. The provider still determines availability.
  // https://developers.openai.com/api/docs/guides/image-prompting?model=gpt-image-2.6
  const SCENE_MODEL_GUIDE=new Map([
    ['gpt-image-2.6-flare',['Latest generation','Quick scenes','Choose Flare when you want an illustration quickly during play.']],
    ['gpt-image-2.6-sunburst',['Latest generation','Best for detail','Choose Sunburst for intricate scenes, precise composition, or careful edits to a room image.']],
    ['gpt-image-2.5-flare',['Earlier generations','Everyday scenes','A good everyday choice with image quality comparable to GPT Image 2.']],
    ['gpt-image-2.5-sunburst',['Earlier generations','Detailed scenes','The detail-focused 2.5 model for complex scenes or edits that need precision.']],
    ['gpt-image-2',['Earlier generations','General purpose','An earlier general-purpose model for scene generation and editing.']],
  ]);
  const SCENE_MODEL_SNAPSHOT=/-\d{4}-\d{2}-\d{2}$/;
  const sceneOutputKey=name=>'tableforge.sceneImage.'+name;
  const scenePreference=name=>{try{return localStorage.getItem(sceneOutputKey(name));}catch{return null;}};
  const setScenePreference=(name,value)=>{try{localStorage.setItem(sceneOutputKey(name),value);}catch{/* Not remembered. */}};
  const sceneModelOptions=result=>{
    const groups=new Map(['Latest generation','Earlier generations','Other models','Dated snapshots'].map(label=>[label,[]]));
    for(const model of result.models){
      const snapshot=SCENE_MODEL_SNAPSHOT.test(model);
      const [group,role]=SCENE_MODEL_GUIDE.get(model)||[];
      const label=model+(role?` · ${role}`:'')+(model===result.default?' (default)':'');
      groups.get(snapshot?'Dated snapshots':group||'Other models').push(`<option value="${esc(model)}">${esc(label)}</option>`);
    }
    return [...groups].filter(([,options])=>options.length).map(([label,options])=>
      `<optgroup label="${label}">${options.join('')}</optgroup>`).join('');
  };
  const syncSceneModelHint=()=>{
    const model=$('sceneModel').value;
    const base=model.replace(SCENE_MODEL_SNAPSHOT,'');
    const description=SCENE_MODEL_GUIDE.get(base)?.[2]||'';
    $('sceneModelHint').textContent=base!==model?`Pinned to a specific model version. ${description}`.trim():description;
  };
  let sceneModelList=null;
  const loadSceneModels=async dialog=>{
    try{
      sceneModelList=sceneModelList||request('image-models').catch(error=>{sceneModelList=null;throw error;});
      const result=await sceneModelList;
      // Keep only a real list; after a fallback, the next opening asks again.
      if(!result.listed)sceneModelList=null;
      if(!imageDialogActive(dialog))return;
      const select=$('sceneModel'),saved=scenePreference('model');
      select.innerHTML=sceneModelOptions(result);
      select.value=result.models.includes(saved)?saved:result.default;
      select.title=result.listed?'Image models your API key can use':'Could not list models from the provider; only the default is offered.';
      syncSceneModelHint();
    }catch(error){
      if(!imageDialogActive(dialog))return;
      $('sceneModel').innerHTML='<option value="">Default model</option>';
      $('sceneModelHint').textContent='Could not load the model list. TableForge will use its configured default.';
    }
  };
  const renderScenePreview=dialog=>{
    if(!imageDialogActive(dialog))return;
    // Drafts of other narrations stay with those messages; open Illustrate there to see them.
    const mine=dialog.images.filter(i=>i.player_id===dialog.playerId&&i.source_message_id===dialog.sourceId);
    const drafts=mine.filter(i=>i.status==='draft'),failed=mine.filter(i=>i.status==='failed');
    const generating=dialog.images.find(i=>i.status==='generating');
    const ownBusy=dialog.submitting||generating?.player_id===dialog.playerId;
    if(!drafts.some(d=>d.id===dialog.selectedId))dialog.selectedId=drafts.at(-1)?.id||null;
    const selected=drafts.find(d=>d.id===dialog.selectedId);
    const latest=state.save.messages.findLast(m=>m.kind==='ai');
    $('sceneSourceNotice').textContent=dialog.wasLatest&&latest?.id!==dialog.sourceId?'The story has moved on. This window still illustrates the narration shown. Reopen it to use the latest narration.':'';
    const problem=sceneProblem(dialog);
    const key=JSON.stringify([dialog.images,dialog.selectedId,dialog.submitting,dialog.acting,problem,!!state.save.sessions.at(-1)?.ended_at]);
    if(dialog.rendered===key)return;
    dialog.rendered=key;
    const imageUrl=item=>`/api/saves/${encodeURIComponent(dialog.saveId)}/images/${encodeURIComponent(item.id)}?playerId=${encodeURIComponent(dialog.playerId)}`;
    $('scenePreviewMeta').textContent=ownBusy?'Generating…':selected?`Draft ${drafts.indexOf(selected)+1} of ${drafts.length} · ${sceneTime(selected.completed_at||selected.created_at)}`:'No draft yet';
    const frame=$('sceneFrame');
    if(ownBusy)frame.innerHTML='<div class="scene-frame-pulse"></div><div class="scene-frame-message"><strong>Painting the scene…</strong><span>This can take up to a minute. You can close this window and keep playing; reopen Illustrate Scene to see the draft.</span></div>';
    else if(selected){
      frame.innerHTML=`<img alt="Draft scene illustration" src="${esc(imageUrl(selected))}"><span class="scene-frame-badge">Draft · only you can see this</span>`;
    }else frame.innerHTML='<div class="scene-frame-message"><svg aria-hidden="true" width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="M21 16l-5-5-8 8"/></svg><strong>Your illustration will appear here</strong><span>Pick who is in the frame, then generate. Settings stay on the left so you can tweak and regenerate.</span></div>';
    const strip=$('sceneDrafts');strip.replaceChildren();strip.classList.toggle('hidden',!drafts.length);
    drafts.forEach((draft,index)=>{
      const thumb=document.createElement('button');thumb.type='button';thumb.className='scene-draft-thumb';
      thumb.setAttribute('aria-pressed',String(draft.id===dialog.selectedId));thumb.setAttribute('aria-label',`Show draft ${index+1}`);
      thumb.innerHTML=`<img src="${esc(imageUrl(draft))}" alt="">`;
      thumb.onclick=()=>{dialog.selectedId=draft.id;renderScenePreview(dialog);};
      strip.append(thumb);
    });
    if(drafts.length){
      const note=document.createElement('span');note.className='illustrate-meta';
      note.textContent=drafts.length===1?'Draft 1. Regenerating keeps earlier drafts here so you can compare and pick one to share.':`${drafts.length} drafts. Pick one to share; the others stay private until you discard them.`;
      strip.append(note);
    }
    const failures=$('sceneFailures');failures.replaceChildren();
    for(const item of failed){
      const row=document.createElement('div');row.className='scene-failure';
      const text=document.createElement('span');text.textContent='Image request failed. '+(item.error||'');
      row.append(text,sceneButton('Dismiss','small ghost',()=>resolveSceneImage(dialog,item.id,'discard'),dialog.acting));
      failures.append(row);
    }
    const busy=dialog.submitting||!!generating;
    const other=generating&&generating.player_id!==dialog.playerId?state.save.players.find(p=>p.id===generating.player_id):null;
    const quality=$('sceneQuality').value||'low';
    $('sceneImageStatus').textContent=problem||(generating&&!ownBusy?`${other?.character||'Another player'} is generating an illustration. One image at a time per table.`
      :`${quality[0].toUpperCase()+quality.slice(1)} quality, landscape · each image is 1 paid request${quality==='low'?'':'; higher quality costs more'}`);
    const actions=$('sceneActions');actions.replaceChildren();
    if(selected&&!ownBusy){
      actions.append(
        sceneButton('Discard','ghost',()=>resolveSceneImage(dialog,selected.id,'discard'),dialog.acting),
        sceneButton('<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 5v6h-6"/></svg>Regenerate','',()=>generateScene(dialog),busy||!!problem||dialog.acting),
        sceneButton('Share with table','primary',()=>resolveSceneImage(dialog,selected.id,'share'),dialog.acting||!!state.save.sessions.at(-1)?.ended_at));
    }else{
      const close=sceneButton('Close','',()=>$('sceneImageDialog').querySelector('[data-close]').click());
      actions.append(close,sceneButton(ownBusy?'Generating…':'Generate image','primary',()=>generateScene(dialog),busy||!!problem));
    }
  };
  const refreshSceneImages = async dialog => {
    if(!imageDialogActive(dialog))return;
    const result=await request(`saves/${dialog.saveId}/images?playerId=${encodeURIComponent(dialog.playerId)}`);
    if(!imageDialogActive(dialog))return;
    dialog.images=result.images;renderScenePreview(dialog);
  };
  const loadSceneReferences=async dialog=>{
    try{
      const result=await request(`saves/${dialog.saveId}/image-references?playerId=${encodeURIComponent(dialog.playerId)}&sourceMessageId=${encodeURIComponent(dialog.sourceId)}${dialog.pilot?'&pilot=true':''}`);
      if(!imageDialogActive(dialog))return;
      if(result.location)$('sceneLocation').textContent=result.location;
      // Authored scenes.json room views. Everyone starts from the current room's arrival view;
      // Pilot Mode may pick later moments or other rooms, which can show what the party has not seen.
      const bases=result.sceneBases||[],current=bases.filter(b=>b.current),elsewhere=bases.filter(b=>!b.current);
      const options=list=>list.map(b=>`<option value="${esc(b.id)}">${esc(b.label)}</option>`).join('');
      $('sceneBase').innerHTML=(current.length?`<optgroup label="Current area">${options(current)}</optgroup>`:'')
        +(elsewhere.length?`<optgroup label="Other areas">${options(elsewhere)}</optgroup>`:'')+'<option value="none">None: narration only</option>';
      $('sceneBase').value=result.sceneBase||'none';
      $('sceneBase').onchange=()=>syncSceneSettings(dialog);
      dialog.hasSceneBase=!!result.sceneBase;
      $('sceneBaseRow').classList.toggle('hidden',!dialog.pilot||!bases.length);
      // Cast members mentioned in the selected or recent narration, one tile per person.
      const groups=new Map();
      for(const asset of result.assets.filter(asset=>asset.inScene)){if(!groups.has(asset.name))groups.set(asset.name,[]);groups.get(asset.name).push(asset);}
      dialog.npcGroups=[...groups].map(([name,assets])=>({name,assets}));
      $('sceneNpcs').innerHTML=dialog.npcGroups.map(group=>sceneTile(`data-npc="${esc(group.name)}"`,{img:group.assets[0].url,name:group.name,sub:plural(group.assets.length,'image')})).join('')
        ||'<p class="illustrate-hint">No cast artwork for anyone named in the selected or recent narration.</p>';
      // Pilot Mode also offers the rest of the cartridge's artwork, which may show what the party has not met.
      const others=result.assets.filter(asset=>!asset.inScene);
      $('sceneOther').classList.toggle('hidden',!dialog.pilot||!others.length);
      $('sceneOther').querySelector('summary').textContent=`Add NPCs or artwork (${others.length})`;
      $('sceneOtherList').innerHTML=others.map(asset=>{
        const artwork=!asset.isCastMember&&/(^|[\/_. -])(maps?|scenes?|rooms?|backgrounds?)([\/_. -]|$)/i.test(asset.path);
        return `<div class="scene-other" data-asset-id="${esc(asset.id)}"><label><input type="checkbox" aria-label="Use ${esc(asset.path)}"><img src="${esc(asset.url)}" alt="" loading="lazy"></label><input type="text" maxlength="100" value="${esc(asset.name||'')}" placeholder="Name" aria-label="Name for ${esc(asset.path)}" title="${esc(asset.path)}"><select aria-label="Use ${esc(asset.path)} as"><option value="npc"${artwork?'':' selected'}>NPC in scene</option><option value="artwork"${artwork?' selected':''}>Artwork reference</option></select></div>`;
      }).join('');
      syncSceneSettings(dialog);
    }catch(error){if(imageDialogActive(dialog))$('sceneNpcs').innerHTML='<p class="illustrate-hint">Could not load NPC artwork. Reopen this window to retry.</p>';}
  };
  // Opens for the latest narration from Tools, or for any AI-DM message from its Illustrate button.
  const openSceneDialog=async source=>{
    if(!state.identity||!state.save||source?.kind!=='ai')return;
    const wasLatest=state.save.messages.findLast(m=>m.kind==='ai')?.id===source.id;
    const dialog={saveId:state.save.save.id,playerId:state.identity,sourceId:source.id,wasLatest,pilot:state.pilot,images:[],submitting:false,acting:false,polling:false,rendered:null,
      camera:'pov',characters:new Set(state.save.players.filter(p=>p.portraitUrl).map(p=>p.id)),npcs:new Set(),npcGroups:[],presets:new Set(),selectedId:null};
    sceneDialog=dialog;
    modal(`<div id="sceneImageDialog" role="dialog" aria-modal="true" aria-labelledby="sceneImageTitle">
      <header class="illustrate-head"><h3 id="sceneImageTitle">Illustrate Scene</h3><span id="sceneLocation" class="illustrate-location"></span><button type="button" class="illustrate-close" data-close aria-label="Close"><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg></button></header>
      <div class="illustrate-body">
        <div class="illustrate-settings">
          <section>
            <div class="illustrate-label"><h4 class="illustrate-heading">Scene</h4><span class="illustrate-meta">${wasLatest?'Latest':'Earlier'} AI-DM narration · ${esc(sceneTime(source.created_at))}</span></div>
            <p id="sceneSourceNotice" class="binding-issue illustrate-hint"></p>
            <div class="illustrate-source"><div id="sceneSourceText" class="markdown-body"></div><button type="button" class="illustrate-link hidden" id="sceneSourceToggle" aria-expanded="false">Show full narration</button></div>
            <div role="radiogroup" aria-label="Camera" class="illustrate-camera">${SCENE_CAMERAS.map(([id,label])=>`<button type="button" role="radio" data-camera="${id}" aria-checked="false">${label}</button>`).join('')}</div>
            <p id="sceneCameraHint" class="illustrate-hint" aria-live="polite"></p>
            <div id="sceneBaseRow" class="illustrate-base hidden"><label for="sceneBase" class="illustrate-sub">Room view</label><select id="sceneBase"></select></div>
            <p id="sceneBaseHint" class="illustrate-hint"></p>
          </section>
          <section>
            <div class="illustrate-label"><h4 class="illustrate-heading">In the frame</h4><span id="sceneRefCount" class="illustrate-meta"></span></div>
            <span class="illustrate-sub">Party</span>
            <div class="illustrate-tiles">${state.save.players.map(p=>sceneTile(`data-character="${esc(p.id)}"`,{img:p.portraitUrl,name:p.character,sub:p.portraitUrl?'':'No portrait yet'})).join('')}</div>
            <span class="illustrate-sub">NPCs from recent narration</span>
            <div class="illustrate-tiles" id="sceneNpcs"><p class="illustrate-hint">Loading artwork…</p></div>
            <details id="sceneOther" class="illustrate-more hidden"><summary></summary><p class="illustrate-hint">Pilot Mode only. Select any NPC you want in the picture, even if their name is missing from the narration. Choose Artwork reference for maps or other visual references.</p><div id="sceneOtherList"></div></details>
          </section>
          <section>
            <label for="sceneDirection" class="illustrate-heading">Visual direction <span>(optional)</span></label>
            <textarea id="sceneDirection" rows="3" maxlength="2000" placeholder="Mood, lighting or framing"></textarea>
            <div class="illustrate-chips">${SCENE_PRESETS.map(label=>`<button type="button" data-preset="${esc(label)}" aria-pressed="false">${esc(label)}</button>`).join('')}</div>
          </section>
        </div>
        <div class="illustrate-preview">
          <div class="illustrate-label"><h4 class="illustrate-heading">Preview</h4><span id="scenePreviewMeta" class="illustrate-meta"></span></div>
          <div id="sceneFrame" class="scene-frame"></div>
          <div id="sceneDrafts" class="illustrate-drafts hidden"></div>
          <div id="sceneFailures"></div>
          <p id="sceneImageError" class="binding-issue illustrate-hint" role="alert"></p>
          <footer class="illustrate-foot">
            <div class="illustrate-output">
              <label class="illustrate-model">Model<select id="sceneModel" aria-describedby="sceneModelHint"><option value="">Loading…</option></select></label>
              <span id="sceneModelHint" class="illustrate-meta" aria-live="polite"></span>
              <label>Quality<select id="sceneQuality">${SCENE_QUALITIES.map(([id,label])=>`<option value="${id}">${label}</option>`).join('')}</select></label>
              <label class="illustrate-autoshare"><input type="checkbox" id="sceneAutoShare">Auto share when ready</label>
            </div>
            <p id="sceneImageStatus" role="status" aria-live="polite"></p><div id="sceneActions" class="illustrate-actions"></div>
          </footer>
        </div>
      </div></div>`,'illustrate');
    const sourceBox=$('sceneSourceText');
    sourceBox.innerHTML=TableForgeMarkdown.render(source.body);
    requestAnimationFrame(()=>$('sceneSourceToggle')?.classList.toggle('hidden',sourceBox.scrollHeight<=sourceBox.clientHeight+2));
    $('sceneSourceToggle').onclick=()=>{
      const open=sourceBox.parentElement.classList.toggle('expanded');
      $('sceneSourceToggle').textContent=open?'Show less':'Show full narration';
      $('sceneSourceToggle').setAttribute('aria-expanded',String(open));
    };
    const root=$('sceneImageDialog');
    root.addEventListener('click',event=>{
      const target=event.target.closest('[data-camera],[data-character],[data-npc],[data-preset]');
      if(!target||target.disabled||!imageDialogActive(dialog))return;
      const toggle=(set,value)=>set.has(value)?set.delete(value):set.add(value);
      if(target.dataset.camera)dialog.camera=target.dataset.camera;
      else if(target.dataset.character)toggle(dialog.characters,target.dataset.character);
      else if(target.dataset.npc)toggle(dialog.npcs,target.dataset.npc);
      else toggle(dialog.presets,target.dataset.preset);
      syncSceneSettings(dialog);
    });
    // Arrow keys move between camera choices, as in any radio group.
    root.querySelector('.illustrate-camera').addEventListener('keydown',event=>{
      const step={ArrowRight:1,ArrowDown:1,ArrowLeft:-1,ArrowUp:-1}[event.key];
      if(!step||dialog.submitting)return;
      event.preventDefault();
      const ids=SCENE_CAMERAS.map(([id])=>id);
      dialog.camera=ids[(ids.indexOf(dialog.camera)+step+ids.length)%ids.length];
      syncSceneSettings(dialog);
      root.querySelector(`[data-camera="${dialog.camera}"]`).focus();
    });
    $('sceneDirection').oninput=()=>syncSceneSettings(dialog);
    $('sceneOtherList').addEventListener('input',()=>syncSceneSettings(dialog));
    $('sceneOtherList').addEventListener('change',()=>syncSceneSettings(dialog));
    $('sceneQuality').value=SCENE_QUALITIES.some(([id])=>id===scenePreference('quality'))?scenePreference('quality'):'low';
    $('sceneQuality').onchange=()=>{setScenePreference('quality',$('sceneQuality').value);dialog.rendered=null;syncSceneSettings(dialog);};
    $('sceneAutoShare').checked=scenePreference('autoShare')!=='off';
    $('sceneAutoShare').onchange=()=>setScenePreference('autoShare',$('sceneAutoShare').checked?'on':'off');
    $('sceneModel').onchange=()=>{
      if($('sceneModel').value)setScenePreference('model',$('sceneModel').value);
      syncSceneModelHint();
    };
    syncSceneSettings(dialog);
    loadSceneReferences(dialog);
    loadSceneModels(dialog);
    try{await refreshSceneImages(dialog);}catch(error){if(imageDialogActive(dialog))$('sceneImageError').textContent=error.message;}
  };
  $('illustrateScene').onclick=()=>openSceneDialog(state.save?.messages.findLast(m=>m.kind==='ai'));
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&$('sceneImageDialog')){event.preventDefault();$('sceneImageDialog').querySelector('[data-close]').click();}});
  setInterval(async()=>{
    const dialog=sceneDialog;if(document.hidden||!dialog||!imageDialogActive(dialog)||dialog.polling)return;
    dialog.polling=true;
    try{await refreshSceneImages(dialog);}catch(error){if(imageDialogActive(dialog))$('sceneImageError').textContent=error.message;}
    finally{dialog.polling=false;}
  },2500);
  $('askAi').onclick=()=>{
    if(!state.pilot||!state.save||!state.identity)return;
    modal('<h3>Ask AI-DM privately</h3><p>Your questions and replies are private to your selected player profile and saved separately from table chat. Asking does not change Ready or advance the table.</p><div id="pilotThread" class="pilot-chat-log" role="log" aria-label="Your private AI-DM conversation"></div><div id="askHistoryError" class="muted" role="status"></div><div id="pilotAskStatus" class="muted" role="status" aria-live="polite"></div><label>Question<textarea id="pilotAsk" rows="4" maxlength="20000" placeholder="Ask the AI-DM a question"></textarea></label><div class="actions"><button class="btn" data-close>Close</button><button class="btn primary" id="pilotSend">Send question</button></div>');
    const dialog=askDialog={saveId:state.save.save.id,playerId:state.identity,thread:$('pilotThread'),messages:[],loaded:false,loading:false,revision:0};
    fillPilotThread();renderActivity();
    const field=$('pilotAsk');
    const send=async()=>{
      const body=field.value.trim();
      if(!body)return notify(Error('Enter a question for the AI-DM.'));
      if(state.asking||state.generating||state.save.activity?.aiDm)return;
      if(!askDialogActive(dialog)||!dialog.loaded)return;
      const previousId=dialog.messages.at(-1)?.id||0;
      dialog.revision++;
      state.asking=true;render();
      try{
        const result=await request('saves/'+dialog.saveId+'/ask',{playerId:dialog.playerId,pilot:true,text:body});
        if(askDialogActive(dialog)){dialog.revision++;dialog.messages=result.pilot;dialog.loaded=true;field.value='';}
        result.pilot=[];
        if(state.save?.save.id===dialog.saveId)state.save=result;
      }catch(error){
        try{
          const latest=await request(`saves/${dialog.saveId}/ask?playerId=${encodeURIComponent(dialog.playerId)}&pilot=true`);
          if(askDialogActive(dialog)){
            dialog.revision++;
            dialog.messages=latest.pilot;dialog.loaded=true;
            if(latest.pilot.some(m=>m.id>previousId&&m.player_id===dialog.playerId&&m.body===body))field.value='';
          }
        }catch(refreshError){console.error(refreshError);}
        notify(error);
      }finally{state.asking=false;render();if(askDialogActive(dialog))field.focus();}
    };
    $('pilotSend').onclick=send;
    field.addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();send();}});
    field.focus();
  };
  // Review Context shows the exact provider payload for the next advance and everything left out of it.
  const count=value=>new Intl.NumberFormat().format(value||0);
  const plural=(n,word)=>`${count(n)} ${word}${n===1?'':'s'}`;
  const when=value=>value?new Date(value).toLocaleString([], {month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}):'';
  const contextFlags=report=>{
    const flags=[],module=report.module,transcript=report.transcript,outcomes=report.combatOutcomes;
    if(module.truncated){
      const later=module.omittedSections;
      flags.push({level:'warn',text:`Module cut off: ${count(module.sentChars)} of ${count(module.chars)} characters sent.${module.cutSection?` The cut falls inside “${module.cutSection}”.`:''}${later.length?` ${plural(later.length,'later section')} not sent: ${later.slice(0,8).join(', ')}${later.length>8?', …':''}`:''}`});
    }
    if(transcript.omitted) flags.push({level:'warn',text:`${plural(transcript.omitted,'older message')} (${count(transcript.omittedChars)} characters, ${when(transcript.omittedFrom)} – ${when(transcript.omittedThrough)}) are not sent and not covered by a summary.`});
    if(outcomes?.omitted) flags.push({level:'warn',text:`${plural(outcomes.omitted,'older combat outcome')} not sent; only the latest ${count(outcomes.total-outcomes.omitted)} are included.`});
    if(outcomes?.summarized) flags.push({level:'info',text:`${plural(outcomes.summarized,'earlier combat outcome')} ${outcomes.summarized===1?'is':'are'} folded into the summary or chapter recaps; ${count(outcomes.sent)} newer ${outcomes.sent===1?'is':'are'} sent word for word.`});
    if(transcript.currentBeatOverBudget) flags.push({level:'info',text:`The current beat is ${count(transcript.currentBeatChars)} characters, over the ${count(transcript.cap)}-character transcript budget. It is still sent in full.`});
    if(transcript.level==='soft') flags.push({level:'info',text:`${count(transcript.unsummarizedChars)} characters of chat are not yet summarized. TableForge condenses older history automatically after the next narration.`});
    if(transcript.level==='cap'||transcript.level==='ceiling') flags.push({level:'info',text:`${count(transcript.unsummarizedChars)} characters of chat are not yet summarized. The next Advance summarizes older history first, then narrates.`});
    if(transcript.summarized) flags.push({level:'info',text:`${plural(transcript.summarized,'earlier message')} are represented by the saved summary instead of verbatim.`});
    if(module.staleLocation) flags.push({level:'warn',text:'The saved party location no longer exists in this cartridge. Approach is used until a Pilot picks the right area.'});
    if(report.missingTreasureDetails?.length) flags.push({level:'warn',text:`The cartridge has missing or incomplete loot definitions. ${report.missingTreasureDetails.join(' · ')}`});
    if(report.treasureWarnings?.length) flags.push({level:'warn',text:`Ignored loot records: ${report.treasureWarnings.join(' · ')}`});
    // Loot audit: what needs the Pilot now is a warning; routine entries are grouped in collapsed info lists.
    const auditText=audit=>`${audit.kind==='gated'?'Gated item text published':'Attunement recorded'} at beat ${audit.beat??'?'} for ${audit.number?`item ${audit.number}`:audit.itemId} (${audit.method||'no method'}), citing ${audit.character||'an unknown character'}: "${audit.citedText||'no message text'}". Published: ${audit.text}`;
    const correctionText=entry=>`Beat ${entry.beat??'?'}, ${entry.name||entry.itemId}: ${entry.place==='carried'?'carried by the party':`left in Area ${entry.place}`}, corrected by ${entry.playerName||'a player'}${entry.character?` (${entry.character})`:''}, citing ${entry.citedName||'a message'}: "${entry.citedText||'message unavailable'}"`;
    const refusalText=entry=>`Beat ${entry.beat??'?'}, ${entry.number?`item ${entry.number}`:entry.itemId||'record'}${entry.stage?` ${entry.stage}`:''}: ${entry.reason}`;
    const audits=report.revealAudits||[];
    for(const audit of audits.filter(a=>a.attention)) flags.push({level:'warn',text:`Check the fiction: ${auditText(audit)}`});
    const routine=audits.filter(a=>!a.attention);
    if(routine.length) flags.push({level:'info',text:`${plural(routine.length,'attunement or identified reveal')} recorded this session.`,details:routine.map(auditText)});
    if(report.rejectedReveals?.rejected?.length){
      const {rejected,total=rejected.length}=report.rejectedReveals;
      const latest=rejected.filter(entry=>entry.attention),older=rejected.filter(entry=>!entry.attention);
      const shown=total>rejected.length?` Newest ${rejected.length} of ${count(total)} shown.`:'';
      if(latest.length) flags.push({level:'warn',text:`Refused loot metadata in the latest beat: ${latest.map(refusalText).join(' · ')}`});
      if(older.length) flags.push({level:'info',text:`${plural(older.length,'earlier refused loot record')} this session.${shown}`,details:older.map(refusalText)});
    }
    if(report.lootCorrections?.length) flags.push({level:'info',text:`${plural(report.lootCorrections.length,'Pilot item location correction')} recorded.`,details:report.lootCorrections.map(correctionText)});
    if(report.opening?.withheldCompanionFiles?.length) flags.push({level:'info',text:`Opening stage: ${report.opening.stage}. ${plural(report.opening.withheldCompanionFiles.length,'companion file')} withheld until exploration so future outcomes cannot be mistaken for history.`});
    if(!flags.some(flag=>flag.level==='warn')) flags.unshift({level:'ok',text:module.mode==='opening'?'Only the authored current opening material is sent. Later scenes are withheld until play reaches them.':module.mode==='focused'?'Nothing is unexpectedly omitted. Module sections outside the current focus are left out by design; see Module focus below.':'Nothing is omitted. The full module and every unsummarized message are sent.'});
    return flags;
  };
  const contextKey=()=>state.save?state.save.save.id+'|'+state.save.save.updated_at:'';
  const contextPath=()=>`saves/${state.save.save.id}/context?playerId=${encodeURIComponent(state.identity||'')}&pilot=true`;
  let contextFlagKey='';
  const refreshContextFlag=async()=>{
    const button=$('reviewContext'),key=contextKey();
    if(!state.pilot||!key||key===contextFlagKey||!state.save.cartridge.available)return;
    contextFlagKey=key;
    try{
      const preview=await request(contextPath());
      state.locations=preview.report.locations||[];renderLocation();
      const warnings=contextFlags(preview.report).filter(flag=>flag.level==='warn').length;
      const transcript=preview.report.transcript,level=transcript.level==='ceiling'?'cap':transcript.level||'ok';
      button.classList.toggle('flagged',!!warnings);
      // Context gauge: green below the soft limit, yellow while condensing is due, red at the cap.
      button.dataset.memory=level;
      button.title=`${count(transcript.unsummarizedChars)} characters of chat not yet summarized. Condensing starts at ${count(transcript.soft)}; an Advance summarizes first at ${count(transcript.normalCap)}.`;
      button.textContent=warnings?`Review Context · ${plural(warnings,'omission')}`:`Review Context · ${Math.round(transcript.unsummarizedChars/1000)}k`;
    }catch(error){contextFlagKey='';console.error(error);}
  };
  const renderLocation=()=>{
    const wrap=$('pilotLocationWrap'),select=$('pilotLocation');
    wrap.classList.toggle('hidden',!state.locations.length);
    if(!state.locations.length||!state.save)return;
    const options=state.locations.map(item=>`<option value="${item.value??''}">${esc(item.label)}</option>`).join('');
    if(select.dataset.options!==options){select.innerHTML=options;select.dataset.options=options;}
    select.value=String(state.save.save.location??'');
    select.disabled=!state.identity||state.generating||state.updating;
  };
  $('pilotLocation').onchange=async event=>{
    const value=event.target.value;
    await update('location',{playerId:state.identity,location:value===''?null:Number(value)});
    renderLocation();
  };
  const moduleFocus=module=>{
    if(module.mode!=='focused'&&module.mode!=='opening') return `<p>${module.roomsInRunData?'run-data.json lists rooms, but module.md has no matching “### Area N” headings under “## Areas”, so':'run-data.json has no rooms, so'} the full module is sent every time.</p>`;
    const included=module.included.filter(item=>item.chars>20);
    const rows=included.map(item=>`<li><span>${esc(item.title.replace(/\s*\*\(.*\)\*\s*$/,''))}</span><span class="muted">${esc(item.reason)} · ${count(item.chars)}</span></li>`).join('');
    const skipped=module.excluded.map(title=>`<li>${esc(title.replace(/\s*\*\(.*\)\*\s*$/,''))}</li>`).join('');
    return `<p>${module.mode==='opening'?`Opening stage <strong>${esc(module.openingStage)}</strong>: only its relevant sections are sent. Later scenes and future outcomes are withheld.`:`Focused on <strong>${esc(module.locationLabel)}</strong>: the core is always sent; areas and stat blocks follow the party and the subjects of current contributions.`} Sending ${count(module.moduleChars??module.sentChars)} of ${count(module.fullChars)} module characters${module.sentChars>(module.moduleChars??module.sentChars)?`, plus ${count(module.sentChars-module.moduleChars)} characters of TableForge focus notes`:''}. This count covers module text only.</p>
      <ul class="context-sections">${rows}</ul>
      ${skipped?`<details class="context-message"><summary>Not sent this turn · ${plural(module.excluded.length,'section')}</summary><ul class="context-skipped">${skipped}</ul></details>`:''}`;
  };
  const openContextReview=async()=>{
    if(!state.pilot||!state.save)return;
    modal('<h3>Review Context</h3><p>Loading the next AI-DM request…</p>','wide');
    let preview;
    try{preview=await request(contextPath());}
    catch(error){$('modalRoot').querySelector('.modal p').textContent=error.message;return;}
    const {report,summary,messages,runtime}=preview,total=messages.reduce((sum,m)=>sum+m.content.length,0);
    const prompt=report.narrationPrompt,upgrade=preview.promptUpdate;
    const promptLabel=p=>p.kind==='legacy'?'Legacy AI-DM instructions':`AdventureForge Stage 3 ${p.version} · TableForge integration ${p.integrationVersion}`;
    const promptInfo=`<div class="context-section"><div class="section-title">AI-DM instructions</div><p>${esc(promptLabel(prompt))}</p>
      ${upgrade?`<p>This cartridge provides different instructions. Review them before changing future narration in this save. History and Ready states are preserved.</p><details class="context-message"><summary>Review cartridge ${esc(promptLabel(upgrade))}</summary><pre>${esc(upgrade.instructions)}</pre></details><div class="actions"><button class="btn" id="upgradeNarrationPrompt"${state.identity&&!state.save.activity.aiDm?'':' disabled'}>Use cartridge instructions for this save…</button></div>`:''}
      ${preview.promptUpdateError?`<p class="muted">${esc(preview.promptUpdateError)} The saved instructions remain in use.</p>`:''}</div>`;
    const flags=contextFlags(report).map(flag=>`<li class="context-flag ${flag.level}">${flag.details?`<details><summary>${esc(flag.text)}</summary><ul>${flag.details.map(line=>`<li>${esc(line)}</li>`).join('')}</ul></details>`:esc(flag.text)}</li>`).join('');
    const summaryBlock=summary?`<div class="context-summary"><div class="muted">Saved by ${esc(summary.player_id?summary.player_character||'a Pilot':'TableForge (automatic)')} · ${esc(when(summary.created_at))}</div><div class="markdown-body">${TableForgeMarkdown.render(summary.body)}</div></div>`:'<p>No summary saved yet.</p>';
    const canSummarize=report.summaryAvailable>0;
    const payload=messages.map((m,i)=>`<details class="context-message"${i===messages.length-1?' open':''}><summary><strong>${esc(m.role)}</strong> · ${count(m.content.length)} characters</summary><pre>${esc(m.content)}</pre></details>`).join('');
    modal(`<h3>Review Context</h3>
      <p>${esc(runtime.provider==='openai'?`Exactly what the next advance sends to ${runtimeLabel(runtime)}, as the table stands right now.`:'Mock AI is active, so nothing leaves this machine. This is exactly what a live provider would receive for the next advance.')}</p>
      <ul class="context-flags">${flags}</ul>
      ${promptInfo}
      <div class="context-section"><div class="section-title">Module focus</div>${moduleFocus(report.module)}</div>
      <div class="context-section"><div class="section-title">Continuity summary</div>${summaryBlock}
        <div id="summaryDraft"></div>
        <div class="actions"><button class="btn" id="draftSummary"${canSummarize?'':' disabled'}>${canSummarize?`Summarize ${plural(report.summaryAvailable,'older message')}`:'Recent history fits; nothing to summarize yet'}</button></div>
      </div>
      <div class="context-section"><div class="section-title">Request · ${plural(messages.length,'message')} · ${count(total)} characters</div>${payload}</div>
      <div class="actions"><button class="btn" data-close>Close</button></div>`,'wide');
    $('draftSummary').onclick=()=>draftSummary(report.summaryAvailable);
    $('upgradeNarrationPrompt')?.addEventListener('click',async()=>{
      if(!confirm(`Use ${promptLabel(upgrade)} for future narration in this save? This does not generate a reply or restart the adventure.`))return;
      try{
        state.save=await request('saves/'+state.save.save.id+'/narration-prompt',{
          playerId:state.identity,pilot:true,confirm:true,fromSha256:prompt.sha256,toSha256:upgrade.sha256});
        render();await openContextReview();
      }catch(error){notify(error);}
    });
  };
  const draftSummary=async size=>{
    const button=$('draftSummary'),target=$('summaryDraft');
    button.disabled=true;button.textContent='Drafting summary…';
    let draft;
    try{draft=await request('saves/'+state.save.save.id+'/summary-draft',{playerId:state.identity});}
    catch(error){button.disabled=false;button.textContent=`Summarize ${plural(size,'older message')}`;return notify(error);}
    button.classList.add('hidden');
    target.innerHTML=`<label>Draft summary · replaces the saved summary and covers ${plural(draft.messageCount,'more message')}. Edit anything that is wrong before saving.<textarea id="summaryText" rows="10" maxlength="20000"></textarea></label><div class="actions"><button class="btn" id="discardSummary">Discard draft</button><button class="btn good" id="saveSummary">Save summary</button></div>`;
    $('summaryText').value=draft.draft;
    $('discardSummary').onclick=openContextReview;
    $('saveSummary').onclick=async()=>{
      const text=$('summaryText').value.trim();if(!text)return notify(Error('The summary cannot be empty.'));
      try{state.save=await request('saves/'+state.save.save.id+'/summaries',{playerId:state.identity,text,basedOn:draft.basedOn,throughMessageId:draft.throughMessageId,draftRequestId:draft.draftRequestId});render();await openContextReview();}
      catch(error){notify(error);}
    };
  };
  $('reviewContext').onclick=openContextReview;
  const openAIRequestLog=()=>{
    if(!state.pilot||!state.save||!state.identity)return;
    modal('<div id="aiRequestLogDialog"><h3>AI Request Log</h3><p class="muted">Saved request metadata across this playthrough’s sessions. Expand a request to compare routing, provider models, and usage. Temporary payload captures contain the full context sent to the provider.</p><div id="aiRequestLogEntries" class="pilot-chat-log" role="log" aria-label="AI request log"></div><div class="actions"><button class="btn" data-close>Close</button></div></div>','wide');
    const dialog=$('aiRequestLogDialog'),list=$('aiRequestLogEntries');
    const saveId=state.save.save.id;
    let loading=false,rendered='';
    const refresh=async()=>{
      if(!dialog?.isConnected||!state.pilot||loading)return;
      loading=true;
      try{
        const result=await request(`saves/${saveId}/request-log?playerId=${encodeURIComponent(state.identity)}&pilot=true`);
        if(!dialog.isConnected)return;
        const entries=result.entries||[];
        const key=JSON.stringify(entries);
        if(key!==rendered){
          const atBottom=list.scrollHeight-list.scrollTop-list.clientHeight<32;
          const expanded=new Set([...list.querySelectorAll('.ai-request[open]')].map(item=>item.dataset.requestId));
          const payloads=new Set([...list.querySelectorAll('.ai-request .request-payload[open]')].map(item=>item.closest('.ai-request').dataset.requestId));
          list.innerHTML=entries.length?entries.map(entry=>TableForgeRequestLog.render(entry,when)).join(''):'<p class="muted">No AI requests recorded for this playthrough yet.</p>';
          list.querySelectorAll('.ai-request').forEach(item=>{
            item.open=expanded.has(item.dataset.requestId);
            const payload=item.querySelector('.request-payload');
            if(payload)payload.open=payloads.has(item.dataset.requestId);
          });
          if(atBottom)list.scrollTop=list.scrollHeight;
          rendered=key;
        }
      }catch(error){if(dialog.isConnected)list.innerHTML=`<p class="binding-issue" role="alert">${esc(error.message)}</p>`;}
      finally{loading=false;}
    };
    refresh();
    const poll=()=>{if(dialog.isConnected&&state.pilot){refresh().finally(()=>setTimeout(poll,900));}};
    setTimeout(poll,900);
  };
  const openMessageDiagnostics=async messageId=>{
    if(!state.pilot||!state.save||!state.identity)return;
    const saveId=state.save.save.id;
    modal('<div id="messageDiagnosticsDialog"><h3>Inspect AI-DM message</h3><p class="muted">Pilot diagnostics for one narration: what the AI-DM returned, and what TableForge added, refused or retried.</p><div id="messageDiagnosticsBody" class="diagnostics-body" aria-live="polite"><p class="muted">Loading…</p></div><div class="actions"><button class="btn" type="button" id="copyDiagnostics" disabled>Copy report</button><button class="btn" data-close>Close</button></div></div>','wide');
    const body=$('messageDiagnosticsBody');
    try{
      const trace=await request(`saves/${saveId}/messages/${encodeURIComponent(messageId)}/diagnostics?playerId=${encodeURIComponent(state.identity)}&pilot=true`);
      if(!body?.isConnected)return;
      const character=id=>state.save?.players.find(p=>p.id===id)?.character||id;
      body.innerHTML=TableForgeMessageDiagnostics.render(trace,{when,character});
      const copy=$('copyDiagnostics');copy.disabled=false;
      copy.onclick=async()=>{
        const copied=await copyText(TableForgeMessageDiagnostics.report(trace,character));
        copy.textContent=copied?'Copied':'Copy failed';
        setTimeout(()=>{if(copy.isConnected)copy.textContent='Copy report';},1200);
      };
    }catch(error){if(body?.isConnected)body.innerHTML=`<p class="binding-issue" role="alert">${esc(error.message)}</p>`;}
  };
  const promoteToMap=(attachmentId,caption)=>{
    if(!state.save||!state.identity||!state.pilot)return;
    const saveId=state.save.save.id,suggested=String(caption||'').trim().split('\n')[0].slice(0,80)||'Map';
    modal('<h3>Add to Maps</h3><p class="muted">The party has already seen this image in chat, so it appears in everyone\'s Maps right away.</p><form id="promoteMapForm"><label>Map name<input id="promoteMapName" maxlength="80" required></label><p id="promoteMapError" class="binding-issue" role="alert"></p><div class="actions"><button class="btn" type="button" data-close>Cancel</button><button class="btn primary" type="submit">Add to Maps</button></div></form>');
    const form=$('promoteMapForm'),input=$('promoteMapName'),error=$('promoteMapError');
    input.value=suggested;input.select();
    form.onsubmit=async event=>{
      event.preventDefault();
      const submit=form.querySelector('[type="submit"]');submit.disabled=true;error.textContent='';
      try{
        await request(`saves/${saveId}/maps`,{playerId:state.identity,pilot:true,name:input.value,attachmentId});
        if(form.isConnected)$('modalRoot').replaceChildren();
        if(state.save?.save.id===saveId){state.save=await request('saves/'+saveId);render();}
      }catch(failure){error.textContent=failure.message;submit.disabled=false;}
    };
  };
  const openMaps=async()=>{
    if(!state.save||!state.identity)return;
    const pilot=state.pilot,saveId=state.save.save.id;
    let result;
    try{result=await request(`saves/${saveId}/assets?playerId=${encodeURIComponent(state.identity)}${pilot?'&pilot=true':''}`);}
    catch(error){return notify(error);}
    const items=result.assets.map(asset=>{
      const name=mapAssetName(asset);
      const actions=pilot?[asset.revealed?'':'<button class="btn primary reveal-asset">Reveal to players</button>','<button class="btn share-asset" title="Reveal it and post it in the chat for everyone">Send to table</button>',asset.added?'<button class="btn remove-map">Remove</button>':''].join(''):'';
      const show=asset.revealed?'<button class="btn table-map-asset">Show on table map</button>':'';
      return `<section class="note-card" data-asset="${esc(asset.id)}" data-name="${esc(name)}"><div class="row"><strong>${esc(name)}</strong><span>${asset.revealed?'Revealed':pilot?'Pilot only':''}</span></div>${asset.added?`<div class="muted">Added during play by ${esc(asset.addedBy)} · ${esc(new Date(asset.addedAt).toLocaleString())}</div>`:''}<img src="${esc(asset.url)}" alt="${esc(name)}" style="display:block;max-width:100%;max-height:65vh;margin:12px auto">${actions||show?`<div class="actions">${actions}${show}</div>`:''}</section>`;
    }).join('');
    const addForm=!pilot?'':!result.canAddMaps?'<p class="muted">Restart the TableForge server to add maps during play.</p>':'<form id="addMapForm" class="note-card"><strong>Add a map to this playthrough</strong><p class="muted">PNG, JPEG, or WebP up to 20 MB. It stays hidden until you reveal it, and the cartridge is not changed.</p><label>Image<input id="addMapFile" type="file" accept="image/png,image/jpeg,image/webp" required></label><label>Map name<input id="addMapName" maxlength="80" required></label><p id="addMapError" class="binding-issue" role="alert"></p><div class="actions"><button class="btn primary" type="submit">Add map</button></div></form>';
    modal(`<h3>Maps</h3><p class="muted">${pilot?'Maps stay hidden from players until a Pilot reveals them.':'Only maps revealed to the party appear here.'}</p><div class="note-list">${items||`<p>${pilot?'This playthrough has no maps yet.':'No maps have been revealed to the party.'}</p>`}${addForm}</div><div class="actions"><button class="btn" data-close>Close</button></div>`,'wide');
    const form=$('addMapForm');
    if(form){
      const file=$('addMapFile'),name=$('addMapName'),error=$('addMapError');
      file.onchange=()=>{if(file.files[0]&&!name.value.trim())name.value=file.files[0].name.replace(/\.[^.]+$/,'').slice(0,80);};
      form.onsubmit=async event=>{
        event.preventDefault();
        const chosen=file.files[0],submit=form.querySelector('[type="submit"]');
        error.textContent='';
        if(!chosen||!['image/png','image/jpeg','image/webp'].includes(chosen.type)||chosen.size>20*1024*1024){error.textContent='Choose a PNG, JPEG, or WebP image up to 20 MB.';return;}
        submit.disabled=true;submit.textContent='Adding…';
        try{
          await request(`saves/${saveId}/maps`,{playerId:state.identity,pilot:true,name:name.value,image:{mime:chosen.type,data:await bytes64(chosen)}});
          if(form.isConnected)await openMaps();
        }catch(failure){error.textContent=failure.message;submit.disabled=false;submit.textContent='Add map';}
      };
    }
    $('modalRoot').querySelectorAll('.table-map-asset').forEach(button=>button.onclick=()=>{
      const assetId=button.closest('[data-asset]').dataset.asset;$('modalRoot').replaceChildren();showOnTableMap(assetId);
    });
    $('modalRoot').querySelectorAll('.share-asset').forEach(button=>button.onclick=async()=>{
      const card=button.closest('[data-asset]');
      if(!confirm(`Show "${card.dataset.name}" to everyone in the chat?${card.querySelector('.reveal-asset')?' This also reveals it to players.':''}`))return;
      button.disabled=true;
      try{state.save=await request(`saves/${saveId}/assets/${card.dataset.asset}/share`,{playerId:state.identity,pilot:true});$('modalRoot').replaceChildren();render();}
      catch(error){button.disabled=false;notify(error);}
    });
    $('modalRoot').querySelectorAll('.reveal-asset').forEach(button=>button.onclick=async()=>{
      const assetId=button.closest('[data-asset]').dataset.asset;
      if(!confirm('Reveal this map to every player in this save?'))return;
      try{await request(`saves/${saveId}/assets/${assetId}/reveal`,{playerId:state.identity,pilot:true});await openMaps();}
      catch(error){notify(error);}
    });
    $('modalRoot').querySelectorAll('.remove-map').forEach(button=>button.onclick=async()=>{
      const card=button.closest('[data-asset]');
      if(!confirm(`Remove "${card.dataset.name}" from Maps for everyone?`))return;
      try{await request(`saves/${saveId}/maps/${card.dataset.asset}/remove`,{playerId:state.identity,pilot:true});await openMaps();}
      catch(error){notify(error);}
    });
  };
  $('pilotMap').onclick=openMaps;
  const mountAdventureRecords=(saveId,options)=>{
    const save=()=>state.save?.save.id===saveId?state.save:null;
    const canEdit=()=>!!save()?.players.some(player=>player.id===state.identity);
    const adopt=next=>{
      if(save()&&next.save.updated_at>=state.save.save.updated_at){state.save=next;render();}
    };
    return TableForgeAdventureRecords.mount({...options,save,canEdit,canScan:()=>canEdit()&&state.pilot,notify,esc,
      confirmAction:message=>confirm(message),
      send:async body=>{
        try{adopt(await request(`saves/${saveId}/adventure-records`,{...body,playerId:state.identity,pilot:state.pilot}));}
        catch(error){
          if(error.code==='adventure_record_conflict'){
            try{adopt(await request(`saves/${saveId}`));}catch(fetchError){notify(fetchError);}
          }
          throw error;
        }
      },
      canPilot:()=>canEdit()&&state.pilot===true,
      areas:()=>state.locations||[],
      correctLoot:async body=>{
        try{adopt(await request(`saves/${saveId}/loot-correction`,{...body,playerId:state.identity,pilot:state.pilot===true}));}
        catch(error){
          if(error.code==='loot_correction_conflict'){
            try{adopt(await request(`saves/${saveId}`));}catch(fetchError){notify(fetchError);}
          }
          throw error;
        }
      },
      viewSource:id=>{
        const row=$(id);
        if(!row)return notify(Error('This source is unavailable in the shared chat.'));
        $('modalRoot').querySelector('[data-close]')?.click();
        row.tabIndex=-1;row.focus({preventScroll:true});row.scrollIntoView({block:'center'});
      },
    });
  };
  // NPCs, Locations, and Notes are shared: any player may add, edit, or delete, with autosave and conflict checks.
  const notesSessions=new Map();
  let sharedNotesDialog=null;
  const notesSession=()=>{
    if(!state.save||!state.identity)return null;
    let tab=sessionStorage.getItem('tableforge-notes-tab');
    if(!tab){tab=newRequestId();sessionStorage.setItem('tableforge-notes-tab',tab);}
    const saveId=state.save.save.id,playerId=state.identity;
    const key=`tableforge-notes:${saveId}:${playerId}:${tab}`;
    if(!notesSessions.has(key))notesSessions.set(key,new TableForgeNotes.NotesSession({
      storage:localStorage,key,uuid:newRequestId,
      send:async body=>{
        const result=await request(`saves/${saveId}/notes`,{playerId,...body});
        if(state.save?.save.id===saveId){state.save.notes=result.notes;sharedNotesDialog?.refresh();}
        return result;
      },
      changed:()=>sharedNotesDialog?.refresh(),
    }));
    return notesSessions.get(key);
  };
  const noteCategories={
    npcs:{category:'npc',heading:'NPCs',noun:'NPC',titleLabel:'Name',bodyLabel:'Known to the party',placeholder:'Only what the party has learned in play.',
      intro:'Known to the party. Everyone can add and edit what the table has learned in play.'},
    locations:{category:'location',heading:'Locations',noun:'location',titleLabel:'Name',bodyLabel:'Known to the party',placeholder:'Only what the party has learned in play.',
      intro:'Known to the party. Everyone can add and edit what the table has learned in play.'},
    notes:{category:'world',heading:'Notes',noun:'note',titleLabel:'Title',bodyLabel:'Text',placeholder:'',
      intro:'Shared notes for the table. Everyone can add and edit.'},
  };
  $('showPartyInventory').onclick=()=>TableForgePartyInventory(state.save.save.id,state.identity,modal,request,esc);
  const openNotes=ref=>{
    const config=noteCategories[ref],category=config.category;
    const s=state.save,session=notesSession();if(!s||!session)return;
    // NPCs and Locations also list what TableForge recorded from shared play.
    const tracked=category==='npc'||category==='location';
    let editing=null,listMarkup='',draftMarkup='';
    modal(`<h3>${esc(config.heading)}</h3><p class="muted">${esc(config.intro)}</p><div id="sharedNotes"><div id="sharedNoteEditor"></div><div id="sharedNoteDrafts"></div>${tracked?`<div id="noteRecordEditor"></div><div id="noteRecords"><div class="note-list" data-record-category="${category}"></div></div>`:''}<div class="note-list" id="sharedNoteList"></div><div class="actions"><button class="btn primary" id="sharedNoteAdd">Add ${esc(config.noun)}</button><button class="btn" data-close>Close</button></div></div>`,'wide');
    // modal() binds Close buttons present at creation time.
    const root=$('sharedNotes');
    const currentNotes=()=>state.save?.save.id===s.save.id?(state.save.notes||[]).filter(n=>n.category===category):[];
    const draftCategory=d=>d.category||'world';
    const editor=d=>{
      editing=d;
      $('sharedNoteEditor').innerHTML=`<div class="note-form"><label>${esc(config.titleLabel)}<input id="sharedNoteTitle" maxlength="200"></label><label>${esc(config.bodyLabel)}<textarea id="sharedNoteBody" rows="7" maxlength="10000" placeholder="${esc(config.placeholder)}"></textarea></label><p class="muted" id="sharedNoteStatus" role="status" aria-live="polite"></p><p id="sharedNoteError" role="alert"></p><div id="sharedNoteConflict" hidden><p>Another player changed or deleted this note. Your text is kept above. Review the saved version below, then keep your draft as a separate note or use the saved version.</p><div id="sharedNoteLatest" class="markdown-body"></div><div class="actions"><button class="btn" id="sharedNoteCopy">Save draft as a new note</button><button class="btn" id="sharedNoteLatestUse">Use saved version</button></div></div><div class="actions"><button class="btn" id="sharedNoteDone">Done</button></div></div>`;
      $('sharedNoteTitle').value=d.title;$('sharedNoteBody').value=d.body;
      const input=()=>session.input(d,$('sharedNoteTitle').value,$('sharedNoteBody').value);
      $('sharedNoteTitle').oninput=input;$('sharedNoteBody').oninput=input;
      $('sharedNoteDone').onclick=()=>{session.flush(d);editing=null;$('sharedNoteEditor').replaceChildren();refresh();};
      $('sharedNoteCopy').onclick=()=>editor(session.copy(d));
      $('sharedNoteLatestUse').onclick=()=>{
        if(!confirm('Discard your local draft and use the saved version?'))return;
        session.discard(d);editing=null;$('sharedNoteEditor').replaceChildren();refresh();
      };
      refresh();$('sharedNoteTitle').focus();
    };
    const name=id=>s.players.find(p=>p.id===id)?.character||s.players.find(p=>p.id===id)?.name||'a player';
    const renderNote=(n,standalone=true)=>`<section class="${standalone?'note-card':'record-linked-note'}" data-note="${n.id}"><div class="row">${standalone?`<strong>${esc(n.title)}</strong>`:''}<span class="note-actions"><button class="btn small note-edit">Edit note</button><button class="btn small warn note-remove">Delete note</button></span></div><div class="markdown-body">${TableForgeMarkdown.render(n.body||'')}</div><div class="muted note-meta">Last edited by ${esc(name(n.updated_by||n.created_by))} · ${esc(when(n.updated_at))}</div></section>`;
    const bindNotes=container=>{
      const notes=currentNotes();
      container.querySelectorAll('.note-edit').forEach(b=>b.onclick=()=>{
        const n=notes.find(n=>n.id===Number(b.closest('[data-note]').dataset.note));
        const d=[...session.drafts.values()].find(d=>d.id===n.id);
        if(d&&!d.dirty&&!d.op&&!session.running.has(d.key))session.discard(d);
        editor(d&&(d.dirty||d.op)?d:session.edit(n));
      });
      container.querySelectorAll('.note-remove').forEach(b=>b.onclick=async()=>{
        const n=notes.find(n=>n.id===Number(b.closest('[data-note]').dataset.note));
        const drafts=[...session.drafts.values()].filter(d=>d.id===n.id);
        if(drafts.some(d=>session.running.has(d.key)))return notify(Error('Wait for this note to finish saving before deleting it.'));
        if(!confirm(`Delete “${n.title}”? Any local draft will also be discarded. It stays in the save history.`))return;
        try{
          await session.send({id:n.id,category,revision:n.revision,remove:true,mutationId:newRequestId()});
          drafts.forEach(d=>session.discard(d));
          if(editing?.id===n.id){editing=null;$('sharedNoteEditor').replaceChildren();}refresh();
        }catch(error){notify(error);}
      });
    };
    const records=tracked?mountAdventureRecords(s.save.id,{
      panel:$('noteRecords'),editor:$('noteRecordEditor'),renderNote,bindNotes,
    }):null;
    const refresh=()=>{
      if(!root.isConnected)return;
      const notes=currentNotes();
      const linked=records?.refresh(notes);
      const nextList=notes.filter(n=>!linked?.has(n.id)).map(n=>renderNote(n)).join('')
        ||(tracked?'':`<p>No ${esc(config.heading.toLowerCase())} recorded yet.</p>`);
      if(nextList!==listMarkup){$('sharedNoteList').innerHTML=nextList;listMarkup=nextList;bindNotes($('sharedNoteList'));}
      const pending=[...session.drafts.values()].filter(d=>(d.dirty||d.op||d.conflict)&&d!==editing&&draftCategory(d)===category);
      const nextDrafts=pending.map(d=>`<p><button class="btn small" data-draft="${esc(d.key)}">Continue draft: ${esc(d.title||'Untitled '+config.noun)}</button> <span>${esc(d.status)}</span></p>`).join('');
      if(nextDrafts!==draftMarkup){$('sharedNoteDrafts').innerHTML=nextDrafts;draftMarkup=nextDrafts;}
      $('sharedNoteDrafts').querySelectorAll('[data-draft]').forEach(b=>b.onclick=()=>editor(session.drafts.get(b.dataset.draft)));
      if(editing){
        $('sharedNoteStatus').textContent=editing.status||'Enter a title and text to start saving.';
        $('sharedNoteError').textContent=session.storageError?'Browser draft storage is unavailable. Keep this page open until your note is saved.':editing.error||'';
        $('sharedNoteConflict').hidden=!editing.conflict;
        if(editing.conflict){
          const latest=notes.find(n=>n.id===editing.id||n.client_key===editing.clientKey);
          $('sharedNoteLatest').innerHTML=latest?`<strong>${esc(latest.title)}</strong>${TableForgeMarkdown.render(latest.body)}`:'<p>The saved note was deleted.</p>';
        }
      }
    };
    sharedNotesDialog={refresh};$('sharedNoteAdd').onclick=()=>editor(session.edit(null,category));
    refresh();session.resume();
  };
  // Journal: player-safe record of play. Facts come only from shared table chat; any player reads them,
  // Pilots add, edit, resolve, or remove them, and a Pilot change locks the fact from automatic summaries.
  const rewardStatuses={offered:'Offered',earned:'Earned, not yet paid',paid:'Paid',declined:'Declined',not_earned:'Not earned'};
  const factCategories={location:'Where everyone is',promise:'Open promises and bargains',item:'Important items',condition:'Conditions',hook:'Unresolved hooks',clue:'Clues and where they were found'};
  let journalDialog=null;
  const openJournal=()=>{
    const s=state.save;if(!s)return;
    const saveId=s.save.id;
    let editing=null,markup='';
    const tabs=['Overview','Loot','Story'];
    modal(`<div id="journal" role="dialog" aria-modal="true" aria-labelledby="journalTitle">
      <header class="journal-header">
        <h2 id="journalTitle">Journal</h2>
        <div class="journal-tabs" role="tablist" aria-label="Journal sections">${tabs.map((label,index)=>
          `<button type="button" id="journalTab${index}" role="tab" aria-controls="journalPane${index}">${label}</button>`).join('')}</div>
        <button class="btn" type="button" data-close>Close</button>
      </header>
      <div class="journal-scroll" id="journalRecords">
        <div id="journalRecordProgress" class="record-progress"></div>
        <div id="journalPane0" role="tabpanel" aria-labelledby="journalTab0" tabindex="0">
          <div class="journal-columns journal-overview">
            <div class="journal-column">
              <div id="journalFacts"></div>
              <div id="journalAdd"></div>
              <details class="journal-resolved" id="journalResolved" hidden></details>
            </div>
            <div class="journal-column">
              <div id="journalPartyFacts"></div>
              <section data-loot-overview hidden></section>
              <section><h3>Rewards</h3><div id="journalRewards"></div><div id="journalRewardAdd"></div></section>
            </div>
          </div>
        </div>
        <div id="journalPane1" role="tabpanel" aria-labelledby="journalTab1" tabindex="0" hidden>
          <div class="journal-columns journal-loot" id="journalLoot">
            <div class="journal-loot-index">
              <div class="journal-loot-filters">
                <label>Find an item<input type="search" placeholder="Name, rule or place"></label>
                <label hidden>Last confirmed holder<select></select></label>
              </div>
              <div class="journal-loot-list" data-loot-list></div>
            </div>
            <div class="journal-loot-entry">
              <button class="btn journal-loot-back" type="button" data-loot-back>← Back to loot</button>
              <div data-loot-detail tabindex="-1"></div>
              <div data-record-editor-for="loot"></div>
            </div>
          </div>
        </div>
        <div id="journalPane2" role="tabpanel" aria-labelledby="journalTab2" tabindex="0" hidden>
          <div class="journal-columns journal-story-layout">
            <section><h3>Story so far</h3><div id="journalStory" class="journal-story"></div></section>
            <section><h3>Encounters</h3><div data-record-editor-for="encounter"><div id="journalRecordEditor"></div></div>
              <div class="note-list" data-record-category="encounter"></div></section>
          </div>
        </div>
      </div>
    </div>`,'journal-modal');
    const root=$('journal');
    const scroll=$('journalRecords');
    const tabButtons=[...root.querySelectorAll('[role="tab"]')];
    const scrollPositions=[0,0,0];
    let currentTab=0;
    const showTab=index=>{
      scrollPositions[currentTab]=scroll.scrollTop;
      currentTab=index;
      tabButtons.forEach((button,i)=>{
        button.setAttribute('aria-selected',i===index);
        button.tabIndex=i===index?0:-1;
        $(button.getAttribute('aria-controls')).hidden=i!==index;
      });
      scroll.scrollTop=scrollPositions[index];
    };
    tabButtons.forEach((button,index)=>button.onclick=()=>showTab(index));
    const close=root.querySelector('[data-close]');
    const launcher=$('showJournal');
    close.addEventListener('click',()=>launcher.focus());
    root.closest('.overlay').addEventListener('click',event=>{if(event.target===event.currentTarget)launcher.focus();});
    root.onkeydown=event=>{
      if(event.key==='Escape'){event.preventDefault();close.click();return;}
      if(event.key==='Tab'){
        const stops=[...root.querySelectorAll('button,input,select,textarea,a[href],summary,[tabindex]')]
          .filter(el=>el.tabIndex>=0&&!el.disabled&&el.getClientRects().length);
        const first=stops[0],last=stops.at(-1);
        if(event.shiftKey&&event.target===first){event.preventDefault();last.focus();}
        if(!event.shiftKey&&event.target===last){event.preventDefault();first.focus();}
        return;
      }
      if(!tabButtons.includes(event.target))return;
      const next={ArrowLeft:(currentTab+2)%3,ArrowRight:(currentTab+1)%3,Home:0,End:2}[event.key];
      if(next===undefined)return;
      event.preventDefault();showTab(next);tabButtons[next].focus();
    };
    showTab(0);tabButtons[0].focus();
    const records=mountAdventureRecords(saveId,{
      panel:scroll,editor:$('journalRecordEditor'),progress:$('journalRecordProgress'),
      lootBrowser:$('journalLoot'),onLootOpen:()=>showTab(1),
    });
    const name=id=>state.save?.players.find(p=>p.id===id)?.character||'a Pilot';
    const send=async body=>{
      try{
        const result=await request(`saves/${saveId}/facts`,{playerId:state.identity,pilot:true,mutationId:newRequestId(),...body});
        if(state.save?.save.id===saveId){state.save=result;render();}
        editing=null;refresh(true);return true;
      }catch(error){notify(error);if(error.code==='fact_conflict'){editing=null;refresh(true);}return false;}
    };
    const meta=f=>f.locked?`Kept by ${esc(name(f.updated_by||f.created_by))}`:f.reason&&f.status==='open'&&f.updated_by===null&&f.revision>1?`Updated by TableForge · ${esc(f.reason)}`:'Recorded by TableForge';
    const item=f=>{
      const pilot=state.pilot&&state.identity;
      if(editing===f.id)return `<li class="journal-fact editing" data-fact="${f.id}"><select class="fact-category">${Object.entries(factCategories).map(([k,v])=>`<option value="${k}"${k===f.category?' selected':''}>${esc(v)}</option>`).join('')}</select><textarea class="fact-body" rows="2" maxlength="500"></textarea><div class="actions"><button class="btn small fact-cancel">Cancel</button><button class="btn small good fact-save">Save</button></div></li>`;
      const actions=!pilot?'':f.status==='open'?`<span class="note-actions"><button class="btn small fact-edit">Edit</button><button class="btn small fact-resolve">Resolve</button><button class="btn small warn fact-remove">Remove</button></span>`:`<span class="note-actions"><button class="btn small fact-reopen">Reopen</button></span>`;
      return `<li class="journal-fact" data-fact="${f.id}"><div class="row"><span>${esc(f.body)}</span>${actions}</div><div class="muted note-meta">${f.status==='resolved'?esc(f.reason||'Resolved'):meta(f)}${f.locked?' · locked':''}</div></li>`;
    };
    let storyKey='',editingRecap=null;
    const renderStory=()=>{
      if(!root.isConnected)return;
      const listed=state.save?.save.id===saveId?state.save.chapters||[]:[];
      const key=JSON.stringify([listed,state.save?.summary?.body,state.pilot,editingRecap]);
      if(key===storyKey)return;
      storyKey=key;
      const pilot=!!(state.pilot&&state.identity);
      const open=listed.at(-1),summary=state.save?.summary;
      // The rolling summary describes the open chapter once it starts after the last recapped chapter.
      const sofar=summary&&open&&summary.through_message_id>open.started_after?summary.body:'';
      $('journalStory').innerHTML=listed.map(c=>{
        const heading=`<h4>${esc(chapterName(c))}</h4>`;
        if(c.ended_through===null)return `<section class="journal-chapter current">${heading}<p class="muted">In progress.</p>${sofar?`<div class="markdown-body">${TableForgeMarkdown.render(sofar)}</div>`:''}</section>`;
        if(editingRecap===c.id)return `<section class="journal-chapter" data-chapter="${c.id}">${heading}<textarea class="recap-body" rows="8" maxlength="20000"></textarea><div class="actions"><button class="btn small recap-cancel">Cancel</button><button class="btn small good recap-save">Save recap</button></div></section>`;
        const by=c.recap_by?`Edited by ${esc(name(c.recap_by))}`:'Written by TableForge';
        return `<section class="journal-chapter" data-chapter="${c.id}">${heading}${c.recap?`<div class="markdown-body">${TableForgeMarkdown.render(c.recap)}</div><div class="muted note-meta">${by}${pilot?' · <button class="btn small recap-edit">Edit recap</button>':''}</div>`:'<p class="muted">Recap being written…</p>'}</section>`;
      }).join('')||'<p>The story begins with the first narration.</p>';
      const chapter=el=>listed.find(c=>c.id===Number(el.closest('[data-chapter]').dataset.chapter));
      root.querySelectorAll('.recap-edit').forEach(b=>b.onclick=()=>{const c=chapter(b);editingRecap=c.id;renderStory();const el=root.querySelector(`[data-chapter="${c.id}"] .recap-body`);el.value=c.recap;el.focus();});
      root.querySelectorAll('.recap-cancel').forEach(b=>b.onclick=()=>{editingRecap=null;renderStory();});
      root.querySelectorAll('.recap-save').forEach(b=>b.onclick=async()=>{
        const c=chapter(b),recap=b.closest('[data-chapter]').querySelector('.recap-body').value.trim();
        if(!recap)return notify(Error('The recap cannot be empty.'));
        try{
          const result=await request(`saves/${saveId}/chapters`,{playerId:state.identity,pilot:true,action:'recap',chapterId:c.id,revision:c.revision,recap});
          if(state.save?.save.id===saveId){state.save=result;render();}
          editingRecap=null;renderStory();
        }catch(error){notify(error);}
      });
    };
    const refresh=(force=false)=>{
      if(!root.isConnected)return;
      records.refresh();
      if(editingRecap===null)renderStory();
      if(editing!==null&&!force)return;  // Never clobber a fact being edited.
      const all=state.save?.save.id===saveId?state.save.facts||[]:[];
      const open=all.filter(f=>f.status==='open'),resolved=all.filter(f=>f.status==='resolved');
      const key=JSON.stringify([all,state.pilot,editing]);
      if(key!==markup){
        markup=key;
        const groups=categories=>categories.map(category=>{
          const list=open.filter(f=>f.category===category);
          const label=category==='hook'?'Still ahead':factCategories[category];
          return list.length?`<section class="journal-group"><h3>${esc(label)}</h3><ul>${list.map(item).join('')}</ul></section>`:'';
        }).join('');
        $('journalFacts').innerHTML=groups(['hook','promise','clue'])||
          (open.length?'':'<p>No current facts recorded yet. TableForge adds them as it condenses older chat.</p>');
        $('journalPartyFacts').innerHTML=groups(['location','condition','item']);
        const resolvedList=$('journalResolved');
        resolvedList.hidden=!resolved.length;
        resolvedList.innerHTML=resolved.length?`<summary>Resolved (${resolved.length})</summary><ul>${resolved.map(item).join('')}</ul>`:'';
        const fact=el=>all.find(f=>f.id===Number(el.closest('[data-fact]').dataset.fact));
        root.querySelectorAll('.fact-edit').forEach(b=>b.onclick=()=>{editing=fact(b).id;refresh(true);const f=fact(b);const el=root.querySelector(`[data-fact="${f.id}"] .fact-body`);el.value=f.body;el.focus();});
        root.querySelectorAll('.fact-cancel').forEach(b=>b.onclick=()=>{editing=null;refresh(true);});
        root.querySelectorAll('.fact-save').forEach(b=>b.onclick=()=>{const f=fact(b),li=b.closest('[data-fact]');send({action:'edit',id:f.id,revision:f.revision,category:li.querySelector('.fact-category').value,body:li.querySelector('.fact-body').value});});
        root.querySelectorAll('.fact-resolve').forEach(b=>b.onclick=()=>{const f=fact(b);send({action:'resolve',id:f.id,revision:f.revision});});
        root.querySelectorAll('.fact-reopen').forEach(b=>b.onclick=()=>{const f=fact(b);send({action:'reopen',id:f.id,revision:f.revision});});
        root.querySelectorAll('.fact-remove').forEach(b=>b.onclick=()=>{const f=fact(b);if(confirm(`Remove “${f.body}”? It stays in the save history but leaves the Journal and the AI-DM's context.`))send({action:'remove',id:f.id,revision:f.revision});});
      }
      const add=$('journalAdd'),pilot=!!(state.pilot&&state.identity);
      if(add.dataset.pilot!==String(pilot)){
        add.dataset.pilot=String(pilot);
        add.innerHTML=pilot?`<div class="journal-add"><select id="factCategory">${Object.entries(factCategories).map(([k,v])=>`<option value="${k}">${esc(v)}</option>`).join('')}</select><input id="factBody" maxlength="500" placeholder="Add a fact the AI-DM must keep straight"><button class="btn small primary" id="factAdd">Add fact</button></div>`:'';
        if(pilot)$('factAdd').onclick=async()=>{const body=$('factBody').value.trim();if(!body)return notify(Error('Enter the fact to add.'));if(await send({action:'add',category:$('factCategory').value,body}))$('factBody').value='';};
      }
    };
    // Rewards: promised payments and whether they were handed over. The AI-DM records them from its own
    // narration; any player reads them, and Pilots correct them. A reward's status is never inferred from chat.
    let editingReward=null,rewardMarkup='';
    const sendReward=async body=>{
      try{
        const result=await request(`saves/${saveId}/rewards`,{playerId:state.identity,pilot:true,mutationId:newRequestId(),...body});
        if(state.save?.save.id===saveId){state.save=result;render();}
        editingReward=null;renderRewards(true);return true;
      }catch(error){notify(error);if(error.code==='reward_conflict'){editingReward=null;renderRewards(true);}return false;}
    };
    const rewardBy=r=>r.updated_source==='pilot'?`Set by ${esc(name(r.updated_by))}`:r.updated_source==='wrapup'?'Recorded by the wrap-up':'Recorded by the AI-DM';
    const rewardItem=r=>{
      const pilot=!!(state.pilot&&state.identity);
      if(editingReward===r.id)return `<li class="journal-fact editing" data-reward="${r.id}"><input class="reward-giver" maxlength="120" placeholder="Who pays"><input class="reward-what" maxlength="200" placeholder="What (100 gp each, salvage rights…)"><input class="reward-condition" maxlength="400" placeholder="Condition"><div class="actions"><button class="btn small reward-cancel">Cancel</button><button class="btn small good reward-save">Save</button></div></li>`;
      const actions=pilot?`<span class="note-actions"><select class="reward-status" aria-label="Reward status">${Object.entries(rewardStatuses).map(([k,v])=>`<option value="${k}"${k===r.status?' selected':''}>${esc(v)}</option>`).join('')}</select><button class="btn small reward-edit">Edit</button><button class="btn small warn reward-remove">Remove</button></span>`:`<span class="reward-state ${r.status}">${esc(rewardStatuses[r.status]||r.status)}</span>`;
      return `<li class="journal-fact" data-reward="${r.id}"><div class="row"><span><strong>${esc(r.giver)}</strong>: ${esc(r.reward)}</span>${actions}</div><div class="muted note-meta">${r.condition?`For: ${esc(r.condition)} · `:''}${r.note?`${esc(r.note)} · `:''}${rewardBy(r)}</div></li>`;
    };
    const renderRewards=(force=false)=>{
      if(!root.isConnected)return;
      if(editingReward!==null&&!force)return;  // Never clobber a reward being edited.
      const all=state.save?.save.id===saveId?state.save.rewards||[]:[];
      const pilot=!!(state.pilot&&state.identity);
      const key=JSON.stringify([all,pilot,editingReward]);
      if(key!==rewardMarkup){
        rewardMarkup=key;
        $('journalRewards').innerHTML=all.length?`<ul class="journal-rewards">${all.map(rewardItem).join('')}</ul>`:'<p>No rewards recorded yet. The AI-DM records offers and payments as they happen.</p>';
        const reward=el=>all.find(r=>r.id===Number(el.closest('[data-reward]').dataset.reward));
        root.querySelectorAll('.reward-status').forEach(sel=>sel.onchange=()=>{const r=reward(sel);sendReward({action:'status',id:r.id,revision:r.revision,status:sel.value}).then(ok=>{if(!ok)sel.value=r.status;});});
        root.querySelectorAll('.reward-edit').forEach(b=>b.onclick=()=>{const r=reward(b);editingReward=r.id;renderRewards(true);const li=root.querySelector(`[data-reward="${r.id}"]`);li.querySelector('.reward-giver').value=r.giver;li.querySelector('.reward-what').value=r.reward;li.querySelector('.reward-condition').value=r.condition;li.querySelector('.reward-giver').focus();});
        root.querySelectorAll('.reward-cancel').forEach(b=>b.onclick=()=>{editingReward=null;renderRewards(true);});
        root.querySelectorAll('.reward-save').forEach(b=>b.onclick=()=>{const r=reward(b),li=b.closest('[data-reward]');sendReward({action:'edit',id:r.id,revision:r.revision,giver:li.querySelector('.reward-giver').value,reward:li.querySelector('.reward-what').value,condition:li.querySelector('.reward-condition').value});});
        root.querySelectorAll('.reward-remove').forEach(b=>b.onclick=()=>{const r=reward(b);if(confirm(`Remove “${r.giver}: ${r.reward}”? It stays in the save history but leaves the Journal and the AI-DM's context.`))sendReward({action:'remove',id:r.id,revision:r.revision});});
      }
      const add=$('journalRewardAdd');
      if(add.dataset.pilot!==String(pilot)){
        add.dataset.pilot=String(pilot);
        add.innerHTML=pilot?`<div class="journal-add"><input id="rewardGiver" maxlength="120" placeholder="Who pays"><input id="rewardWhat" maxlength="200" placeholder="What"><input id="rewardCondition" maxlength="400" placeholder="Condition"><button class="btn small primary" id="rewardAdd">Add reward</button></div>`:'';
        if(pilot)$('rewardAdd').onclick=async()=>{
          const giver=$('rewardGiver').value.trim(),reward=$('rewardWhat').value.trim();
          if(!giver||!reward)return notify(Error('Enter who pays and what the reward is.'));
          if(await sendReward({action:'add',giver,reward,condition:$('rewardCondition').value.trim()}))['rewardGiver','rewardWhat','rewardCondition'].forEach(id=>$(id).value='');
        };
      }
    };
    journalDialog={refresh:(force=false)=>{refresh(force);if(root.isConnected)renderRewards();}};
    refresh(true);renderRewards(true);
  };
  $('showJournal').onclick=openJournal;
  // Chapters: the prologue ends on its own when the party enters the site. After that the AI-DM may
  // suggest a break, and any Pilot can end the chapter. Its recap then replaces its chat for the AI-DM.
  const chapterName=c=>c.title===`Chapter ${c.number}`?c.title:`Chapter ${c.number}: ${c.title}`;
  const endChapter=async(number,title,source)=>{
    try{
      state.save=await request(`saves/${state.save.save.id}/chapters`,{playerId:state.identity,pilot:true,action:'end',number,title,source});
      render();journalDialog?.refresh();return true;
    }catch(error){notify(error);return false;}
  };
  function renderChapterControls(s,blocked){
    const listed=s.chapters||[],open=listed.at(-1),suggestion=s.chapterSuggestion;
    const box=$('chapterSuggestion');
    const show=!!(suggestion&&open&&suggestion.number===open.number+1);
    const key=JSON.stringify([suggestion,open?.number,blocked]);
    if(box.dataset.key!==key){
      box.dataset.key=key;
      box.classList.toggle('hidden',!show);
      box.innerHTML=show?`The AI-DM thinks ${esc(chapterName(open))} is complete.<div class="actions"><button class="btn small primary" id="chapterAccept"${blocked?' disabled':''}>Start ${esc(chapterName(suggestion))}</button><button class="btn small" id="chapterDismiss">Not yet</button></div>`:'';
      if(show){
        $('chapterAccept').onclick=()=>endChapter(open.number,suggestion.title,'suggestion');
        $('chapterDismiss').onclick=async()=>{
          try{state.save=await request(`saves/${s.save.id}/chapters`,{playerId:state.identity,pilot:true,action:'dismiss'});render();}
          catch(error){notify(error);}
        };
      }
    }
    $('endChapter').disabled=blocked||!open;
    $('endChapter').textContent=open?`End Chapter ${open.number}…`:'End chapter…';
    const handoff=$('campaignHandoff');
    const wrap=latestWrap(s);
    handoff.classList.toggle('hidden',!wrap);
    if(wrap){
      const status=handoffStatus(s);
      handoff.textContent=status==='reviewed'?'Campaign handoff · Reviewed':status==='later'?'Review campaign handoff…':'Campaign handoff…';
    }
    $('campaignHandoff').disabled=!state.identity||!!s.activity?.aiDm;
    $('wrapUpAdventure').disabled=blocked||!s.messages.some(m=>m.kind==='ai');
    const goalMet=adventureGoalMet(s);
    $('adventureGoal').textContent=goalMet?'Main goal met ✓ (undo)':'Mark main goal met';
    $('adventureGoal').disabled=blocked||!s.messages.some(m=>m.kind==='ai');
    // Move the existing buttons so a suggestion is actionable even with More Controls closed.
    const more=$('pilotMoreControls'),panel=$('pilotPanel');
    const chapterButton=$('endChapter'),wrapButton=$('wrapUpAdventure');
    if(show&&chapterButton.parentElement!==panel)panel.insertBefore(chapterButton,$('clearTravelPlan'));
    else if(!show&&chapterButton.parentElement!==more)more.insertBefore(chapterButton,$('adventureGoal'));
    const ending=!!pendingEnding(s)||(goalMet&&!wrap);
    if(ending&&wrapButton.parentElement!==panel)panel.insertBefore(wrapButton,handoff);
    else if(!ending&&wrapButton.parentElement!==more)more.append(wrapButton);
  };
  const latestWrap=s=>s.events.findLast(e=>e.kind==='adventure_wrapup');
  // Remember only the decision in local storage, never the draft or a claim about AdventureForge.
  function handoffStatus(s,value){
    const key='tableforge-handoff:'+s.save.id+':'+latestWrap(s).id;
    try{
      if(value)localStorage.setItem(key,value);
      return localStorage.getItem(key);
    }catch{return null;}
  }
  const handoffPreparations=new Map();
  function preparedCampaignHandoff(saveId,wrapId,playerId){
    const key=JSON.stringify([saveId,wrapId,playerId]);
    if(!handoffPreparations.has(key)){
      const pending=request('saves/'+saveId+'/campaign-handoff',{playerId,pilot:true}).catch(error=>{
        handoffPreparations.delete(key);
        throw error;
      });
      handoffPreparations.set(key,pending);
    }
    return handoffPreparations.get(key);
  }
  $('campaignHandoff').onclick=()=>openCampaignHandoff(false);
  async function openCampaignHandoff(offer){

    const s=state.save,playerId=state.identity;
    if(!state.pilot||!playerId)return;
    const wrapId=latestWrap(s)?.id;
    const current=()=>state.pilot&&playerId===state.identity&&s.save.id===state.save?.save.id&&
      wrapId===latestWrap(state.save)?.id;
    const remember=value=>{
      if(!current())return;
      handoffStatus(s,value);
      render();
    };
    const handoffModal=(html,size='')=>modal(html,size,{closeOnBackdrop:false});
    try{
      if(!current())return;
      if(!offer)return await prepare();
      handoffModal('<h3>Review campaign history together?</h3><p>Prepare a concise campaign patch with AI, then review decisions, rewards and loose threads while the group is here, or return to Pilot Mode → Campaign handoff before the next adventure.</p>'+
        '<p>For a one-shot, you can skip this. Nothing is sent to AdventureForge automatically.</p>'+
        '<div class="actions"><button class="btn primary" id="reviewHandoff">Review now</button><button class="btn" id="laterHandoff">Review later</button><button class="btn" id="skipHandoff">Skip</button></div>');
      $('reviewHandoff').onclick=()=>{if(current())prepare();};
      for(const [id,value] of [['laterHandoff','later'],['skipHandoff','skip']]){
        $(id).onclick=()=>{$('modalRoot').replaceChildren();remember(value);};
      }
      async function prepare(){
        if(!current())return;
        handoffModal('<h3>Preparing campaign handoff</h3><p id="handoffPreparing" role="status">AI is consolidating the final outcomes, rewards, relationships and unresolved hooks…</p><p>Preparation continues if you close this dialog. Reopen Campaign handoff to see the draft.</p><div class="actions"><button class="btn" data-close>Close</button></div>');
        const pending=$('handoffPreparing');
        try{
          const draft=await preparedCampaignHandoff(s.save.id,wrapId,playerId);
          if(current()&&$('handoffPreparing')===pending)review(draft);
        }catch(error){
          if(!current()||$('handoffPreparing')!==pending)return;
          handoffModal('<h3>Campaign handoff</h3><p id="handoffError" role="status"></p><div class="actions"><button class="btn" data-close>Close</button><button class="btn primary" id="retryHandoff">Retry</button></div>');
          $('handoffError').textContent=error.message||'Campaign handoff preparation failed.';
          $('retryHandoff').onclick=prepare;
        }
      }
      function review(draft){
        const records=state.save.adventureRecords;
        const warning=records.pending||records.failed?'<p>Some records are pending or failed. Check for missing outcomes before exporting.</p>':'';
        handoffModal('<h3>Campaign handoff</h3><p>Review the AI-consolidated draft. Confirm outcomes, rewards, relationships, unresolved hooks and where the party ended. Edit or remove entries as needed. Hooks may include unpublished cartridge material.</p>'+
          warning+'<div id="handoffReview"></div><p>In AdventureForge, open the campaign editor, choose Session patch, paste the downloaded JSON and select Review patch.</p>'+
          '<div class="actions"><button class="btn" data-close>Close</button><button class="btn primary" id="handoffDownload">Mark reviewed and download</button></div><p id="handoffResult" role="status"></p>','wide');
        const root=$('handoffReview');
        const field=(parent,obj,key,label,rows=2,required=false)=>{
          const wrap=document.createElement('label'),input=document.createElement('textarea');
          wrap.textContent=label;
          input.rows=rows;
          input.value=obj[key]||'';
          input.required=required;
          input.oninput=()=>{
            obj[key]=input.value.trim();
            input.setCustomValidity(required&&!obj[key]?'Enter a value or remove this entry.':'');
          };
          wrap.append(input);
          parent.append(wrap);
        };
        field(root,draft,'adventure','Adventure',1,true);
        field(root,draft.log,'date','Wrap-up date',1);
        field(root,draft,'region','Final region (optional)',1);
        field(root,draft.log,'endedAt','Final location (leave blank to keep the campaign location)');
        field(root,draft.log,'summary','Wrap-up and rewards',9);
        field(root,draft.log,'whoDidWhat','Decisions, objectives and other outcomes',3);
        const groups={
          worldFacts:['Facts and outcomes',{fact:'Fact'}],
          recurringNPCs:['NPCs',{name:'Name',notes:'Relationships and status'}],
          holdings:['Holdings',{what:'Item',detail:'Details'}],
          openThreads:['Unresolved hooks',{summary:'Hook',stakes:'Possible lead'}]
        };
        for(const [section,[heading,labels]] of Object.entries(groups)){
          const title=document.createElement('h4');
          title.textContent=heading;
          root.append(title);
          const add=document.createElement('button');
          add.className='btn small';
          add.textContent='Add '+Object.values(labels)[0].toLowerCase();
          root.append(add);
          const renderRow=change=>{
            const row=document.createElement('div'),remove=document.createElement('button');
            for(const [key,label] of Object.entries(labels)){
              field(row,change.entry,key,label,2,key===Object.keys(labels)[0]);
            }
            remove.className='btn small';
            remove.textContent='Remove';
            remove.onclick=()=>{
              draft.changes=draft.changes.filter(c=>c!==change);
              row.remove();
            };
            row.append(remove);
            add.before(row);
          };
          draft.changes.filter(c=>c.section===section).forEach(renderRow);
          add.onclick=()=>{
            const change={op:'add',section,entry:{}};
            draft.changes.push(change);
            renderRow(change);
            add.previousElementSibling.querySelector('textarea').focus();
          };
        }
        $('handoffDownload').onclick=()=>{
          if(!current())return notify(new Error('Reopen the handoff in Pilot Mode for this save.'));
          for(const input of root.querySelectorAll('textarea'))if(!input.reportValidity())return;
          const link=document.createElement('a');
          link.href=URL.createObjectURL(new Blob([JSON.stringify(draft,null,2)],{type:'application/json'}));
          link.download=(draft.adventure.replace(/[^a-z0-9]+/gi,'-')||'adventure')+'-campaign-patch.json';
          link.click();
          setTimeout(()=>URL.revokeObjectURL(link.href),30000);
          remember('reviewed');
          $('handoffResult').textContent='Reviewed. Keep the downloaded file with your edits. Apply it and save in AdventureForge to update campaign history.';
        };
      }
    }catch(error){notify(error);}
  };
  $('wrapUpAdventure').onclick=wrapUpAdventure;
  $('adventureGoal').onclick=toggleAdventureGoal;
  $('endChapter').onclick=()=>{
    const s=state.save,open=s?.chapters?.at(-1);if(!open||!state.pilot||!state.identity)return;
    modal(`<h3>End ${esc(chapterName(open))}?</h3><p>Everything up to the latest AI-DM narration becomes this chapter's recap in the Journal, and the recap replaces that chat in the AI-DM's context. Messages sent since then start the next chapter.</p><label>Next chapter title <span class="muted">(optional)</span><input id="nextChapterTitle" maxlength="80" placeholder="Chapter ${open.number+1}"></label><div class="actions"><button class="btn" data-close>Cancel</button><button class="btn primary" id="confirmEndChapter">End chapter</button></div>`);
    $('confirmEndChapter').onclick=async()=>{if(await endChapter(open.number,$('nextChapterTitle').value.trim(),'pilot'))$('modalRoot').replaceChildren();};
  };
  setInterval(()=>{notesSession()?.resume();sharedNotesDialog?.refresh();journalDialog?.refresh();},3000);
  const openModuleViewer=async()=>{
    if(!state.pilot){
      modal('<h3>Module Viewer</h3><p>Enable Pilot Mode to read the adventure module, which may contain spoilers.</p><div class="actions"><button class="btn" data-close>Close</button></div>');
      return;
    }
    if(!state.save||!state.identity)return notify(Error('Choose a player first.'));
    const saveId=state.save.save.id;
    modal('<div id="moduleViewerLoading"><h3>Module Reader</h3><p>Loading this adventure’s cartridge…</p><div class="actions"><button class="btn" data-close>Close</button></div></div>');
    let result;
    try{result=await request(`saves/${saveId}/artifacts?playerId=${encodeURIComponent(state.identity)}&pilot=true`);}
    catch(error){
      let message=error.message;
      if(message==='Save not found'){
        try{
          await request(`saves/${saveId}`);
          message='The web page has newer code than the running TableForge server. Restart server.py on the host, then reload this page.';
        }catch{/* The save itself is unavailable; keep the original error. */}
      }
      if(state.save?.save.id===saveId&&state.pilot)modal(`<div id="moduleViewerMessage"><h3>Module Reader</h3><p class="binding-issue">${esc(message)}</p><div class="actions"><button class="btn" data-close>Close</button></div></div>`);
      return;
    }
    if(state.save?.save.id!==saveId||!state.pilot)return;
    const runData=result.artifacts['run-data.json']?.text;
    const moduleText=result.artifacts['module.md']?.text;
    if(runData===null||runData===undefined){
      modal('<div id="moduleViewerMessage"><h3>Module Reader</h3><p class="binding-issue">This cartridge has no bound run-data.json. Correct the cartridge binding in New Adventure to use the Module Reader.</p><div class="actions"><button class="btn" data-close>Close</button></div></div>');
      return;
    }
    $('modalRoot').replaceChildren();
    const frame=$('moduleViewer');
    const payload={type:'tableforge:load-module-reader',saveId,runData,module:moduleText};
    const send=()=>frame.contentWindow?.postMessage(payload,window.location.origin);
    frame.onload=()=>{frame.dataset.ready='true';send();};
    showTool('showModuleViewer');
    if(frame.dataset.ready==='true')send();
  };
  // Pilot hands a cartridge .monster file to StatblockForge. The monster travels in the URL fragment,
  // which the browser never sends to a server, so this works from a LAN host without CORS.
  const STATBLOCK_FORGE_URL='/tools/statblockforge/dnd-statblock.html';
  const openMonsters=async()=>{
    if(!state.pilot){
      modal('<h3>Monsters</h3><p>Enable Pilot Mode to open cartridge monsters, which may contain spoilers.</p><div class="actions"><button class="btn" data-close>Close</button></div>');
      return;
    }
    if(!state.save||!state.identity)return notify(Error('Choose a player first.'));
    const saveId=state.save.save.id;
    modal('<div id="monstersDialog"><h3>Monsters</h3><p id="monstersStatus" class="muted">Loading this adventure’s monsters…</p><div class="actions"><button class="btn" data-close>Close</button></div></div>');
    let monsters;
    try{({monsters}=await request(`saves/${saveId}/monsters?playerId=${encodeURIComponent(state.identity)}&pilot=true`));}
    catch(error){
      if($('monstersStatus'))$('monstersStatus').textContent=error.message;
      return;
    }
    const dialog=$('monstersDialog');
    if(state.save?.save.id!==saveId||!state.pilot||!dialog)return;
    if(!monsters.length){
      $('monstersStatus').textContent='This cartridge has no .monster files.';
      return;
    }
    $('monstersStatus').textContent='Click a monster to open its stat block in a new StatblockForge tab. StatblockForge saves the last monster opened as its browser default.';
    const list=document.createElement('div');
    list.className='monster-list';
    for(const monster of monsters){
      const link=document.createElement('a');
      link.className='btn monster-open';
      link.target='_blank';
      link.rel='noopener noreferrer';
      link.href=`${STATBLOCK_FORGE_URL}#monster=${encodeURIComponent(JSON.stringify(JSON.parse(monster.text)))}`;
      link.textContent=monster.name;
      link.title=monster.path;
      link.onclick=event=>{
        if(event.defaultPrevented||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
        event.preventDefault();
        window.open(link.href,'_blank','noopener,noreferrer');
        dialog.querySelector('[data-close]').click();
      };
      list.append(link);
    }
    $('monstersStatus').after(list);
  };
  // Tools → Map always shows the map view; Chat returns to it.
  function openMapView(){
    if($('mainChat').classList.contains('showing-tool'))showTool(null);
    if(!layoutUi.active)chooseView('map');
    sidebar.dismiss();
  }
  document.querySelectorAll('.ref-open').forEach(b=>b.onclick=()=>noteCategories[b.dataset.ref]?openNotes(b.dataset.ref):b.dataset.ref==='map'?openMapView():b.dataset.ref==='module'?openModuleViewer():modal(`<h3>${esc(b.textContent)}</h3><p>Player-safe reference entries will appear here after discovery tracking is built.</p><div class="actions"><button class="btn" data-close>Close</button></div>`));
  // The embedded Travel tool can send its rolled log here. The itinerary becomes shared AI-DM
  // context (Pilot only), so only the Travel frame's own origin and window are trusted.
  const TRAVEL_ORIGIN='https://adventure-forge.pages.dev';
  window.addEventListener('message',event=>{
    const frame=$('travelViewer');
    const data=event.data;
    if(!frame||event.origin!==TRAVEL_ORIGIN||event.source!==frame.contentWindow)return;
    if(!data||data.type!=='adventureforge:travel-log'||typeof data.text!=='string'||!data.text.trim())return;
    if(!state.pilot||!state.save||!state.identity){
      modal('<h3>Send to table</h3><p>Enable Pilot Mode and choose a player to send a travel itinerary to the AI-DM.</p><div class="actions"><button class="btn" data-close>Close</button></div>');
      return;
    }
    const text=data.text.trim();
    const replacing=travelPlanActive(state.save);
    modal(`<div id="travelSendDialog"><h3>Send travel itinerary to the AI-DM?</h3><p>${replacing?'This replaces the current travel itinerary. ':''}The AI-DM will play the road night by night, ask the table to roll any checks, and arrive with the consequences. Players will not see the itinerary.</p><pre class="travel-preview">${esc(text)}</pre><p id="travelSendStatus" role="status"></p><div class="actions"><button class="btn" data-close>Cancel</button><button class="btn good" id="travelSendConfirm">Send to AI-DM</button></div></div>`);
    $('travelSendConfirm').onclick=async()=>{
      $('travelSendConfirm').disabled=true;
      $('travelSendStatus').textContent='Sending…';
      try{
        state.save=await request(`saves/${state.save.save.id}/travel-plan`,{playerId:state.identity,pilot:true,text});
        $('modalRoot').replaceChildren();
        render();
        showTool(null);
      }catch(error){$('travelSendConfirm').disabled=false;$('travelSendStatus').textContent=error.message;}
    };
  });
  const toolFrames=[
    {id:'castViewer',url:()=>{
      const params=new URLSearchParams({saveId:state.save?.save.id||'',playerId:state.identity||''});
      return `/cast-viewer/index.html?${params}`;
    },button:'showCastViewer'},
    {id:'sceneViewer',url:()=>{
      const params=new URLSearchParams({saveId:state.save?.save.id||'',playerId:state.identity||''});
      return `/scene-viewer/index.html?${params}`;
    },button:'showSceneViewer'},
    {id:'musicViewer',url:()=>{
      const params=new URLSearchParams({saveId:state.save.save.id,playerId:state.identity});
      return `/adventureforge-music/index.html?${params}`;
    },button:'showMusicViewer'},
    {id:'moduleViewer',url:'/adventureforge-reader/index.html',button:'showModuleViewer'},
    {id:'travelViewer',url:'https://adventure-forge.pages.dev/travel',button:'showTravelViewer',public:true}
  ];
  const showTool=buttonId=>{
    const open=toolFrames.find(tool=>tool.button===buttonId)||null;
    if(open&&!open.public&&(!state.pilot||!state.save||!state.identity)){
      if(!state.pilot){
        modal(`<h3>${esc($(open.id).title)}</h3><p>Enable Pilot Mode to inspect cartridge content, which may contain adventure spoilers.</p><div class="actions"><button class="btn" data-close>Close</button></div>`);
      }
      else notify(Error('Choose a player first.'));
      return;
    }
    $('mainChat').classList.toggle('showing-tool',!!open);
    $('showTable').classList.toggle('active',!open);
    for(const tool of toolFrames){
      const on=tool===open;
      $(tool.id).classList.toggle('hidden',!on);
      $(tool.button).classList.toggle('active',on);
      if(on){const url=typeof tool.url==='function'?tool.url():tool.url;if($(tool.id).getAttribute('src')!==url)$(tool.id).src=url;}
    }
    if(layoutUi.active)feedAnchor.prepare();
    applyLayout();
  };
  $('showTable').onclick=()=>{showTool(null);if(layoutUi.held?.view==='map')chooseView('chat');sidebar.dismiss();};
  $('clearTravelPlan').onclick=async()=>{
    if(!state.pilot||!state.save||!state.identity)return;
    try{state.save=await request(`saves/${state.save.save.id}/travel-plan`,{playerId:state.identity,pilot:true,clear:true});render();}
    catch(error){notify(error);}
  };
  for(const tool of toolFrames.filter(tool=>tool.button!=='showModuleViewer')) $(tool.button).onclick=()=>showTool(tool.button);
  $('showModuleViewer').onclick=openModuleViewer;
  $('showMonsters').onclick=openMonsters;
  const applySearch=()=>{const q=$('messageSearch').value.trim().toLowerCase();let hits=0;document.querySelectorAll('#feedInner .message').forEach(el=>{const found=!!q&&el.dataset.searchText.includes(q);hits+=Number(found);el.classList.toggle('search-dim',!!q&&!found);el.classList.toggle('search-match',found);});$('searchCount').textContent=q?hits:'';};
  $('messageSearch').oninput=applySearch;
  $('messageSearch').onkeydown=e=>{if(e.key==='Escape'){$('messageSearch').value='';applySearch();}if(e.key==='Enter')document.querySelector('.search-match')?.scrollIntoView({block:'center'});};
  // Typing dots cycle . .. ... together wherever they appear.
  setInterval(()=>{dotCount=dotCount%3+1;document.querySelectorAll('.typing-dots').forEach(el=>el.textContent='.'.repeat(dotCount));},450);
  // Reconcile saved state independently of the optional narration stream.
  let refreshingTable=false, refreshRequested=false;
  const refreshTable=async(urgent=false)=>{
    if(refreshingTable){ if(urgent)refreshRequested=true; return; }
    // A background tab keeps checking when it announces replies or narrates for the table.
    if((document.hidden&&!aiNotificationsEnabled()&&!speakingHere())||!state.save||!$('play').classList.contains('active'))return;
    const previous=state.save,saveId=previous.save.id,reactionsSeen=reactionUi.settled;
    refreshingTable=true;
    try{
      const next=await request('saves/'+saveId);
      if(state.save?.save.id!==saveId)return;
      if(state.save!==previous&&next.save.updated_at<state.save.save.updated_at)return;
      // A reply that started before this browser's own reaction was saved is already out of date.
      if(reactionUi.settled!==reactionsSeen)next.reactions=state.save.reactions;
      const reactionsChanged=JSON.stringify(next.reactions)!==JSON.stringify(state.save.reactions);
      if(next.save.updated_at!==state.save.save.updated_at){state.save=next;render();}
      else if(reactionsChanged){state.save.reactions=next.reactions;state.save.activity=next.activity;render();}
      else if(next.sceneImageGenerating!==state.save.sceneImageGenerating||JSON.stringify(next.activity)!==JSON.stringify(state.save.activity)){
        state.save.sceneImageGenerating=next.sceneImageGenerating;state.save.activity=next.activity;render();
      }
      syncCombatDialog();
    }catch(error){
      if(error.code==='save_unavailable'&&state.save?.save.id===saveId){
        await leaveUnavailableSave();notify(Error('This playthrough was deleted or is no longer available.'));
      }else console.error(error);
    }
    finally{
      refreshingTable=false;
      if(refreshRequested){refreshRequested=false;refreshTable();}
    }
  };
  setInterval(refreshTable,2500);
})();
