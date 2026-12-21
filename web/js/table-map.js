/* Shared table map viewer: pan/zoom an image and drag one party token.
   Pan and zoom stay local to each viewer. The token position is reported in
   normalized image coordinates (0..1), so every screen agrees on it. */
(function(root){
  const clamp=(value,low,high)=>Math.min(high,Math.max(low,value));
  // Tokens may sit a quarter of the image past each edge. Matches the server.
  const LOWEST=-0.25,HIGHEST=1.25,DEFAULT_SCALE=0.04;
  // Conditions players mark by hand, with the short form shown on a badge.
  const CONDITIONS={blinded:'BLND',charmed:'CHRM',concentrating:'CONC',deafened:'DEAF',frightened:'FRGT',grappled:'GRPL',incapacitated:'INCP',invisible:'INVS',paralyzed:'PARA',petrified:'PETR',poisoned:'POIS',prone:'PRON',restrained:'REST',stunned:'STUN',unconscious:'UNCN'};
  // What is marked on a creature, in words, for labels read aloud and tooltips.
  const markWords=marks=>[...(marks?.dead?['dead']:[]),...(marks?.conditions||[])].join(', ');
  const markBadges=marks=>(marks?.conditions||[]).map(name=>CONDITIONS[name]||name.slice(0,4).toUpperCase());
  const COLORS={gold:'#a87b3d',red:'#b23c36',orange:'#bf6d17',green:'#3b7f4a',teal:'#217d77',
    blue:'#3a69b4',purple:'#7650ac',pink:'#b4557f',gray:'#6c747e',black:'#23272d'};
  const ICONS={skull:'☠',sword:'⚔',star:'★',heart:'♥',flag:'⚑',shield:'⛨',fire:'🔥',paw:'🐾'};
  // With no symbol chosen, "Goblin 2" shows G2 so numbered copies can be told apart.
  const symbolText=props=>{
    if(props.symbol?.startsWith('icon:'))return ICONS[props.symbol.slice(5)]||'';
    if(props.symbol)return props.symbol;
    const label=props.label||'',first=[...label][0]?.toUpperCase()||'',number=label.match(/\s(\d{1,2})$/)?.[1]||'';
    return first+number;
  };
  // What a character token shows without a portrait.
  const initials=name=>String(name||'').trim().split(/\s+/).slice(0,2).map(word=>[...word][0]||'').join('').toUpperCase()||'?';
  // On-screen diameter of a marker; never too small to grab.
  const markerPixels=(view,imageW,scale,spaces)=>Math.max(14,scale*spaces*imageW*view.scale);
  // A view maps image pixels to stage pixels: stage = image*scale + offset.
  const fitView=(stageW,stageH,imageW,imageH)=>{
    if(!(stageW>0&&stageH>0&&imageW>0&&imageH>0))return {scale:1,x:0,y:0};
    const scale=Math.min(stageW/imageW,stageH/imageH)*0.95;
    return {scale,x:(stageW-imageW*scale)/2,y:(stageH-imageH*scale)/2};
  };
  const toImage=(view,imageW,imageH,stageX,stageY)=>({
    x:clamp((stageX-view.x)/(view.scale*imageW),LOWEST,HIGHEST),
    y:clamp((stageY-view.y)/(view.scale*imageH),LOWEST,HIGHEST)});
  const toStage=(view,imageW,imageH,point)=>({x:view.x+point.x*imageW*view.scale,y:view.y+point.y*imageH*view.scale});
  // Zoom around a stage point so the spot under the cursor stays put.
  const zoomAt=(view,stageX,stageY,factor,minScale,maxScale)=>{
    const scale=clamp(view.scale*factor,minScale,maxScale),ratio=scale/view.scale;
    return {scale,x:stageX-(stageX-view.x)*ratio,y:stageY-(stageY-view.y)*ratio};
  };
  // Two-finger gesture step: zoom around where the fingers were, then follow
  // them, so the map point between the fingers stays under them.
  const pinchView=(view,from,to,minScale,maxScale)=>{
    const zoomed=zoomAt(view,from.x,from.y,to.distance/from.distance,minScale,maxScale);
    return {...zoomed,x:zoomed.x+to.x-from.x,y:zoomed.y+to.y-from.y};
  };

  // Choose between two reports of the shared map. A higher epoch means the server
  // restarted or a backup was restored, and revisions only compare within one. A
  // late reply from an earlier epoch is dropped. The live stream is the server
  // speaking now, so its epoch wins even if the server clock went backwards.
  const newerMap=(held,incoming,live=false)=>{
    if(!held)return incoming;
    if(incoming.epoch!==held.epoch)return live||incoming.epoch>held.epoch?incoming:held;
    return incoming.revision<held.revision?held:incoming;
  };

  // Keeps the shared map current while it is on screen: a server event stream,
  // with polling whenever the stream is not delivering.
  class MapLink {
    constructor({openStream,fetchState,onState,onGone,now=()=>Date.now(),retryMs=15000}){
      Object.assign(this,{openStream,fetchState,onState,onGone,now,retryMs});this.saveId=null;this.drop();
    }
    drop(){this.source?.close();this.source=null;this.live=false;this.polling=false;this.retryAt=0;}
    // Name the save to follow, or null when the map is not on screen.
    watch(saveId){
      if(saveId===this.saveId)return;
      this.drop();this.saveId=saveId;
      if(saveId)this.connect();
    }
    connect(){
      const saveId=this.saveId,source=this.openStream(saveId);
      if(!source){this.retryAt=Infinity;return;}
      this.source=source;
      const current=()=>this.source===source;
      source.onmessage=message=>{
        if(!current())return;
        const state=JSON.parse(message.data);
        if(!state){this.drop();this.retryAt=Infinity;this.onGone(saveId);return;}
        this.live=true;this.onState(saveId,state,true);
      };
      source.onerror=()=>{
        if(!current())return;
        this.live=false;
        // The browser retries a dropped stream itself, but not a refused one (state 2).
        if(source.readyState===2){source.close();this.source=null;this.retryAt=this.now()+this.retryMs;}
      };
    }
    // Called about once a second.
    async tick(){
      const saveId=this.saveId;if(!saveId)return;
      if(!this.source&&this.now()>=this.retryAt)this.connect();
      if(this.live||this.polling)return;
      this.polling=true;
      try{
        const state=await this.fetchState(saveId);
        if(this.saveId===saveId&&!this.live)this.onState(saveId,state);
      }catch(error){
        if(this.saveId===saveId&&error.code==='save_unavailable')this.onGone(saveId);
      }finally{if(this.saveId===saveId)this.polling=false;}
    }
  }

  // One in-flight update at a time. Coalesce mouse motion, send a release promptly,
  // and refresh a stationary held pointer so the server can expire abandoned ones.
  class PointerSender {
    constructor({send,now=()=>Date.now(),interval=50,heartbeat=350}){
      Object.assign(this,{send,now,interval,heartbeat});
      this.active=null;this.pending=null;this.sending=false;this.lastSent=-Infinity;this.timer=null;
    }
    move(value){this.active=value;this.queue(value);}
    stop(){
      if(!this.active)return;
      const release={...this.active,point:null};this.active=null;this.queue(release,true);
    }
    tick(){if(this.active&&!this.pending&&this.now()-this.lastSent>=this.heartbeat)this.queue(this.active);}
    queue(value,immediate=false){
      this.pending=value;
      if(this.sending)return;
      clearTimeout(this.timer);
      const wait=immediate?0:Math.max(0,this.interval-(this.now()-this.lastSent));
      if(wait)this.timer=setTimeout(()=>this.flush(),wait);else this.flush();
    }
    async flush(){
      if(this.sending||!this.pending)return;
      const value=this.pending;this.pending=null;this.sending=true;this.lastSent=this.now();
      try{await this.send(value);}catch{/* Retry while held; an abandoned pointer expires. */}
      finally{this.sending=false;if(this.pending)this.queue(this.pending,this.pending.point===null);}
    }
  }

  const POINTER_COLORS=['#ff5a5f','#49b6ff','#48dd86','#ffc857','#d88cff','#ff9d5c','#2de0dc','#ff81c4','#d4e56e','#bfbfff'];

  // The party token and any markers over a pannable, zoomable image. Mouse and pen
  // drag a token at once; touch selects it first, so panning never grabs a token.
  class TableMapView {
    constructor({stage,layer,image,token,markers,onMove,onSelect=()=>{},onViewChange=()=>{},onPaint=()=>{},onSketch=()=>{}}){
      Object.assign(this,{stage,layer,image,token,markers,onMove,onSelect,onViewChange,onPaint,onSketch});
      // While drawing, one pointer drags out a measurement instead of panning.
      this.drawing=false;this.sketch=null;
      this.view={scale:1,x:0,y:0};this.pointers=new Map();this.drag=null;this.tap=null;this.selected=null;
      this.party={id:'party',element:token,position:null,locked:false};this.items=new Map();this.scale=DEFAULT_SCALE;
      // A new map stays hidden until it is fitted and painted over, so fog is
      // in place before anyone sees what is under it.
      this.image.addEventListener('load',()=>{this.fit();this.image.style.visibility='';});
      stage.addEventListener('pointerdown',event=>this.pointerDown(event));
      stage.addEventListener('pointermove',event=>this.pointerMove(event));
      for(const type of ['pointerup','pointercancel'])stage.addEventListener(type,event=>this.pointerUp(event));
      stage.addEventListener('wheel',event=>{
        if(!this.ready())return;event.preventDefault();
        const box=stage.getBoundingClientRect();
        this.setView(zoomAt(this.view,event.clientX-box.left,event.clientY-box.top,Math.exp(-event.deltaY*0.0015),...this.limits()));
      },{passive:false});
      this.listen(this.party);
      if(typeof ResizeObserver==='function')new ResizeObserver(()=>this.paint()).observe(stage);
    }
    get position(){return this.party.position;}
    listen(item){
      item.element.addEventListener('keydown',event=>this.key(item,event));
      item.element.addEventListener('focus',()=>this.select(item.owner||item.id));
    }
    ready(){return this.image.naturalWidth>0&&!!this.image.getAttribute('src');}
    size(){return {w:this.image.naturalWidth,h:this.image.naturalHeight};}
    limits(){const fit=fitView(this.stage.clientWidth,this.stage.clientHeight,this.size().w,this.size().h).scale;return [fit*0.5,Math.max(fit*8,2)];}
    setImage(url){
      if(this.image.getAttribute('src')===url)return;
      this.cancelDrag();this.sketch=null;this.party.position=null;this.setMarkers([],this.scale);this.select(null);
      if(url){this.image.style.visibility='hidden';this.image.setAttribute('src',url);}else this.image.removeAttribute('src');
      this.paint();
    }
    fit(){if(!this.ready())return;this.setView(fitView(this.stage.clientWidth,this.stage.clientHeight,this.size().w,this.size().h));}
    setView(view){this.view=view;this.paint();this.onViewChange(view);}
    dragging(item){return this.drag?.item===item;}
    // Server positions never override a drag in progress.
    setPosition(point){if(!this.dragging(this.party)){this.party.position=point?{x:point.x,y:point.y}:null;this.paint();}}
    setMarkers(list,scale){
      this.scale=scale||DEFAULT_SCALE;
      const keep=new Set(list.map(marker=>marker.id));
      for(const [id,item] of this.items)if(!keep.has(id)){
        if(this.dragging(item))this.cancelDrag();
        item.element.remove();this.items.delete(id);
        if(this.selected===id)this.select(null);
      }
      for(const marker of list){
        let item=this.items.get(marker.id);
        if(!item){
          const page=this.markers.ownerDocument,element=page.createElement('button');
          element.type='button';
          const face=page.createElement('span'),label=page.createElement('span'),marks=page.createElement('span');
          face.className='map-marker-face';label.className='map-marker-label';marks.className='map-marker-marks';element.append(face,label,marks);
          item={id:marker.id,element,face,label,marks,position:null};
          this.items.set(marker.id,item);this.markers.append(element);this.listen(item);
        }
        const props=marker.props||{};
        item.locked=!!props.locked;item.spaces=marker.spaces||props.size||1;item.step=marker.step||null;
        // A handle on another object: pressing it keeps that object selected.
        item.owner=marker.owner||null;
        if(item.locked&&this.dragging(item))this.cancelDrag();
        if(!this.dragging(item))item.position={x:marker.x,y:marker.y};
        item.element.className=`map-marker${marker.kind==='shape'?' map-shape-handle':''}${marker.owner?' map-shape-end':''}`;
        for(const [name,on] of [['art',!!props.art],['dead',!!props.dead],['locked',item.locked],['selected',this.selected===item.id],['dragging',this.dragging(item)],['attached',!!marker.attached]])
          item.element.classList.toggle(name,on);
        const words=markWords(props);
        item.marks.textContent=markBadges(props).join(' ');item.element.title=words;
        item.element.setAttribute('aria-label',`${marker.name||props.label||'Unnamed token'}${words?`, ${words}`:''}${item.locked?', locked.':`. ${marker.hint||'Drag, or use the arrow keys, to move it for everyone.'}`}`);
        item.face.style.background=COLORS[props.color]||COLORS.gold;
        // A portrait covers the color; the label still names the token.
        item.face.style.backgroundImage=props.image?`url("${props.image}")`:'';
        item.face.style.backgroundSize=props.art?'contain':'cover';item.face.style.backgroundPosition='center';
        item.face.style.backgroundRepeat='no-repeat';
        // Uploaded art is shown as it is, clear parts and all.
        if(props.art)item.face.style.backgroundColor='transparent';
        item.face.textContent=props.image?'':symbolText(props);item.label.textContent=props.label||'';
        if(marker.kind==='shape')item.element.title=marker.name;
      }
      this.paint();
    }
    item(id){return id==='party'?this.party:this.items.get(id)||null;}
    // Keep a handle beside the object it belongs to while that one is dragged.
    follow(id,point){
      const item=this.items.get(id);
      if(!item||this.dragging(item))return;
      item.position={x:point.x,y:point.y};if(this.ready())this.place(item);
    }
    select(id){
      if(this.selected===id)return;
      this.item(this.selected)?.element.classList.remove('selected');
      this.selected=id;this.item(id)?.element.classList.add('selected');
      this.onSelect(id);
    }
    center(){
      if(!this.ready())return null;
      return toImage(this.view,this.size().w,this.size().h,this.stage.clientWidth/2,this.stage.clientHeight/2);
    }
    focusToken(){this.focusOn(this.position);}
    focusOn(point){
      if(!this.ready()||!point)return;
      const at=toStage(this.view,this.size().w,this.size().h,point);
      this.setView({...this.view,x:this.view.x+this.stage.clientWidth/2-at.x,y:this.view.y+this.stage.clientHeight/2-at.y});
    }
    place(item){
      const at=toStage(this.view,this.size().w,this.size().h,item.position);
      item.element.style.left=`${at.x}px`;item.element.style.top=`${at.y}px`;
    }
    paint(){
      const ready=this.ready();
      this.layer.style.transform=`translate(${this.view.x}px,${this.view.y}px) scale(${this.view.scale})`;
      this.token.classList.toggle('hidden',!ready||!this.position);
      if(ready&&this.position)this.place(this.party);
      for(const item of this.items.values()){
        item.element.classList.toggle('hidden',!ready);
        if(!ready)continue;
        item.element.style.setProperty('--token',`${markerPixels(this.view,this.size().w,this.scale,item.spaces)}px`);
        this.place(item);
      }
      this.onPaint();
    }
    // Turning drawing on or off drops whatever was being dragged out.
    setDrawing(on){
      this.drawing=on;this.sketch=null;this.stage.classList.toggle('drawing',on);
      if(on){this.cancelDrag();this.select(null);}
    }
    pointAt(at){return toImage(this.view,this.size().w,this.size().h,at.x,at.y);}
    local(event){const box=this.stage.getBoundingClientRect();return {x:event.clientX-box.left,y:event.clientY-box.top};}
    hit(target){
      if(this.position&&this.token.contains(target))return this.party;
      for(const item of this.items.values())if(item.element.contains(target))return item;
      return null;
    }
    // Pressing on the map is handled here rather than by the browser, so the
    // keyboard is handed to the pressed token, or taken back on a press elsewhere.
    hold(item){item.element.focus?.({preventScroll:true});}
    release(){
      for(const item of [this.party,...this.items.values()])
        if(item.element===item.element.ownerDocument?.activeElement)item.element.blur();
    }
    pointerDown(event){
      if(!this.ready()||event.button>0)return;
      try{this.stage.setPointerCapture(event.pointerId);}catch{/* Dragging still works inside the stage. */}
      const at=this.local(event);this.pointers.set(event.pointerId,at);
      if(this.pointers.size===1&&this.drawing){
        this.stage.focus({preventScroll:true});
        const from=this.pointAt(at);this.sketch={from,to:from};this.tap=null;this.onSketch(this.sketch,false);
      }else if(this.pointers.size===1){
        const handle=this.hit(event.target);
        const item=handle||this.items.get(event.target.closest?.('[data-map-area]')?.dataset.mapArea);
        const chosen=item&&(item.owner||item.id);
        if(handle&&!handle.locked&&(event.pointerType!=='touch'||this.selected===chosen)){
          this.select(chosen);this.tap=null;
          this.drag={item,before:{...item.position},moved:false};item.element.classList.add('dragging');
          this.hold(item);
        }else this.tap={id:chosen||null,item,from:at,moved:false};
      }else if(this.pointers.size===2){
        this.cancelDrag();this.tap=null;this.pinch=this.pinchState();
        if(this.sketch){this.sketch=null;this.onSketch(null,false);}
      }
      event.preventDefault();
    }
    pointerMove(event){
      if(!this.pointers.has(event.pointerId))return;
      const last=this.pointers.get(event.pointerId),now=this.local(event);this.pointers.set(event.pointerId,now);
      if(this.tap&&Math.hypot(now.x-this.tap.from.x,now.y-this.tap.from.y)>6)this.tap.moved=true;
      if(this.sketch&&this.pointers.size===1){
        this.sketch={from:this.sketch.from,to:this.pointAt(now)};this.onSketch(this.sketch,false);
      }else if(this.drag){
        this.drag.item.position=toImage(this.view,this.size().w,this.size().h,now.x,now.y);this.drag.moved=true;this.paint();
      }else if(this.pointers.size===2&&this.pinch){
        const next=this.pinchState();
        this.setView(pinchView(this.view,this.pinch,next,...this.limits()));this.pinch=next;
      }else if(this.pointers.size===1){
        this.setView({...this.view,x:this.view.x+now.x-last.x,y:this.view.y+now.y-last.y});
      }
    }
    pointerUp(event){
      if(!this.pointers.delete(event.pointerId))return;
      this.pinch=null;
      const tap=this.tap;this.tap=null;
      if(this.sketch){
        const sketch=this.sketch;this.sketch=null;
        this.onSketch(event.type==='pointerup'?sketch:null,true);
        return;
      }
      if(this.drag){
        const {item,before,moved}=this.drag;this.drag=null;item.element.classList.remove('dragging');
        if(moved)this.onMove(item.id,{...item.position},before);
      }else if(tap&&!tap.moved&&event.type==='pointerup'){
        this.select(tap.id);
        if(tap.item)this.hold(tap.item);else this.release();
      }
    }
    pinchState(){
      const [a,b]=[...this.pointers.values()];
      return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,distance:Math.max(1,Math.hypot(a.x-b.x,a.y-b.y))};
    }
    cancelDrag(){
      if(!this.drag)return;
      const {item,before}=this.drag;item.position=before;this.drag=null;item.element.classList.remove('dragging');
    }
    key(item,event){
      const steps={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[event.key];
      if(!steps||!item.position||item.locked||this.drag)return;
      event.preventDefault();
      const before={...item.position};
      // A snapping object names its own step; Shift takes two of them.
      const own=item.step?.(),size=event.shiftKey?0.05:0.01,times=event.shiftKey?2:1;
      const step=own?{x:own.x*times,y:own.y*times}:{x:size,y:size};
      item.position={x:clamp(before.x+steps[0]*step.x,LOWEST,HIGHEST),y:clamp(before.y+steps[1]*step.y,LOWEST,HIGHEST)};
      // Painting puts a resize handle back on its shape, so note the target first.
      const to={...item.position};
      this.paint();this.onMove(item.id,to,before);
    }
  }
  // What a key press asks of the map: 'remove' the selection, 'undo' the last
  // change, or nothing. Keys typed into a field belong to the field.
  const keyCommand=event=>{
    if(event.defaultPrevented||event.repeat||event.altKey||event.shiftKey)return null;
    if(event.target?.isContentEditable||event.target?.closest?.('input,textarea,select'))return null;
    const command=event.ctrlKey||event.metaKey;
    if(!command&&(event.key==='Delete'||event.key==='Backspace'))return 'remove';
    return command&&event.key?.toLowerCase()==='z'?'undo':null;
  };
  const api={keyCommand,CONDITIONS,markWords,markBadges,TableMapView,MapLink,PointerSender,POINTER_COLORS,newerMap,COLORS,ICONS,DEFAULT_SCALE,initials,symbolText,markerPixels,fitView,toImage,toStage,zoomAt,pinchView};
  if(typeof module==='object'&&module.exports)module.exports=api;else root.TableForgeMap=api;
})(typeof window==='undefined'?globalThis:window);
