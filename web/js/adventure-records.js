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
  const lootTitle=item=>item.identifiedName?
    `${item.identifiedName}${item.number==null?'':` (item ${item.number})`}`:item.details[0]?.text||'Item';
  const lootGroups=['Magic to identify','Identified','Other loot','Declined or no longer held'];
  const lootRows=(tracked,entries)=>[
    ...tracked.map(item=>{
      const departed=['Consumed','Gone','Left behind'].includes(item.status);
      // Use the explicit published handling reveal.
      const pending=item.status==='Handled'&&!item.identifiedName&&item.details.some(detail=>
        detail.text.endsWith('. It feels magical.')||detail.text.includes('. It feels magical. Cast Identify'));
      return {key:`item:${item.id}`,name:lootTitle(item),status:item.status,holder:'',item,
        group:departed?3:pending?0:item.identifiedName?1:2,
        search:item.details.map(detail=>detail.text).join(' ')};
    }),
    ...entries.filter(entry=>entry.category==='loot').map(entry=>{
      const {status='',holder='',location='',details='',quantity=''}=entry.fields;
      return {key:`record:${entry.id}`,name:title(entry),status,holder,entry,
        group:['declined','given away','sold','used','lost'].includes(status)?3:2,
        search:`${location} ${details} ${quantity}`};
    }),
  ];
  // A Pilot's location correction cites its own message; narration sources list only the AI-DM's records.
  const correctionMeta=(detail,esc)=>{
    const {correction}=detail,who=correction.playerName||correction.character||'a player';
    return `<div class="muted note-meta loot-correction-meta">Corrected by ${esc(who)}${correction.character&&correction.playerName?
      ` (${esc(correction.character)})`:''}${detail.messageId?` · <button class="btn small" type="button" data-source="message-${esc(detail.messageId)}">View cited message</button>`:''}</div>`;
  };
  const renderLootItem=(item,esc,{pilot=false}={})=>{
    const details=item.identifiedName?item.details:item.details.slice(1);
    const sources=[...new Set(item.details.filter(detail=>!detail.correction).map(detail=>detail.messageId).filter(Boolean))];
    return `<article class="note-card adventure-record" data-loot-item="${esc(item.id??'')}">
      <div class="row"><strong>${esc(lootTitle(item))}</strong>${pilot&&item.status!=='Consumed'?`<span class="note-actions">
        <button class="btn small" type="button" data-loot-correct>Correct location</button></span>`:''}</div>
      <p class="record-status">${esc(item.status)}</p>
      ${details.map(detail=>`<p class="record-details">${esc(detail.text)}</p>${detail.correction?correctionMeta(detail,esc):''}`).join('')}
      ${sources.length?`<details class="record-sources"><summary>Sources (${sources.length})</summary><ul>${sources.map((id,index)=>
        `<li><button class="btn small" type="button" data-source="message-${esc(id)}">${sources.length===1?'View narration':`Narration ${index+1}`}</button></li>`).join('')}</ul></details>`:''}
    </article>`;
  };
  // Only where the item is can be corrected: carried, or left in one of the adventure's areas.
  const correctionForm=(item,areas,messages,esc)=>`<form class="note-form record-editor loot-correction" data-loot-correction="${esc(item.id)}">
    <h4>Correct location</h4>
    <p class="muted">Adds a correction to this item's record. Earlier records stay; a mistake is fixed with another correction.</p>
    <label>Location<select name="place" required><option value="">Choose…</option><option value="carried">Carried by the party</option>
      ${areas.map(area=>`<option value="${esc(area.value)}">Left in ${esc(area.label)}</option>`).join('')}</select></label>
    ${areas.length?'':'<p class="muted">Areas appear once Review Context has loaded the cartridge.</p>'}
    <label>Supporting message<select name="source" required><option value="">Choose the message that shows it…</option>
      ${messages.map(message=>`<option value="${esc(message.id)}">${esc(`${message.name||'Message'}: ${String(message.body||'').replace(/\s+/g,' ').slice(0,90)}`)}</option>`).join('')}</select></label>
    <p class="record-error" role="alert"></p>
    <div class="actions"><button class="btn" type="button" data-loot-correction-cancel>Cancel</button>
    <button class="btn primary" type="submit">Save correction</button></div></form>`;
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
    renderNote,bindNotes,lootBrowser,onLootOpen,canPilot=()=>false,areas=()=>[],correctLoot})=>{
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
      if(lootBrowser)panel.querySelector(`[data-record-editor-for="${entry.category}"]`).append(editor);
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

    const bindRecords=container=>{
      const selected=button=>getEntry(button.closest('[data-record]').dataset.record);
      container.querySelectorAll('[data-record-edit]').forEach(button=>button.onclick=()=>{
        const entry=selected(button);
        if(entry&&!busy&&(!active||confirmAction('Discard the unsaved correction?')))openEditor(entry);
      });
      container.querySelectorAll('[data-record-remove]').forEach(button=>button.onclick=async()=>{
        const entry=selected(button);
        if(!entry||busy||!confirmAction(`Remove “${title(entry)}” from the shared record?`))return;
        try{
          if(await execute({action:'remove',entryId:entry.id,revision:entry.revision})){
            if(active?.entry.id===entry.id)closeEditor();
            refresh();
          }
        }catch(error){notify(error);}
      });
      container.querySelectorAll('[data-source]').forEach(button=>button.onclick=()=>{
        if(!active||confirmAction('Discard the unsaved correction?'))viewSource(button.dataset.source);
      });
    };

    let browseLoot;
    if(lootBrowser){
      const search=lootBrowser.querySelector('input[type="search"]');
      const holder=lootBrowser.querySelector('select');
      const list=lootBrowser.querySelector('[data-loot-list]');
      const detail=lootBrowser.querySelector('[data-loot-detail]');
      const overview=panel.querySelector('[data-loot-overview]');
      let rows=[],selected='',detailMarkup='',correcting=null;
      const renderList=()=>{
        const terms=normalize(search.value).split(' ');
        const filtered=rows.filter(row=>(!holder.value||row.holder===holder.value)&&
          terms.every(term=>normalize(`${row.name} ${row.status} ${row.holder} ${row.search}`).includes(term)));
        list.innerHTML=lootGroups.map((label,index)=>{
          const group=filtered.filter(row=>row.group===index);
          return group.length?`<section><h3>${label} <span>(${group.length})</span></h3>
            ${group.map(row=>`<button class="journal-loot-row" type="button" data-loot-pick="${esc(row.key)}" aria-pressed="${row.key===selected}">
              <strong>${esc(row.name)}</strong><span>${esc([index===0?'Feels magical':row.status,row.holder].filter(Boolean).join(' · '))}</span></button>`).join('')}</section>`:'';
        }).join('')||(rows.length?'<p>No items match these filters.</p><button class="btn small" type="button" data-loot-clear>Clear filters</button>':`<p>${empty.loot}</p>`);
      };
      const recentMessages=()=>(save()?.messages||[]).filter(message=>message.body).slice(-40).reverse();
      const closeCorrection=()=>{correcting?.remove();correcting=null;};
      const openCorrection=item=>{
        closeCorrection();
        detail.insertAdjacentHTML('beforeend',correctionForm(item,areas().filter(area=>area.value!=null),recentMessages(),esc));
        const form=correcting=detail.querySelector('[data-loot-correction]');
        const errorText=form.querySelector('.record-error'),submit=form.querySelector('[type="submit"]');
        form.querySelector('[data-loot-correction-cancel]').onclick=closeCorrection;
        form.onsubmit=async event=>{
          event.preventDefault();
          const place=form.elements.namedItem('place').value,source=Number(form.elements.namedItem('source').value);
          if(!place||!source){errorText.textContent='Choose a location and the message that supports it.';return;}
          if(busy)return;
          busy=true;submit.disabled=true;
          try{
            await correctLoot({itemId:item.id,place:place==='carried'?place:Number(place),sourceMessageId:source,revision:item.revision});
            closeCorrection();refresh();
          }catch(error){
            if(!form.isConnected)return;
            // A stale record is reviewed again before anything is corrected.
            if(error.code==='loot_correction_conflict'){closeCorrection();notify(error);return;}
            errorText.textContent=error.message;
            submit.disabled=false;
          }finally{busy=false;}
        };
        form.elements.namedItem('place').focus();
      };
      const renderDetail=()=>{
        const row=rows.find(row=>row.key===selected);
        const pilot=!!(canPilot()&&correctLoot);
        const markup=row?(row.item?renderLootItem(row.item,esc,{pilot}):renderEntry(row.entry)):
          `<p>${selected?'This item is no longer in Loot.':'Select an item to see its details and sources.'}</p>`;
        if(correcting&&(!pilot||correcting.dataset.lootCorrection!==row?.item?.id))closeCorrection();
        if(detailMarkup!==markup){
          detailMarkup=markup;
          // An open correction form keeps its choices when the record around it refreshes.
          const form=correcting;
          detail.innerHTML=markup;
          if(form)detail.append(form);
          bindRecords(detail);
          detail.querySelector('[data-loot-correct]')?.addEventListener('click',()=>{
            if(!busy&&row?.item)openCorrection(row.item);
          });
        }
      };
      const clearFilters=()=>{search.value='';holder.value='';renderList();};
      const pick=(key,fromOverview=false)=>{
        if(busy)return;
        if(key!==selected&&active?.entry.category==='loot'){
          if(!confirmAction('Discard the unsaved correction?'))return;
          closeEditor();
        }
        if(key!==selected)closeCorrection();
        selected=key;
        if(fromOverview){clearFilters();onLootOpen();}
        lootBrowser.classList.add('show-loot-detail');
        renderList();
        renderDetail();
        detail.focus();
      };
      search.oninput=renderList;
      holder.onchange=renderList;
      list.onclick=event=>{
        const button=event.target.closest('[data-loot-pick],[data-loot-clear]');
        if(!button)return;
        if(button.hasAttribute('data-loot-clear')){clearFilters();search.focus();}
        else pick(button.dataset.lootPick);
      };
      overview.onclick=event=>{
        const button=event.target.closest('[data-loot-pick]');
        if(button)pick(button.dataset.lootPick,true);
      };
      lootBrowser.querySelector('[data-loot-back]').onclick=()=>{
        lootBrowser.classList.remove('show-loot-detail');
        const button=[...list.querySelectorAll('[data-loot-pick]')].find(row=>row.dataset.lootPick===selected);
        (button||search).focus();
      };
      browseLoot=(tracked,all)=>{
        rows=lootRows(tracked,all);
        const holders=[...new Set(rows.map(row=>row.holder).filter(Boolean))].sort((a,b)=>a.localeCompare(b));
        const previous=holder.value;
        holder.innerHTML='<option value="">All items</option>'+holders.map(name=>`<option>${esc(name)}</option>`).join('');
        if(holders.includes(previous))holder.value=previous;
        holder.closest('label').hidden=!holders.length;
        const pending=rows.filter(row=>row.group===0);
        overview.hidden=!pending.length;
        overview.innerHTML=pending.length?`<h3>Magic items to identify</h3>${pending.map(row=>
          `<button class="journal-loot-row" type="button" data-loot-pick="${esc(row.key)}"><strong>${esc(row.name)}</strong><span>View</span></button>`).join('')}`:'';
        renderList();
        renderDetail();
      };
    }

    const refresh=(notes=lastNotes)=>{
      if(!panel.isConnected)return new Set();
      lastNotes=notes;
      const recordState=save()?.adventureRecords;
      const all=entries();
      const loot=save()?.lootJournal||[];
      const matches=noteMatches(all,notes);
      const categories=Object.keys(empty).filter(category=>panel.querySelector(`[data-record-category="${category}"]`));
      const key=JSON.stringify([all,loot,notes,canEdit(),canPilot(),areas(),(save()?.messages||[]).length]);
      if(key!==listKey){
        listKey=key;
        for(const category of categories){
          const list=panel.querySelector(`[data-record-category="${category}"]`);
          const tracked=category==='loot'?loot.map(item=>renderLootItem(item,esc)):[];
          const records=all.filter(entry=>entry.category===category).map(entry=>renderEntry(entry,matches.get(entry.id)));
          list.innerHTML=[...tracked,...records].join('')||`<p class="muted">${esc(empty[category])}</p>`;
        }
        browseLoot?.(loot,all);
        for(const category of categories)bindRecords(panel.querySelector(`[data-record-category="${category}"]`));
        bindNotes?.(panel);
      }
      if(progress){
        const {pending=0,failed=0,historyTotal=0,historyDone=0}=recordState||{};
        const nextProgress=JSON.stringify([pending,failed,historyTotal,historyDone,canEdit(),canScan()]);
        if(nextProgress!==progressKey){
          progressKey=nextProgress;
          const status=[
            pending?'Updating adventure records.':'',
            historyTotal?`Earlier play scanned · ${historyDone} of ${historyTotal} sources.`:'',
            failed?'Some sources could not be recorded.':'',
          ].filter(Boolean).join(' ');
          progress.innerHTML=`<div class="record-progress-text" role="status">${status}</div>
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

  return {mount,noteMatches,renderLootItem,lootRows,correctionForm};
});
