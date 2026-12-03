const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {test}=require('node:test');
const vm=require('node:vm');

const source=readFileSync(require.resolve('../web/js/app.js'),'utf8');
const start=source.indexOf('  const openChatImage=');
const end=source.indexOf('  const render=',start);
assert.ok(start>=0&&end>start);

function element(){
  const attributes=new Map();
  const listeners=new Map();
  return {
    style:{},
    addEventListener(type,listener){listeners.set(type,listener);},
    dispatch(type,event){listeners.get(type)?.(event);},
    setAttribute(name,value){attributes.set(name,value);},
    getAttribute(name){return attributes.get(name);},
    append(child){this.child=child;},
  };
}

function viewer(src){
  const stage=element(),zoom=element(),img=element(),root=element();
  const dialog=Object.assign(element(),{
    querySelector:selector=>({'.chat-image-stage':stage,button:zoom,img}[selector]),
    showModal(){this.open=true;},
    close(){this.open=false;this.dispatch('close');},
    remove(){root.child=null;},
  });
  zoom.setAttribute('aria-pressed','false');
  zoom.scrollIntoView=()=>{zoom.centered=true;};
  img.naturalWidth=1200;
  img.getBoundingClientRect=()=>({width:600});
  const document={createElement:tag=>tag==='dialog'?dialog:element()};
  const context={document,$:()=>root};
  vm.runInNewContext(source.slice(start,end)+'\nthis.buildThumbnail=chatImageThumbnail;',context);
  return {thumbnail:context.buildThumbnail(src,'Chat image'),root,dialog,stage,zoom,img};
}

test('chat image thumbnails open the original image in an in-place modal',()=>{
  for(const route of ['images','attachments']){
    const src=`/api/saves/save-id/${route}/image-id`;
    const {thumbnail,root,dialog,img}=viewer(src);
    assert.equal(thumbnail.type,'button');
    assert.equal(thumbnail.child.src,src);
    thumbnail.dispatch('click');
    assert.equal(root.child,dialog);
    assert.equal(dialog.open,true);
    assert.equal(img.src,src);
    assert.equal(img.alt,'Chat image');
  }
});

test('the image toggles zoom and clicking outside dismisses the modal',()=>{
  const {thumbnail,root,dialog,stage,zoom,img}=viewer('/api/saves/save-id/images/image-id');
  thumbnail.dispatch('click');
  zoom.dispatch('click');
  dialog.dispatch('click',{target:img});
  assert.equal(dialog.open,true);
  assert.equal(zoom.getAttribute('aria-pressed'),'true');
  assert.equal(img.style.width,'1200px');
  assert.equal(zoom.centered,true);
  zoom.dispatch('click');
  assert.equal(zoom.getAttribute('aria-pressed'),'false');
  assert.equal(img.style.width,'');
  dialog.dispatch('click',{target:stage});
  assert.equal(dialog.open,false);
  assert.equal(root.child,null);
});
