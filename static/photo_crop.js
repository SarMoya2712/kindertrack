'use strict';
// Crop selected uploads locally; the server still validates every resulting file.
window.cropPhoto = file => new Promise((resolve,reject)=>{
 const url=URL.createObjectURL(file),img=new Image();
 img.onerror=()=>{URL.revokeObjectURL(url);reject(Error(tr('image_invalid')));};
 img.onload=()=>{
  URL.revokeObjectURL(url);
  const dialog=document.createElement('dialog'),heading=document.createElement('h2'),hint=document.createElement('p');heading.textContent=tr('crop_photo');hint.textContent=tr('crop_hint');
  const canvas=document.createElement('canvas');canvas.width=canvas.height=600;canvas.className='crop-canvas';canvas.setAttribute('aria-label',tr('crop_photo'));
  const label=document.createElement('label'),zoom=document.createElement('input');label.textContent=tr('zoom');zoom.type='range';zoom.min=1;zoom.max=3;zoom.step=.01;zoom.value=1;label.append(zoom);
  const controls=document.createElement('div');controls.className='form-footer';const cancel=document.createElement('button'),save=document.createElement('button');cancel.type=save.type='button';cancel.className='button secondary';save.className='button';cancel.textContent=tr('cancel');save.textContent=tr('save');controls.append(cancel,save);
  dialog.append(heading,hint,canvas,label,controls);document.body.append(dialog);
  let x=300,y=300,drag=null;const base=600/Math.min(img.width,img.height),ctx=canvas.getContext('2d');
  function draw(){const scale=base*Number(zoom.value),w=img.width*scale,h=img.height*scale;x=Math.max(600-w/2,Math.min(w/2,x));y=Math.max(600-h/2,Math.min(h/2,y));ctx.clearRect(0,0,600,600);ctx.drawImage(img,x-w/2,y-h/2,w,h);}
  zoom.oninput=draw;
  canvas.onpointerdown=event=>{canvas.setPointerCapture(event.pointerId);drag=[event.clientX,event.clientY];};
  canvas.onpointermove=event=>{if(!drag)return;const ratio=600/canvas.getBoundingClientRect().width;x+=(event.clientX-drag[0])*ratio;y+=(event.clientY-drag[1])*ratio;drag=[event.clientX,event.clientY];draw();};
  canvas.onpointerup=canvas.onpointercancel=()=>drag=null;
  function close(value){dialog.close();dialog.remove();resolve(value);}
  cancel.onclick=()=>close(null);dialog.oncancel=event=>{event.preventDefault();close(null);};
  save.onclick=()=>{save.disabled=true;canvas.toBlob(blob=>{if(blob)close(new File([blob],file.name.replace(/\.[^.]+$/,'')+'.jpg',{type:'image/jpeg'}));else{dialog.close();dialog.remove();reject(Error(tr('image_invalid')));}},'image/jpeg',.92);};
  draw();dialog.showModal();
 };
 img.src=url;
});
