'use strict';
setInterval(async()=>{
 if(document.hidden)return;
 try{const response=await fetch('/api/attendance/summary');if(!response.ok||response.redirected)return;const data=await response.json();
 const genders=data.gender_counts;
 if(genders){let position=0;const total=Object.values(genders).reduce((sum,value)=>sum+value,0);for(const key of ['male','female','unspecified']){const value=genders[key];
  const count=document.querySelector(`[data-gender-count="${key}"]`),segment=document.querySelector(`[data-gender-segment="${key}"]`);
  const width=total?value*100/total:0;if(count)count.textContent=value;if(segment){segment.setAttribute('x',position);segment.setAttribute('width',width);}position+=width;
 }}for(const [key,value] of Object.entries(data)){const el=document.querySelector(`[data-metric="${key}"] strong`);if(el){el.textContent=value;el.dataset.value=value;}}}catch(_){}
},15000);
