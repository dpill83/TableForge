((root,factory)=>{
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;
  else root.TableForgeAdventureRecords=api;
})(globalThis,()=>{
  const fields={
    loot:{title:['Item or reward',120],status:['Status',30],quantity:['Quantity',80],holder:['Last confirmed holder',120],location:['Location',120],details:['Details',600]},
    npc:{title:['Name',120],aliases:['Aliases',240],location:['Last known location',120],details:['Known to the party',600]},
    encounter:{title:['Encounter',120],location:['Location',120],outcome:['Outcome',240],details:['Details',600]},
    location:{title:['Name',120],aliases:['Also called',240],details:['Known to the party',600]},
  };
  const lootStatuses=['offered','found','received','declined','given away','sold','used','lost'];
  const empty={loot:'Loot will appear here when it comes up in play.',npc:'NPCs the party meets will appear here.',encounter:'Encounters will appear here as the party faces them.',location:'Places the party visits will appear here.'};
  const normalize=text=>String(text??'').trim().toLowerCase().replace(/\s+/g,' ');
  const title=entry=>entry.fields.title||'Combat encounter';
  const renderLootItem=(item,esc)=>{
    const [sighting,...updates]=item.details;
    const number=item.number==null?'':` (item ${item.number})`;
    const heading=item.identifiedName?`${item.identifiedName}${number}`:sighting.text;
    const details=item.identifiedName?item.details:updates;
    const sources=[...new Set(item.details.map(detail=>detail.messageId).filter(Boolean))];
    return `<article class="note-card adventure-record">
      <strong>${esc(heading)}</strong><p class="record-status">${esc(item.status)}</p>
      ${details.map(detail=>`<p class="record-details">${esc(detail.text)}</p>`).join('')}
      ${sources.length?`<details class="record-sources"><summary>Sources (${sources.length})</summary><ul>${sources.map((id,index)=>
        `<li><button class="btn small" type="button" data-source="message-${esc(id)}">${sources.length===1?'View narration':`Narration ${index+1}`}</button></li>`).join('')}</ul></details>`:''}
    </article>`;
  };
  const recordLabel=source=>{
    const kind=source.kind==='combat_outcome'?'Combat report':source.kind==='combat_correction'?'Combat correction':'Narration';
    const date=new Date(source.createdAt);
    return Number.isNaN(date.getTime())?kind:`${kind} · ${date.toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})}`;
  };
  const noteMatches=(entries,notes)=>{
    const matches=new Map(),multiple=new Set();
    for(const note of notes){
      const name=normalize(note.title);
      // A note links to a record of its own kind; notes saved before categories existed are NPC notes.
      const known=entries.filter(entry=>entry.category===(note.category||'npc')&&
        [entry.fields.title,...(entry.fields.aliases||'').split(',')].some(alias=>normalize(alias)===name));
      if(name&&known.length===1&&notes.filter(row=>normalize(row.title)===name).length===1){
        const id=known[0].id;
        if(matches.has(id))multiple.add(id);
        matches.set(id,note);
      }
    }
    for(const id of multiple)matches.delete(id);
    return matches;
  };

  const mount=({panel,editor,progress,save,canEdit,canScan,send,viewSource,notify,esc,confirmAction,
    renderNote,bindNotes})=>{
    let active=null,listKey='',progressKey='',busy=false;
    let lastNotes=[];
    const entries=()=>save()?.adventureRecords?.entries||[];
    const getEntry=id=>entries().find(entry=>entry.id===id);
    const fieldText=(entry,key)=>entry.fields[key]||'';
    const renderEntry=(entry,note)=>{
      const {fields:values}=entry;
      const report=entry.sources.some(source=>source.kind==='combat_outcome'||source.kind==='combat_correction');
      const status=entry.category==='loot'?values.status:
        entry.category==='encounter'?(values.outcome||(entry.id.startsWith('combat-')?(report?'Outcome reported':'Combat started'):'')):'';
      const metadata=Object.entries(fields[entry.category]).filter(([key])=>
        !['title','status','details','outcome'].includes(key)&&values[key]);
      const editorName=save()?.players.find(player=>player.id===entry.editedBy)?.character;
      return `<article class="note-card adventure-record" data-record="${esc(entry.id)}">
        <div class="row"><strong>${esc(title(entry))}</strong>${canEdit()?`<span class="note-actions">
          <button class="btn small" type="button" data-record-edit>Correct</button>
          <button class="btn small warn" type="button" data-record-remove>Remove</button></span>`:''}</div>
        ${status?`<p class="record-status">${esc(status)}</p>`:''}
        ${metadata.length?`<dl class="record-fields">${metadata.map(([key,[label]])=>`<div><dt>${esc(label)}</dt><dd>${esc(values[key])}</dd></div>`).join('')}</dl>`:''}
        ${values.details?`<p class="record-details">${esc(values.details)}</p>`:''}
        ${entry.editedBy?`<div class="muted note-meta">Corrected by ${esc(editorName||'a player')}</div>`:''}
        ${entry.sources.length?`<details class="record-sources"><summary>Sources (${entry.sources.length})</summary><ul>${entry.sources.map(source=>
          `<li><button class="btn small" type="button" data-source="${esc(source.type)}-${esc(source.id)}">${esc(recordLabel(source))}</button></li>`).join('')}</ul></details>`:''}
        ${note?`<div class="record-player-note"><h5>Player note</h5>${renderNote(note,false)}</div>`:''}
        </article>`;
    };

    const execute=async body=>{
      if(busy)return false;
      busy=true;
      try{await send(body);return true;}
      finally{busy=false;}
    };
    const closeEditor=()=>{active=null;editor.replaceChildren();};
    const openEditor=entry=>{
      const labels=fields[entry.category];
      active={entry,base:{...entry.fields},revision:entry.revision};
      editor.innerHTML=`<form class="note-form record-editor"><h4>Correct ${esc(title(entry))}</h4>
        ${Object.entries(labels).map(([key,[label,max]])=>`<label>${esc(label)}${key==='status'?
          `<select name="${key}"><option value="">Unknown</option>${lootStatuses.map(status=>`<option>${esc(status)}</option>`).join('')}</select>`:
          key==='details'?`<textarea name="${key}" rows="3" maxlength="${max}"></textarea>`:
          `<input name="${key}" maxlength="${max}" ${key==='title'?'required':''}>`}</label>`).join('')}
        <p class="record-error" role="alert"></p><div class="record-latest" hidden></div>
        <div class="actions"><button class="btn" type="button" data-record-cancel>Cancel</button>
        <button class="btn" type="button" data-record-rebase hidden>Review draft on latest version</button>
        <button class="btn primary" type="submit">Save correction</button></div></form>`;
      const form=editor.querySelector('form');
      for(const key of Object.keys(labels))form.elements.namedItem(key).value=fieldText(entry,key)||(key==='title'?title(entry):'');
      const changed=()=>Object.fromEntries(Object.keys(labels).map(key=>[key,form.elements.namedItem(key).value.trim()])
        .filter(([key,value])=>value!==(active.base[key]||(key==='title'?title(active.entry):''))));
      const saveButton=form.querySelector('[type="submit"]');
      const rebase=form.querySelector('[data-record-rebase]');
      const errorText=form.querySelector('.record-error');
      const latestDetails=form.querySelector('.record-latest');
      form.querySelector('[data-record-cancel]').onclick=closeEditor;
      rebase.onclick=()=>{
        const latest=getEntry(entry.id);
        if(!latest){errorText.textContent='This entry was removed. You can copy your draft before closing.';return;}
        const draft=changed();
        active={entry:latest,base:{...latest.fields},revision:latest.revision};
        for(const key of Object.keys(labels))form.elements.namedItem(key).value=draft[key]??(fieldText(latest,key)||(key==='title'?title(latest):''));
        rebase.hidden=true;latestDetails.hidden=true;saveButton.disabled=false;
        errorText.textContent='Review your draft before saving it against the latest version.';
      };
      form.onsubmit=async event=>{
        event.preventDefault();
        if(busy||!active)return;
        const changes=changed();
        if(!Object.keys(changes).length){closeEditor();return;}
        saveButton.disabled=true;
        try{
          if(await execute({action:'edit',entryId:entry.id,revision:active.revision,fields:changes})){closeEditor();refresh();}
        }catch(error){
          if(!form.isConnected)return;
          errorText.textContent=error.message;
          if(error.code==='adventure_record_conflict'){
            const latest=getEntry(entry.id);
            rebase.hidden=!latest;
            latestDetails.hidden=false;
            latestDetails.innerHTML=latest?`<p>Latest saved version</p><ul>${Object.entries(latest.fields).map(([key,value])=>
              `<li>${esc(labels[key]?.[0]||key)} · ${esc(value)}</li>`).join('')}</ul>`:'<p>This entry was removed. You can copy your draft before closing.</p>';
          }else saveButton.disabled=false;
        }
      };
      form.elements.namedItem('title').focus();
    };

    const refresh=(notes=lastNotes)=>{
      if(!panel.isConnected)return new Set();
      lastNotes=notes;
      const recordState=save()?.adventureRecords;
      const all=entries();
      const loot=save()?.lootJournal||[];
      const matches=noteMatches(all,notes);
      const categories=Object.keys(empty).filter(category=>panel.querySelector(`[data-record-category="${category}"]`));
      const key=JSON.stringify([all,loot,notes,canEdit()]);
      if(key!==listKey){
        listKey=key;
        for(const category of categories){
          const list=panel.querySelector(`[data-record-category="${category}"]`);
          const tracked=category==='loot'?loot.map(item=>renderLootItem(item,esc)):[];
          const records=all.filter(entry=>entry.category===category).map(entry=>renderEntry(entry,matches.get(entry.id)));
          list.innerHTML=[...tracked,...records].join('')||`<p class="muted">${esc(empty[category])}</p>`;
        }
        const selected=button=>getEntry(button.closest('[data-record]').dataset.record);
        panel.querySelectorAll('[data-record-edit]').forEach(button=>button.onclick=()=>{
          if(!busy&&(!active||confirmAction('Discard the unsaved correction?')))openEditor(selected(button));
        });
        panel.querySelectorAll('[data-record-remove]').forEach(button=>button.onclick=async()=>{
          const entry=selected(button);
          if(busy||!confirmAction(`Remove “${title(entry)}” from the shared record?`))return;
          try{
            if(await execute({action:'remove',entryId:entry.id,revision:entry.revision})){
              if(active?.entry.id===entry.id)closeEditor();
              refresh(notes);
            }
          }catch(error){notify(error);}
        });
        panel.querySelectorAll('[data-source]').forEach(button=>button.onclick=()=>{
          if(!active||confirmAction('Discard the unsaved correction?'))viewSource(button.dataset.source);
        });
        bindNotes?.(panel);
      }
      if(progress){
        const {pending=0,failed=0,historyTotal=0,historyDone=0}=recordState||{};
        const nextProgress=JSON.stringify([pending,failed,historyTotal,historyDone,canEdit(),canScan()]);
        if(nextProgress!==progressKey){
          progressKey=nextProgress;
          progress.innerHTML=`<div class="record-progress-text" role="status">${pending?'Updating adventure records. ':''}
            ${historyTotal?`Earlier play scanned · ${historyDone} of ${historyTotal} sources. `:''}
            ${failed?'Some sources could not be recorded.':''}</div>
            ${failed&&canEdit()?'<button class="btn small" type="button" data-record-retry>Retry records</button>':''}
            ${canScan()?'<button class="btn small" type="button" data-record-scan>Scan earlier play…</button>':''}`;
          const retry=progress.querySelector('[data-record-retry]');
          if(retry)retry.onclick=async()=>{try{await execute({action:'retry'});refresh(notes);}catch(error){notify(error);}};
          const scan=progress.querySelector('[data-record-scan]');
          if(scan)scan.onclick=async()=>{
            if(busy||!confirmAction('Scan earlier shared play for loot, NPCs, encounters, and locations? This uses your configured AI provider.'))return;
            try{await execute({action:'scan'});refresh(notes);}catch(error){notify(error);}
          };
        }
      }
      return new Set([...matches.values()].map(note=>note.id));
    };
    return {refresh};
  };

  return {mount,noteMatches,renderLootItem};
});
