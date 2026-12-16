/* A square crop of a chosen picture: drag or use the arrow keys to position it,
   zoom with a slider, and click to choose another. Transparency is kept. */
(function(root){
  const TYPES=['image/png','image/jpeg','image/webp'];
  // Art with a clear corner brings its own outline. Solid art would show as a square.
  const cornersSolid=(pixels,width,height)=>[0,width-1,width*(height-1),width*height-1]
    .every(index=>pixels[index*4+3]===255);
  // Keep the crop inside the picture: its scale, and the point at the middle.
  const framed=(size,image,zoom,center)=>{
    const scale=Math.max(size/image.width,size/image.height)*zoom,half=size/(2*scale);
    const held=(value,length)=>Math.max(half,Math.min(length-half,value));
    return {scale,x:held(center.x,image.width),y:held(center.y,image.height)};
  };
  const webp=async(canvas,quality)=>{
    const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/webp',quality));
    if(!blob)throw Error('Could not prepare the image.');
    return blob;
  };
  // Keep the whole frame in a browser-friendly copy without the upload's metadata.
  const portraitSource=async file=>{
    const limit=1.5*1024*1024;
    const image=await createImageBitmap(file);
    try{
      const canvas=document.createElement('canvas');
      const context=canvas.getContext('2d');
      for(const size of [1600,1024,640]){
        const scale=Math.min(1,size/Math.max(image.width,image.height));
        canvas.width=Math.max(1,Math.round(image.width*scale));
        canvas.height=Math.max(1,Math.round(image.height*scale));
        context.drawImage(image,0,0,canvas.width,canvas.height);
        const blob=await webp(canvas,0.88);
        if(blob.size<=limit)return blob;
      }
      throw Error('Could not prepare the full portrait.');
    }finally{image.close();}
  };

  class SquareCrop {
    constructor({canvas,zoom,onChoose,onLoad=()=>{},onDraw=()=>{},label='Crop preview',wheelZoom=false}){
      Object.assign(this,{canvas,zoomInput:zoom,onChoose,onLoad,onDraw,label});
      this.context=canvas.getContext('2d');
      this.image=null;this.center={x:0,y:0};this.zoom=1;this.pointer=null;this.dragged=false;this.version=0;
      this.listen(wheelZoom);this.draw();
    }
    listen(wheelZoom){
      const {canvas}=this;
      canvas.onclick=()=>{if(!this.dragged)this.onChoose();this.dragged=false;};
      canvas.onkeydown=event=>{
        if(event.key==='Enter'||event.key===' '){event.preventDefault();this.onChoose();return;}
        const way={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[event.key];
        if(!this.image||!way)return;
        event.preventDefault();
        const step=event.shiftKey?32:8;
        this.shift(way[0]*step,way[1]*step);
      };
      const updateZoom=()=>{this.zoom=Number(this.zoomInput.value);this.draw();};
      this.zoomInput.oninput=updateZoom;
      if(wheelZoom)canvas.addEventListener('wheel',event=>{
        if(!this.image||!event.deltaY||event.ctrlKey||event.metaKey)return;
        event.preventDefault();
        const units=event.deltaMode===1?16:event.deltaMode===2?canvas.clientHeight:1;
        const steps=Math.max(1,Math.round(Math.abs(event.deltaY)*units/8));
        this.zoomInput.stepUp(event.deltaY<0?steps:-steps);
        updateZoom();
      },{passive:false});
      canvas.onpointerdown=event=>{
        if(!this.image)return;
        this.pointer={id:event.pointerId,x:event.clientX,y:event.clientY,startX:event.clientX,startY:event.clientY};
        this.dragged=false;
        canvas.setPointerCapture(event.pointerId);canvas.classList.add('dragging');
      };
      canvas.onpointermove=event=>{
        const pointer=this.pointer;
        if(!pointer||pointer.id!==event.pointerId||!this.image)return;
        if(Math.hypot(event.clientX-pointer.startX,event.clientY-pointer.startY)>4)this.dragged=true;
        const shown=canvas.width/canvas.getBoundingClientRect().width;
        this.shift((pointer.x-event.clientX)*shown,(pointer.y-event.clientY)*shown);
        pointer.x=event.clientX;pointer.y=event.clientY;
      };
      const stop=()=>{this.pointer=null;canvas.classList.remove('dragging');};
      canvas.onpointerup=stop;canvas.onpointercancel=()=>{stop();this.dragged=false;};
    }
    // Move the middle of the crop by this many canvas pixels.
    shift(x,y){
      const {scale}=framed(this.canvas.width,this.image,this.zoom,this.center);
      this.center={x:this.center.x+x/scale,y:this.center.y+y/scale};this.draw();
    }
    draw(){
      const {canvas,context,image}=this;
      context.clearRect(0,0,canvas.width,canvas.height);
      if(!image){
        context.fillStyle='#9ca8b5';context.font='14px sans-serif';context.textAlign='center';
        context.fillText('Choose an image to preview',canvas.width/2,canvas.height/2);
        return;
      }
      const {scale,x,y}=framed(canvas.width,image,this.zoom,this.center);
      this.center={x,y};
      context.drawImage(image,canvas.width/2-x*scale,canvas.height/2-y*scale,image.width*scale,image.height*scale);
      this.onDraw();
    }
    // Show a file or an address. A later choice, or leaving the form, wins.
    async load(source,{x=0.5,y=0.5,zoom=1}={}){
      const version=++this.version;
      const blob=source instanceof Blob?source:await fetch(source).then(response=>{
        if(!response.ok)throw Error('Could not load the current image.');
        return response.blob();
      });
      const loaded=await createImageBitmap(blob);
      if(version!==this.version||!this.canvas.isConnected){loaded.close();return;}
      this.image?.close();this.image=loaded;
      this.center={x:x*loaded.width,y:y*loaded.height};this.zoom=zoom;this.zoomInput.value=String(zoom);
      this.canvas.classList.remove('empty');
      this.canvas.setAttribute('aria-label',`${this.label}. Click or press Enter to choose another image; drag or use arrow keys to position it.`);
      this.draw();this.onLoad();
      return blob;
    }
    framing(){
      return {x:this.center.x/this.image.width,y:this.center.y/this.image.height,zoom:this.zoom};
    }
    // With `round`, solid art is cut to a circle; art with its own outline is left alone.
    async blob({round=false}={}){
      let source=this.canvas;
      const {width,height}=source;
      if(round&&cornersSolid(this.context.getImageData(0,0,width,height).data,width,height)){
        source=this.canvas.ownerDocument.createElement('canvas');
        source.width=width;source.height=height;
        const context=source.getContext('2d');
        context.beginPath();context.arc(width/2,height/2,width/2,0,Math.PI*2);context.clip();
        context.drawImage(this.canvas,0,0);
      }
      return webp(source,0.9);
    }
    close(){this.version++;this.image?.close();this.image=null;}
  }

  const api={TYPES,cornersSolid,framed,portraitSource,SquareCrop};
  if(typeof module==='object'&&module.exports)module.exports=api;else root.TableForgeCrop=api;
})(typeof window==='undefined'?globalThis:window);
