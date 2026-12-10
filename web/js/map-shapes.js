/* Grid, ruler and area-of-effect geometry for the shared table map. It only
   measures and draws: nothing here decides who is hit or how far anyone moves.
   Map points are normalized image coordinates; geometry is in image pixels, so
   shapes keep their proportions on maps that are not square. */
(function(root){
  const KINDS=['circle','cone','line','square'];
  // Boxes and outlines drawn by hand. They need no grid. Fog is one of their colors.
  const DRAW_KINDS=['rect','polygon'];
  const FOG='fog';
  // How far past the image's edges a token may be parked, as the server allows.
  const LOWEST=-0.25,HIGHEST=1.25;
  const toPixels=(point,size)=>({x:point.x*size.w,y:point.y*size.h});
  const toPoint=(pixels,size)=>({x:pixels.x/size.w,y:pixels.y/size.h});
  // A grid stores one square's side and one corner as fractions of the image width.
  const square=(grid,size)=>grid.size*size.w;
  const pixelsPerFoot=(grid,size)=>square(grid,size)/grid.feet;
  const snapTo=(value,origin,step)=>origin+Math.round((value-origin)/step)*step;
  const snap=(point,grid,size,step,offset)=>{
    const side=square(grid,size),at=toPixels(point,size);
    return toPoint({x:snapTo(at.x,grid.x*size.w+offset*side,step*side),y:snapTo(at.y,grid.y*size.w+offset*side,step*side)},size);
  };
  // One square along each side.
  const squareStep=(grid,size)=>({x:grid.size,y:square(grid,size)/size.h});
  // How close to where grid lines cross a dragged token must be dropped to stand there.
  const CROSSING_REACH=0.25;
  // A token settles where it covers whole squares: an odd width centers on a
  // square, an even one on a corner. With `crossings`, as when a token is dragged,
  // an odd width dropped near where grid lines cross stands on the crossing instead.
  // It stays within where tokens may be parked.
  const snapToken=(point,spaces,grid,size,{crossings=false}={})=>{
    let found=snap(point,grid,size,1,spaces%2?0.5:0);
    if(crossings&&spaces%2){
      const corner=snap(point,grid,size,1,0),a=toPixels(point,size),b=toPixels(corner,size);
      if(Math.hypot(a.x-b.x,a.y-b.y)<=CROSSING_REACH*square(grid,size))found=corner;
    }
    const step=squareStep(grid,size);
    const parked=(value,by)=>value>HIGHEST?value-by:value<LOWEST?value+by:value;
    return {x:parked(found.x,step.x),y:parked(found.y,step.y)};
  };
  // Shapes start on a corner, an edge middle or a square's middle.
  const snapAnchor=(point,grid,size)=>snap(point,grid,size,0.5,0);
  // One arrow press: from one anchor to the next, so snapping cannot swallow it.
  const anchorStep=(grid,size)=>({x:grid.size/2,y:square(grid,size)/2/size.h});
  // The ruler measures from square to square.
  const snapCenter=(point,grid,size)=>snap(point,grid,size,1,0.5);

  // Both readings are shown: tables differ on how diagonals count.
  const measure=(from,to,grid,size)=>{
    const a=toPixels(from,size),b=toPixels(to,size),perFoot=pixelsPerFoot(grid,size);
    const dx=Math.abs(b.x-a.x),dy=Math.abs(b.y-a.y);
    return {straight:Math.round(Math.hypot(dx,dy)/perFoot),squares:Math.round(Math.max(dx,dy)/square(grid,size))*grid.feet};
  };
  const measureText=result=>result.straight===result.squares?`${result.straight} ft`:
    `${result.squares} ft on the grid · ${result.straight} ft straight`;

  // The size and direction that put a shape's far end at `to`, in whole squares.
  // Its start stays where it is.
  const reshape=(kind,start,to,grid,size)=>{
    const a=toPixels(start,size),b=toPixels(to,size),dx=b.x-a.x,dy=b.y-a.y;
    const reach=kind==='square'?Math.max(Math.abs(dx),Math.abs(dy)):Math.hypot(dx,dy);
    const squares=Math.round(reach/square(grid,size));
    if(!squares)return null;
    // A square opens toward the corner dragged to; a circle has no direction.
    const angle=kind==='square'?Math.atan2(dy<0?-1:1,dx<0?-1:1)*180/Math.PI:kind==='circle'?0:Math.atan2(dy,dx)*180/Math.PI;
    return {feet:Math.min(1000,squares*grid.feet),angle:Math.round(angle)};
  };
  // A drag from a new shape's start to its far end.
  const shapeFromDrag=(kind,from,to,grid,size,snapped=true)=>{
    const origin=snapped?snapAnchor(from,grid,size):{x:from.x,y:from.y},made=reshape(kind,origin,to,grid,size);
    return made&&{x:origin.x,y:origin.y,props:{shape:kind,...made}};
  };

  // The outline in image pixels: a circle, or the corners of a polygon.
  const outline=(shape,grid,size)=>{
    const {x,y}=toPixels(shape,size),{shape:kind,feet,angle}=shape.props;
    const length=feet*pixelsPerFoot(grid,size),turn=angle*Math.PI/180;
    if(kind==='circle')return {circle:{x,y,r:length}};
    if(kind==='square'){
      const sx=Math.cos(turn)<0?-length:length,sy=Math.sin(turn)<0?-length:length;
      return {points:[{x,y},{x:x+sx,y},{x:x+sx,y:y+sy},{x,y:y+sy}]};
    }
    const along={x:Math.cos(turn),y:Math.sin(turn)},across={x:-along.y,y:along.x};
    const at=(forward,side)=>({x:x+along.x*forward+across.x*side,y:y+along.y*forward+across.y*side});
    // A 5e cone is as wide at its end as it is long; a line is one square wide.
    if(kind==='cone')return {points:[at(0,0),at(length,length/2),at(length,-length/2)]};
    const half=square(grid,size)/2;
    return {points:[at(0,half),at(length,half),at(length,-half),at(0,-half)]};
  };

  // Where a placed shape is resized and turned from: the rim, tip or far corner.
  const farEnd=(shape,grid,size)=>{
    const drawn=outline(shape,grid,size);
    if(drawn.circle)return toPoint({x:drawn.circle.x+drawn.circle.r,y:drawn.circle.y},size);
    if(shape.props.shape==='square')return toPoint(drawn.points[2],size);
    const {x,y}=toPixels(shape,size),length=shape.props.feet*pixelsPerFoot(grid,size),turn=shape.props.angle*Math.PI/180;
    return toPoint({x:x+Math.cos(turn)*length,y:y+Math.sin(turn)*length},size);
  };

  // Lines drawn over a grid. They start off, as many maps print their own.
  const NEW_LINES={show:false,color:'black',opacity:0.5,width:1,style:'solid'};
  const LINE_STYLES=['solid','dashed','dotted'];
  const linesOf=grid=>({...NEW_LINES,...grid.lines});

  // The lines over the part of the map on screen, in screen pixels, as one path
  // of upright strokes and one of level strokes. Dashes and dots are cut to the
  // square and centered on its corners, so every square is drawn alike.
  const gridLines=(grid,size,view,stage)=>{
    const lines=linesOf(grid),side=square(grid,size)*view.scale;
    const left=Math.max(0,view.x),right=Math.min(stage.w,view.x+size.w*view.scale);
    const top=Math.max(0,view.y),bottom=Math.min(stage.h,view.y+size.h*view.scale);
    if(!lines.show||!(side>0)||right<=left||bottom<=top)return null;
    const corner={x:view.x+grid.x*size.w*view.scale,y:view.y+grid.y*size.w*view.scale};
    const tidy=value=>Math.round(value*100)/100;
    const crossings=(low,high,start)=>{
      const first=Math.ceil((low-start)/side-1e-6),last=Math.floor((high-start)/side+1e-6);
      return Array.from({length:Math.max(0,last-first+1)},(_,index)=>tidy(start+(first+index)*side));
    };
    // Fewer to a square when squares are small for the thickness, so they stay apart.
    const apart=(most,room)=>side/Math.max(1,Math.min(most,Math.floor(side/(lines.width*room))));
    const period=lines.style==='dashed'?apart(4,4):lines.style==='dotted'?apart(8,2.5):0;
    const dash=lines.style==='dashed'?[period/2,period/2]:lines.style==='dotted'?[0,period]:null;
    // How far into the pattern a stroke is where it starts.
    const offset=(begin,start)=>dash?tidy(((begin-start)%side+side)%side+dash[0]/2):0;
    return {color:lines.color,opacity:lines.opacity,width:lines.width,
      dash:dash&&dash.map(tidy),round:lines.style==='dotted',
      upright:{d:crossings(left,right,corner.x).map(x=>`M${x} ${tidy(top)}V${tidy(bottom)}`).join(''),offset:offset(top,corner.y)},
      level:{d:crossings(top,bottom,corner.y).map(y=>`M${tidy(left)} ${y}H${tidy(right)}`).join(''),offset:offset(left,corner.x)}};
  };

  const NAMES={circle:'radius circle',cone:'cone',line:'line',square:'square'};
  const describe=props=>`${props.feet} ft ${NAMES[props.shape]||'shape'}`;

  // A grid from a box dragged across a block of squares, `count` squares wide.
  const gridFromDrag=(from,to,count,feet,size)=>{
    const a=toPixels(from,size),b=toPixels(to,size),side=Math.abs(b.x-a.x)/count;
    if(!(side>0))return null;
    const fraction=side/size.w,corner=value=>{const rest=value/side-Math.floor(value/side);return rest*fraction;};
    return {size:fraction,x:corner(Math.min(a.x,b.x)),y:corner(Math.min(a.y,b.y)),feet};
  };

  // A box dragged corner to corner, or null when it is too thin to see (as the server judges).
  const boxFromDrag=(from,to)=>{
    if(Math.abs(to.x-from.x)<0.002||Math.abs(to.y-from.y)<0.002)return null;
    return {shape:'rect',points:[[Math.min(from.x,to.x),Math.min(from.y,to.y)],[Math.max(from.x,to.x),Math.max(from.y,to.y)]]};
  };
  // A drawing's corners as map points, moved by an offset while its handle is dragged.
  const drawingCorners=(props,dx=0,dy=0)=>{
    const points=props.shape==='rect'?(([[l,t],[r,b]])=>[[l,t],[r,t],[r,b],[l,b]])(props.points):props.points;
    return points.map(([x,y])=>({x:x+dx,y:y+dy}));
  };
  // Twice the area an outline encloses, in map units; near zero for a sliver.
  const outlineArea=points=>Math.abs(points.reduce((sum,a,i)=>{const b=points[(i+1)%points.length];return sum+a.x*b.y-b.x*a.y;},0));
  const describeDrawing=props=>`${props.color===FOG?'Fog':props.color[0].toUpperCase()+props.color.slice(1)} ${props.shape==='rect'?'rectangle':'polygon'}`;

  const api={KINDS,DRAW_KINDS,FOG,boxFromDrag,drawingCorners,outlineArea,describeDrawing,NEW_LINES,LINE_STYLES,linesOf,gridLines,pixelsPerFoot,squareStep,anchorStep,snapAnchor,snapCenter,snapToken,measure,measureText,reshape,shapeFromDrag,farEnd,outline,describe,gridFromDrag};
  if(typeof module==='object'&&module.exports)module.exports=api;else root.TableForgeShapes=api;
})(typeof window==='undefined'?globalThis:window);
