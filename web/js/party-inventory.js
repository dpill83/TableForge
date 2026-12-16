function TableForgePartyInventory(saveId,playerId,modal,request,esc){
  modal(`<h3>Party Inventory</h3><section id="partyInventory">Loading inventory...</section>
    <div class="actions"><button class="btn" data-close>Close</button></div>`,'wide');
  const root=document.getElementById('partyInventory');
  const find=selector=>root.querySelector(selector);
  const date=value=>new Date(value).toLocaleString();
  let current=null,revision=null,draft=null;
  async function run(op,extra={}){
    const controls=root.querySelectorAll('button,input');
    controls.forEach(el=>el.disabled=true);
    try{
      const data=await request('saves/'+saveId+'/party-inventory',{playerId,op,revision,...extra});
      current=data.inventory;
      revision=data.revision;
      draft=null;
      render();
    }catch(error){
      controls.forEach(el=>el.disabled=false);
      if(find('[role=alert]'))find('[role=alert]').textContent=error.message;
      else root.textContent=error.message;
    }
  }
  function render(){
    const data=draft||current,items=data?.items||[];
    const warnings=[];
    if(draft){
      if(current)warnings.push('This replaces all '+current.items.length+' saved entries, including any you leave out.');
      if(current&&Date.parse(data.exportedAt)<Date.parse(current.exportedAt))warnings.push('This export is older than the saved inventory.');
      if(current?.campaignName&&data.campaignName&&current.campaignName!==data.campaignName)warnings.push('The campaign names differ.');
      if(data.errors)warnings.push(data.errors+' export errors. Some entries may be missing.');
    }
    if(data?.omitted)warnings.push(data.omitted+' entries withheld by adventure loot checks. See the journal for discoveries.');
    root.innerHTML=`
      ${data?`<strong>${draft?'Preview &middot; ':''}${items.length} entries</strong>
        <p class="hint">Exported ${esc(date(data.exportedAt))}${data.campaignName?' &middot; '+esc(data.campaignName):''}
        ${draft?'':' &middot; Shared by '+esc(data.updatedBy)+' &middot; AI-DM access '+(data.share?'on':'off')}</p>
        <p class="hint">${items.filter(x=>x.quantity==null).length} unknown quantities &middot; ${items.filter(x=>!x.description).length} missing descriptions</p>`:
        '<p>Import a D&amp;D Beyond Party Inventory JSON to share known items with this table.</p>'}
      <p class="binding-issue">${esc(warnings.join(' '))}</p>
      ${draft?`<p>Choose only items whose names and descriptions everyone knows. Custom notes stay out of the import. Adventure loot checks may withhold additional entries.</p>
        <div class="actions"><button class="btn small" data-all>Select shown</button><button class="btn small" data-none>Clear shown</button></div>`:''}
      ${data?`<input type="search" aria-label="Search party inventory" placeholder="Search names and descriptions">
        <div class="hint" data-count></div><div class="inventory-list"></div>`:''}
      <div role="alert" class="binding-issue"></div>
      ${draft?`<label><input type="checkbox" data-share> Allow the AI-DM to reference these items for OOC and Pilot questions</label>
        <div class="actions"><button class="btn" data-cancel>Discard preview</button>
        <button class="btn primary" data-save>Share selected items</button></div>`:
      `<input type="file" hidden accept=".json,application/json">
        <div class="actions">${current?'<button class="btn warn" data-remove>Remove inventory</button><button class="btn" data-refresh>Refresh</button><button class="btn" data-toggle>'+(current.share?'Disable':'Enable')+' AI-DM access</button>':''}
        <button class="btn primary" data-pick>${current?'Update':'Import'} party inventory</button></div>`}`;
    const choices=[];
    if(data){
      const list=find('.inventory-list');
      const search=find('input[type=search]');
      function filter(){
        const term=search.value.trim().toLowerCase();
        let shown=0;
        Array.from(list.children).forEach((row,i)=>{
          row.hidden=!(items[i].name+' '+(items[i].description||'')).toLowerCase().includes(term);
          if(!row.hidden)shown++;
        });
        const selected=choices.filter(x=>x.checked).length;
        find('[data-count]').textContent=shown+' shown'+(draft?' / '+selected+' selected across all entries':'');
        if(draft)find('[data-save]').disabled=!selected;
      }
      items.forEach(item=>{
        const row=document.createElement('div');
        row.innerHTML=`${draft?'<input type="checkbox" aria-label="Include '+esc(item.name)+'">':''}
          <details><summary>${esc(item.name)} &times; ${item.quantity??'?'}</summary>
          <p>${esc(item.description||'No description available.')}</p></details>`;
        list.append(row);
        if(draft){
          const check=row.querySelector('input');
          choices.push(check);
          check.onchange=filter;
        }
      });
      search.oninput=filter;
      if(draft){
        function select(value){choices.forEach(x=>{if(!x.parentElement.hidden)x.checked=value;});filter();}
        find('[data-all]').onclick=()=>select(true);
        find('[data-none]').onclick=()=>select(false);
        find('[data-cancel]').onclick=()=>{draft=null;render();};
        find('[data-save]').onclick=()=>run('save',{share:find('[data-share]').checked,
          export:{metadata:{source:'D&D Beyond Party Inventory',exportedAt:data.exportedAt,campaignName:data.campaignName},
                  items:items.filter((_,i)=>choices[i].checked)}});
      }
      filter();
    }
    if(draft)return;
    if(current){
      find('[data-toggle]').onclick=()=>{
        if(current.share||confirm('Allow the AI-DM to reference this inventory for OOC and Pilot questions?'))
          run('share',{share:!current.share});
      };
      find('[data-refresh]').onclick=()=>run('read');
      find('[data-remove]').onclick=()=>{
        if(confirm('Remove the shared inventory for everyone in this save?'))run('remove');
      };
    }
    const picker=find('input[type=file]');
    find('[data-pick]').onclick=()=>picker.click();
    picker.onchange=async()=>{
      const file=picker.files[0];
      if(!file)return;
      picker.value='';
      try{
        if(file.size>8*1024*1024)throw Error('Choose a JSON file under 8 MB.');
        const {metadata:m,items,errors}=JSON.parse(await file.text());
        if(m?.source!=='D&D Beyond Party Inventory'||!Number.isFinite(Date.parse(m.exportedAt))||
           !Array.isArray(items)||!items.length||items.length>1000||
           items.some(x=>typeof x?.name!=='string'||!x.name.trim()||
             (x.description!=null&&typeof x.description!=='string')||
             (x.quantity!=null&&(!Number.isSafeInteger(x.quantity)||x.quantity<0)))){
          throw Error('Choose a D&D Beyond Party Inventory export with 1 to 1,000 entries.');
        }
        draft={exportedAt:m.exportedAt,campaignName:String(m.campaignName||''),errors:Number(m.errorCount||errors?.length||0),
          items:items.map(({name,quantity,description})=>({name,quantity,description}))};
        render();
      }catch(error){find('[role=alert]').textContent=error instanceof SyntaxError?'Invalid JSON file.':error.message;}
    };
  }
  run('read');
}
