function TableForgeCharacterImport(root,player,saveId,request,esc,refresh=()=>{}){
  const path='saves/'+saveId+'/players/'+player.id+'/ddb';
  const call=(op,extra={})=>request(path,{op,playerId:player.id,...extra});
  let current=null,revision=null,selected=null,preview=null;
  const date=p=>p.exportedAt?new Date(p.exportedAt).toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'}):'Date unavailable';
  const summary=p=>{
    const s=p.stats,items=p.inventory,attuned=items.filter(x=>x.attuned);
    const list=rows=>rows.map(x=>esc(x.name)).join(', ')||'None';
    const stats=entries=>Object.entries(entries).map(([key,n])=>esc(key)+' '+(n>=0?'+':'')+n).join(', ')||'Unavailable';
    const classes=p.classes.map(c=>[c.name,c.level,c.subclass].filter(Boolean).join(' ')).join(' / ');
    return `<div class="sheet-heading"><div><strong>${esc(p.name)}, ${esc(p.species)} ${esc(classes)}</strong>
        <div>Exported ${esc(date(p))}</div></div>
        ${preview?'<span class="sheet-pending">Not saved yet</span>':''}</div>
      <details><summary>View character information</summary>
      <dl>
        <dt>Species</dt><dd>${esc(p.species)}</dd>
        <dt>Class</dt><dd>${esc(classes)}</dd>
        <dt>Stats</dt><dd>AC ${s.armorClass??'-'} &middot; Initiative ${s.initiative??'-'} &middot; Proficiency ${s.proficiencyBonus??'-'}</dd>
        <dt>Passive</dt><dd>Perception ${s.passivePerception??'-'}, Investigation ${s.passiveInvestigation??'-'}, Insight ${s.passiveInsight??'-'}</dd>
        ${Object.keys(s.abilityScores).length?'<dt>Abilities</dt><dd>'+Object.entries(s.abilityScores).map(([k,n])=>esc(k)+' '+n).join(', ')+'</dd>':''}
        ${s.maxHitPoints!=null?'<dt>Maximum HP</dt><dd>'+s.maxHitPoints+'</dd>':''}
        ${s.speeds?.length?'<dt>Speed</dt><dd>'+esc(s.speeds.join(', '))+'</dd>':''}
        ${s.tools?.length?'<dt>Tools</dt><dd>'+esc(s.tools.join(', '))+'</dd>':''}
        <dt>Saves</dt><dd>${stats(s.savingThrows)}</dd>
        <dt>Skills</dt><dd>${stats(s.skills)}</dd>
        <dt>Languages</dt><dd>${esc(s.languages?.join(', ')||'Unavailable')}</dd>
        <dt>Senses</dt><dd>${esc(s.senses?.join(', ')||'None listed')}</dd>
        <dt>Attuned</dt><dd>${list(attuned)}</dd>
        <dt>Item spells</dt><dd>${p.itemSpells.map(x=>esc(x.name)+(x.source?' ('+esc(x.source)+')':'')).join(', ')||'None'}</dd>
        <dt>Inventory (${items.length})</dt><dd>${items.map(x=>esc(x.name)+' &times; '+x.quantity).join(', ')||'None'}</dd>
        <dt>Feats</dt><dd>${list(p.feats)}</dd>
        <dt>Class features</dt><dd>${list(p.features)}</dd>
      </dl></details>`;
  };
  let removed=false,sharing=true,loading=false;
  const savedSharing=()=>!current||!!(current.sharedStats||current.effects);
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
    root.innerHTML=`<section class="sheet-section"><h4>D&amp;D Beyond sheet</h4>
      <input hidden type="file" aria-label="Character sheet file" accept=".json,application/json">
      <div class="sheet-card ${profile?'':'empty'}">
        ${profile?summary(profile):`<p>${removed?'Sheet will be removed when you save.':'No sheet imported. Add a D&amp;D Beyond export to fill in species, class and stats.'}</p>`}
        ${error||warnings.length?`<div role="status" class="binding-issue">${esc(error||warnings.join(' '))}</div>`:''}
        <div class="sheet-actions">
          <button data-pick>${profile?'Choose another file':'Choose file'}</button>
          ${removed||preview?`<button class="quiet" data-undo>${removed?'Undo removal':'Undo import'}</button>`:current?'<button class="quiet" data-remove>Remove import</button>':''}
        </div>
      </div></section>
      <section class="profile-sharing">
        <label class="profile-row"><strong>Share sheet with the AI-DM</strong>
        <span class="profile-toggle"><span data-state></span><input class="options-switch" type="checkbox" role="switch" aria-label="Share sheet with the AI-DM" data-stats ${sharing?'checked':''}></span></label>
        <dl><dt>Shared</dt><dd data-shared></dd><dt>Private</dt><dd data-private></dd></dl>
        ${notes?`<details><summary>Saved effects</summary><p>${esc(notes)}</p></details>`:''}
      </section>`;
    const find=selector=>root.querySelector(selector);
    const updateSharing=()=>{
      const effectsOnly=notes&&current.effects&&!current.sharedStats;
      find('[data-state]').textContent=sharing?'On':'Off';
      find('[data-shared]').textContent=!sharing?'Nothing from your sheet':!profile?'Nothing until you import a sheet':
        effectsOnly?'Saved effects only':'Species, class and stats'+(notes?' plus saved effects':'')+', for narration and public answers';
      find('[data-private]').textContent=!sharing?'Your whole sheet':effectsOnly?'Inventory and stats':'Inventory';
    };
    updateSharing();
    find('[data-stats]').onchange=e=>{sharing=e.target.checked;updateSharing();refresh();};
    if(find('[data-remove]'))find('[data-remove]').onclick=()=>{removed=true;render();refresh();};
    if(find('[data-undo]'))find('[data-undo]').onclick=()=>{
      removed=false;preview=selected=null;sharing=savedSharing();render();refresh();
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
        if(prior&&prior.characterId!==data.profile.characterId)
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
    }finally{loading=false;refresh();}
  }
  load();
  return {change,get sharingChanged(){return !!current&&!removed&&sharing!==savedSharing();},get loading(){return loading;}};
}
