/* Grid, ruler and area-of-effect geometry for the shared table map. It only
   measures and draws: nothing here decides who is hit or how far anyone moves.
   Map points are normalized image coordinates; geometry is in image pixels, so
   shapes keep their proportions on maps that are not square. */
(function(root){
  const KINDS=['circle','cone','line','square'];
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
  const shapeFromDrag=(kind,from,to,grid,size)=>{
    const origin=snapAnchor(from,grid,size),made=reshape(kind,origin,to,grid,size);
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
  // One arrow press on that end: a whole square.
  const endStep=(grid,size)=>({x:grid.size,y:square(grid,size)/size.h});

  const NAMES={circle:'radius circle',cone:'cone',line:'line',square:'square'};
  const describe=props=>`${props.feet} ft ${NAMES[props.shape]||'shape'}`;

  // A grid from a box dragged across a block of squares, `count` squares wide.
  const gridFromDrag=(from,to,count,feet,size)=>{
    const a=toPixels(from,size),b=toPixels(to,size),side=Math.abs(b.x-a.x)/count;
    if(!(side>0))return null;
    const fraction=side/size.w,corner=value=>{const rest=value/side-Math.floor(value/side);return rest*fraction;};
    return {size:fraction,x:corner(Math.min(a.x,b.x)),y:corner(Math.min(a.y,b.y)),feet};
  };

  const api={KINDS,pixelsPerFoot,anchorStep,snapAnchor,snapCenter,measure,measureText,reshape,shapeFromDrag,farEnd,endStep,outline,describe,gridFromDrag};
  if(typeof module==='object'&&module.exports)module.exports=api;else root.TableForgeShapes=api;
})(typeof window==='undefined'?globalThis:window);
