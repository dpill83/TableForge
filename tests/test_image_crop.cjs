const assert=require('node:assert/strict');
const {test}=require('node:test');
const {cornersSolid,framed}=require('../web/js/image-crop.js');

const pixels=(width,height,alpha)=>Array.from({length:width*height},(_,index)=>[0,0,0,alpha(index%width,Math.floor(index/width))]).flat();

test('solid art is told apart from art with its own clear outline',()=>{
  assert.equal(cornersSolid(pixels(4,4,()=>255),4,4),true);
  assert.equal(cornersSolid(pixels(4,4,(x,y)=>x===3&&y===3?0:255),4,4),false);
  assert.equal(cornersSolid(pixels(4,4,(x,y)=>x===1&&y===1?0:255),4,4),true,'a hole in the middle is not an outline');
});

test('a crop covers the square and stays inside the picture',()=>{
  assert.deepEqual(framed(100,{width:400,height:200},1,{x:200,y:100}),{scale:0.5,x:200,y:100});
  assert.deepEqual(framed(100,{width:400,height:200},1,{x:0,y:900}),{scale:0.5,x:100,y:100});
  assert.deepEqual(framed(100,{width:200,height:200},2,{x:0,y:200}),{scale:1,x:50,y:150});
});
