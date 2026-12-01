'use strict';
setInterval(async()=>{
 if(document.hidden)return;
 try{const response=await fetch('/api/attendance/summary');if(!response.ok||response.redirected)return;const data=await response.json();for(const [key,value] of Object.entries(data)){const el=document.querySelector(`[data-metric="${key}"] strong`);if(el){el.textContent=value;el.dataset.value=value;}}}catch(_){}
},15000);
