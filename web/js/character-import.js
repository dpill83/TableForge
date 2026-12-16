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
  let removed=false,sharing=false,loading=false;
  const savedSharing=()=>!!(current?.sharedStats||current?.effects);
  function change(){
    if(removed)return {op:'remove',revision};
    if(preview){
      const draft={op:'save',revision,export:selected};
      // A legacy import may share effects alone. Refreshing its file must
      // not expand that permission to stats without an explicit change.
      if(preview.characterId!==current?.characterId||sharing!==savedSharing())draft.sharing=sharing;
      return draft;
    }
    if(current&&sharing!==savedSharing())return {op:'toggle',revision,sharing};
    return null;
  }
  function render(error=''){
    const profile=removed?null:preview||current;
    const warnings=[];
    if(preview){
      if(current&&current.characterId!==preview.characterId)warnings.push('This replaces a different character.');
      if(player.character.toLowerCase()!==preview.name.toLowerCase())warnings.push('The import will not rename your character.');
      if(current&&Date.parse(current.exportedAt)>Date.parse(preview.exportedAt))warnings.push('This export is older than your saved copy.');
      if(!preview.exportedAt)warnings.push('This export has no timestamp.');
      if(Object.keys(preview.stats.abilityScores).length<6||Object.keys(preview.stats.skills).length<18||Object.keys(preview.stats.savingThrows).length<6)
        warnings.push('Some stats are missing. Export with the full sheet visible using version 3.6.2 or later.');
    }
    const notes=current&&profile?.characterId===current.characterId&&(current.effects||current.inactiveEffects);
    root.innerHTML=`<h4>D&amp;D Beyond</h4>
      ${profile?(preview?'<span class="hint">Import preview</span><br>':'')+summary(profile):''}
      ${removed?'<p>Import will be removed when you save.</p>':''}
      <div role="status" class="binding-issue">${esc(error||warnings.join(' '))}</div>
      <input hidden type="file" accept=".json,application/json">
      <div class="actions">
        ${removed||preview?'<button class="btn small" data-undo>Undo</button>':current?'<button class="btn small warn" data-remove>Remove import</button>':''}
        <button class="btn small" data-pick>${preview?'Choose another file':profile?'Update character':'Import character'}</button>
      </div>
      ${profile?`<label class="options-row ddb-sharing"><span class="options-text"><span class="options-name">AI-DM sharing</span>
      <span class="options-hint">Share species, classes and stats${notes?' plus saved effects':''} for narration and public answers. Inventory stays private.</span></span>
      <span data-state>${sharing?'On':'Off'}</span><input class="options-switch" type="checkbox" role="switch" aria-label="AI-DM sharing" data-stats ${sharing?'checked':''}></label>
      ${notes?`<details><summary>Saved effects</summary><p>${esc(notes)}</p></details>`:''}`:''}`;
    const find=selector=>root.querySelector(selector);
    if(profile)find('[data-stats]').onchange=e=>{
      sharing=e.target.checked;
      find('[data-state]').textContent=sharing?'On':'Off';
    };
    if(find('[data-remove]'))find('[data-remove]').onclick=()=>{removed=true;render();};
    if(find('[data-undo]'))find('[data-undo]').onclick=()=>{
      removed=false;preview=selected=null;sharing=savedSharing();render();
    };
    const picker=find('input[type=file]');
    find('[data-pick]').onclick=()=>picker.click();
    picker.onchange=()=>{if(picker.files[0])load(picker.files[0]);};
  }
  async function load(file){
    loading=true;
    root.textContent='Reading character information...';
    try{
      if(file){
        if(file.size>8*1024*1024)throw Error('Choose a character JSON under 8 MB.');
        const raw=JSON.parse(await file.text());
        const data=await call('preview',{export:raw});
        const prior=preview||current;
        if(prior?.characterId!==data.profile.characterId)
          sharing=current?.characterId===data.profile.characterId?savedSharing():true;
        preview=data.profile;selected=raw;removed=false;
      }else{
        const data=await call('read');
        current=data.profile;revision=data.revision;sharing=savedSharing();
      }
      render();
    }catch(e){
      if(file)render(e instanceof SyntaxError?'Choose a valid Character JSON file.':e.message);
      else root.textContent=e.message;
    }finally{loading=false;}
  }
  load();
  return {change,get loading(){return loading;}};
}
