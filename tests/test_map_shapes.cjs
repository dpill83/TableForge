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
