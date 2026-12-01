'use strict';
(() => {
 const journal=document.getElementById('journal'),notice=document.getElementById('journal-message');
 const dialog=document.getElementById('attendance-correction'),form=document.getElementById('correction-form');
 let editing=null,editVersion=null,inFlight=false,polling=false;
 const readOnly=journal.dataset.date!==journal.dataset.today;
 const duration=value=>value==null?'—':`${Math.floor(value/3600)}:${String(Math.floor(value%3600/60)).padStart(2,'0')}`;
 function render(row){
  const el=journal.querySelector(`[data-child-id="${row.child_id}"]`);if(!el)return;
  if(JSON.parse(el.dataset.record).version>row.version)return;el.dataset.record=JSON.stringify(row);for(const key of ['check_in','check_out','duration_seconds'])el.querySelector(`[data-field="${key}"]`).dataset.label=tr(key==='duration_seconds'?'duration':key);
  for(const key of ['status','check_in','check_out','duration_seconds'])el.querySelector(`[data-field="${key}"]`).textContent=key==='status'?tr(row[key]):key==='duration_seconds'?duration(row[key]):row[key]||'—';
  const button=el.querySelector('[data-transition]');button.textContent=tr(row.status==='checked_out'?'checked_out':row.status==='present'?'check_out':'check_in');
  button.disabled=readOnly||row.status==='checked_out'||(row.status==='not_arrived'&&!row.active)||inFlight;
 }
 function counts(values){for(const [key,value] of Object.entries(values)){const el=document.querySelector(`[data-metric="${key}"] strong`);if(el){el.textContent=value;el.dataset.value=value;}}}
 async function refresh(){
  if(polling||inFlight||document.hidden)return;polling=true;
  try{const response=await fetch('/api/attendance'+location.search,{headers:{Accept:'application/json'}});if(!response.ok||response.redirected)throw Error(tr('attendance_load_failed'));const data=await response.json();data.rows.forEach(render);counts(data.counts);}catch(error){notice.textContent=error.message;}finally{polling=false;}
 }
 async function save(el,action,values={}){
  if(inFlight)return false;inFlight=true;notice.textContent='';el.querySelectorAll('button').forEach(b=>b.disabled=true);
  const data=JSON.parse(el.dataset.record),body=new URLSearchParams({date:journal.dataset.date,version:data.version,action,group_id:new URLSearchParams(location.search).get('group_id')||'',q:new URLSearchParams(location.search).get('q')||'',...values});
  let ok=false;
  try{const response=await fetch('/api/attendance/'+data.child_id,{method:'POST',headers:{'X-CSRF-Token':document.querySelector('meta[name="csrf-token"]').content},body});if(response.redirected)throw Error(tr('attendance_load_failed'));const result=await response.json();if(!response.ok)throw Error(result.message||tr('server_error'));render(result.row);counts(result.counts);ok=true;}
  catch(error){notice.textContent=error.message;document.getElementById('correction-error').textContent=error.message;}
  finally{inFlight=false;el.querySelector('[data-correct]').disabled=journal.dataset.date>journal.dataset.today;render(JSON.parse(el.dataset.record));}
  return ok;
 }
 journal.addEventListener('click',async event=>{
  const el=event.target.closest('.journal-row');if(!el||inFlight)return;const data=JSON.parse(el.dataset.record);
  if(event.target.closest('[data-transition]'))await save(el,data.status==='present'?'check_out':'check_in');
  if(event.target.closest('[data-correct]')){editing=el;editVersion=data.version;form.reset();form.elements.check_in.value=data.check_in_local;form.elements.check_out.value=data.check_out_local;document.getElementById('correction-error').textContent='';dialog.showModal();}
 });
 form.addEventListener('submit',async event=>{event.preventDefault();const button=form.querySelector('button:not([type="button"])');button.disabled=true;
  try{if(await save(editing,'correct',{version:editVersion,check_in:form.elements.check_in.value,check_out:form.elements.check_out.value,reason:form.elements.reason.value}))dialog.close();}finally{button.disabled=false;}});
 document.getElementById('cancel-correction').onclick=()=>dialog.close();
 journal.querySelectorAll('.journal-row').forEach(el=>render(JSON.parse(el.dataset.record)));
 setInterval(refresh,15000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
})();
