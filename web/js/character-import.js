function TableForgeCharacterImport(root,player,saveId,request,esc){
  const path='saves/'+saveId+'/players/'+player.id+'/ddb';
  const call=(op,extra={})=>request(path,{op,playerId:player.id,...extra});
  let current=null,revision=null,selected=null,preview=null;
  const date=p=>p.exportedAt?new Date(p.exportedAt).toLocaleString():'Date unavailable';
  const summary=p=>{
    const s=p.stats,items=p.inventory,attuned=items.filter(x=>x.attuned);
    const list=rows=>rows.map(x=>esc(x.name)).join(', ')||'None';
    const stats=entries=>Object.entries(entries).map(([key,n])=>esc(key)+' '+(n>=0?'+':'')+n).join(', ')||'Unavailable';
    const classes=p.classes.map(c=>[c.name,c.level,c.subclass].filter(Boolean).join(' ')).join(' / ');
    return `<strong>${esc(p.name)}</strong> &middot; ${esc(p.species)} &middot; ${esc(classes)}
      <div class="hint">Exported ${esc(date(p))}</div>
      <details><summary>View character information</summary>
      <p>AC ${s.armorClass??'-'} &middot; Initiative ${s.initiative??'-'} &middot; Proficiency ${s.proficiencyBonus??'-'}</p>
      <p>Passive Perception ${s.passivePerception??'-'}, Investigation ${s.passiveInvestigation??'-'}, Insight ${s.passiveInsight??'-'}</p>
      ${Object.keys(s.abilityScores).length?'<p>'+Object.entries(s.abilityScores).map(([k,n])=>esc(k)+' '+n).join(', ')+'</p>':''}
      ${s.maxHitPoints!=null?'<p>Maximum HP '+s.maxHitPoints+'</p>':''}
      ${s.speeds?.length?'<p>Speed &middot; '+esc(s.speeds.join(', '))+'</p>':''}
      ${s.tools?.length?'<p>Tools &middot; '+esc(s.tools.join(', '))+'</p>':''}
      <p>Saves &middot; ${stats(s.savingThrows)}</p><p>Skills &middot; ${stats(s.skills)}</p>
      <p>Languages &middot; ${esc(s.languages?.join(', ')||'Unavailable')}</p>
      <p>Senses &middot; ${esc(s.senses?.join(', ')||'None listed')}</p>
      <p>Attuned &middot; ${list(attuned)}</p>
      <p>Item spells &middot; ${p.itemSpells.map(x=>esc(x.name)+(x.source?' ('+esc(x.source)+')':'')).join(', ')||'None'}</p>
      <p>Inventory (${items.length}) &middot; ${items.map(x=>esc(x.name)+' &times; '+x.quantity).join(', ')}</p>
      <p>Feats &middot; ${list(p.feats)}</p><p>Class features &middot; ${list(p.features)}</p></details>`;
  };
  function sharing(){
    const options=references().map((x,i)=>`<option value="${i}">${esc(x.label)}</option>`).join('');
    return `<details class="ddb-sharing"><summary>AI-DM sharing &middot; ${current.sharedStats||current.effects?'On':'Off'}</summary>
      <p class="hint">Shared information may appear in narration, public answers and Pilot context. Include only known, table-safe effects. Changes apply to future requests.</p>
      <label><input type="checkbox" data-stats ${current.sharedStats?'checked':''}> Share species, classes and calculated stats, including skills, languages and senses. Shared passive Perception overrides the cartridge score.</label>
      <label for="ddbEffects">Active effects and abilities</label>
      <p class="hint">Type a rule or copy one below and review it. Include the trigger, roll and consequences. Clear an effect when it ends. These notes survive updates for the same character.</p>
      <select aria-label="Copy an effect" data-copy><option value="">Copy from character...</option>${options}</select>
      <textarea id="ddbEffects" maxlength="4000" rows="6" placeholder="For example, when attempting a Short or Long Rest...">${esc(current.effects||'')}</textarea>
      <div role="status" data-feedback></div>
      <button class="btn small" data-share>Save AI-DM sharing</button></details>`;
  }
  function references(){
    return [
      ...current.inventory.filter(x=>x.equipped||x.attuned).map(x=>({...x,label:x.name+(x.attuned?' (attuned)':' (equipped)')})),
      ...current.itemSpells.map(x=>({...x,label:x.name+(x.source?' from '+x.source:'')})),
      ...[...current.feats,...current.features].map(x=>({...x,label:x.name}))
    ];
  }
  function bindSharing(){
    const effects=root.querySelector('#ddbEffects'),stats=root.querySelector('[data-stats]');
    const status=root.querySelector('[data-feedback]'),button=root.querySelector('[data-share]');
    root.querySelector('[data-copy]').onchange=e=>{
      if(!e.target.value)return;
      const item=references()[Number(e.target.value)];
      e.target.value='';
      // Decode formatting in an inert template. Never insert imported markup into the document.
      const template=document.createElement('template');
      template.innerHTML=item.description.replace(/<[^>]+>/g,' ');
      const text=template.content.textContent.replace(/\s+/g,' ').trim();
      const next=[effects.value.trim(),item.label+' - '+text].filter(Boolean).join('\n');
      if(next.length>4000){status.textContent='Too long. Type the relevant rule instead.';return;}
      effects.value=next;
      status.textContent='Review before sharing.';
    };
    button.onclick=async()=>{
      const controls=root.querySelectorAll('button,select,input,textarea');
      controls.forEach(x=>x.disabled=true);
      try{
        const data=await call('share',{revision,sharedStats:stats.checked,effects:effects.value});
        current=data.profile;
        revision=data.revision;
        render();
        root.querySelector('.ddb-sharing').open=true;
        root.querySelector('[data-feedback]').textContent='Sharing saved.';
      }catch(e){
        controls.forEach(x=>x.disabled=false);
        status.textContent=e.message;
      }
    };
  }
  function render(error=''){
    const warnings=[];
    if(preview){
      if(current&&current.characterId!==preview.characterId)warnings.push('This replaces a different D&D Beyond character.');
      if(player.character.toLowerCase()!==preview.name.toLowerCase())warnings.push('The names differ. Your table name will stay the same.');
      if(current?.sharedStats&&current.characterId===preview.characterId)warnings.push('Saving updates the stats shared with the AI-DM. Review your active effects separately.');
      if(current&&Date.parse(current.exportedAt)>Date.parse(preview.exportedAt))warnings.push('This export is older than your saved copy.');
      if(!preview.exportedAt)warnings.push('This export has no timestamp.');
      if(Object.keys(preview.stats.abilityScores).length<6)warnings.push('Final ability scores are missing. Export with version 3.6.2 or later to include them.');
      if(Object.keys(preview.stats.skills).length<18||Object.keys(preview.stats.savingThrows).length<6)
        warnings.push('Some calculated values are unavailable. Try exporting with the full sheet visible.');
    }
    root.innerHTML=`<h4>D&amp;D Beyond (optional)</h4>
      <p class="hint">Import a Character JSON for this save. The host reads the file and keeps selected character details. Only the details you choose below are shared with the AI-DM.</p>
      ${current?summary(current):''}
      ${current&&!preview?sharing():''}
      ${preview?'<h4>Import preview</h4>'+summary(preview):''}
      <div role="status" class="binding-issue">${esc(error||warnings.join(' '))}</div>
      <input hidden type="file" accept=".json,application/json">
      <div class="actions">${preview?'<button class="btn small" data-cancel>Discard preview</button><button class="btn primary" data-save>Save import</button>':
      (current?'<button class="btn small warn" data-remove>Remove import</button>':'')+
      '<button class="btn small" data-pick>'+(current?'Update character':'Import character')+'</button>'}</div>`;
    const find=selector=>root.querySelector(selector);
    if(preview){
      find('[data-cancel]').onclick=()=>{preview=selected=null;render();};
      find('[data-save]').onclick=()=>run('save');
    }else{
      if(current)bindSharing();
      const picker=find('input[type=file]');
      find('[data-pick]').onclick=()=>picker.click();
      picker.onchange=()=>{if(picker.files[0])run('preview',picker.files[0]);};
      if(current)find('[data-remove]').onclick=()=>{
        if(confirm('Remove imported details for '+current.name+' from this save?'))run('remove');
      };
    }
  }
  async function run(op,file){
    root.textContent='Reading character information...';
    try{
      if(file){
        if(file.size>8*1024*1024)throw Error('Choose a character JSON under 8 MB.');
        selected=JSON.parse(await file.text());
      }
      const data=await call(op,{revision,export:selected||undefined});
      if(op==='preview')preview=data.profile;
      else{
        current=data.profile;
        revision=data.revision;
        selected=preview=null;
      }
      render();
    }catch(e){
      if(op==='read'){
        root.textContent=e.message;
        return;
      }
      if(!preview)selected=null;
      render(e instanceof SyntaxError?'Choose a valid Character JSON file.':e.message);
    }
  }
  run('read');
}
