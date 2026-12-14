/* Emoji reactions on chat messages: which chips to show, and the shared wording. */
const TableForgeReactions = (() => {
  // Keep in step with EMOJI in message_reactions.py.
  const EMOJI=['❤️','👍','👎','‼️','😂','🔥'];
  const NAMES={'❤️':'Heart','👍':'Thumbs up','👎':'Thumbs down','‼️':'Exclamation','😂':'Laughing','🔥':'Fire'};
  const icon='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.5 11.5a9 9 0 1 1-8-8"></path><path d="M8 14s1.3 2 3.8 2 3.7-2 3.7-2M9 9.5v.01M14.5 9.5v.01M19 2v6M16 5h6"></path></svg>';
  const pendingKey=(messageId,emoji)=>messageId+':'+emoji;
  // One entry per emoji in use. `pending` holds this player's clicks the server has not confirmed yet.
  const chipsFor=(reactions,messageId,identity,pending=new Map())=>{
    const groups=new Map();
    for(const item of reactions||[]){
      if(item.messageId!==messageId)continue;
      if(!groups.has(item.emoji))groups.set(item.emoji,[]);
      groups.get(item.emoji).push(item.playerId);
    }
    for(const emoji of EMOJI){
      const wanted=pending.get(pendingKey(messageId,emoji));
      if(wanted===undefined||!identity)continue;
      const players=(groups.get(emoji)||[]),has=players.includes(identity);
      if(wanted&&!has)groups.set(emoji,[...players,identity]);
      else if(!wanted&&has)groups.set(emoji,players.filter(id=>id!==identity));
    }
    const rank=emoji=>{const index=EMOJI.indexOf(emoji);return index<0?EMOJI.length:index;};
    return [...groups].filter(([,players])=>players.length).sort((a,b)=>rank(a[0])-rank(b[0]))
      .map(([emoji,players])=>({emoji,players,mine:players.includes(identity)}));
  };
  const label=emoji=>NAMES[emoji]||emoji;
  return {EMOJI,icon,pendingKey,chipsFor,label};
})();
if(typeof module!=='undefined')module.exports=TableForgeReactions;
