const assert=require('node:assert/strict');
const {test}=require('node:test');
const shapes=require('../web/js/map-shapes.js');
const {TableMapView}=require('../web/js/table-map.js');

// A wide map: 1000 by 500, with 50 pixel squares of 5 feet from the top-left.
const size={w:1000,h:500},grid={size:0.05,x:0,y:0,feet:5};
const at=(x,y)=>({x:x/size.w,y:y/size.h});
const pixels=drawn=>drawn.points.map(point=>[Math.round(point.x),Math.round(point.y)]);

test('a grid comes from a box dragged across a counted block of squares',()=>{
  const made=shapes.gridFromDrag(at(320,260),at(120,60),4,5,size);
  assert.equal(made.size,0.05);
  assert.ok(Math.abs(made.x-0.02)<1e-9&&Math.abs(made.y-0.01)<1e-9);
  assert.equal(made.feet,5);
  assert.equal(shapes.gridFromDrag(at(10,10),at(10,90),1,5,size),null);
});

test('the ruler measures square to square, both as a grid and straight',()=>{
  const from=shapes.snapCenter(at(30,12),grid,size),to=shapes.snapCenter(at(230,160),grid,size);
  assert.deepEqual([from,to],[at(25,25),at(225,175)]);
  assert.deepEqual(shapes.measure(from,to,grid,size),{straight:25,squares:20});
  assert.equal(shapes.measureText({straight:25,squares:20}),'20 ft on the grid · 25 ft straight');
  assert.equal(shapes.measureText({straight:15,squares:15}),'15 ft');
});

test('shapes start on half squares and are sized in whole squares',()=>{
  const circle=shapes.shapeFromDrag('circle',at(98,104),at(296,100),grid,size);
  assert.deepEqual(circle,{...at(100,100),props:{shape:'circle',feet:20,angle:0}});
  assert.equal(shapes.shapeFromDrag('cone',at(100,100),at(110,100),grid,size),null);
  assert.equal(shapes.shapeFromDrag('line',at(100,100),at(100,400),grid,size).props.angle,90);
  const square=shapes.shapeFromDrag('square',at(200,200),at(95,170),grid,size);
  assert.deepEqual(square.props,{shape:'square',feet:10,angle:-135});
  assert.equal(shapes.describe(square.props),'10 ft square');
});

test('outlines keep their proportions on a map that is not square',()=>{
  const shape=(kind,angle,feet=20)=>({...at(200,200),props:{shape:kind,feet,angle}});
  assert.equal(shapes.outline(shape('circle',0),grid,size).circle.r,200);
  assert.deepEqual(pixels(shapes.outline(shape('cone',0),grid,size)),[[200,200],[400,300],[400,100]]);
  assert.deepEqual(pixels(shapes.outline(shape('line',90),grid,size)),[[175,200],[175,400],[225,400],[225,200]]);
  assert.deepEqual(pixels(shapes.outline(shape('square',-135,10),grid,size)),[[200,200],[100,200],[100,100],[200,100]]);
});

test('each arrow press moves a snapping shape to the next anchor',()=>{
  const view={drag:null,paint(){},onMove(id,point){item.position=shapes.snapAnchor(point,grid,size);}};
  const item={id:'s',position:at(100,100),locked:false,step:()=>shapes.anchorStep(grid,size)};
  const press=(key,shiftKey=false)=>TableMapView.prototype.key.call(view,item,{key,shiftKey,preventDefault(){}});
  const where=()=>[Math.round(item.position.x*size.w),Math.round(item.position.y*size.h)];
  press('ArrowRight');press('ArrowRight');assert.deepEqual(where(),[150,100]);
  press('ArrowDown');assert.deepEqual(where(),[150,125]);
  press('ArrowLeft',true);press('ArrowUp',true);assert.deepEqual(where(),[100,75]);
});

test('a placed shape is resized and turned from its far end without moving its start',()=>{
  // The start stays put even if a recalibrated grid left it between anchors.
  const start=at(110,105);
  assert.deepEqual(shapes.reshape('cone',start,at(110,305),grid,size),{feet:20,angle:90});
  assert.deepEqual(shapes.reshape('circle',start,at(10,105),grid,size),{feet:10,angle:0});
  assert.deepEqual(shapes.reshape('square',start,at(40,200),grid,size),{feet:10,angle:135});
  assert.equal(shapes.reshape('line',start,at(120,105),grid,size),null,'no smaller than one square');
});

test('the far end is the rim, tip or opposite corner, and reshaping there changes nothing',()=>{
  const start=at(500,250);
  for(const [kind,angle,expected] of [['circle',0,[600,250]],['cone',90,[500,350]],['line',180,[400,250]],['square',-45,[600,150]]]){
    const shape={...start,props:{shape:kind,feet:10,angle}},end=shapes.farEnd(shape,grid,size);
    assert.deepEqual([Math.round(end.x*size.w),Math.round(end.y*size.h)],expected,kind);
    assert.deepEqual(shapes.reshape(kind,start,end,grid,size),{feet:10,angle},kind);
  }
});

test('an arrow press on the far end changes a shape by a whole square',()=>{
  let shape={...at(500,250),props:{shape:'line',feet:10,angle:0}};
  let item;
  // As on the page, painting returns the handle to the shape not yet changed.
  const view={drag:null,paint(){item.position=shapes.farEnd(shape,grid,size);},
    onMove(id,point){shape={...shape,props:{...shape.props,...shapes.reshape('line',shape,point,grid,size)}};}};
  const press=key=>{
    item={id:'s~end',position:shapes.farEnd(shape,grid,size),locked:false,step:()=>shapes.squareStep(grid,size)};
    TableMapView.prototype.key.call(view,item,{key,preventDefault(){}});
  };
  press('ArrowRight');assert.equal(shape.props.feet,15);
  press('ArrowLeft');press('ArrowLeft');assert.equal(shape.props.feet,5);
  press('ArrowDown');assert.deepEqual([shape.props.feet,shape.props.angle],[5,45],'a sideways press turns it');
});

test('grid lines are off until shown, and follow the squares across the map',()=>{
  const view={x:0,y:0,scale:1},stage={w:1200,h:800};
  assert.equal(shapes.gridLines(grid,size,view,stage),null);
  const drawn=shapes.gridLines({...grid,lines:{show:true}},size,view,stage);
  // 1000 by 500 with 50 pixel squares: 21 upright lines and 11 level ones, both edges included.
  assert.equal(drawn.upright.d.split('M').length-1,21);
  assert.equal(drawn.level.d.split('M').length-1,11);
  assert.ok(drawn.upright.d.startsWith('M0 0V500M50 0V500'));
  assert.deepEqual([drawn.color,drawn.opacity,drawn.width,drawn.dash,drawn.round],['black',0.5,1,null,false]);
});

test('only the grid lines on screen are drawn',()=>{
  // Zoomed in four times and panned: squares are 200 pixels, the stage 400 by 300.
  const drawn=shapes.gridLines({...grid,x:0.01,lines:{show:true}},size,{x:-1000,y:-500,scale:4},{w:400,h:300});
  assert.equal(drawn.upright.d,'M40 0V300M240 0V300');
  assert.equal(drawn.level.d,'M0 100H400M0 300H400');
  assert.equal(shapes.gridLines({...grid,lines:{show:true}},size,{x:2000,y:0,scale:1},{w:400,h:300}),null);
});

test('dashes and dots repeat the same way in every square',()=>{
  const stage={w:400,h:300},view={x:-30,y:-20,scale:1};
  const dashed=shapes.gridLines({...grid,lines:{show:true,style:'dashed'}},size,view,stage);
  assert.deepEqual(dashed.dash,[6.25,6.25]);
  // Strokes start 20 and 30 pixels past a corner; a dash is centered on each corner.
  assert.equal(dashed.upright.offset,23.13);
  assert.equal(dashed.level.offset,33.13);
  const dotted=shapes.gridLines({...grid,lines:{show:true,style:'dotted'}},size,view,stage);
  assert.deepEqual([dotted.dash,dotted.round,dotted.upright.offset],[[0,6.25],true,20]);
  // Thick strokes on the same squares space out instead of running together.
  const thick=style=>shapes.gridLines({...grid,lines:{show:true,style,width:5}},size,view,stage).dash;
  assert.deepEqual([thick('dashed'),thick('dotted')],[[12.5,12.5],[0,12.5]]);
});

test('tokens settle to cover whole squares',()=>{
  const where=(point,spaces)=>{const found=shapes.snapToken(point,spaces,grid,size);return [Math.round(found.x*size.w),Math.round(found.y*size.h)];};
  // One and three spaces center on a square; two and four on a corner.
  assert.deepEqual(where(at(112,97),1),[125,75]);
  assert.deepEqual(where(at(112,97),3),[125,75]);
  assert.deepEqual(where(at(112,97),2),[100,100]);
  assert.deepEqual(where(at(138,130),4),[150,150]);
  // Squares reaching past the parking area leave the token a square inside it.
  const edge=shapes.snapToken({x:1.25,y:-0.25},1,{...grid,size:0.4},size);
  assert.ok(edge.x<=1.25&&edge.y>=-0.25);
});

test('a dragged token dropped near where grid lines cross stands on the crossing',()=>{
  // Squares are 50 pixels; (100,100) is a crossing and (125,75) a square's middle.
  const where=(point,spaces,crossings=true)=>{const found=shapes.snapToken(point,spaces,grid,size,{crossings});return [Math.round(found.x*size.w),Math.round(found.y*size.h)];};
  assert.deepEqual(where(at(108,94),1),[100,100]);
  // Farther than a quarter square from the crossing, it settles in the square as before.
  assert.deepEqual(where(at(115,88),1),[125,75]);
  assert.deepEqual(where(at(112,97),3),[100,100]);
  // Even widths already stand on crossings; new tokens (no `crossings`) keep to squares.
  assert.deepEqual(where(at(108,94),2),[100,100]);
  assert.deepEqual(where(at(108,94),1,false),[125,75]);
  // Arrow keys move a square at a time, so a token on a crossing stays on crossings.
  assert.deepEqual(where(at(150,100),1),[150,100]);
});

test('with snapping off an area starts where it was drawn, still sized in squares',()=>{
  const made=shapes.shapeFromDrag('circle',at(113,87),at(311,87),grid,size,false);
  assert.deepEqual(made,{...at(113,87),props:{shape:'circle',feet:20,angle:0}});
});

test('each arrow press moves a snapping token one square',()=>{
  const view={drag:null,paint(){},onMove(id,point){item.position=shapes.snapToken(point,1,grid,size);}};
  const item={id:'t',position:at(125,75),locked:false,step:()=>shapes.squareStep(grid,size)};
  const press=(key,shiftKey=false)=>TableMapView.prototype.key.call(view,item,{key,shiftKey,preventDefault(){}});
  const where=()=>[Math.round(item.position.x*size.w),Math.round(item.position.y*size.h)];
  press('ArrowRight');press('ArrowDown');assert.deepEqual(where(),[175,125]);
  press('ArrowLeft',true);assert.deepEqual(where(),[75,125]);
});

test('a drawn box keeps its top-left corner first and refuses a sliver',()=>{
  assert.deepEqual(shapes.boxFromDrag({x:0.6,y:0.5},{x:0.2,y:0.1}),{shape:'rect',points:[[0.2,0.1],[0.6,0.5]]});
  assert.equal(shapes.boxFromDrag({x:0.5,y:0.1},{x:0.5005,y:0.9}),null);
});

test('drawings give their corners, follow a dragged handle, and are named by color',()=>{
  const box={shape:'rect',points:[[0.2,0.1],[0.6,0.5]],color:'fog'};
  assert.deepEqual(shapes.drawingCorners(box),[{x:0.2,y:0.1},{x:0.6,y:0.1},{x:0.6,y:0.5},{x:0.2,y:0.5}]);
  const outline={shape:'polygon',points:[[0.1,0.1],[0.3,0.1],[0.2,0.4]],color:'teal'};
  const moved=shapes.drawingCorners(outline,0.5,0.25).map(p=>[Math.round(p.x*100),Math.round(p.y*100)]);
  assert.deepEqual(moved,[[60,35],[80,35],[70,65]]);
  assert.equal(shapes.describeDrawing(box),'Fog rectangle');
  assert.equal(shapes.describeDrawing(outline),'Teal polygon');
  assert.ok(shapes.outlineArea(shapes.drawingCorners(outline))>0.05);
  assert.ok(shapes.outlineArea([{x:0,y:0},{x:0.5,y:0.5},{x:1,y:1}])<1e-9);
});
