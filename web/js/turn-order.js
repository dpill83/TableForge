/* Small rules for the shared turn order list. Players type every number; this
   only decides how the list reads on screen. The server keeps the order. */
(function(root){
  // An entry can be moved up only past one with the same number.
  const raisable=(entries,index)=>index>0&&entries[index-1].number===entries[index].number;
  // What a typed number means: null when left blank, undefined when unreadable.
  const readNumber=text=>{
    const trimmed=String(text).trim();
    if(!trimmed)return null;
    const value=Number(trimmed);
    return Number.isFinite(value)&&value>=-100&&value<=1000?value:undefined;
  };
  const turnSummary=order=>{
    const entry=order?.entries.find(item=>item.id===order.current);
    return entry?`Round ${order.round} · ${entry.name}’s turn.`:'';
  };
  // The token standing for an entry on the map now shown, if it is there.
  const tokenFor=(entry,assetId)=>{
    if(!entry)return null;
    if(entry.playerId)return `character-${entry.playerId}`;
    return entry.assetId===assetId?entry.tokenId:null;
  };
  // Turn limits on offer, in seconds. None unless the table picks one.
  const LIMITS=[30,60,90,120,180,300];
  const clockText=seconds=>{
    const whole=Math.max(0,Math.floor(seconds)),hours=Math.floor(whole/3600),minutes=Math.floor(whole/60)%60;
    return `${hours?`${hours}:${String(minutes).padStart(2,'0')}`:minutes}:${String(whole%60).padStart(2,'0')}`;
  };
  // Amber for the last quarter of a limited turn, red once the limit is reached.
  const clockState=(seconds,limit)=>!limit?'':seconds>=limit?'over':seconds>=limit*.75?'near':'';
  const limitText=limit=>limit<60?`${limit} seconds`:limit%60?clockText(limit):`${limit/60} minute${limit===60?'':'s'}`;
  const api={raisable,readNumber,turnSummary,tokenFor,LIMITS,clockText,clockState,limitText};
  if(typeof module==='object'&&module.exports)module.exports=api;else root.TableForgeTurns=api;
})(typeof window==='undefined'?globalThis:window);
