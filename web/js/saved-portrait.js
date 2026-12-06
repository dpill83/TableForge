/* One portrait kept in this browser so a player can reuse it in their next adventure.
   It never leaves the device unless the player chooses it and saves it to a playthrough. */
(function(root){
  const KEY='tableforge-saved-portrait';
  const read=storage=>{
    try{
      const saved=JSON.parse(storage.getItem(KEY)||'null');
      return saved&&typeof saved.data==='string'&&saved.data.startsWith('data:image/')?saved:null;
    }catch{return null;}
  };
  // `source` is the portrait address it came from, so the same picture is not copied twice.
  const write=(storage,data,source='')=>{
    try{storage.setItem(KEY,JSON.stringify({data,source}));return true;}
    catch{return false;}
  };
  const dataUrl=async blob=>{
    if(!/^image\//.test(blob.type))throw Error('Not an image');
    const bytes=new Uint8Array(await blob.arrayBuffer());
    let text='';
    for(let i=0;i<bytes.length;i+=0x8000)text+=String.fromCharCode(...bytes.subarray(i,i+0x8000));
    return `data:${blob.type};base64,${btoa(text)}`;
  };
  // Copy a playthrough portrait into this browser unless it is already the saved one.
  const pending=new Set();
  const remember=async(storage,url,fetcher=fetch)=>{
    if(!url||read(storage)?.source===url||pending.has(url))return false;
    pending.add(url);
    try{
      const response=await fetcher(url);
      if(!response.ok)return false;
      return write(storage,await dataUrl(await response.blob()),url);
    }catch{return false;}
    finally{pending.delete(url);}
  };
  const api={KEY,read,write,remember};
  if(typeof module==='object'&&module.exports)module.exports=api;
  else root.TableForgeSavedPortrait=api;
})(typeof window==='undefined'?globalThis:window);
