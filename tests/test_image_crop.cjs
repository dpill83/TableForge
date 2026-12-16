const assert=require('node:assert/strict');
const {test}=require('node:test');
const {cornersSolid,framed,portraitSource,SquareCrop}=require('../web/js/image-crop.js');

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

test('the portrait wheel updates the same zoom as the slider without scrolling the page',()=>{
  let wheel,redraws=0,prevented=0;
  const context={clearRect(){},fillText(){},drawImage(){}};
  const canvas={width:320,getContext:()=>context,addEventListener(type,listener,options){
    assert.equal(type,'wheel');
    assert.equal(options.passive,false);
    wheel=listener;
  }};
  const zoom={value:'1',stepUp(steps){
    const value=Math.round(Number(this.value)*100)+steps;
    this.value=String(Math.max(100,Math.min(400,value))/100);
  }};
  const crop=new SquareCrop({canvas,zoom,wheelZoom:true,onDraw:()=>redraws++});
  const scroll=(deltaY,ctrlKey=false)=>wheel({deltaY,ctrlKey,deltaMode:0,preventDefault:()=>prevented++});
  scroll(-120);
  assert.equal(prevented,0);
  crop.image={width:400,height:800};
  crop.center={x:200,y:400};
  scroll(-120,true);
  assert.equal(prevented,0);
  scroll(-120);
  assert.equal(crop.zoom,1.15);
  assert.equal(zoom.value,'1.15');
  scroll(120);
  assert.equal(crop.zoom,1);
  assert.equal(zoom.value,'1');
  assert.equal(redraws,2);
  assert.equal(prevented,2);
});

test('reopening a tall portrait restores its zoom, position and preview',async t=>{
  const source=new Blob(['portrait'],{type:'image/webp'});
  t.mock.method(globalThis,'fetch',async()=>({ok:true,blob:async()=>source}));
  const original=globalThis.createImageBitmap;
  globalThis.createImageBitmap=async()=>({width:400,height:800,close(){}});
  t.after(()=>{globalThis.createImageBitmap=original;});
  const makeCrop=()=>{
    let preview;
    const context={clearRect(){},fillText(){},drawImage(_image,...rect){preview=rect;}};
    const canvas={width:320,height:320,isConnected:true,getContext:()=>context,
      classList:{remove(){}},setAttribute(){}};
    const zoom={};
    return {crop:new SquareCrop({canvas,zoom}),zoom,preview:()=>preview};
  };
  const first=makeCrop();
  await first.crop.load(source);
  first.zoom.value='2.5';first.zoom.oninput();
  first.crop.shift(40,-250);
  const framing=first.crop.framing();
  const reopened=makeCrop();
  assert.equal(await reopened.crop.load('/saved-source',framing),source);
  assert.equal(reopened.zoom.value,'2.5');
  assert.deepEqual(reopened.crop.framing(),framing);
  assert.ok(reopened.preview().every((value,index)=>Math.abs(value-first.preview()[index])<1e-9));
});

test('saving a large portrait scales the entire tall image in proportion',async t=>{
  const originalBitmap=globalThis.createImageBitmap,originalDocument=globalThis.document;
  let closed=false,drawn;
  const bitmap={width:1200,height:2400,close(){closed=true;}};
  const output=new Blob(['full frame'],{type:'image/webp'});
  const canvas={
    getContext(){return {drawImage(...args){drawn=args;}};},
    toBlob(done){done(output);}
  };
  globalThis.createImageBitmap=async()=>bitmap;
  globalThis.document={createElement:()=>canvas};
  t.after(()=>{
    globalThis.createImageBitmap=originalBitmap;
    globalThis.document=originalDocument;
  });
  assert.equal(await portraitSource(new Blob()),output);
  assert.deepEqual(drawn,[bitmap,0,0,800,1600]);
  assert.equal(closed,true);
});
