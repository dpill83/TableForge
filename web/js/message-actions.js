/* Choice eligibility and draft text shared by chat controls and their tests. */
const TableForgeMessageActions = (() => {
  const copyIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"></rect><path d="M16 8V4a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h4"></path></svg>';
  const checkIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 4 4L19 6"></path></svg>';
  const errorIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"></path></svg>';
  const groupsFor=(choices,playerId)=>playerId?(choices?.groups||[]).filter(group=>group.playerId===null||group.playerId===playerId):[];
  const canChoose=(state,message,staleDraft=false)=>{
    const table=state.save,session=table?.sessions?.at(-1);
    return !!(table&&message?.kind==='ai'&&message.choices&&
      table.players.some(player=>player.id===state.identity)&&
      table.save.mode!=='combat'&&(!table.combat||table.combat.phase==='complete')&&
      !state.generating&&!state.updating&&!table.activity?.aiDm&&!staleDraft&&
      session&&!session.ended_at&&message.session_id===session.id&&
      table.messages.findLast(item=>item.kind==='ai')?.id===message.id&&
      message.choices.beat===table.save.beat);
  };
  const editIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16z"></path><path d="m13.5 6.5 4 4"></path></svg>';
  const deleteIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"></path></svg>';
  // Your own messages after the latest narration stay editable until the AI-DM answers them.
  // The server enforces the same rule; this only decides which buttons to show.
  const revisable=(table,playerId)=>{
    const session=table?.sessions?.at(-1);
    if(!playerId||!table||table.save.mode!=='normal'||(table.combat&&table.combat.phase!=='complete')||
       !session||session.ended_at)return [];
    const narrated=table.messages.findLast(item=>item.kind==='ai')?.id??0;
    return table.messages.filter(item=>item.kind==='player'&&item.player_id===playerId&&item.id>narrated).map(item=>item.id);
  };
  const appendText=(draft,text)=>draft?draft+(draft.endsWith('\n')?'':'\n')+text:text;
  // Copied messages start with who said it, so a pasted excerpt still reads as a conversation.
  const copyText=message=>{
    const said=(name,body)=>{const text=String(body||'').trim();return text?`${name}: ${text}`:name;};
    let text=said(message.name||'Unknown',message.body);
    if(message.ooc?.status==='complete')text+='\n\n'+said('AI-DM (OOC)',message.ooc.answer);
    return text;
  };
  return {copyIcon,checkIcon,errorIcon,editIcon,deleteIcon,groupsFor,canChoose,revisable,appendText,copyText};
})();
if(typeof module!=='undefined')module.exports=TableForgeMessageActions;
