/* Play-screen layout: the single resizable, collapsible left sidebar, and
   keeping the reader's paragraph in place when the chat column changes width.
   Sidebar width and collapsed state are per-browser preferences, separate
   from saves and shared player state. */
(function(root){
  // Provisional tuning values (see docs/SINGLE-SIDEBAR-PLAN.md).
  const DEFAULTS={width:260,min:220,max:400,collapseTravel:40,chatMin:420,keyStep:16};
  const STORAGE_KEY='tableforge-sidebar';
  const clamp=(value,low,high)=>Math.min(high,Math.max(low,value));

  // Widest sidebar that still leaves chatMin for the conversation; never below min.
  const maxWidth=(available,config=DEFAULTS)=>Math.max(config.min,Math.min(config.max,available-config.chatMin));
  // Below min sidebar + min chat, the sidebar floats over the chat instead.
  const isOverlay=(viewportWidth,config=DEFAULTS)=>viewportWidth<config.min+config.chatMin;

  // One drag position. `raw` is the width the pointer asks for. Past min the
  // sidebar holds at min until it has travelled collapseTravel further, then
  // collapses. Once collapsed in a gesture it only reopens when the pointer
  // comes back past the min line, so one gesture cannot flicker.
  const dragStep=(raw,{min,max,collapseTravel},collapsed)=>{
    if(raw>=min)return {collapsed:false,width:Math.min(raw,Math.max(min,max))};
    if(collapsed||raw<min-collapseTravel)return {collapsed:true,width:min};
    return {collapsed:false,width:min};
  };

  // Keyboard adjustment of the divider. Arrow keys never collapse.
  const keyWidth=(key,width,{min,max,keyStep},large=false)=>{
    const step=keyStep*(large?3:1);
    if(key==='ArrowLeft')return clamp(width-step,min,max);
    if(key==='ArrowRight')return clamp(width+step,min,max);
    if(key==='Home')return min;
    if(key==='End')return max;
    return null;
  };

  const parsePrefs=(text,config=DEFAULTS)=>{
    try{
      const value=JSON.parse(text);
      const width=Number(value?.width);
      return {width:Number.isFinite(width)&&width>0?Math.round(width):config.width,collapsed:value?.collapsed===true};
    }catch{return {width:config.width,collapsed:false};}
  };
  const serializePrefs=prefs=>JSON.stringify({width:Math.round(prefs.width),collapsed:!!prefs.collapsed});

  /* Which of chat or the table map holds the center. `held` is this browser's
     choice so far; `encounter` names the unfinished fight, or is null. A fight
     starting leaves the view alone unless this browser asked to `follow` it,
     so the message that called for initiative can be read. A fight ending
     returns to chat for the aftermath. */
  const combatView=(held,{encounter,follow})=>{
    if(!held)return {encounter,view:encounter&&follow?'map':'chat'};
    if(held.encounter===encounter)return held;
    if(!encounter)return {encounter,view:'chat'};
    return follow&&!held.floating?{encounter,view:'map'}:{...held,encounter};
  };
  const parseView=raw=>{
    try{
      const value=JSON.parse(raw);
      if(value&&(value.view==='map'||value.view==='chat')&&(value.encounter===null||typeof value.encounter==='string'))
        return {encounter:value.encounter,view:value.view,...(value.chosen===true?{chosen:true}:{}),
          ...(value.view==='map'&&value.floating===true?{floating:true}:{})};
    }catch{/* Start fresh. */}
    return null;
  };
  // A map view entered automatically needs a map to show: until the list of
  // revealed maps is known, chat stays put, and `blocked` means there is none.
  // One chosen by hand opens regardless, since the turn order lives there.
  const centerMap=({view,shared,revealed,chosen=false})=>({
    active:view==='map'&&(chosen||!!shared||revealed>0),
    blocked:view==='map'&&!chosen&&!shared&&revealed===0});
  // Messages from others that arrived since the chat was last on screen.
  const unreadCount=(messages,seenId,me)=>messages.filter(message=>message.id>seenId&&message.player_id!==me).length;

  /* Reading-position anchor. Stored as data (row ID, block index, offset from
     the feed's top edge) because routine renders may rebuild the feed DOM. */
  const ROW_SELECTOR='.feed-inner > .message[id]';
  const BLOCK_SELECTOR='p,li,h1,h2,h3,h4,h5,h6,pre,blockquote,table,img';
  const FALLBACK_ROWS=3;
  const rowById=(feed,id)=>feed.querySelector(`[id="${String(id).replace(/["\\]/g,'\\$&')}"]`);
  const captureAnchor=(feed,following)=>{
    if(following)return {pinned:true};
    const feedTop=feed.getBoundingClientRect().top;
    const rows=[...feed.querySelectorAll(ROW_SELECTOR)];
    const first=rows.findIndex(row=>row.getBoundingClientRect().bottom>feedTop);
    if(first<0)return {pinned:false,rowId:null,index:-1,offset:0,fallbacks:[]};
    const row=rows[first];
    // Long AI-DM replies can be taller than the viewport, so prefer the first
    // paragraph-level block at or below the top edge over the row itself.
    const blocks=[...row.querySelectorAll(BLOCK_SELECTOR)];
    const index=blocks.findIndex(block=>block.getBoundingClientRect().top>=feedTop-0.5);
    const element=index>=0?blocks[index]:row;
    return {
      pinned:false,rowId:row.id,index,offset:element.getBoundingClientRect().top-feedTop,
      fallbacks:rows.slice(first+1,first+1+FALLBACK_ROWS).map(next=>({rowId:next.id,offset:next.getBoundingClientRect().top-feedTop}))
    };
  };
  // The absolute scrollTop that puts the anchor back at its offset, or null
  // when nothing survives (the numeric position is then left alone).
  const anchorTop=(feed,anchor)=>{
    if(!anchor)return null;
    if(anchor.pinned)return feed.scrollHeight;
    if(!anchor.rowId)return null;
    const feedTop=feed.getBoundingClientRect().top;
    const place=(element,offset)=>feed.scrollTop+(element.getBoundingClientRect().top-feedTop)-offset;
    const row=rowById(feed,anchor.rowId);
    if(row){
      const element=anchor.index>=0?row.querySelectorAll(BLOCK_SELECTOR)[anchor.index]:row;
      if(element)return place(element,anchor.offset);
    }
    for(const fallback of anchor.fallbacks||[]){
      const next=rowById(feed,fallback.rowId);
      if(next)return place(next,fallback.offset);
    }
    return null;
  };

  /* Keeps an anchor current while the reader scrolls, takes a fresh one before
     TableForge itself changes the chat width, and restores it after reflow.
     A resize observer only runs after layout, so it never captures. */
  /* Where to scroll when a reply grows while the reader follows the chat. It keeps
     following until the reply's first line reaches the top of the feed, then holds
     there so the line being read never slides away. A reader already scrolled past
     that line (they chose to follow the bottom) keeps following. */
  const readingTop=({rowTop,before,scrollHeight,clientHeight,margin=12})=>{
    const bottom=Math.max(0,scrollHeight-clientHeight);
    return before>rowTop?bottom:Math.min(bottom,Math.max(0,rowTop-margin));
  };
  class FeedAnchor{
    constructor({feed,isFollowing,raf=root.requestAnimationFrame?.bind(root),now=()=>Date.now()}){
      this.feed=feed;this.isFollowing=isFollowing;this.raf=raf||(fn=>setTimeout(fn,16));this.now=now;
      this.anchor=null;this.pending=false;this.pendingToken=0;this.expected=null;this.frame=false;
      this.lastWidth=feed.clientWidth;
      if(typeof root.ResizeObserver==='function')new root.ResizeObserver(()=>this.resized()).observe(feed);
    }
    capture(){
      if(!this.feed.clientWidth)return;// Hidden screen: keep the last good anchor.
      this.anchor=captureAnchor(this.feed,this.isFollowing());
    }
    // Call synchronously before applying a width change TableForge initiates.
    prepare(){
      if(!this.pending)this.capture();
      this.pending=true;
      // If the width did not actually change, no resize follows; stop
      // suppressing scroll updates after the next frames regardless.
      const token=++this.pendingToken;
      this.raf(()=>this.raf(()=>{if(this.pendingToken===token)this.pending=false;}));
    }
    resized(){
      const width=this.feed.clientWidth;
      if(!width||width===this.lastWidth)return;// Height-only changes keep today's behavior.
      this.lastWidth=width;
      this.restore();
    }
    restore(){
      const top=anchorTop(this.feed,this.anchor);
      if(top!==null){
        this.feed.scrollTop=top;
        this.expected={top:this.feed.scrollTop,at:this.now()};
      }
      this.pending=false;
    }
    /* Call first from the feed's scroll listener. Returns true when the event
       came from restoration, so follow-latest and Jump to latest stay as they
       were. Otherwise refreshes the anchor (once per frame) unless a width
       change is pending, when reflow-driven scrolls must not overwrite it. */
    handleScroll(){
      const expected=this.expected;this.expected=null;
      if(expected&&this.now()-expected.at<500&&Math.abs(this.feed.scrollTop-expected.top)<1)return true;
      if(!this.pending&&!this.frame){
        this.frame=true;
        this.raf(()=>{this.frame=false;if(!this.pending)this.capture();});
      }
      return false;
    }
  }

  /* Sidebar controller. beforeWidthChange runs synchronously before every
     width change TableForge initiates; mapWidth reports space the table map
     takes from the chat column. */
  function createSidebar({workarea,sidebar,toggle,divider,storage,beforeWidthChange=()=>{},mapWidth=()=>0,config=DEFAULTS,win=root,doc=root.document}){
    let prefs={width:config.width,collapsed:false};
    try{prefs=parsePrefs(storage?.getItem(STORAGE_KEY),config);}catch{/* Defaults. */}
    let overlay=false,overlayOpen=false,displayWidth=prefs.width,drag=null,frame=0;
    const save=()=>{try{storage?.setItem(STORAGE_KEY,serializePrefs(prefs));}catch{/* Not remembered. */}};
    const viewportWidth=()=>doc.documentElement.clientWidth||win.innerWidth||0;
    const currentMax=()=>maxWidth((workarea.clientWidth||viewportWidth())-mapWidth(),config);
    const collapsed=()=>drag?drag.collapsed:overlay?!overlayOpen:prefs.collapsed;
    const effectiveWidth=()=>collapsed()||overlay?0:displayWidth;

    const render=()=>{
      const hidden=collapsed();
      workarea.classList.toggle('sidebar-overlay',overlay);
      workarea.classList.toggle('sidebar-collapsed',hidden);
      workarea.classList.toggle('sidebar-resizing',!!drag);
      workarea.style.setProperty('--sidebar-w',`${effectiveWidth()}px`);
      workarea.style.setProperty('--sidebar-overlay-w',`${config.min}px`);
      sidebar.inert=hidden;
      if(hidden)sidebar.setAttribute('aria-hidden','true');else sidebar.removeAttribute('aria-hidden');
      const label=hidden?'Show sidebar':'Hide sidebar';
      toggle.setAttribute('aria-expanded',String(!hidden));
      toggle.setAttribute('aria-label',label);toggle.title=label;
      const max=currentMax();
      divider.setAttribute('aria-valuemin',String(config.min));
      divider.setAttribute('aria-valuemax',String(max));
      divider.setAttribute('aria-valuenow',String(Math.round(displayWidth)));
    };
    // Recheck bounds (window resize, map changes). Clamping for display never
    // overwrites the remembered width.
    const refresh=()=>{
      const wasOverlay=overlay;
      overlay=isOverlay(viewportWidth(),config);
      if(overlay&&!wasOverlay)overlayOpen=false;// Overlay starts closed.
      if(!drag)displayWidth=clamp(prefs.width,config.min,currentMax());
      render();
    };
    const focusToggleIfInside=()=>{if(sidebar.contains(doc.activeElement))toggle.focus();};

    // Put away a sidebar floating over the page, once a choice in it is made.
    const dismiss=()=>{
      if(!overlay||!overlayOpen)return;
      beforeWidthChange();focusToggleIfInside();overlayOpen=false;render();
    };

    toggle.addEventListener('click',()=>{
      const hiding=!collapsed();
      beforeWidthChange();
      if(hiding)focusToggleIfInside();
      if(overlay)overlayOpen=!overlayOpen;
      else{prefs.collapsed=hiding;save();}
      refresh();
    });
    doc.addEventListener('keydown',event=>{
      if(event.key!=='Escape'||!overlay||!overlayOpen||event.defaultPrevented)return;
      if(doc.querySelector('#modalRoot .overlay'))return;// Let dialogs handle Escape.
      dismiss();
    });

    const workareaLeft=()=>workarea.getBoundingClientRect().left;
    const step=clientX=>{
      if(!drag)return;
      const result=dragStep(clientX-workareaLeft()-drag.grab,{...config,max:currentMax()},drag.collapsed);
      beforeWidthChange();
      drag.collapsed=result.collapsed;
      if(!result.collapsed)displayWidth=result.width;
      render();
    };
    const endDrag=commit=>{
      if(!drag)return;
      const gesture=drag;drag=null;
      if(frame){win.cancelAnimationFrame?.(frame);frame=0;}
      divider.classList.remove('active');doc.body.classList.remove('sidebar-dragging');
      beforeWidthChange();
      if(commit){
        // A collapse keeps the width from before the drag; release in the
        // resistance zone leaves the sidebar at min.
        if(gesture.collapsed){prefs.collapsed=true;displayWidth=gesture.startWidth;}
        else{prefs.collapsed=false;prefs.width=Math.round(displayWidth);}
        save();
      }else displayWidth=gesture.startWidth;
      refresh();
      if(prefs.collapsed&&commit)toggle.focus();
    };
    divider.addEventListener('pointerdown',event=>{
      if(event.button!==0||overlay||collapsed())return;
      event.preventDefault();
      try{divider.setPointerCapture(event.pointerId);}catch{/* Still resizes over the divider. */}
      drag={pointerId:event.pointerId,startWidth:displayWidth,grab:event.clientX-(workareaLeft()+displayWidth),collapsed:false,x:event.clientX};
      divider.classList.add('active');doc.body.classList.add('sidebar-dragging');
      render();
    });
    divider.addEventListener('pointermove',event=>{
      if(!drag||event.pointerId!==drag.pointerId)return;
      drag.x=event.clientX;
      if(!frame)frame=win.requestAnimationFrame(()=>{frame=0;if(drag)step(drag.x);});
    });
    divider.addEventListener('pointerup',event=>{
      if(!drag||event.pointerId!==drag.pointerId)return;
      step(event.clientX);endDrag(true);
    });
    divider.addEventListener('pointercancel',event=>{if(drag&&event.pointerId===drag.pointerId)endDrag(false);});
    divider.addEventListener('lostpointercapture',event=>{if(drag&&event.pointerId===drag.pointerId)endDrag(false);});
    divider.addEventListener('keydown',event=>{
      if(overlay||collapsed())return;
      const next=keyWidth(event.key,displayWidth,{...config,max:currentMax()},event.shiftKey);
      if(next===null)return;
      event.preventDefault();
      beforeWidthChange();
      prefs.width=next;displayWidth=next;save();refresh();
    });
    win.addEventListener('resize',()=>{if(!frame)frame=win.requestAnimationFrame(()=>{frame=0;if(drag)step(drag.x);else refresh();});});

    refresh();
    return {
      refresh,
      dismiss,
      // Width the sidebar currently takes from the layout (0 when hidden or floating).
      width:effectiveWidth,
      isOverlay:()=>overlay,
      config,
    };
  }

  function bindLayoutDrag(handle,start){
    let drag=null;
    handle.addEventListener('pointerdown',event=>{
      if(event.button!==0||drag)return;
      event.preventDefault();
      handle.focus({preventScroll:true});
      try{handle.setPointerCapture(event.pointerId);}catch{/* Window listeners still track the drag. */}
      drag={id:event.pointerId,x:event.clientX,y:event.clientY,...start()};
      handle.classList.add('active');
    });
    const move=event=>drag.update(event.clientX-drag.x,event.clientY-drag.y);
    root.addEventListener('pointermove',event=>{if(event.pointerId===drag?.id)move(event);});
    const finish=(event,commit)=>{
      if(event.pointerId!==drag?.id)return;
      if(commit)move(event);
      const gesture=drag;drag=null;handle.classList.remove('active');
      gesture.finish(commit);
    };
    root.addEventListener('pointerup',event=>finish(event,true));
    root.addEventListener('pointercancel',event=>finish(event,false));
    handle.addEventListener('lostpointercapture',event=>finish(event,false));
  }

  function createMapLayout({workarea,composer,chat,divider,panel,title,corner,storage,sidebarWidth,beforeChatResize,preserveMapCenter}){
    const key='tableforge-map-layout',chatMin=240,mapMin=260,windowMinWidth=300,windowMinHeight=220;
    let chatWidth=null,chatOnLeft=false,preferredWindow=null,displayWindow=null;
    try{
      const saved=JSON.parse(storage?.getItem(key));
      if(Number.isFinite(saved?.chatWidth)&&saved.chatWidth>0)chatWidth=saved.chatWidth;
      chatOnLeft=saved?.chatOnLeft===true;
      const box=saved?.window;
      if(box&&[box.x,box.y,box.width,box.height].every(Number.isFinite)&&box.width>0&&box.height>0)preferredWindow=box;
    }catch{/* Use default sizes. */}
    const save=()=>{try{storage?.setItem(key,JSON.stringify({chatWidth,chatOnLeft,window:preferredWindow}));}catch{/* Preferences are unavailable. */}};
    const chatMax=()=>Math.max(chatMin,workarea.clientWidth-sidebarWidth()-mapMin);
    workarea.style.setProperty('--split-chat-min',`${chatMin}px`);
    workarea.style.setProperty('--split-map-min',`${mapMin}px`);
    const applyChatWidth=width=>{
      if(width===null)workarea.style.removeProperty('--split-chat-width');
      else workarea.style.setProperty('--split-chat-width',`${width}px`);
    };
    applyChatWidth(chatWidth);
    workarea.classList.toggle('chat-on-left',chatOnLeft);
    divider.setAttribute('aria-valuemin',String(chatMin));
    const syncDivider=()=>{
      if(!divider.offsetWidth)return;
      divider.setAttribute('aria-valuemax',String(chatMax()));
      divider.setAttribute('aria-valuenow',String(chat.offsetWidth));
    };
    const resizeChat=width=>{
      preserveMapCenter(()=>{beforeChatResize();applyChatWidth(width);});
      syncDivider();
    };
    const swapSides=()=>{
      chatOnLeft=!chatOnLeft;
      preserveMapCenter(()=>{beforeChatResize();workarea.classList.toggle('chat-on-left',chatOnLeft);});
      syncDivider();save();
    };
    bindLayoutDrag(divider,()=>{
      const start=chat.offsetWidth;
      const direction=chatOnLeft?1:-1;
      let next=start;
      return {
        update:dx=>{
          const width=clamp(start+direction*dx,chatMin,chatMax());
          if(width!==next){next=width;resizeChat(next);}
        },
        finish:commit=>{
          if(commit&&next!==start){chatWidth=next;save();}
          else resizeChat(chatWidth);
        }
      };
    });
    const horizontalKeys={ArrowLeft:'ArrowRight',ArrowRight:'ArrowLeft'};
    divider.addEventListener('keydown',event=>{
      const width=keyWidth(chatOnLeft?event.key:horizontalKeys[event.key]||event.key,
        chat.offsetWidth,{min:chatMin,max:chatMax(),keyStep:16},event.shiftKey);
      if(width===null)return;
      event.preventDefault();resizeChat(width);chatWidth=width;save();
    });

    const windowSpace=()=>({width:workarea.clientWidth,height:workarea.clientHeight-composer.offsetHeight});
    const paintWindow=box=>{
      const {width,height}=windowSpace();
      if(width<=0||height<=0||!workarea.classList.contains('map-floating'))return;
      if(!box){
        const w=Math.min(660,Math.round(width*0.7)),h=Math.min(540,Math.round(height*0.76));
        box={x:width-w-16,y:16,width:w,height:h};
      }
      const w=clamp(box.width,Math.min(windowMinWidth,width),width),h=clamp(box.height,Math.min(windowMinHeight,height),height);
      const next={x:clamp(box.x,0,width-w),y:clamp(box.y,0,height-h),width:w,height:h};
      const old=displayWindow;
      if(old&&Object.keys(next).every(key=>old[key]===next[key]))return;
      const sizeChanged=!old||w!==old.width||h!==old.height;
      const position=()=>{
        panel.style.setProperty('--map-window-x',`${next.x}px`);
        panel.style.setProperty('--map-window-y',`${next.y}px`);
        panel.style.setProperty('--map-window-w',`${w}px`);
        panel.style.setProperty('--map-window-h',`${h}px`);
        displayWindow=next;
      };
      if(sizeChanged)preserveMapCenter(position);else position();
    };
    const changeWindow=(box,dx,dy,resizing)=>{
      if(!resizing){paintWindow({...box,x:box.x+dx,y:box.y+dy});return;}
      // Resizing the lower-right corner keeps the top-left corner in place.
      const space=windowSpace(),width=space.width-box.x,height=space.height-box.y;
      paintWindow({...box,width:clamp(box.width+dx,Math.min(windowMinWidth,width),width),
        height:clamp(box.height+dy,Math.min(windowMinHeight,height),height)});
    };
    const registerWindowHandle=(handle,resizing)=>{
      bindLayoutDrag(handle,()=>{
        const start=displayWindow;
        return {
          update:(dx,dy)=>changeWindow(start,dx,dy,resizing),
          finish:commit=>{
            if(commit&&displayWindow!==start){preferredWindow=displayWindow;save();}
            else paintWindow(preferredWindow);
          }
        };
      });
      handle.addEventListener('keydown',event=>{
        const steps={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
        if(!Object.hasOwn(steps,event.key)||!displayWindow)return;
        event.preventDefault();
        const [x,y]=steps[event.key],step=event.shiftKey?48:16;
        changeWindow(displayWindow,x*step,y*step,resizing);
        preferredWindow=displayWindow;save();
      });
    };
    registerWindowHandle(title,false);
    registerWindowHandle(corner,true);
    const refresh=()=>{syncDivider();paintWindow(preferredWindow);};
    if(typeof root.ResizeObserver==='function'){
      const observer=new root.ResizeObserver(refresh);
      for(const element of [workarea,composer,chat])observer.observe(element);
    }else root.addEventListener('resize',refresh);
    return {refresh,swapSides};
  }

  const api={DEFAULTS,STORAGE_KEY,maxWidth,isOverlay,dragStep,keyWidth,parsePrefs,serializePrefs,combatView,parseView,centerMap,unreadCount,captureAnchor,anchorTop,readingTop,FeedAnchor,createSidebar,createMapLayout};
  if(typeof module==='object'&&module.exports)module.exports=api;else root.TableForgeLayout=api;
})(typeof window==='undefined'?globalThis:window);
